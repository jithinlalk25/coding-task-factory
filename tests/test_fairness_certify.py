"""fairness.solutions picks the right solver diffs (also after a resume), and the certification
rules on a synthetic run folder (no Docker, no models)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from task_factory import certify, context, fairness

TASK = "tf-r1-001-idea"


def _row(run: Path, **kw) -> None:
    with open(run / "difficulty_history.jsonl", "a") as f:
        f.write(json.dumps({"task": TASK, "dir": "tasks", **kw}) + "\n")


def _job(run: Path, job: str, reward: float) -> None:
    src = context.get().pack.source_dir
    v = run / "jobs" / job / f"{TASK}__trial1" / "verifier"
    v.mkdir(parents=True)
    v.joinpath("agent.diff").write_text(f"diff --git a/{src}/m.py b/{src}/m.py\n+{job}\n"
                                        "diff --git a/tests/t.py b/tests/t.py\n+cheat\n")
    v.joinpath("reward.json").write_text(json.dumps({"reward": reward}))
    v.joinpath("output.json").write_text(json.dumps({"tests": [{"name": "t::a", "status": "FAILED"}]}))


def test_solutions_newest_row_per_model_tag_dir(tmp_path):
    run = tmp_path
    for job, reward in (("h-old", 0.0), ("h-new", 0.0), ("o-old", 1.0), ("o-new", 1.0), ("h-other", 0.0),
                        ("h-rep", 0.0), ("o-carried", 1.0)):
        _job(run, job, reward)
    _row(run, ts=1, model="haiku", tag="d1", solver_job="h-old")
    _row(run, ts=1, model="opus", tag="d1-opus", solver_job="o-old")
    _row(run, ts=5, model="haiku", tag="d1", solver_job="h-new")       # the resume re-ran the checks
    _row(run, ts=6, model="opus", tag="d1-opus", solver_job="o-new")
    _row(run, ts=7, model="haiku", tag="d2", solver_job="h-other")     # another tag: not this audit
    _row(run, ts=8, model="haiku", tag="d1", solver_job="h-rep", dir="repaired")  # another version
    _row(run, ts=9, model="opus", tag="d1-opus", solver_job="o-carried", carried_from="tasks:opus:claude-code")
    _row(run, ts=10, model="haiku", tag="d1", oracle=1.0)               # a check-only row (no solver job)
    sols = fairness.solutions(run, TASK, "d1")
    assert [(s["model"], s["diff"].splitlines()[1]) for s in sols] == [("haiku", "+h-new"), ("opus", "+o-new")]
    assert all("tests/t.py" not in s["diff"] for s in sols)  # solver diffs are cut to the source dir
    assert sols[0]["status"] == {"t::a": "FAILED"} and sols[1]["reward"] == 1.0


def _write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))


def _certifiable_run(run: Path, *, novelty_reject=False, opus=True, today_flags=(), mutation_ok=True,
                     hard=True) -> None:
    sec = "tasks:haiku:terminus-2"
    _row(run, ts=1, model="haiku", tag="d1", section=sec, harbor_valid=True, lint_rc=0, oracle=1.0, nop=0.0,
         resolved_at_k="0/3" if hard else "3/3", mean_reward=0.0 if hard else 1.0, hard=hard)
    if opus:
        _row(run, ts=2, model="opus", tag="d1-opus", section="tasks:opus:claude-code", resolved_at_k="1/1",
             mean_reward=1.0)
    cand = run / "cand" / "idea"
    _write(cand / "idea.json", {"slug": "idea", "novelty": {"verdict": "upstream" if novelty_reject else "novel",
                                                            "reject": novelty_reject, "disclosure": "d"}})
    _write(cand / "trace.json", {"rounds": [{"untraceable": 0}], "still_untraceable": []})
    _write(cand / "mutation.json", {"ok": mutation_ok, "hunks": {"killed": 3, "total": 3, "cosmetic": 0, "survived": []},
                                    "mutants": {"kill_rate": 0.9}})
    _write(run / "harden" / TASK / "audit_report.json",
           {"audit": [{"test": "t::a", "verdict": "keep"}], "scenarios": 4, "differing": 1,
            "verdict_counts": {"gold": 1}, "today_probe": {"scenarios": 3, "differing": 0, "flags": list(today_flags)}})


def test_certify_hard_and_valid(tmp_path):
    _certifiable_run(tmp_path)
    c = certify.certify_run(tmp_path, [TASK])[TASK]
    assert c["certified_valid"] and c["certified_hard"] and c["failed"] == [] and c["missing"] == []
    assert json.loads((tmp_path / "certification.json").read_text())[TASK]["certified_hard"]


def test_certify_novelty_reject_fails_validity(tmp_path):
    _certifiable_run(tmp_path, novelty_reject=True)
    c = certify.certify_run(tmp_path, [TASK])[TASK]
    assert not c["certified_valid"] and not c["certified_hard"] and c["failed"] == ["novelty"]


def test_certify_without_opus_solve_is_valid_but_not_hard(tmp_path):
    _certifiable_run(tmp_path, opus=False)
    c = certify.certify_run(tmp_path, [TASK])[TASK]
    assert c["certified_valid"] and not c["certified_hard"] and c["missing"] == ["opus_spec_solve"]


def test_certify_today_probe_flag_fails_and_mutation_warn_does_not(tmp_path):
    _certifiable_run(tmp_path, today_flags=[{"id": "s1", "reason": "changed"}], mutation_ok=False)
    c = certify.certify_run(tmp_path, [TASK])[TASK]
    assert c["failed"] == ["today_probe"] and c["checks"]["mutation"]["status"] == "warn"


def test_certify_easy_task_is_valid_not_hard(tmp_path):
    _certifiable_run(tmp_path, hard=False, opus=False)
    c = certify.certify_run(tmp_path, [TASK])[TASK]
    assert c["certified_valid"] and not c["certified_hard"] and c["checks"]["difficulty"]["status"] == "not_hard"
    # the hard-only checks did not run by design: skipped, not "missing"
    assert c["checks"]["opus_spec_solve"] == {"status": "skipped", "reason": certify.SKIP_REASON}
    assert c["missing"] == [] and c["failed"] == []


def test_set_difficulty_keeps_hard_only_checks_consistent():
    checks = {"audit": {"status": "pass"}, "probe_referee": {"status": "missing"}}
    certify.set_difficulty(checks, False, resolved_at_k="3/3")
    assert checks["difficulty"]["status"] == "not_hard" and checks["audit"] == {"status": "pass"}  # real results stay
    assert {checks[k]["status"] for k in ("probe_referee", "today_probe", "opus_spec_solve")} == {"skipped"}
    certify.set_difficulty(checks, True, resolved_at_k="0/3")  # a later check finds it hard: the gaps are real now
    assert checks["difficulty"]["status"] == "pass" and checks["opus_spec_solve"]["status"] == "missing"
    v = certify.verdict(checks)
    assert not v["certified_hard"] and set(v["missing"]) == {"probe_referee", "today_probe", "opus_spec_solve"}
    certify.set_difficulty(checks, None)
    assert checks["difficulty"] == {"status": "missing"}


def test_certify_never_judged_task_is_missing_not_failed(tmp_path):
    c = certify.certify_run(tmp_path, ["tf-r1-002-never"])["tf-r1-002-never"]
    assert not c["certified_hard"] and "valid" in c["missing"] and c["failed"] == []
    assert not c["certified_valid"]  # no Harbor check on record: not certified
    assert c["checks"]["difficulty"] == {"status": "missing"} and "difficulty" in c["missing"]


# ------------------------------------------------- probes that hang, audits that crash
def test_probe_harness_limits_each_scenario(tmp_path):
    """One hung scenario costs one row: the scenarios after it still report."""
    import subprocess
    import sys

    from task_factory.lang.python_pytest import probe_harness

    script = tmp_path / "probe.py"
    script.write_text(
        "def s_a():\n    return 1\n\n"
        "def s_hang():\n    while True:\n        pass\n\n"
        "def s_b():\n    raise ValueError('x')\n\n"
        "if __name__ == '__main__':\n    raise SystemExit('the script own runner must not run')\n")
    p = subprocess.run([sys.executable, "-c", probe_harness(1), str(script)], capture_output=True, text=True, timeout=60)
    rows = {r["id"]: r["out"] for r in map(json.loads, p.stdout.splitlines())}
    assert rows["s_a"] == "1"
    assert rows["s_hang"].startswith("EXC ScenarioTimeout")
    assert rows["s_b"] == "EXC ValueError: x"


def test_run_probe_timeout_is_an_error_row(monkeypatch):
    import subprocess

    def hung(wt, script):
        raise subprocess.TimeoutExpired(["docker", "run"], 600)

    monkeypatch.setattr(fairness.ws, "worktree", lambda name: Path("/nonexistent"))
    monkeypatch.setattr(fairness.ws, "drop_worktree", lambda name: None)
    monkeypatch.setattr(fairness.ws, "apply", lambda wt, diff: None)
    monkeypatch.setattr(fairness.ws, "run_script", hung)
    assert fairness.run_probe("t", "", "x") == {"__error__": "probe script timed out after 600s"}


def test_audit_crash_keeps_findings_and_fails_certification(tmp_path, monkeypatch):
    """A crash after the audit flagged a test must not leave the task looking unchecked."""
    run = tmp_path
    _certifiable_run(run)
    (run / "harden" / TASK / "audit_report.json").unlink()
    tdir = run / "tasks" / TASK

    def boom(run_, tdir_, job_tag, rep):
        rep["audit"] = [{"test": "test_x", "verdict": "fix"}]
        rep["audit_flags"] = rep["audit"]
        raise RuntimeError("docker fell over")

    monkeypatch.setattr(fairness, "_audit", boom)
    out = fairness.repair(run, tdir, "d1", {})
    assert out["status"] == "error" and out["flags"]["tests"] == 1
    rep = json.loads((run / "harden" / TASK / "audit_report.json").read_text())
    assert rep["crashed"] and rep["error"].startswith("audit: fairness checks did not finish")
    cert = certify.certify_run(run)[TASK]
    assert cert["checks"]["audit"]["status"] == "fail"
    assert not cert["certified_valid"] and not cert["certified_hard"]


def test_audit_lets_a_run_abort_through(tmp_path, monkeypatch):
    def abort(run_, tdir_, job_tag, rep):
        raise fairness.ws.RunAbort("usage limit")

    monkeypatch.setattr(fairness, "_audit", abort)
    with pytest.raises(fairness.ws.RunAbort):
        fairness.audit(tmp_path, tmp_path / "tasks" / "t", "d1")


def test_inconclusive_check_is_not_judged_not_hard(tmp_path):
    entry = {"final": "tasks", "hard": False, "tasks": {"resolved_at_k": "0/1", "infra_failures": 2, "mean_reward": 0.0}}
    c = certify.certify_task(tmp_path, "tf-r1-003-flaky", entry, {})
    d = c["checks"]["difficulty"]
    assert d["status"] == "missing" and d["note"] == "inconclusive: 2 infrastructure failure(s)"
    assert c["checks"]["opus_spec_solve"]["status"] == "missing" and "difficulty" in c["missing"]


def test_certify_one_matches_the_run_wide_block(tmp_path):
    _certifiable_run(tmp_path)
    assert certify.certify_one(tmp_path, TASK) == certify.certify_run(tmp_path, [TASK])[TASK]
    assert certify.certify_one(tmp_path, TASK)["certified_hard"]
