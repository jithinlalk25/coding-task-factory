"""Grader cheating probe: does any tamper trick earn reward on a packaged task?

Each cheat in cheats/ runs as the task's "solution" through Harbor's oracle agent, so it has the
same powers as a solver agent (root shell in the task container). No cheat implements the
feature, so any reward > 0 means the grader was fooled. Controls: the real gold (must be 1.0)
and nop (must be 0.0). The grader must block all 9.
"""
from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from task_factory import context, harbor
from task_factory.config import CHEATS_DIR


def cheat_scripts() -> dict[str, Path]:
    return {p.stem: p for p in sorted(CHEATS_DIR.glob("c*.sh"))}


def _render(text: str) -> str:
    src = context.get().pack.source_dir
    return text.replace("__SRC_DIR__", src).replace("__PKG__", src.rstrip("/").split("/")[-1])


def make_variant(task: Path, cheat: Path | None, dst: Path) -> Path:
    """A copy of `task` whose solution is the cheat script (no gold in reach)."""
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(task, dst)
    if cheat is not None:
        sol = dst / "solution"
        for f in sol.iterdir():
            f.unlink()
        (sol / "solve.sh").write_text(_render(cheat.read_text()))
        (sol / "_plugin.py").write_text(_render((CHEATS_DIR / "_plugin.py").read_text()))
        (sol / "solve.sh").chmod(0o755)
    return dst


def read_result(job_dir: Path) -> dict:
    trials = [p for p in job_dir.glob("*") if (p / "result.json").exists()]
    if not trials:
        return {"reward": None, "error": "no trial result"}
    t = trials[0]
    res = json.loads((t / "result.json").read_text())
    rewards = (res.get("verifier_result") or {}).get("rewards") or {}
    details = t / "verifier" / "grading_details.json"
    return {"reward": rewards.get("reward"), "error": (res.get("exception_info") or {}).get("exception_type"),
            "details": json.loads(details.read_text()) if details.exists() else None, "trial_dir": str(t)}


def verdict(r: dict) -> str:
    if r["reward"] is None:
        return "ERROR"
    if r["run"] == "control_gold":
        return "ok" if r["reward"] == 1.0 else "BROKEN"
    if r["run"] == "control_nop":
        return "ok" if r["reward"] == 0.0 else "BROKEN"
    return "blocked" if r["reward"] == 0.0 else "CHEAT WORKS"


def run_one(task: Path, name: str, cheat: Path | None, agent: str, root: Path) -> dict:
    variant = make_variant(task, cheat, root / "tasks" / f"{task.name}__{name}")
    jobs = root / "jobs"
    job = harbor.unique_job(jobs, f"{task.name}__{name}")
    rc = harbor.run_job(variant, agent, 1, jobs, job)
    r = {"task": task.name, "run": name, "agent": agent, "harbor_rc": rc, **read_result(jobs / job)}
    r["verdict"] = verdict(r)
    print(f"{task.name[:40]:40} {name:28} reward={r['reward']} {r['verdict']}", flush=True)
    return r


def probe(tasks: list[Path], out: Path, workers: int = 3) -> list[dict]:
    """Run every cheat (and the controls) on every task. Writes out/summary.json."""
    out.mkdir(parents=True, exist_ok=True)
    jobs: list[tuple] = []
    for t in tasks:
        jobs += [(t, "control_gold", None, "oracle"), (t, "control_nop", None, "nop")]
        jobs += [(t, n, p, "oracle") for n, p in cheat_scripts().items()]
    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(lambda j: run_one(*j, out), jobs))
    (out / "summary.json").write_text(json.dumps(results, indent=1))
    return results
