"""`factory validate`: structure check + Harbor oracle (1.0) + nop (0.0) on task folders.

Writes DIR/validate.json and DIR/events.jsonl (`check` events: {task, check: structure|lint|oracle|nop,
status: started|pass|fail, detail?}). Uses the official command shape:
`harbor run -p <task> -a oracle|nop -k 1 ...` (oracle is run 3 times, as the pipeline does).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from task_factory import events, harbor
from task_factory.gates import structure


def _check(task: str, check: str, status: str, detail: str | None = None) -> None:
    fields = {"task": task, "check": check, "status": status}
    if detail:
        fields["detail"] = detail
    events.emit("check", **fields)


def validate_task(tdir: Path, out: Path, use_harbor: bool = True, oracle_k: int = 3) -> dict:
    name = tdir.name
    res: dict = {"task": name, "path": str(tdir)}
    _check(name, "structure", "started")
    problems = structure.check(tdir, extra_required=()) + structure.name_integrity(tdir)
    res["structure"] = problems
    _check(name, "structure", "fail" if problems else "pass", "; ".join(problems)[:500] or None)
    if not use_harbor:
        res["valid"] = not problems
        return res
    jobs = out / "jobs"
    _check(name, "lint", "started")
    res["lint_rc"] = harbor.lint(tdir, log=jobs / f"{name}-lint.log")
    _check(name, "lint", "pass" if res["lint_rc"] == 0 else "fail", f"rc={res['lint_rc']}")
    for agent, k, want in (("oracle", oracle_k, 1.0), ("nop", 1, 0.0)):
        _check(name, agent, "started")
        job = harbor.unique_job(jobs, f"{name}-{agent}")
        rc = harbor.run_job(tdir, agent, k, jobs, job)
        trials = harbor.trials(jobs / job)
        rewards = [t["reward"] for t in trials]
        res[agent] = rewards
        res[f"{agent}_f2p"] = [t["f2p"] for t in trials]
        ok = rc == 0 and len(rewards) == k and all(r == want for r in rewards)
        _check(name, agent, "pass" if ok else "fail", f"rewards={rewards} f2p={res[f'{agent}_f2p']} rc={rc}")
    res["valid"] = (not problems and res["lint_rc"] == 0 and res["oracle"] == [1.0] * oracle_k and res["nop"] == [0.0])
    return res


def validate(paths: list[Path], out: Path, use_harbor: bool = True) -> dict:
    """Validate every task folder in `paths` (a path may also be a folder of task folders)."""
    out.mkdir(parents=True, exist_ok=True)
    events.use(events.EventLog(out / "events.jsonl"))
    tasks: list[Path] = []
    for given in paths:
        p = Path(given).resolve()
        tasks += [p] if (p / "task.toml").exists() else sorted(d for d in p.iterdir() if (d / "task.toml").exists())
    t0 = time.time()
    if use_harbor:
        harbor.check_version()
    results = [validate_task(t, out, use_harbor) for t in tasks]
    report = {"tasks": results, "valid": sum(r["valid"] for r in results), "total": len(results),
              "harbor": harbor.version() if use_harbor else None, "secs": round(time.time() - t0, 1)}
    (out / "validate.json").write_text(json.dumps(report, indent=1))
    events.use(None)
    return report
