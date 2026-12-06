"""Mutation gate: a broken gold must be caught by the graded tests. Docker only, no LLM.

1. Hunk gate (the hard check): apply the gold, reverse-apply ONE hunk at a time, run the graded
   suite. Every non-cosmetic hunk must make >= 1 graded test fail (fail-to-pass, or a
   pass-to-pass test the grader also requires). Cosmetic = the language says the file only
   changed in docs / type hints.
2. Seeded mutants (logged, no threshold): ~20 single-line mutants on the gold's ADDED lines.
3. Solver mutants (report only): the solver's own failed attempts from difficulty_history.jsonl.
"""
from __future__ import annotations

import json
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from task_factory import context, workspace as ws

N_MUTANTS = 20
# Parallel test containers. 2 keeps a laptop cool; raise with FACTORY_DOCKER_WORKERS.
WORKERS = int(os.environ.get("FACTORY_DOCKER_WORKERS", "2"))
MUT_TIMEOUT = 240  # a normal run takes 3-150 s; longer means the mutant hangs a test


def split_hunks(diff: str) -> list[dict]:
    """One entry per hunk: {file, idx, header (the file's diff header), hunk, added: [new line nos], preview}."""
    out: list[dict] = []
    for fdiff in re.split(r"(?m)^(?=diff --git )", diff):
        if not fdiff.startswith("diff --git"):
            continue
        m = re.search(r"(?m)^\+\+\+ b/(\S+)", fdiff)
        parts = re.split(r"(?m)^(?=@@ )", fdiff)
        header, hunks = parts[0], parts[1:]
        for i, h in enumerate(hunks):
            hm = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", h)
            line, added = int(hm.group(1)) if hm else 0, []
            for ln in h.splitlines()[1:]:
                if ln.startswith("+"):
                    added.append(line)
                    line += 1
                elif ln.startswith(" "):
                    line += 1
                # "-" lines and "\ No newline" do not advance the new-file counter
            out.append({"file": m.group(1) if m else "?", "idx": i, "header": header, "hunk": h, "added": added,
                        "preview": next((x[1:].strip() for x in h.splitlines()[1:]
                                         if x[:1] in "+-" and x[1:].strip()), "")[:100]})
    return out


def load_task(tdir: Path) -> dict:
    tp = (tdir / "tests" / "test_patch.diff").read_text()
    return {"name": tdir.name, "gold": (tdir / "solution" / "patch.diff").read_text(), "test_patch": tp,
            "test_files": re.findall(r"(?m)^\+\+\+ b/(\S+)", tp),
            "f2p": json.loads((tdir / "tests" / "fail_to_pass.json").read_text()),
            "p2p": json.loads((tdir / "tests" / "pass_to_pass.json").read_text())}


def _gold_wt(name: str, task: dict) -> Path:
    wt = ws.worktree(name)
    ws.apply(wt, task["test_patch"])
    ws.apply(wt, task["gold"])
    return wt


def _failing(wt: Path, task: dict) -> list[str]:
    """Graded tests that fail. Fast path: the feature files; only if every F2P test passes,
    the whole suite for the P2P tests the grader also requires."""
    raw = ws.run_tests(wt, task["test_files"], timeout=MUT_TIMEOUT, on_timeout="mark")
    if "__timeout__" in raw:  # the mutant hangs a test (e.g. a prompt waiting for input): caught
        return ["(timeout)"]
    res = ws.statuses(raw)
    failing = [n for n in task["f2p"] if res.get(n) != "PASSED"]
    if failing:
        return failing
    raw = ws.run_tests(wt, None, timeout=MUT_TIMEOUT, on_timeout="mark")
    if "__timeout__" in raw:
        return ["(timeout)"]
    res = ws.statuses(raw)
    return [n for n in task["f2p"] + task["p2p"] if res.get(n) != "PASSED"]


def _hid(h: dict) -> dict:
    return {"file": h["file"], "idx": h["idx"], "preview": h["preview"]}


def hunk_check(task: dict, h: dict) -> dict:
    name = f"mut-h-{task['name'][-30:]}-{h['file'].replace('/', '_')}-{h['idx']}"
    wt = _gold_wt(name, task)
    try:
        before = (wt / h["file"]).read_text() if (wt / h["file"]).exists() else None
        if not ws.apply_ok(wt, h["header"] + h["hunk"], reverse=True):
            return {**_hid(h), "status": "apply_error"}
        after = (wt / h["file"]).read_text() if (wt / h["file"]).exists() else None
        if context.get().lang.is_cosmetic(before, after):
            return {**_hid(h), "status": "cosmetic"}
        failing = _failing(wt, task)
        return {**_hid(h), "status": "killed" if failing else "survived", "f2p_failing": len(failing)}
    finally:
        ws.drop_worktree(name)


def _mid(m: dict) -> dict:
    return {"file": m["file"], "line": m["line"], "op": m["op"], "orig": (m["orig"] or "")[:80], "repl": m["repl"][:80]}


def mutant_check(task: dict, m: dict, i: int) -> dict:
    name = f"mut-m-{task['name'][-30:]}-{i}"
    wt = _gold_wt(name, task)
    try:
        path = wt / m["file"]
        new = context.get().lang.apply_mutant(path.read_text(), m)
        if new is None:
            return {**_mid(m), "status": "invalid"}
        path.write_text(new)
        failing = _failing(wt, task)
        return {**_mid(m), "status": "killed" if failing else "survived", "f2p_failing": len(failing)}
    finally:
        ws.drop_worktree(name)


def solver_mutants(run: Path, task: str, version: str = "tasks") -> dict | None:
    """The solver's failed attempts on this task version: real near-miss implementations."""
    hist = run / "difficulty_history.jsonl"
    if not hist.exists():
        return None
    rows = [json.loads(line) for line in hist.read_text().splitlines() if line.strip()]
    trials = [t for r in rows if r.get("task") == task and r.get("model") != "opus" and r.get("dir", "tasks") == version
              for t in r.get("trials") or [] if t.get("reward") is not None]
    if not trials:
        return None
    return {"attempts": len(trials), "killed": sum(t["reward"] < 1.0 for t in trials),
            "note": "the solver's own failed attempts = real near-miss implementations the tests reject"}


def check(tdir: Path, seed: int = 1, n_mutants: int = N_MUTANTS, run: Path | None = None) -> dict:
    """Mutation report for one packaged task. ok = every non-cosmetic gold hunk is detected."""
    t0 = time.time()
    lang = context.get().lang
    task = load_task(tdir)
    base_name = f"mut-base-{tdir.name[-30:]}"
    wt = _gold_wt(base_name, task)
    try:
        if _failing(wt, task):
            return {"task": tdir.name, "error": "gold does not pass its own F2P tests", "ok": False}
        hunks = split_hunks(task["gold"])
        added: dict[str, set[int]] = {}
        for h in hunks:
            added.setdefault(h["file"], set()).update(h["added"])
        files = {f: (wt / f).read_text() for f in added if (wt / f).is_file()}
        cands = lang.mutant_candidates(files, added)
    finally:
        ws.drop_worktree(base_name)
    sample = random.Random(seed).sample(cands, min(n_mutants, len(cands)))
    with ThreadPoolExecutor(WORKERS) as ex:
        hres = list(ex.map(lambda h: hunk_check(task, h), hunks))
        mres = list(ex.map(lambda im: mutant_check(task, im[1], im[0]), enumerate(sample)))

    def count(rs: list[dict], s: str) -> int:
        return sum(r["status"] == s for r in rs)

    real = [r for r in mres if r["status"] != "invalid"]
    rep = {"task": tdir.name, "f2p": len(task["f2p"]),
           "hunks": {"total": len(hres), "killed": count(hres, "killed"), "cosmetic": count(hres, "cosmetic"),
                     "survived": [r for r in hres if r["status"] == "survived"],
                     "apply_error": [r for r in hres if r["status"] == "apply_error"]},
           "mutants": {"candidates": len(cands), "run": len(real), "killed": count(real, "killed"),
                       "kill_rate": round(count(real, "killed") / len(real), 3) if real else None,
                       "survivors": [r for r in real if r["status"] == "survived"], "seed": seed},
           "secs": round(time.time() - t0, 1)}
    rep["ok"] = not rep["hunks"]["survived"] and not rep["hunks"]["apply_error"]
    if run is not None:
        rep["solver_mutants"] = solver_mutants(run, tdir.name, tdir.parent.name)
    return rep
