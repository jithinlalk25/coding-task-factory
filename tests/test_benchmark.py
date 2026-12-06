"""`factory benchmark` on fake Harbor job folders: no Docker, no model, no key."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from task_factory import benchmark as B, difficulty, events, harbor
from task_factory.export import task_checksum


def w(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def make_task(d: Path, iid: str) -> Path:
    w(d / "task.toml", f'[metadata]\ninstance_id = "{iid}"\n\n[verifier]\nenvironment_mode = "separate"\n')
    w(d / "instruction.md", "Add the widget.\n")
    w(d / "solution/patch.diff", "+y = 2\n")
    w(d / "tests/fail_to_pass.json", json.dumps(["tests/test_w.py::test_a", "tests/test_w.py::test_b"]))
    w(d / "tests/pass_to_pass.json", json.dumps(["tests/test_old.py::test_c"]))
    w(d / "environment/Dockerfile", "FROM python:3.12\n")
    return d


class FakeHarbor:
    """Stands in for `harbor run`: writes k trial folders per call from a queue of planned outcomes.
    An outcome is a reward (graded) or an exception type (an infra failure when not graded)."""

    def __init__(self, outcomes: list):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    def run_job(self, task: Path, agent: str, k: int, jobs: Path, job_name: str, **kw) -> int:
        self.calls.append({"task": task, "agent": agent, "k": k, "job": job_name, **kw})
        for i in range(k):
            out = self.outcomes.pop(0)
            t = jobs / job_name / f"{task.name[:32]}__{job_name[-6:]}{i}"
            graded = isinstance(out, float)
            res = {"trial_name": t.name, "task_name": task.name, "task_checksum": task_checksum(task),
                   "started_at": f"2026-11-25T10:{len(self.calls):02d}:{i:02d}Z",
                   "finished_at": f"2026-11-25T10:{len(self.calls):02d}:{i + 30:02d}Z",
                   "config": {"task": {"path": str(task)}, "agent": {"kwargs": {"max_turns": 150}}},
                   "agent_info": {"name": agent, "version": "0.25.0", "model_info": {"name": "claude-haiku-5-5"}},
                   "agent_result": {"cost_usd": 0.05, "n_input_tokens": 1000, "n_output_tokens": 50},
                   "agent_execution": {"started_at": "2026-11-25T10:00:00Z", "finished_at": "2026-11-25T10:01:40Z"},
                   "verifier_result": {"rewards": {"reward": out}} if graded else None,
                   "exception_info": None if graded else {"exception_type": out}}
            w(t / "result.json", json.dumps(res))
            if graded:
                w(t / "verifier/reward.json", json.dumps({"reward": out}))
                w(t / "verifier/grading_details.json", json.dumps(
                    {"reward": out, "f2p_passed": 2 if out >= 1 else 1, "f2p_total": 2, "p2p_passed": 1, "p2p_total": 1}))
                w(t / "verifier/agent.diff", "+y = 2\n")
        return 0


@pytest.fixture()
def fake(monkeypatch) -> FakeHarbor:
    fh = FakeHarbor([])
    monkeypatch.setattr(harbor, "run_job", fh.run_job)
    monkeypatch.setattr(harbor, "check_version", lambda: "0.25.0")
    monkeypatch.setattr(harbor, "harness_versions", lambda: {"harbor": "0.25.0", "litellm": "1.0"})
    monkeypatch.setattr(difficulty, "solver_env", lambda solver: {})
    yield fh
    events.use(None)


def test_judging_resume_and_skip(tmp_path, fake):
    task = make_task(tmp_path / "pkgs" / "org__pkg-r1-01-widget", "org__pkg-r1-01-widget")
    out = tmp_path / "bench"
    # first run: two graded fails and one infra failure -> incomplete (2 of 3 graded)
    fake.outcomes = [0.5, "RuntimeRequestError", 0.0]
    data = B.run_benchmark([task.parent], out, k=3)
    e = data["tasks"][0]
    assert fake.calls[0]["k"] == 3 and fake.calls[0]["agent"] == "terminus-2"
    assert fake.calls[0]["model"] == "anthropic/claude-haiku-5-5"
    assert fake.calls[0]["agent_kwargs"] == [f"max_turns={difficulty.T2_MAX_TURNS}"]
    assert fake.calls[0]["solver"] is True  # infra-only retries for solver runs
    assert fake.calls[0]["task"] == out / "tasks" / task.name  # a staged copy, never the package itself
    assert not e["complete"] and e["resolved_at_k"] == "0/2" and e["infra_failures"] == 1
    assert e["task_checksum"] == e["source_checksum"] == task_checksum(task)
    # second run: only the missing trial runs
    fake.outcomes = [1.0]
    data = B.run_benchmark([task], out, k=3)
    e = data["tasks"][0]
    assert fake.calls[1]["k"] == 1
    assert e["complete"] and e["resolved_at_k"] == "1/3" and e["hard"] is True and e["judged"]
    assert e["infra_failures"] == 1 and sum(t["used"] for t in e["trials"]) == 3 and len(e["trials"]) == 4
    assert e["cost_usd"] == pytest.approx(0.2) and data["spent_last_invocation_usd"] == pytest.approx(0.05)
    # third run: complete, nothing runs
    data = B.run_benchmark([task], out, k=3)
    assert len(fake.calls) == 2 and data["tasks"][0]["ran_now"] == 0 and data["spent_last_invocation_usd"] == 0
    # outputs
    evs = [json.loads(x) for x in (out / "events.jsonl").read_text().splitlines()]
    trials = [x for x in evs if x["type"] == "trial"]
    assert len(trials) == 4 and {"task", "agent", "model", "trial", "reward", "f2p", "tag", "cost_usd", "secs"} <= set(trials[0])
    assert [x["seq"] for x in evs] == list(range(1, len(evs) + 1))
    hist = [json.loads(x) for x in (out / "history.jsonl").read_text().splitlines()]
    assert [h["k"] for h in hist] == [3, 1] and hist[0]["section"] == "shipped:haiku:terminus-2"
    summary = json.loads((out / "benchmark.json").read_text())
    for key in ("generated_at", "agent", "model", "k", "rule", "harbor", "litellm", "max_turns", "deviation",
                "total_cost_usd", "counts", "tasks"):
        assert key in summary, key
    assert summary["counts"] == {"tasks": 1, "complete": 1, "hard": 1}


def test_changed_package_reruns_and_other_model_is_refused(tmp_path, fake):
    task = make_task(tmp_path / "pkgs" / "org__pkg-r1-02-gadget", "org__pkg-r1-02-gadget")
    out = tmp_path / "bench"
    fake.outcomes = [1.0, 1.0, 1.0]
    assert B.run_benchmark([task], out, k=3)["tasks"][0]["resolved_at_k"] == "3/3"
    (task / "instruction.md").write_text("Add the gadget, differently.\n")  # new checksum: old trials do not count
    fake.outcomes = [0.0, 0.0, 1.0]
    e = B.run_benchmark([task], out, k=3)["tasks"][0]
    assert fake.calls[-1]["k"] == 3 and e["resolved_at_k"] == "1/3" and len(e["trials"]) == 3
    with pytest.raises(B.BenchmarkError):
        B.run_benchmark([task], out, k=1)


def test_find_tasks(tmp_path):
    a = make_task(tmp_path / "gen" / "a", "a")
    make_task(tmp_path / "gen" / "b", "b")
    assert [p.name for p in B.find_tasks([tmp_path / "gen"])] == ["a", "b"]
    assert B.find_tasks([a]) == [a.resolve()]
    with pytest.raises(B.BenchmarkError):
        B.find_tasks([tmp_path / "nothing"])
    assert B.job_prefix("t", "haiku") == "t-t2-haiku-bench" and B.job_prefix("t", "opus") == "t-cc-opus-bench"
