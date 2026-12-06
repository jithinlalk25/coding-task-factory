"""The LLM client: the Anthropic SDK on ANTHROPIC_API_KEY, with a response cache and a per-call log.

  ask(...)   one text / JSON-schema call, no tools.
  agent(...) a file-editing agent inside a git worktree (gold agent, gold fix): our own jailed
             tool loop (task_factory.api_agent).
Cache: .factory/cache/llm/<stage>-<key>.json. The key covers (stage, version, model, system,
prompt, schema, inputs, effort, salt).
A salt (pipeline default = the run id) makes a new run id call fresh while the same run id
resumes; `fresh=True` skips cache reads. An agent() hit resets the worktree and re-applies the
cached diff. Every call (cached or not) goes to <run>/calls.jsonl with its candidate id, and
emits an `llm_call` event.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from task_factory import config, context, events, workspace
from task_factory.workspace import RunAbort

OPUS = config.OPUS
HAIKU = config.HAIKU

# Effort per stage. Opus 5.5's default is `medium`: "high" for intelligence-sensitive work
# (design, tests, gold, every fairness referee), `medium` for rewrites a later gate re-checks.
STAGE_EFFORT = {
    "plan_composite": "high", "spec": "high", "tests": "high", "gold": "high",
    "tests_repair": "high", "trace": "high", "probe_referee": "high", "spec_repair": "high",
    "probe_today": "medium", "tests_mutation": "high",
    "spec_lean": "medium", "probe": "medium", "novelty": "medium", "dedupe": "medium",
}
DEFAULT_EFFORT = "high"

# USD per million tokens (input, output, cache read, cache write): the cost of each call is
# computed from its token usage with this table.
PRICES = {OPUS: (4.0, 20.0, 0.20, 5.0), HAIKU: (0.10, 0.50, 0.01, 0.125)}


# Real output caps (max_tokens) per model: Opus 5.5 and Haiku 5.5 both allow 128K output tokens
# (streaming required at this size). Thinking counts toward the cap.
MAX_OUTPUT = {OPUS: 128000, HAIKU: 128000}


def max_output(model: str) -> int:
    return MAX_OUTPUT.get(model, 64000)


NO_KEY = "ANTHROPIC_API_KEY is not set: put it in .env (see .env.example) or the environment"


class UsageLimit(RunAbort):
    """The generation account hit its usage limit: stop the run (like broken infra), don't
    reject candidates one by one. Re-run the same run id after the reset: cached calls replay."""


class BackendError(RunAbort):
    """Generation cannot work at all (missing/rejected key, no access to the model): every
    later call would fail the same way, so the run stops."""


class Truncated(RuntimeError):
    """The model's output hit max_tokens: the answer is incomplete."""


class ApiTimeout(TimeoutError):
    """An API call ran past its wall-clock deadline."""


class Refused(RuntimeError):
    """The API refused the request (stop_reason "refusal"). Not retried and not worked around: the
    candidate is recorded as an error with this message (docs/LIMITATIONS.md)."""

    def __init__(self, details: object) -> None:
        self.category = getattr(details, "category", None) or "unknown"
        why = (getattr(details, "explanation", None) or "").split(" To learn more")[0].strip()
        super().__init__(f"refused by the API (category {self.category}){': ' + why if why else ''}. "
                         "Not retried: this candidate is recorded as an error")


class BudgetReached(RunAbort):
    """Billed spend of this run reached `--max-usd`: no new API call, agent turn or solver check
    starts. Candidates already valid are kept; the run stops like any other RunAbort."""


@dataclass
class Result:
    text: str
    data: dict | list | None = None  # structured output when a schema was given
    diff: str | None = None  # agent() only
    cost_usd: float = 0.0
    usage: dict = field(default_factory=dict)
    secs: float = 0.0
    cached: bool = False
    turns: int = 0


@dataclass
class _State:
    run_dir: Path | None = None
    salt: str = ""
    fresh: bool = False
    gen_model: str = ""
    max_usd: float | None = None  # spending limit of this run (None = no limit)
    spent: float = 0.0  # billed $ of this run so far (calls.jsonl, cached replays excluded)


_S = _State()
LOG_LOCK = threading.Lock()  # calls.jsonl is appended from parallel candidate threads
SPEND_LOCK = threading.Lock()


def configure(run_dir: Path | None = None, salt: str = "", fresh: bool = False,
              gen_model: str | None = None, max_usd: float | None = None) -> None:
    """Where calls are logged, the cache policy, the generation model (default: Opus;
    `gen_model` or FACTORY_GEN_MODEL overrides it, e.g. Haiku for a cheap wiring test) and the
    spending limit (`max_usd`; spend already billed to this run id counts, so a resume keeps it)."""
    _S.run_dir = Path(run_dir) if run_dir else None
    if _S.run_dir:
        _S.run_dir.mkdir(parents=True, exist_ok=True)
    _S.salt, _S.fresh = salt, fresh
    _S.gen_model = config.model_id(gen_model or "")
    _S.max_usd = max_usd
    _S.spent = billed_usd(_S.run_dir) if _S.run_dir else 0.0


# ---------------------------------------------------------------- spending limit
def billed_usd(run_dir: Path) -> float:
    """Billed $ in a run's calls.jsonl: every row that is not a cached replay (generation, failed
    calls with their usage, solver trials)."""
    log = Path(run_dir) / "calls.jsonl"
    if not log.is_file():
        return 0.0
    total = 0.0
    for line in log.read_text().splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not row.get("cached"):
            total += float(row.get("cost_usd") or 0.0)
    return round(total, 6)


def add_spend(usd: float) -> None:
    with SPEND_LOCK:
        _S.spent += float(usd or 0.0)


def spent() -> float:
    return round(_S.spent, 4)


def check_budget(what: str, pending: float = 0.0) -> None:
    """Raise BudgetReached when billed spend (+ `pending`, e.g. an agent's turns not logged yet)
    has reached the run's spending limit. Called before every live API call, agent turn and solver check."""
    if _S.max_usd is None:
        return
    now = _S.spent + pending
    if now >= _S.max_usd:
        raise BudgetReached(f"spending limit reached: ${now:.2f} billed, --max-usd {_S.max_usd:.2f}; {what} not started. "
                            "Valid tasks so far are kept. To go on, re-run the same run id with a higher --max-usd "
                            "(finished calls replay from the cache)")


def backend() -> str:
    """"api" when ANTHROPIC_API_KEY is set, else "none"."""
    return config.resolve_backend(context.get().paths.root)


def generation_model() -> str:
    return _S.gen_model or config.model_id(config.env_value("FACTORY_GEN_MODEL", context.get().paths.root) or "") or OPUS


def sdk_version() -> str:
    import anthropic

    return anthropic.__version__


def cache_policy() -> dict:
    return {"salt": _S.salt, "fresh": _S.fresh}


def system_role() -> str:
    """The system prompt of text/JSON calls: the pack's role line."""
    return context.get().pack.prompt_vars.get("system_role", "")


# ---------------------------------------------------------------- helpers
def _key(**parts: object) -> str:
    if _S.salt:  # only when set, so salt "" reproduces unsalted keys
        parts["salt"] = _S.salt
    blob = json.dumps(parts, sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:24]


def _cache_path(stage: str, key: str) -> Path:
    return context.get().paths.llm_cache / f"{stage}-{key}.json"


def _usage_brief(u: dict) -> dict:
    return {k: int(u.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                            "cache_read_input_tokens", "cache_creation_input_tokens")}


def estimate_cost(model: str, usage: dict) -> float:
    """API-price estimate of one call from its token usage."""
    pin, pout, pread, pwrite = PRICES.get(model, PRICES[OPUS])
    u = _usage_brief(usage)
    return round((u["input_tokens"] * pin + u["output_tokens"] * pout + u["cache_read_input_tokens"] * pread
                  + u["cache_creation_input_tokens"] * pwrite) / 1e6, 6)


def _log(stage: str, kind: str, model: str, r: Result, extra: dict | None = None) -> None:
    if not r.cached:
        add_spend(r.cost_usd)
    u = _usage_brief(r.usage)
    events.emit("llm_call", stage=stage, model=model, cost_usd=round(r.cost_usd, 6),
                input_tokens=u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"],
                output_tokens=u["output_tokens"], cache_tokens=u["cache_read_input_tokens"],
                secs=round(r.secs, 1), cached=r.cached, kind=kind)
    if _S.run_dir is None:
        return
    row = {"ts": time.time(), "cand": events.CAND.get(), "stage": stage, "kind": kind, "model": model,
           "backend": backend(), "cached": r.cached, "salt": _S.salt, "cost_usd": r.cost_usd,
           "secs": round(r.secs, 1), "turns": r.turns, "usage": r.usage, **(extra or {})}
    with LOG_LOCK, open(_S.run_dir / "calls.jsonl", "a") as f:
        f.write(json.dumps(row) + "\n")


def _log_failed(stage: str, kind: str, model: str, e: BaseException, t0: float, extra: dict) -> None:
    """A live call that failed after billing tokens (refusal, timeout, turn cap, spending limit inside
    an agent): log its cost, so the run's spend and the limit stay true. No usage, no row."""
    usage = getattr(e, "usage", None)
    if not usage:
        return
    r = Result(text="", cost_usd=estimate_cost(model, usage), usage=_usage_brief(usage), secs=time.time() - t0,
               turns=int(getattr(e, "turns", 0) or 0))
    # no cache "key": every failed attempt counts once (unique_calls keeps keyless rows), and a later
    # success of the same call is not hidden behind it
    _log(stage, kind, model, r, {**extra, "key": None, "call_key": extra.get("key"),
                                 "error": f"{type(e).__name__}: {e}"[:300]})


def _strict(schema: dict) -> dict:
    """Copy of a JSON schema with additionalProperties: false on every object (structured outputs)."""
    if isinstance(schema, dict):
        out = {k: _strict(v) for k, v in schema.items()}
        if out.get("type") == "object":
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [_strict(x) for x in schema]
    return schema


# Seconds a streamed read may wait for data. A healthy stream sends thinking, text or ping events far
# more often; on 27 Nov a connection the server dropped without a clean close held a plan call for
# 20 min, because the deadline timer's stream.close() does not wake a read blocked in the socket and
# the old per-read limit was 600 s. A read timeout is transient: stream_message retries the call
# while its deadline allows, else the caller sees ApiTimeout.
READ_TIMEOUT = 180.0


def api_client(timeout: float):
    """Anthropic SDK client on ANTHROPIC_API_KEY (from .env or the environment). `timeout` bounds
    connect, write and pool waits; a read gives up after READ_TIMEOUT s without data (or `timeout`,
    if smaller). Wall-clock deadlines are enforced by `stream_message`."""
    import anthropic

    key = config.env_value("ANTHROPIC_API_KEY", context.get().paths.root)
    if not key:
        raise BackendError(NO_KEY)
    limits = anthropic.Timeout(timeout, read=min(timeout, READ_TIMEOUT), connect=min(timeout, 30))
    return anthropic.Anthropic(api_key=key, timeout=limits, max_retries=4)


def api_fatal(e: BaseException, model: str | None = None) -> RunAbort | None:
    """The RunAbort an API error maps to when every later call would fail the same way
    (rejected key, no access, credit / spend limit, rate limit after the SDK's retries); else None."""
    import anthropic

    msg = str(getattr(e, "message", "") or e)[:300]
    payment = tuple(c for c in (getattr(anthropic, "PaymentRequiredError", None),) if c)
    if isinstance(e, anthropic.AuthenticationError):
        return BackendError(f"API key rejected (401): {msg}. Check ANTHROPIC_API_KEY in .env")
    if isinstance(e, anthropic.PermissionDeniedError):
        return BackendError(f"API key has no access (403): {msg}")
    if isinstance(e, anthropic.NotFoundError):
        return BackendError(f"model {model} not available to this API key (404): {msg}")
    if isinstance(e, payment) or (isinstance(e, anthropic.BadRequestError)
                                  and re.search(r"credit balance|billing|spend limit|on hold", msg, re.I)):
        return UsageLimit(f"API account cannot pay for calls: {msg}. Add credit or raise the limit, then "
                          "re-run the same run id (finished calls replay from the cache)")
    if isinstance(e, anthropic.RateLimitError):
        return UsageLimit(f"API rate / spend limit still hit after retries (429): {msg}. Re-run the same "
                          "run id later (finished calls replay from the cache)")
    return None


STREAM_RETRY_WAITS = (10, 30)  # seconds before each retry of a stream that broke mid-way


def transient(e: BaseException) -> bool:
    """True for an API error worth retrying: overloaded / server error / dropped connection. The SDK
    retries these only before a stream starts; an error event inside a 200 stream comes back as a
    plain APIStatusError whose body names the error type."""
    import anthropic
    import httpx2

    if isinstance(e, (anthropic.APIConnectionError, anthropic.InternalServerError, httpx2.TransportError)):
        return True
    if isinstance(e, anthropic.APIStatusError) and not isinstance(e, anthropic.RateLimitError):
        body = e.body if isinstance(e.body, dict) else {}
        kind = (body.get("error") or {}).get("type") if isinstance(body.get("error"), dict) else body.get("type")
        return kind in ("overloaded_error", "api_error", "timeout_error") or e.status_code >= 500
    return False


def stream_message(client, *, deadline: float | None = None, **kw):
    """One streamed Messages API call -> the final message, retried after a transient error
    (overloaded, server error, dropped connection; see `transient`) while the deadline allows.

    `deadline` (time.time() value) is a wall-clock limit for the whole call: a timer closes the
    stream when it passes and ApiTimeout is raised (the SDK's own timeout is per read, so a long
    stream would never trip it). API errors that would fail every later call too are raised as
    RunAbort subclasses (api_fatal). A broken stream's partial output is not billed to our totals
    (its usage never arrives)."""
    for wait in (*STREAM_RETRY_WAITS, None):
        try:
            return _stream_once(client, deadline=deadline, **kw)
        except Exception as e:
            if wait is None or not transient(e) or (deadline is not None and time.time() + wait + 60 > deadline):
                raise
            events.say(f"{kw.get('model')} call broke mid-way ({type(e).__name__}: {str(e)[:120]}); "
                       f"retrying in {wait}s")
            time.sleep(wait)
    raise AssertionError("unreachable")


def _stream_once(client, *, deadline: float | None = None, **kw):
    import anthropic

    timer = None
    expired = threading.Event()
    try:
        with client.messages.stream(**kw) as stream:
            if deadline is not None:
                left = deadline - time.time()
                if left <= 0:
                    raise ApiTimeout("no time left before the call started")

                def expire() -> None:
                    expired.set()
                    stream.close()

                timer = threading.Timer(left, expire)
                timer.daemon = True
                timer.start()
            try:
                msg = stream.get_final_message()
            except Exception:
                if expired.is_set():
                    raise ApiTimeout(f"no complete answer before the {kw.get('model')} call's deadline") from None
                raise
            if expired.is_set():
                raise ApiTimeout(f"no complete answer before the {kw.get('model')} call's deadline")
            return msg
    except anthropic.APIError as e:
        fatal = api_fatal(e, kw.get("model"))
        if fatal is not None:
            raise fatal from e
        raise
    finally:
        if timer is not None:
            timer.cancel()


def preflight() -> str:
    """Can generation work at all? Cheap, no billed call. Returns a one-line detail or raises
    BackendError naming the fix."""
    if not config.env_value("ANTHROPIC_API_KEY", context.get().paths.root):
        raise BackendError(NO_KEY)
    try:  # the models endpoint is free: checks the key and access to the generation model
        info = api_client(60).models.retrieve(OPUS)
    except Exception as e:
        fatal = api_fatal(e, OPUS)
        if fatal is not None:
            raise BackendError(str(fatal)) from e
        return f"ANTHROPIC_API_KEY set (model check skipped: {type(e).__name__})"
    cap = getattr(info, "max_tokens", None)
    return f"ANTHROPIC_API_KEY accepted, {OPUS} available" + (f" (max output {cap})" if cap else "")


def _api_ask(prompt: str, *, model: str, system: str | None, schema: dict | None, effort: str,
             timeout: int) -> dict:
    """One Messages API call (streamed: long outputs) with a wall-clock deadline of `timeout`
    seconds. Thinking stays adaptive (the default) and counts toward max_tokens."""
    output_config: dict = {"effort": effort}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": _strict(schema)}
    kw: dict = {"model": model, "max_tokens": max_output(model), "output_config": output_config,
                "messages": [{"role": "user", "content": prompt}]}
    if system:
        kw["system"] = system
    msg = stream_message(api_client(min(timeout, 600)), deadline=time.time() + timeout, **kw)
    usage = msg.usage.model_dump()
    if msg.stop_reason in ("refusal", "max_tokens"):
        err: Exception = (Refused(getattr(msg, "stop_details", None)) if msg.stop_reason == "refusal"
                          else Truncated(f"output hit max_tokens ({kw['max_tokens']}): truncated"))
        err.usage = usage  # billed: ask() logs it
        raise err
    text = "".join(b.text for b in msg.content if b.type == "text")
    return {"result": text, "structured_output": json.loads(text) if schema else None,
            "usage": usage, "total_cost_usd": estimate_cost(model, usage), "num_turns": 1}


# ---------------------------------------------------------------- public API
def ask(stage: str, prompt: str, *, model: str | None = None, system: str | None = None,
        schema: dict | None = None, inputs: dict | None = None, version: str = "v1",
        kind: str = "gen", effort: str | None = None, timeout: int = 1800,
        use_cache: bool = True) -> Result:
    """A single text (or schema-constrained JSON) call with no tools."""
    model = model or generation_model()
    system = system or system_role()
    effort = effort or STAGE_EFFORT.get(stage, DEFAULT_EFFORT)
    k = _key(fn="ask", stage=stage, version=version, model=model, system=system,
             prompt=prompt, schema=schema, inputs=inputs, effort=effort)
    path = _cache_path(stage, k)
    if use_cache and not _S.fresh and path.exists():
        c = json.loads(path.read_text())
        r = Result(text=c["text"], data=c.get("data"), cost_usd=c["cost_usd"],
                   usage=c["usage"], secs=0.0, cached=True, turns=c.get("turns", 0))
        _log(stage, kind, model, r, {"key": k, "effort": effort})
        return r
    check_budget(f"the {stage} call")
    t0 = time.time()
    try:
        out = _api_ask(prompt, model=model, system=system, schema=schema, effort=effort, timeout=timeout)
    except Exception as e:
        _log_failed(stage, kind, model, e, t0, {"key": k, "effort": effort})
        raise
    data = out.get("structured_output")
    if schema and data is None:
        raise RuntimeError(f"{stage}: no structured output returned: {out.get('result')!r:.500}")
    r = Result(text=out.get("result", ""), data=data, cost_usd=out.get("total_cost_usd") or 0.0,
               usage=_usage_brief(out.get("usage", {})), secs=time.time() - t0, turns=out.get("num_turns", 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"text": r.text, "data": r.data, "cost_usd": r.cost_usd,
                                "usage": r.usage, "turns": r.turns, "model": model}, indent=1))
    _log(stage, kind, model, r, {"key": k, "effort": effort})
    return r


def agent(stage: str, prompt: str, worktree: Path, *, model: str | None = None, system: str | None = None,
          inputs: dict | None = None, version: str = "v1", kind: str = "gen", effort: str | None = None,
          max_turns: int | None = 60, timeout: int = 3600, use_cache: bool = True) -> Result:
    """A file-editing agent in `worktree` (a clean git checkout). It has no shell: a host shell
    would run with the credentials in its environment.

    Returns the full `git diff` vs HEAD (incl. new files). Cached by (prompt, start state);
    a hit resets the worktree and re-applies the cached diff."""
    from task_factory import api_agent  # imported here: api_agent imports this module

    worktree = Path(worktree)
    model = model or generation_model()
    effort = effort or STAGE_EFFORT.get(stage, DEFAULT_EFFORT)
    head = workspace.git("rev-parse", "HEAD", cwd=worktree).strip()
    start = workspace.worktree_diff(worktree)  # repair rounds start from earlier edits
    k = _key(fn="agent", stage=stage, version=version, model=model, system=system,
             prompt=prompt, inputs=inputs, head=head, tools=api_agent.TOOL_NAMES, effort=effort,
             start=hashlib.sha256(start.encode()).hexdigest())
    path = _cache_path(stage, k)
    if use_cache and not _S.fresh and path.exists():
        c = json.loads(path.read_text())
        workspace.reset(worktree)
        if c["diff"]:
            workspace.git("apply", "-", cwd=worktree, input=c["diff"])
        r = Result(text=c["text"], diff=c["diff"], cost_usd=c["cost_usd"], usage=c["usage"],
                   cached=True, turns=c.get("turns", 0))
        _log(stage, kind, model, r, {"key": k, "effort": effort})
        return r
    check_budget(f"the {stage} agent")
    t0 = time.time()
    try:
        out = api_agent.run(prompt, worktree, model=model, system=system, effort=effort,
                            max_turns=max_turns or 60, timeout=timeout)
    except Exception as e:
        _log_failed(stage, kind, model, e, t0, {"key": k, "effort": effort})
        raise
    diff = workspace.worktree_diff(worktree)
    r = Result(text=out.get("result", ""), diff=diff, cost_usd=out.get("total_cost_usd") or 0.0,
               usage=_usage_brief(out.get("usage", {})), secs=time.time() - t0, turns=out.get("num_turns", 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"text": r.text, "diff": diff, "cost_usd": r.cost_usd,
                                "usage": r.usage, "turns": r.turns, "model": model}, indent=1))
    _log(stage, kind, model, r, {"key": k, "effort": effort})
    return r


def unique_calls(rows: list[dict]) -> list[dict]:
    """calls.jsonl rows with each LLM call key counted once (the first row wins). A resumed run
    logs a cached replay of a call it already logged: both rows stay in the log, the call counts
    once. Rows without a key (solver trials) are all kept."""
    seen: set[str] = set()
    out = []
    for r in rows:
        k = r.get("key")
        if k:
            if k in seen:
                continue
            seen.add(k)
        out.append(r)
    return out


def summarize(run_dir: Path) -> dict:
    """Cost block. `cost_usd_api_equiv` = every distinct call at its API price (cached ones at
    their original cost; a call replayed on resume counts once). `spent_usd_this_run` = the calls
    actually made (not served from the cache)."""
    log = Path(run_dir) / "calls.jsonl"  # absent if a run aborts before its first call
    rows = [json.loads(line) for line in (log.read_text().splitlines() if log.exists() else []) if line]
    uniq = unique_calls(rows)
    out: dict = {"calls": len(uniq), "cached_calls": sum(r["cached"] for r in uniq),
                 "replayed_rows": len(rows) - len(uniq), "by_kind": {}, "by_stage": {}}
    blank = {"calls": 0, "cost_usd_api_equiv": 0.0, "spent_usd_this_run": 0.0,
             "secs": 0.0, "input_tokens": 0, "output_tokens": 0}
    for r in uniq:
        for bucket, name in (("by_kind", r["kind"]), ("by_stage", r["stage"])):
            b = out[bucket].setdefault(name, dict(blank))
            u = r.get("usage") or {}
            b["calls"] += 1
            b["cost_usd_api_equiv"] += r["cost_usd"]
            b["input_tokens"] += u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) \
                + u.get("cache_creation_input_tokens", 0)
            b["output_tokens"] += u.get("output_tokens", 0)
    for r in rows:  # real spend and time: every call actually made, repeats included
        for bucket, name in (("by_kind", r["kind"]), ("by_stage", r["stage"])):
            b = out[bucket].setdefault(name, dict(blank))
            b["spent_usd_this_run"] += 0.0 if r["cached"] else r["cost_usd"]
            b["secs"] += r["secs"]
    out["total_cost_usd_api_equiv"] = round(sum(b["cost_usd_api_equiv"] for b in out["by_kind"].values()), 4)
    return out
