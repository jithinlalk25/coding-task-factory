"""Cross-run duplicate check: the same cell kept producing the same idea in every run.

Within a run, siblings in the plan prompt already prevent repeats; this adds memory across runs:
- registry(): every idea built by an earlier run in runs/ (one entry per slug). The shipped
  dataset is not in it: a fresh checkout starts from a clean slate.
- prompt_siblings(): earlier ideas as "do not repeat" lines for the plan prompt.
- check(): after a plan, one judge call: same core capability as an earlier idea? -> re-plan.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from task_factory import context, events, llm
from task_factory.gates import novelty
from task_factory.pipeline.prompting import fill

SEND_ALL = 60  # registry this small: send every earlier idea to the judge (wording can differ a lot)

SCHEMA = {
    "type": "object",
    "properties": {"duplicate": {"type": "boolean"}, "duplicate_of": {"type": "string"},
                   "reason": {"type": "string"}},
    "required": ["duplicate", "duplicate_of", "reason"],
}


def _run_order(rdir: Path) -> tuple:
    started = events.read_run_json(rdir).get("started_at") or ""
    return (str(started), rdir.name)


def registry(exclude_run: str | None = None, runs_dir: Path | None = None) -> list[dict]:
    """Earlier ideas, oldest run first, one per slug."""
    runs_dir = runs_dir or context.get().paths.runs
    out, seen = [], set()
    rdirs = sorted((p for p in runs_dir.glob("*") if p.is_dir() and p.name != exclude_run), key=_run_order)
    for rdir in rdirs:
        for f in sorted(rdir.glob("cand/*/idea.json")):
            idea = json.loads(f.read_text())
            if idea["slug"] in seen:
                continue
            seen.add(idea["slug"])
            out.append({"id": f"{rdir.name}/{idea['slug']}", "run": rdir.name, "slug": idea["slug"],
                        "cell": idea.get("subsystem", ""), "title": idea.get("title", ""),
                        "summary": str(idea.get("summary", "")), "building_block": idea.get("building_block")})
    return out


def block_counts(exclude_run: str | None = None, runs_dir: Path | None = None) -> Counter:
    """Building blocks of every valid task of earlier runs (record.json status `valid`); rejected
    ideas do not use up a block. Independent of the dedupe gate's settings."""
    runs_dir = runs_dir or context.get().paths.runs
    out: Counter = Counter()
    for f in sorted(runs_dir.glob("*/cand/*/idea.json")):
        if f.parent.parent.parent.name == exclude_run:
            continue
        rec = f.parent / "record.json"
        if rec.is_file() and json.loads(rec.read_text()).get("status") == "valid":
            block = json.loads(f.read_text()).get("building_block")
            if block:
                out[block] += 1
    return out


def _line(p: dict, n: int = 350) -> str:
    s = " ".join(p["summary"].split())
    return f"{p['title']}: {s[:n]}{'...' if len(s) > n else ''}"


def prompt_siblings(cell: str, prior: list[dict]) -> list[dict]:
    """Sibling entries for the plan prompt: every earlier idea, the same cell's with a summary,
    other cells' as a title only (a cell once re-planned another cell's earlier idea)."""
    tag = "BUILT IN AN EARLIER RUN, do not repeat this capability or a variant: "
    same = [p for p in prior if p["cell"] == cell]
    other = [p for p in prior if p["cell"] != cell]
    return ([{"title": tag + p["title"], "summary": " ".join(p["summary"].split())[:300]} for p in same]
            + [{"title": tag + p["title"], "summary": "(another area)"} for p in other])


def candidates(idea: dict, prior: list[dict]) -> list[dict]:
    if len(prior) <= SEND_ALL:
        return prior
    q = novelty.query(idea)
    hits = novelty.rank([f"{p['title']} {p['summary']}" for p in prior], q, 20, min_terms=2)
    picked = {i for _, i in hits} | {i for i, p in enumerate(prior) if p["cell"] == idea.get("subsystem")}
    return [prior[i] for i in sorted(picked)]


def check(idea: dict, prior: list[dict]) -> dict:
    """{duplicate, duplicate_of, reason, compared}. No call when there is nothing to compare."""
    cands = candidates(idea, prior)
    if not cands:
        return {"duplicate": False, "duplicate_of": "", "reason": "no earlier ideas", "compared": 0}
    view = f"{idea.get('title', '')}\n{' '.join(str(idea.get('summary', '')).split())}"
    text = fill("dedupe", idea=view, prior="\n".join(f"- {p['id']}: {_line(p)}" for p in cands))
    out = dict(llm.ask("dedupe", text, schema=SCHEMA).data)
    if out["duplicate"] and out["duplicate_of"] not in {p["id"] for p in cands}:
        out["reason"] += f" (named id {out['duplicate_of']!r} is not in the list)"
    out["compared"] = len(cands)
    return out
