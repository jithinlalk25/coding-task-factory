"""Planning: which cell each candidate builds in, the composite plan prompt, and the plan gate."""
from __future__ import annotations

import random
import re
import subprocess
from collections import Counter
from pathlib import Path

from task_factory import context, events, llm
from task_factory.gates.spread import plan_spread
from task_factory.pipeline.prompting import fill

# secs. Plans run ~10 s per 1K output tokens: completed high-effort plans took 102-354 s; one
# runaway took 1030 s. 600 s lets the normal tail finish at high effort and still stops a runaway.
PLAN_TIMEOUT = 600

_STR_LIST = {"type": "array", "items": {"type": "string"}}
COMPOSITE_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "slug": {"type": "string"}, "title": {"type": "string"}, "summary": {"type": "string"},
        "interactions": _STR_LIST, "touched_files": _STR_LIST, "difficulty_notes": {"type": "string"},
        "integration_points": _STR_LIST, "breakage_risks": _STR_LIST,
        "per_file": {"type": "array", "items": {
            "type": "object",
            "properties": {"file": {"type": "string"}, "changes": {"type": "string"}},
            "required": ["file", "changes"]}},
        "hazards": {"type": "array", "items": {
            "type": "object",
            "properties": {"category": {"type": "string"}, "file": {"type": "string"},
                           "behaviour": {"type": "string"}},
            "required": ["category", "file", "behaviour"]}},
    },
    "required": ["slug", "title", "summary", "interactions", "touched_files", "difficulty_notes",
                 "integration_points", "breakage_risks", "per_file", "hazards"],
}


def named_cells(pool: list[str], cells_arg: str, n: int, seed: int) -> list[str]:
    """n cells. Cycles when n > len(pool): every cell once (seeded order), then again; siblings in
    the plan prompt keep a repeated cell from repeating an idea."""
    base = [c for c in cells_arg.split(",") if c] or random.Random(seed).sample(pool, len(pool))
    return [base[i % len(base)] for i in range(n)]


def hazard_focus(i: int) -> str:
    """Rotate the preferred hazard categories across a batch (variation)."""
    cats = context.get().pack.hazard_categories
    k = len(cats)
    return ", ".join(cats[(i + j) % k] for j in range(3))


def frozen_surfaces(files: list[str], per_file: int = 15) -> str:
    """Exact messages in the cell's modules + the pack's notes on exact-output tests."""
    f = context.get()
    lines = [f"- {n}" for n in f.pack.frozen_notes]
    rx = re.compile(f.pack.frozen_message_regex)
    for name in files:
        msgs = sorted({next((g for g in m.groups() if g), m.group(0)) for m in rx.finditer((f.src / name).read_text())})
        lines += [f"- {name}: \"{x}\"" for x in msgs[:per_file]]
    return "\n".join(lines)


def source_pack(files: list[str]) -> str:
    f = context.get()
    return "\n\n".join(f"--- {f.pack.source_dir}/{x} ---\n{(f.src / x).read_text()}" for x in files)


def constraints() -> str:
    f = context.get()
    return f.lang.constraints(f.paths.repo) + "\n" + f.pack.constraints_note


def idea_files(idea: dict) -> list[str]:
    """The cell's files plus any existing source file the plan touches."""
    f = context.get()
    base = f.pack.cell(idea["subsystem"]).files
    return sorted(set(base) | {Path(x).name for x in idea.get("touched_files", []) if (f.src / Path(x).name).exists()})


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")


def ask_plan(stage: str, prompt: str, schema: dict) -> llm.Result:
    """Plan call with a timeout and one retry at medium effort (a runaway plan used to hold the
    sequential planning loop for 17 min). A plan cut off at max_tokens is a runaway too."""
    try:
        return llm.ask(stage, prompt, schema=schema, timeout=PLAN_TIMEOUT)
    except Exception as e:  # subprocess.TimeoutExpired, llm.ApiTimeout, an SDK timeout, llm.Truncated
        timed_out = isinstance(e, (subprocess.TimeoutExpired, TimeoutError)) or "Timeout" in type(e).__name__
        if not (timed_out or isinstance(e, llm.Truncated)):
            raise
        why = f"no answer in {PLAN_TIMEOUT}s" if timed_out else "output hit max_tokens"
        events.log(f"{stage}: {why}; retrying once at medium effort", "warn")
        return llm.ask(stage, prompt, schema=schema, effort="medium", timeout=PLAN_TIMEOUT)


def plan_schema(block_names: list[str]) -> dict:
    """The plan schema; with building blocks, `building_block` must name one of them."""
    if not block_names:
        return COMPOSITE_PLAN_SCHEMA
    props = {**COMPOSITE_PLAN_SCHEMA["properties"], "building_block": {"type": "string", "enum": block_names}}
    return {**COMPOSITE_PLAN_SCHEMA, "properties": props,
            "required": [*COMPOSITE_PLAN_SCHEMA["required"], "building_block"]}


def block_rule(cell: str, used: Counter) -> str:
    """Requirement 8 of the plan prompt: the building blocks allowed in `cell`, with how often earlier
    features already used each. Empty when the pack defines no blocks."""
    pack = context.get().pack
    blocks = pack.blocks_for(cell)
    if not blocks:
        return ""
    excluded = [b for b in pack.blocks if b not in blocks]
    lines = "\n".join(f"   - {b.name}: {b.description}"
                      + (f" (already used by {used[b.name]} earlier feature{'s' if used[b.name] > 1 else ''})"
                         if used[b.name] else "") for b in blocks)
    return ("8. One building block. Name in `building_block` the one main mechanism the feature is built around:\n"
            f"{lines}\n"
            "   Choose a block no earlier feature uses, so the batch varies in mechanism, not only in area and names. "
            "The feature may touch other blocks on the way (a new option also shows in help), but `building_block` "
            "names the one it is built around.\n"
            + "".join(f"   Not in this area: {b.name} ({b.description}). Do not build the feature around one, "
                      "under any name.\n" for b in excluded))


def block_check(cell: str, block: str | None, used: Counter) -> dict:
    """Building-block gate: a block earlier features already use is a repeat, unless every block
    allowed in this cell is used (then any is fine)."""
    allowed = [b.name for b in context.get().pack.blocks_for(cell)]
    unused = [b for b in allowed if not used[b]]
    repeat = bool(block and used[block] and unused)
    return {"block": block, "used_before": used[block] if block else 0, "unused": unused, "ok": not repeat}


def plan_composite(cell: str, siblings: list[dict], min_files: int, used_blocks: Counter | None = None) -> dict:
    """Plan + plan gates: the plan must name >= min_files modules that each need a change, and (when
    the pack has building blocks) build on a block no earlier feature uses. One re-plan with
    feedback if either fails. The best try is kept (both gates > grounding alone > block alone,
    earlier first), so fixing one gate never costs the other; the idea records both gate results."""
    c = context.get().pack.cell(cell)
    used = used_blocks or Counter()
    schema = plan_schema([b.name for b in context.get().pack.blocks_for(cell)])
    sib = "\n".join(f"- {s['title']}: {s['summary']}" for s in siblings) or "(none yet)"
    feedback, attempts = "", []
    for _ in range(2):
        r = ask_plan("plan_composite", fill("plan_composite", cell=cell, cell_desc=c.description,
                                            files=", ".join(c.files), min_files=min_files,
                                            siblings=sib, feedback=feedback,
                                            hazard_focus=hazard_focus(len(siblings)),
                                            block_rule=block_rule(cell, used),
                                            frozen=frozen_surfaces(c.files), source=source_pack(c.files)),
                     schema)
        idea = dict(r.data)
        spread = plan_spread(idea)
        bc = block_check(cell, idea.get("building_block"), used) if schema is not COMPOSITE_PLAN_SCHEMA else None
        attempts.append((idea, spread, bc))
        if len(spread) >= min_files and (bc is None or bc["ok"]):
            break
        feedback = ""
        if len(spread) < min_files:
            feedback += (f"\nA previous design changed only {spread}. That is not enough: design a feature "
                         f"that needs real changes in at least {min_files} of these modules: {c.files}.\n")
        if bc and not bc["ok"]:
            feedback += (f"\nA previous design was built on the building block {bc['block']}, which "
                         f"{bc['used_before']} earlier feature(s) already use. Design a different feature, built on "
                         f"one of the unused blocks: {', '.join(bc['unused'])}.\n")

    def score(a: tuple) -> tuple:  # both gates > grounding only (the hard requirement) > block only; earlier first
        _, sp, b = a
        return (len(sp) >= min_files, b is None or b["ok"])

    idea, spread, bc = max(attempts, key=score)  # max keeps the first of equal scores
    idea["slug"] = slugify(idea["slug"])
    idea.update(subsystem=cell, shape="composite",
                plan_gate={"tries": [a[1] for a in attempts], "ok": len(spread) >= min_files})
    if bc is not None:
        idea["block_gate"] = {**bc, "tries": [a[2]["block"] for a in attempts]}
    return idea
