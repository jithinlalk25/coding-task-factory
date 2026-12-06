"""The difficulty rule (hard) and which trial outcomes are graded vs infra (no Harbor runs)."""
from __future__ import annotations

import pytest

from task_factory import difficulty


def trial(reward, error=None, f2p="1/2", p2p_ok=True):
    return {"reward": reward, "error": error, "f2p": f2p, "p2p_ok": p2p_ok}


def test_tags():
    assert difficulty.tag(trial(1.0)) == "solved"
    assert difficulty.tag(trial(0.5)) == "f2p_partial:1/2"
    assert difficulty.tag(trial(0.0, p2p_ok=False)) == "p2p_regression"
    assert difficulty.tag({**trial(0.0, p2p_ok=False), "tamper": True}) == "tamper"  # graded fail, own tag
    assert difficulty.tag(trial(0.0, "AgentTimeoutError")).startswith("timeout:")
    assert difficulty.tag(trial(0.0, "ContextWindowExceededError")).startswith("agent_stop:")
    assert difficulty.tag(trial(None, "SandboxBuildFailedError")).startswith("infra:")
    assert difficulty.tag(trial(None)) == "infra:no_reward"


@pytest.mark.parametrize("rewards, hard", [
    ([0.9, 0.5, 0.0], True),    # 0/3 -> hard
    ([1.0, 0.9, 0.8], True),    # 1/3 -> hard (fails >= 2 of 3)
    ([1.0, 1.0, 0.5], False),   # 2/3 -> borderline, not hard
    ([1.0, 1.0, 1.0], False),   # 3/3 -> trivial
])
def test_difficulty_rule(rewards, hard):
    assert difficulty.judge([trial(r) for r in rewards], 3)["hard"] is hard


def test_timeout_and_agent_stop_are_graded_fails():
    j = difficulty.judge([trial(0.0, "AgentTimeoutError"), trial(0.0, "ContextLengthExceededError"), trial(1.0)], 3)
    assert (j["graded"], j["fails"], j["timeouts"], j["infra_failures"], j["hard"]) == (3, 2, 1, 0, True)


def test_infra_is_excluded_and_missing_trials_count_as_infra():
    j = difficulty.judge([trial(None, "SandboxBuildFailedError"), trial(0.2)], 3)
    assert j["graded"] == 1 and j["infra_failures"] == 2 and j["hard"] is False  # 1 graded: can't call it


def test_hard_summary_prefers_repaired_and_reads_opus():
    sec = {"tasks:haiku:terminus-2": {"t1": {"resolved_at_k": "0/3", "hard": True}},
           "repaired:haiku:terminus-2": {"t1": {"resolved_at_k": "2/3", "hard": False}},
           "repaired:opus:claude-code": {"t1": {"resolved_at_k": "1/1"}}}
    e = difficulty.hard_summary(sec)["tasks"]["t1"]
    assert e["final"] == "repaired" and e["hard"] is False and e["opus_solved"] is True


@pytest.mark.parametrize("model, solver, stage", [("haiku", "terminus-2", "solver"), ("opus", "claude-code", "opus_solve")])
def test_opus_solve_has_its_own_stage_and_no_hard_label(model, solver, stage, tmp_path, monkeypatch):
    """The run page keeps one note per stage name: the Opus k=1 solve must not replace Haiku's hard label."""
    from task_factory import events, harbor

    trials = [{"trial": f"t{i}", "agent_secs": 1, "cost_usd": 0.0, **trial(r)} for i, r in enumerate([1.0, 0.0, 0.0])]
    monkeypatch.setattr(harbor, "run_job", lambda *a, **kw: 0)
    monkeypatch.setattr(harbor, "trials", lambda d: trials[: 3 if model == "haiku" else 1])
    monkeypatch.setattr(harbor, "harness_versions", lambda: {})
    monkeypatch.setattr(difficulty, "solver_env", lambda s: {})
    monkeypatch.setattr(difficulty, "solver_view", lambda tdir, root=None: tdir)
    seen = []
    monkeypatch.setattr(events, "stage", lambda name, status, *a, **kw: seen.append((name, status, a)))
    (tmp_path / "jobs" / "x").mkdir(parents=True)
    monkeypatch.setattr(harbor, "unique_job", lambda jobs, name: "x")
    difficulty.solve(tmp_path / "t1", tmp_path / "jobs", 3 if model == "haiku" else 1, "d1", model, solver)
    assert {n for n, _, _ in seen} == {stage}
    done = seen[-1][2][1]
    assert ("hard=True" in done) is (model == "haiku") and "hard=" not in done.replace("hard=True", "")
