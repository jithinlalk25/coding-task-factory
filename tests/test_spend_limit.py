"""The spending limit (--max-usd), the cost of failed calls, the refusal message and the run
estimate. Fake API clients, no network."""
from __future__ import annotations

import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from task_factory import api_agent, cli, difficulty, llm
from task_factory.pipeline.run import RunOptions, estimate, estimate_text
from task_factory.workspace import RunAbort

BLOCKED = SimpleNamespace(category="reasoning_extraction",
                          explanation="This request was blocked as it seems to violate the terms. To learn more, visit x.")


@pytest.fixture
def run_dir(tmp_path):
    yield tmp_path / "run"
    llm.configure()  # global state: no limit, no log for the next test


def _msg(stop, blocks, inp=10, out=5, **kw):
    return SimpleNamespace(stop_reason=stop, content=blocks,
                           usage=SimpleNamespace(model_dump=lambda: {"input_tokens": inp, "output_tokens": out}), **kw)


class FakeClient:
    """messages.stream(**kw) yields the next scripted message."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.messages = self

    @contextmanager
    def stream(self, **kw):
        self.requests.append(kw)
        msg = self.script.pop(0)
        yield SimpleNamespace(get_final_message=lambda: msg, close=lambda: None)


def _rows(run_dir):
    return [json.loads(x) for x in (run_dir / "calls.jsonl").read_text().splitlines()]


def test_billed_spend_skips_cached_replays(run_dir):
    run_dir.mkdir()
    rows = [{"cached": False, "cost_usd": 1.25}, {"cached": True, "cost_usd": 9.0}, {"kind": "eval", "cost_usd": 0.5}]
    (run_dir / "calls.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
    llm.configure(run_dir, max_usd=5.0)
    assert llm.spent() == 1.75  # a resumed run id keeps what it already spent


def test_the_limit_stops_new_work_and_is_a_run_abort(run_dir):
    llm.configure(run_dir, max_usd=1.0)
    llm.check_budget("first")
    llm.add_spend(0.6)
    llm.check_budget("second")
    with pytest.raises(llm.BudgetReached, match=r"\$1.10 billed, --max-usd 1.00; agent turn 3 not started") as ei:
        llm.check_budget("agent turn 3", pending=0.5)
    assert isinstance(ei.value, RunAbort)  # the run stops cleanly, valid tasks are kept
    llm.configure(run_dir)
    llm.check_budget("no limit")


def test_ask_does_not_start_a_call_past_the_limit(run_dir, monkeypatch):
    client = FakeClient([_msg("end_turn", [SimpleNamespace(type="text", text="x")])])
    monkeypatch.setattr(llm, "api_client", lambda timeout: client)
    llm.configure(run_dir, salt="limit-test", max_usd=0.5)
    llm.add_spend(0.5)
    with pytest.raises(llm.BudgetReached, match="the spec call not started"):
        llm.ask("spec", "p")
    assert client.requests == []


def test_a_refused_call_says_so_and_its_cost_is_logged(run_dir, monkeypatch):
    client = FakeClient([_msg("refusal", [], inp=100_000, out=1_000, stop_details=BLOCKED)])
    monkeypatch.setattr(llm, "api_client", lambda timeout: client)
    llm.configure(run_dir, salt="refusal-test")
    with pytest.raises(llm.Refused) as ei:
        llm.ask("spec", "p")
    msg = str(ei.value)
    assert msg.startswith("refused by the API (category reasoning_extraction): This request was blocked")
    assert "To learn more" not in msg and msg.endswith("Not retried: this candidate is recorded as an error")
    assert not isinstance(ei.value, RunAbort)  # one candidate fails, the run goes on
    (row,) = _rows(run_dir)
    assert row["cost_usd"] == pytest.approx(0.42) and not row["cached"] and row["error"].startswith("Refused:")
    assert row["key"] is None and row["call_key"]  # counted on its own, never merged with a later success
    assert llm.summarize(run_dir)["total_cost_usd_api_equiv"] == pytest.approx(0.42)
    assert llm.spent() == pytest.approx(0.42)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "wt"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("X = 1\n")
    return root


def _tool(i):
    return SimpleNamespace(type="tool_use", name="list_dir", input={}, id=f"t{i}")


def test_agent_stops_at_the_limit_and_keeps_its_usage(repo, run_dir, monkeypatch):
    # each turn bills 100K input + 10K output Opus tokens = $0.60
    script = [_msg("tool_use", [_tool(i)], inp=100_000, out=10_000) for i in range(3)]
    monkeypatch.setattr(llm, "api_client", lambda timeout: FakeClient(script))
    llm.configure(run_dir, max_usd=1.0)
    with pytest.raises(llm.BudgetReached, match="agent turn 3 not started") as ei:
        api_agent.run("p", repo, model=llm.OPUS, system=None, effort="low", max_turns=5, timeout=60)
    assert ei.value.usage["input_tokens"] == 200_000 and ei.value.usage["output_tokens"] == 20_000
    assert ei.value.turns == 2


def test_agent_refusal_raises_refused_with_usage(repo, monkeypatch):
    script = [_msg("tool_use", [_tool(1)]), _msg("refusal", [], stop_details=BLOCKED)]
    monkeypatch.setattr(llm, "api_client", lambda timeout: FakeClient(script))
    with pytest.raises(llm.Refused, match="category reasoning_extraction") as ei:
        api_agent.run("p", repo, model=llm.OPUS, system=None, effort="low", max_turns=5, timeout=60)
    assert ei.value.usage["input_tokens"] == 20 and ei.value.turns == 2


def test_solver_trials_wait_for_the_limit(tmp_path, run_dir, monkeypatch):
    monkeypatch.setattr(difficulty, "harbor_check", lambda tdir, jobs, tag: {
        "harbor_valid": True, "lint_rc": 0, "oracle": 1.0, "nop": 0.0, "harbor_rc": {}})
    monkeypatch.setattr(difficulty, "solve", lambda *a, **kw: pytest.fail("solver started past the limit"))
    llm.configure(run_dir, max_usd=0.0)
    tdir = tmp_path / "tasks" / "t1"
    tdir.mkdir(parents=True)
    with pytest.raises(llm.BudgetReached, match="3 haiku solver trial"):
        difficulty.check_task(tdir, tmp_path / "jobs", 3, "d1")


def test_solver_spend_counts_toward_the_limit(run_dir):
    run_dir.mkdir(parents=True)
    llm.configure(run_dir, max_usd=10.0)
    difficulty.record(run_dir, {"model": "haiku", "task": "t1", "trials": [
        {"cost_usd": 0.3, "agent_secs": 1}, {"cost_usd": 0.2, "agent_secs": 1}]})
    assert llm.spent() == pytest.approx(0.5)


def test_estimate_for_the_default_and_the_options():
    plain = estimate(RunOptions(run_id="x", n=2))
    assert plain["per_candidate_usd"] == [3.0, 6.5] and plain["run_usd"] == [6.0, 13.0]
    assert plain["hard_candidate_usd"] == 15.0 and plain["run_usd_worst"] == 30.0
    quick = estimate(RunOptions(run_id="x", n=1, k=0))
    assert quick["hard_candidate_usd"] is None and quick["run_usd_worst"] == quick["per_candidate_usd"][1]
    text = estimate_text(RunOptions(run_id="x", n=2, workers=3))
    assert "about $3.0-6.5" in text and "at most about $30" in text and "No spending limit" in text
    assert "--workers 1" in text
    assert "Spending limit: $20.00" in estimate_text(RunOptions(run_id="x", n=2, workers=1, max_usd=20))


def test_max_usd_reaches_the_run():
    run = cli._run_options(cli.build_parser().parse_args(["run", "--max-usd", "20"]), "r")
    assert run.max_usd == 20.0
    assert cli._run_options(cli.build_parser().parse_args(["run"]), "r").max_usd is None
