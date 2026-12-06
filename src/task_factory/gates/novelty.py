"""Novelty gate: is the planned feature already upstream? Cheap evidence + one judge call.

Evidence (no LLM): identifiers from the plan that are new on the upstream default branch vs the
base commit (git grep), the unreleased CHANGES section, the closest docs/examples paragraphs, and
the closest cached issue/PR titles. Judge (Opus, medium effort) -> verdict:
  upstream | docs-recipe          -> reject (the agent could recall the real change / the recipe)
  requested | third-party | novel -> keep, and disclose the verdict in the task's metadata.
Setup (`factory setup`): a shallow clone of upstream main + the issue-title cache.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

from task_factory import context, llm
from task_factory.pipeline.prompting import fill
from task_factory.workspace import RunAbort

REJECT = {"upstream", "docs-recipe"}
STOP = set("""a an and are as at be been but by can for from has have if in into is it its not of on or
that the their then there these this to was when where which while will with without would should
new each also same only like used uses using given""".split())  # domain words stay: IDF weighs them

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["upstream", "docs-recipe", "requested", "third-party", "novel"]},
        "evidence": {"type": "array", "items": {"type": "object", "properties": {
            "source": {"type": "string"}, "ref": {"type": "string"}, "why": {"type": "string"}},
            "required": ["source", "ref", "why"]}},
        "disclosure": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "evidence", "disclosure", "reason"],
}


def _stop() -> set[str]:
    return STOP | {w.lower() for w in context.get().pack.stopwords}


def _idea_text(idea: dict) -> str:
    parts = [idea.get("title", ""), idea.get("summary", "")]
    inter = idea.get("interactions") or []
    parts += inter if isinstance(inter, list) else [str(inter)]
    return "\n".join(str(p) for p in parts)


def identifiers(text: str) -> list[str]:
    """API-looking names: `backticked` names and snake_case words."""
    names: set[str] = set()
    for m in re.findall(r"`([^`]+)`", text):
        names.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", m))
    names.update(re.findall(r"\b[a-z]+_[a-z0-9_]+\b", text))
    stop = _stop()
    return sorted(n for n in names if n.lower() not in stop)[:40]


def words(text: str) -> set[str]:
    stop = _stop()
    return {w for w in re.findall(r"[a-z][a-z0-9_]{3,}", text.lower()) if w not in stop}


def query(idea: dict) -> dict[str, float]:
    """Term weights: title/slug words 3 (the feature's name), summary words 0.5 (context)."""
    q = {w: 0.5 for w in words(str(idea.get("summary", "")))}
    q.update({w.rstrip("s") if len(w) > 4 else w: 3.0
              for w in words(str(idea.get("title", "")) + " " + idea.get("slug", "").replace("-", " "))})
    return q


def rank(docs: list[str], q: dict[str, float], top: int, min_terms: int = 2) -> list[tuple[float, int]]:
    """IDF-weighted term overlap (rare shared words count most). Returns (score, index)."""
    toks = [{w.rstrip("s") if len(w) > 4 else w for w in re.findall(r"[a-z][a-z0-9_]{3,}", d.lower())} for d in docs]
    n = len(docs)
    df = {w: sum(w in t for t in toks) for w in q}
    out = []
    for i, t in enumerate(toks):
        shared = [w for w in q if w in t]
        if len(shared) >= min_terms:
            score = sum(q[w] * math.log((n + 1) / (df[w] + 1)) for w in shared)
            out.append((score / math.sqrt(max(len(t), 4)), i))  # long texts don't win by size
    return sorted(out, reverse=True)[:top]


def _git_grep(repo: Path, ident: str, rev: str | None = None) -> list[str]:
    cmd = ["git", "-C", str(repo), "grep", "-n", "-I", "-F", "-w", ident]
    cmd += [rev] if rev else []
    cmd += ["--", *context.get().pack.novelty_paths]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return [line for line in p.stdout.splitlines() if line.strip()]


def grep_evidence(idents: list[str], limit: int = 60) -> str:
    """Names the plan introduces (absent from the base): any hit on main is a strong upstream sign."""
    f = context.get()
    out, new_names = [], []
    for ident in idents:
        if ident[:1].isupper() and ident.isupper() or ident in ("True", "False", "None"):
            continue
        if _git_grep(f.paths.repo, ident, f.pack.base_commit):
            continue  # already exists in the base: says nothing about upstream
        new_names.append(ident)
        main_hits = _git_grep(f.paths.repo_main, ident)
        if main_hits:
            out.append(f"`{ident}`: 0 hits in {f.pack.version}, {len(main_hits)} on main")
            out += [f"    {h[:200]}" for h in main_hits[:6]]
    head = f"New names in the plan (absent from {f.pack.version}): {', '.join(new_names) or '(none)'}\n"
    return head + ("\n".join(out[:limit]) or f"None of them occurs on {f.pack.display_name} main.")


def changes_since_base() -> str:
    f = context.get()
    path = f.paths.repo_main / f.pack.changes_file
    text = path.read_text() if path.exists() else ""
    m = re.search(rf"(?s)^(.*?)^{re.escape(f.pack.changes_heading)}", text, re.M)
    return (m.group(1) if m else text[:6000]).strip()[:8000]


def docs_evidence(q: dict[str, float], top: int = 8) -> str:
    """Closest paragraphs of docs + examples (split on blank lines)."""
    main = context.get().paths.repo_main
    paras = []
    files = sorted({p for g in context.get().pack.docs_globs for p in main.glob(g) if p.is_file()})
    for f in files:
        for i, para in enumerate(re.split(r"\n\s*\n", f.read_text(errors="ignore"))):
            if len(para.strip()) > 40:
                paras.append((f"{f.relative_to(main)} (paragraph {i})", para.strip()[:700]))
    hits = rank([p for _, p in paras], q, top, min_terms=3)
    return "\n\n".join(f"[{paras[i][0]}]\n{paras[i][1]}" for _, i in hits) or "(no matching paragraph)"


def issues_path() -> Path:
    f = context.get()
    return f.paths.novelty_cache / f.pack.issues_cache


def issue_evidence(q: dict[str, float], top: int = 20) -> str:
    path = issues_path()
    if not path.exists():
        return "(issue cache missing)"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    hits = rank([r["t"] for r in rows], q, top, min_terms=2)

    def fmt(r: dict) -> str:
        kind = f"PR {'merged' if r['merged'] else r['s']}" if r["pr"] else f"issue {r['s']}"
        return f"#{r['n']} [{kind}] {r['t']}"

    return "\n".join(fmt(rows[i]) for _, i in hits) or "(no close title)"


class NoveltyUnavailable(RunAbort):
    """The novelty evidence is missing: judging without it would pass every idea as `novel`."""


def missing() -> list[str]:
    """What the novelty gate needs and does not have (empty = ready)."""
    f = context.get()
    out = []
    main = f.paths.repo_main
    if not (main / ".git").exists():
        out.append(f"the upstream main clone ({main})")
    elif f.pack.changes_file and not (main / f.pack.changes_file).exists():
        out.append(f"{f.pack.changes_file} in the upstream main clone ({main})")
    if not issues_path().exists():
        out.append(f"the issue/PR title cache ({issues_path()})")
    return out


def require() -> None:
    """Raise NoveltyUnavailable (a RunAbort: the run stops) naming the remedy if evidence is missing."""
    gaps = missing()
    if gaps:
        raise NoveltyUnavailable("novelty gate: missing " + "; ".join(gaps)
                                 + ". Run `factory setup` (or pass --novelty-gate off)")


def check(idea: dict) -> dict:
    """Novelty verdict for one plan. `reject` is True only for upstream / docs-recipe.
    Raises NoveltyUnavailable rather than judging on empty evidence."""
    require()
    idents, q = identifiers(_idea_text(idea)), query(idea)
    view = {k: idea[k] for k in ("title", "summary", "interactions") if k in idea}
    prompt = fill("novelty", idea=json.dumps(view, indent=1), changes=changes_since_base(),
                  grep=grep_evidence(idents), docs=docs_evidence(q), issues=issue_evidence(q))
    out = dict(llm.ask("novelty", prompt, schema=SCHEMA).data)
    out["reject"] = out["verdict"] in REJECT
    main = context.get().paths.repo_main
    out["main_commit"] = subprocess.run(["git", "-C", str(main), "rev-parse", "--short", "HEAD"],
                                        capture_output=True, text=True).stdout.strip()
    return out
