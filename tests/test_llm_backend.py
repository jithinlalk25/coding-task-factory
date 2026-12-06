"""llm.py without network: output cap, truncation / refusal, the wall-clock
deadline, fatal API errors -> RunAbort, the key preflight, plan re-plan on truncation, and
resume-safe cost summaries."""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from task_factory import context, llm, report
from task_factory.pipeline import plan
from task_factory.workspace import RunAbort


def _msg(stop: str, text: str = "{}", **kw):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 7, "output_tokens": 3}), **kw)


class FakeStreamClient:
    """messages.stream(**kw) -> a stream whose get_final_message returns `result` (or raises it)."""

    def __init__(self, result):
        self.result, self.requests = result, []
        self.messages = self

    @contextmanager
    def stream(self, **kw):
        self.requests.append(kw)
        if isinstance(self.result, Exception):
            raise self.result
        yield SimpleNamespace(get_final_message=lambda: self.result, close=lambda: None)


def _api_error(cls, status: int, message: str):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(message, response=httpx2.Response(status, request=req), body=None)


@pytest.fixture
def fake(monkeypatch):
    def use(result):
        client = FakeStreamClient(result)
        monkeypatch.setattr(llm, "api_client", lambda timeout: client)
        return client
    return use


def test_api_ask_uses_the_models_real_output_cap(fake):
    client = fake(_msg("end_turn", '{"a": 1}'))
    out = llm._api_ask("p", model=llm.OPUS, system="s", schema={"type": "object", "properties": {}},
                       effort="high", timeout=60)
    assert out["structured_output"] == {"a": 1} and out["usage"]["input_tokens"] == 7
    req = client.requests[0]
    assert req["max_tokens"] == llm.max_output(llm.OPUS) == 128000
    assert llm.max_output(llm.HAIKU) == 128000
    assert req["output_config"]["effort"] == "high" and req["output_config"]["format"]["type"] == "json_schema"


def test_api_ask_truncation_and_refusal(fake):
    fake(_msg("max_tokens"))
    with pytest.raises(llm.Truncated, match="max_tokens"):
        llm._api_ask("p", model=llm.OPUS, system=None, schema=None, effort="high", timeout=60)
    fake(_msg("refusal", stop_details={"category": "cyber"}))
    with pytest.raises(RuntimeError, match="refused") as ei:
        llm._api_ask("p", model=llm.OPUS, system=None, schema=None, effort="high", timeout=60)
    assert not isinstance(ei.value, RunAbort)  # a refusal rejects one candidate, not the run


def test_stream_deadline_is_wall_clock():
    """The SDK timeout is per read: a stream that keeps trickling would never trip it. The
    deadline closes the stream and raises ApiTimeout (a TimeoutError)."""
    closed = threading.Event()

    class Slow:
        messages = None

        def __init__(self):
            self.messages = self

        @contextmanager
        def stream(self, **kw):
            def wait():
                if not closed.wait(5):
                    raise AssertionError("deadline never closed the stream")
                raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x"))
            yield SimpleNamespace(get_final_message=wait, close=closed.set)

    t0 = time.time()
    with pytest.raises(llm.ApiTimeout):
        llm.stream_message(Slow(), deadline=time.time() + 0.2, model=llm.OPUS)
    assert closed.is_set() and time.time() - t0 < 2
    assert issubclass(llm.ApiTimeout, TimeoutError)


@pytest.mark.parametrize("err, kind", [
    (lambda: _api_error(anthropic.AuthenticationError, 401, "invalid x-api-key"), llm.BackendError),
    (lambda: _api_error(anthropic.PermissionDeniedError, 403, "no access"), llm.BackendError),
    (lambda: _api_error(anthropic.NotFoundError, 404, "model: claude-opus-5-5"), llm.BackendError),
    (lambda: _api_error(anthropic.RateLimitError, 429, "rate_limit_error"), llm.UsageLimit),
    (lambda: _api_error(anthropic.BadRequestError, 400,
                        "Your credit balance is too low to access the Anthropic API."), llm.UsageLimit),
])
def test_fatal_api_errors_abort_the_run(fake, err, kind):
    fake(err())
    with pytest.raises(kind) as ei:
        llm._api_ask("p", model=llm.OPUS, system=None, schema=None, effort="high", timeout=60)
    assert isinstance(ei.value, RunAbort) and str(ei.value)


def test_ordinary_bad_request_stays_a_candidate_error(fake):
    fake(_api_error(anthropic.BadRequestError, 400, "messages: roles must alternate"))
    with pytest.raises(anthropic.BadRequestError):
        llm._api_ask("p", model=llm.OPUS, system=None, schema=None, effort="high", timeout=60)


@pytest.fixture
def bare_root(tmp_path, monkeypatch, factory):
    """A root with no .env and no credentials in the environment."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    context.use(factory.pack, root=tmp_path)
    return tmp_path


def test_reads_give_up_after_read_timeout_and_are_retried(bare_root, monkeypatch):
    """A dead connection must fail within READ_TIMEOUT, not the call's whole limit; the SDK's read
    timeout counts as transient, so stream_message retries the call while its deadline allows."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    long_call, short_call = llm.api_client(600), llm.api_client(60)
    assert (long_call.timeout.read, long_call.timeout.connect, long_call.timeout.write) == (llm.READ_TIMEOUT, 30, 600)
    assert llm.READ_TIMEOUT <= 180 and (short_call.timeout.read, short_call.timeout.connect) == (60, 30)
    assert llm.transient(anthropic.APITimeoutError(request=httpx2.Request("POST", "https://x")))


def test_missing_api_key_is_a_run_abort(bare_root):
    with pytest.raises(llm.BackendError, match="ANTHROPIC_API_KEY"):
        llm.api_client(10)
    with pytest.raises(llm.BackendError, match="ANTHROPIC_API_KEY"):
        llm.preflight()
    assert llm.backend() == "none"


def test_preflight_api_checks_key_and_model(bare_root, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    models = SimpleNamespace(retrieve=lambda m: SimpleNamespace(id=m, max_tokens=128000))
    monkeypatch.setattr(llm, "api_client", lambda timeout: SimpleNamespace(models=models))
    assert "accepted" in llm.preflight() and llm.backend() == "api"

    def reject(m):
        raise _api_error(anthropic.AuthenticationError, 401, "invalid x-api-key")
    monkeypatch.setattr(llm, "api_client", lambda timeout: SimpleNamespace(models=SimpleNamespace(retrieve=reject)))
    with pytest.raises(llm.BackendError, match="rejected"):
        llm.preflight()


def test_generation_model_default_and_override(bare_root, monkeypatch):
    llm.configure()
    assert llm.generation_model() == llm.OPUS
    monkeypatch.setenv("FACTORY_GEN_MODEL", "haiku")
    assert llm.generation_model() == llm.HAIKU
    llm.configure(gen_model="claude-some-model")
    assert llm.generation_model() == "claude-some-model"
    llm.configure()


@pytest.mark.parametrize("first", [llm.Truncated("output hit max_tokens"), llm.ApiTimeout("deadline")])
def test_plan_retries_at_medium_effort_after_truncation_or_timeout(monkeypatch, first):
    calls = []

    def ask(stage, prompt, schema=None, effort=None, timeout=None):
        calls.append(effort)
        if len(calls) == 1:
            raise first
        return llm.Result(text="", data={"ok": True})
    monkeypatch.setattr(llm, "ask", ask)
    assert plan.ask_plan("plan_composite", "p", {}).data == {"ok": True}
    assert calls == [None, "medium"]


def test_plan_other_errors_are_not_retried(monkeypatch):
    def ask(*a, **kw):
        raise RuntimeError("model refused")
    monkeypatch.setattr(llm, "ask", ask)
    with pytest.raises(RuntimeError, match="refused"):
        plan.ask_plan("plan_composite", "p", {})


def _row(key, cached, cost, cand="c01", stage="spec", out=100):
    return {"ts": 0, "cand": cand, "stage": stage, "kind": "gen", "model": llm.OPUS, "cached": cached, "key": key,
            "cost_usd": cost, "secs": 0.0 if cached else 10.0, "turns": 1,
            "usage": {"input_tokens": 1000, "output_tokens": out}}


def test_resume_counts_a_replayed_call_once(tmp_path):
    """Run 1 makes calls A and B and dies; the resume replays A and B from the cache (same keys)
    and makes C. Both rows stay in the log; the summary counts A, B, C once each."""
    rows = [_row("A", False, 1.0), _row("B", False, 2.0),
            _row("A", True, 1.0), _row("B", True, 2.0), _row("C", False, 4.0, stage="tests")]
    rows.append({"ts": 0, "cand": "c01", "stage": "haiku_k", "kind": "eval", "model": "h", "cached": False,
                 "cost_usd": 0.02, "secs": 5, "turns": 0, "usage": {}})
    (tmp_path / "calls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    s = llm.summarize(tmp_path)
    gen = s["by_kind"]["gen"]
    assert s["calls"] == 4 and s["replayed_rows"] == 2 and len((tmp_path / "calls.jsonl").read_text().splitlines()) == 6
    assert gen["calls"] == 3 and gen["cost_usd_api_equiv"] == 7.0 and gen["spent_usd_this_run"] == 7.0
    assert gen["output_tokens"] == 300 and s["by_stage"]["spec"]["calls"] == 2
    assert s["total_cost_usd_api_equiv"] == 7.02
    row = report.task_row({"cand": "c01", "task": "t1", "attempts": 1}, rows)
    assert row["model_calls"] == 3 and row["n_output_tokens"] == 300 and row["cost_usd_api_equiv"] == 7.0


def _mid_stream_error(kind="overloaded_error", status=200):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": kind, "message": "x"}}
    return anthropic.APIStatusError(str(body), response=httpx2.Response(status, request=req), body=body)


class _FakeStream:
    def __init__(self, outcome):
        self.outcome = outcome

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass

    def get_final_message(self):
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


class _FakeClient:
    def __init__(self, outcomes):
        self.outcomes, self.calls = list(outcomes), 0
        self.messages = self

    def stream(self, **kw):
        self.calls += 1
        return _FakeStream(self.outcomes.pop(0))


def test_stream_retries_a_transient_mid_stream_error(monkeypatch):
    monkeypatch.setattr(llm, "STREAM_RETRY_WAITS", (0, 0))
    client = _FakeClient([_mid_stream_error(), _mid_stream_error("api_error"), "final message"])
    assert llm.stream_message(client, model="m") == "final message" and client.calls == 3


def test_stream_gives_up_after_the_retries_and_skips_non_transient(monkeypatch):
    monkeypatch.setattr(llm, "STREAM_RETRY_WAITS", (0, 0))
    client = _FakeClient([_mid_stream_error()] * 3)
    with pytest.raises(anthropic.APIStatusError):
        llm.stream_message(client, model="m")
    assert client.calls == 3
    bad = _FakeClient([_mid_stream_error("invalid_request_error", 200), "never"])
    with pytest.raises(anthropic.APIStatusError):
        llm.stream_message(bad, model="m")
    assert bad.calls == 1  # a request error is not retried


def test_transient_covers_dropped_connections():
    assert llm.transient(httpx2.RemoteProtocolError("peer closed connection"))
    assert llm.transient(anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x")))
    assert not llm.transient(ValueError("x"))
