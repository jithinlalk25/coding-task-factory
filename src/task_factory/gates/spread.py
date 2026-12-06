"""Spread: a composite feature must need real changes in several source files.

Plan gate (`grounding`): the plan names >= min_files existing source files that each change.
Gold gate (`spread`): the reference touches >= min_files source files (and, as a logged target,
rewrites >= min_rewrite existing lines per added line; golds rarely do, so the default mode is warn).
"""
from __future__ import annotations

import re
from pathlib import Path

from task_factory import context

SPREAD_IGNORE = {"__init__.py"}  # re-exports are not real spread


def gold_stats(diff: str) -> dict:
    lines = diff.splitlines()
    add = sum(1 for line in lines if line.startswith("+") and not line.startswith("+++"))
    rem = sum(1 for line in lines if line.startswith("-") and not line.startswith("---"))
    return {"files": sum(1 for line in lines if line.startswith("+++ ")),
            "hunks": sum(1 for line in lines if line.startswith("@@")), "added": add, "removed": rem}


def plan_spread(idea: dict) -> list[str]:
    """Distinct existing source files the plan says must change (per_file + touched_files)."""
    src = context.get().src
    names = [e["file"] for e in idea.get("per_file", [])] + list(idea.get("touched_files", []))
    return sorted({Path(f).name for f in names if (src / Path(f).name).exists() and Path(f).name not in SPREAD_IGNORE})


def gate_spread(diff: str, min_files: int, min_rewrite: float) -> dict:
    """>= min_files source files and >= min_rewrite removed-per-added lines in the gold."""
    st = gold_stats(diff)
    src = re.escape(context.get().pack.source_dir)
    files = sorted(set(re.findall(rf"(?m)^\+\+\+ b/{src}/(\S+)", diff)) - SPREAD_IGNORE)
    st["files"], st["file_names"] = len(files), files
    rewrite = round(st["removed"] / max(st["added"], 1), 3)
    ok = st["files"] >= min_files and rewrite >= min_rewrite
    return {**st, "rewrite": rewrite, "ok": ok,
            "reason": "" if ok else f"files={st['files']} (need {min_files}), rewrite={rewrite} (need {min_rewrite})"}
