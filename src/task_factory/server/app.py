"""Local web UI: a JSON API over the files the `factory` CLI writes, plus the built UI bundle.

Read side: overview, tasks, variation, runs, run events (JSON and SSE), environment, repo pack, limits.
Write side: start/stop a run, validate a task, run setup. Each starts a `factory …` subprocess.

Security: binds to 127.0.0.1 by default, accepts only localhost Host headers, refuses cross-site writes,
never reads or returns key values, validates every id against a strict pattern and resolves every path
inside the repo root.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
import webbrowser
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from pydantic import BaseModel, Field

from .jobs import Conflict, Jobs
from .store import (
    DATASET,
    ID_RE,
    BadRequest,
    NotFound,
    Store,
    inside,
    read_json,
    read_text,
    safe_id,
)

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
CONTENT = HERE / "content"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
KEY_NAMES = ("ANTHROPIC_API_KEY",)
SECRET_RE = re.compile(r"(sk-ant-[A-Za-z0-9_-]{6,}|sk-[A-Za-z0-9_-]{20,}|[A-Za-z0-9_-]{40,})")


def repo_root() -> Path:
    """FACTORY_HOME if set, else the repo that contains this package (src/task_factory/server → repo),
    else the current folder (an installed, non-editable package, as in the factory image)."""
    env = os.environ.get("FACTORY_HOME")
    if env:
        return Path(env).expanduser().resolve()
    checkout = HERE.parents[2]
    return checkout if (checkout / "packs").is_dir() else Path.cwd().resolve()


# ---------- request bodies ----------

class RunRequest(BaseModel):
    n: int = Field(1, ge=1, le=20)
    seed: int = Field(1, ge=0, le=1_000_000)
    cells: list[str] = Field(default_factory=list, max_length=20)
    k: int = Field(3, ge=1, le=5)
    solver: bool = True
    workers: int = Field(3, ge=1, le=8)
    gen_model: str = Field("opus", pattern=r"^[A-Za-z0-9._-]{1,60}$")
    allow_concurrent: bool = False
    max_usd: float | None = Field(None, ge=1, le=10_000)  # `factory run --max-usd`


class ValidateRequest(BaseModel):
    source: str = Field(DATASET, max_length=160)
    instance_id: str = Field(..., max_length=160)


class SetupRequest(BaseModel):
    pack: str = Field("click", max_length=160)


# ---------- helpers ----------

def _scrub(value: Any) -> Any:
    """Remove anything that looks like a secret from text the CLI printed."""
    if isinstance(value, str):
        return SECRET_RE.sub("[hidden]", value)
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items()}
    return value


SECRET_NAME_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD)", re.I)
PREFIX_SECRET_RE = re.compile(r"sk-ant-[A-Za-z0-9_-]{6,}|sk-[A-Za-z0-9_-]{20,}")


def _secret_values(root: Path) -> list[str]:
    """Values of secret-looking settings in .env and the environment, longest first. Only used to blank them
    out of text the UI shows; never returned."""
    vals = {v for k, v in os.environ.items() if SECRET_NAME_RE.search(k) and len(v) >= 8}
    try:
        for line in (root / ".env").read_text(encoding="utf-8").splitlines():
            name, sep, val = line.partition("=")
            val = val.strip().strip('"').strip("'")
            if sep and SECRET_NAME_RE.search(name) and len(val) >= 8:
                vals.add(val)
    except (OSError, UnicodeDecodeError):
        pass
    return sorted(vals, key=len, reverse=True)


def _redact(value: Any, secrets: list[str]) -> Any:
    """Blank out key-shaped strings and the exact values of configured secrets in log text and event rows.
    Unlike _scrub it leaves long ids alone (task ids are 40+ characters)."""
    if isinstance(value, str):
        for s in secrets:
            if s in value:
                value = value.replace(s, "[hidden]")
        return PREFIX_SECRET_RE.sub("[hidden]", value)
    if isinstance(value, list):
        return [_redact(v, secrets) for v in value]
    if isinstance(value, dict):
        return {k: _redact(v, secrets) for k, v in value.items()}
    return value


def _env_keys(root: Path) -> dict[str, str]:
    """Only whether each key is set in .env (or the environment). The values are never read into a response."""
    found: dict[str, bool] = {k: bool(os.environ.get(k)) for k in KEY_NAMES}
    try:
        for line in (root / ".env").read_text(encoding="utf-8").splitlines():
            name, sep, val = line.partition("=")
            name = name.strip().removeprefix("export ").strip()
            if sep and name in found and val.strip().strip('"').strip("'"):
                found[name] = True
    except (FileNotFoundError, OSError, UnicodeDecodeError):
        pass
    return {k: ("set" if v else "not set") for k, v in found.items()}


def _backend_info(root: Path) -> dict[str, Any]:
    """Whether the API key is set ("api" or "none") and the models, read from settings only (no subprocess),
    so pages can show them before the slower environment check has answered."""
    from task_factory import config

    try:
        backend: str | None = config.resolve_backend(root=root)
    except UnicodeDecodeError:
        backend = "could not read .env"
    except OSError:
        backend = "could not read .env"
    return {"backend": backend, "models": {"generation": config.OPUS, "solver": config.HAIKU}}


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _dataset_funnel(index: dict[str, Any]) -> dict[str, Any]:
    """The exporter's funnel (index.json `funnel`): totals over the source runs, then the dedupe and shipping step."""
    f = index.get("funnel") if isinstance(index.get("funnel"), dict) else {}
    total = f.get("total") if isinstance(f.get("total"), dict) else {}
    ds = f.get("dataset") if isinstance(f.get("dataset"), dict) else {}
    counts = index.get("counts") if isinstance(index.get("counts"), dict) else {}
    rej = total.get("rejected") if isinstance(total.get("rejected"), dict) else {}
    by_gate = rej.get("by_gate") if isinstance(rej.get("by_gate"), dict) else {}
    steps = [
        {"key": "candidates", "label": "Candidates built", "count": total.get("candidates")},
        {"key": "valid", "label": "Valid packages", "count": total.get("valid")},
        {"key": "certified_valid", "label": "Certified valid", "count": total.get("certified_valid")},
        {"key": "hard", "label": "Hard for Haiku", "count": total.get("hard")},
        {"key": "certified_hard", "label": "Certified hard", "count": total.get("certified_hard")},
    ]
    if not total:  # an export without a funnel: show only what the catalogue itself says
        steps = [
            {"key": "tasks", "label": "Shipped", "count": counts.get("tasks")},
            {"key": "certified_valid", "label": "Certified valid", "count": counts.get("certified_valid")},
            {"key": "certified_hard", "label": "Certified hard", "count": counts.get("certified_hard")},
        ]
    per_run = f.get("per_run") if isinstance(f.get("per_run"), dict) else {}
    # When were these labels counted? The bars come from the export; a later `factory benchmark` re-labels tasks.
    benches = [b for b in index.get("benchmarks") or [] if isinstance(b, dict) and isinstance(b.get("date"), str)]
    last_bench = max((b["date"] for b in benches), default=None)
    counted = f.get("labels_as_of") if isinstance(f.get("labels_as_of"), str) else index.get("generated_at")
    return {
        "as_of": {"exported": index.get("generated_at"), "labels_counted": counted, "last_benchmark": last_bench,
                  # a benchmark after the labels were counted, whose changes the bars don't include
                  "stale": bool(last_bench and isinstance(counted, str) and last_bench > counted)},
        "steps": steps,
        "rejected": [{"gate": g, "count": n} for g, n in sorted(by_gate.items()) if isinstance(n, int)],
        "definitions": f.get("definitions") if isinstance(f.get("definitions"), dict) else {},
        "dedupe": {k: ds.get(k) for k in ("packaged", "distinct", "distinct_certified_valid",
                                          "distinct_certified_hard", "shipped", "shipped_certified_hard")} if ds else None,
        "per_run": [
            {"run": r, "candidates": v.get("candidates"), "rejected": (v.get("rejected") or {}).get("total"),
             "valid": v.get("valid"), "certified_valid": v.get("certified_valid"), "hard": v.get("hard"),
             "certified_hard": v.get("certified_hard")}
            for r, v in sorted(per_run.items()) if isinstance(v, dict)
        ],
    }


def _dataset_costs(store: Store, index: dict[str, Any], source: str = DATASET) -> dict[str, Any]:
    """Generation cost per valid task, weighted over the source runs (includes rejected candidates' cost),
    and what the Haiku solver attempts in the shipped tasks' evidence cost."""
    pr = store.export_pipeline_run(source) or {}
    fx = pr.get("factory") if isinstance(pr.get("factory"), dict) else {}
    runs = fx.get("runs") if isinstance(fx.get("runs"), dict) else {}
    spent = valid = 0.0
    wall = 0.0
    for r in runs.values():
        if isinstance(r, dict) and _num(r.get("usd_per_valid_task_api_equiv")) is not None and _num(r.get("valid")):
            spent += r["usd_per_valid_task_api_equiv"] * r["valid"]
            valid += r["valid"]
            wall += _num(r.get("wall_secs")) or 0
    gen_total = fx.get("generation_total") if isinstance(fx.get("generation_total"), dict) else {}
    # billed: usd_api_equiv also prices the calls answered from the cache, which were never billed
    all_in = _num(gen_total.get("usd_spent"))
    if all_in is None:
        all_in = _num(gen_total.get("usd_api_equiv"))
    attempts = 0
    haiku_usd = 0.0
    for row in index.get("tasks") or []:
        iid = row.get("instance_id") if isinstance(row, dict) else None
        if not isinstance(iid, str) or not ID_RE.match(iid):
            continue
        ev = read_json(inside(store.export_dir(source), "evidence", iid, "evidence.json"))
        for check in ev.get("difficulty") or [] if isinstance(ev, dict) else []:
            if not isinstance(check, dict) or "haiku" not in str(check.get("model") or "").lower():
                continue
            if check.get("carried_from"):  # the same attempts, carried over to a repaired version
                continue
            for t in check.get("trials") or []:
                if isinstance(t, dict) and _num(t.get("cost_usd")) is not None:
                    attempts += 1
                    haiku_usd += t["cost_usd"]
    return {
        # at run time: each run's own figure, frozen when it finished (rejected candidates included)
        "usd_per_valid_task": round(spent / valid, 2) if valid else None,
        "gen_usd_total_runs": round(spent, 2) if valid else None,
        # all in: every billed generation call of the source runs, later fairness repairs and re-audits included
        "usd_per_valid_task_all_in": round(all_in / valid, 2) if valid and all_in else None,
        "gen_usd_all_in": round(all_in, 2) if all_in else None,
        "valid_tasks_runs": int(valid) or None,
        "wall_secs_runs": round(wall, 1) if wall else None,
        "latest_benchmark": _latest_benchmark(index),
        # Every Haiku attempt recorded in the shipped tasks' evidence (all checks, carried-over rows counted once).
        "haiku_attempts": attempts or None,
        "haiku_usd_total": round(haiku_usd, 2) if attempts else None,
    }


def _billed_cost(store: Store, source: str, row: Any, evidence: Any = None) -> None:
    """Exports before `cost.generation_usd` (billed) carry only the price with cache replays: add the billed figure
    from the task's evidence.json, so every page shows the same, billed, generation cost."""
    cost = row.get("cost") if isinstance(row, dict) else None
    iid = row.get("instance_id") if isinstance(row, dict) else None
    if not isinstance(cost, dict) or "generation_usd" in cost or not isinstance(iid, str) or not ID_RE.match(iid):
        return
    ev = evidence if evidence is not None else read_json(inside(store.export_dir(source), "evidence", iid, "evidence.json"))
    gen = ev.get("cost", {}).get("generation") if isinstance(ev, dict) and isinstance(ev.get("cost"), dict) else None
    if isinstance(gen, dict) and _num(gen.get("usd_spent")) is not None:
        cost["generation_usd"] = gen["usd_spent"]


def _row_evidence(store: Store, source: str, row: Any) -> Any:
    iid = row.get("instance_id") if isinstance(row, dict) else None
    if not isinstance(iid, str) or not ID_RE.match(iid):
        return None
    return read_json(inside(store.export_dir(source), "evidence", iid, "evidence.json"))


def _before_repair(row: Any, evidence: Any) -> None:
    """For the task list: the first Haiku check and Opus solve on the version before a fairness repair, which
    index.json leaves out (it lists the shipped version only). Display only; nothing is recomputed."""
    if not isinstance(row, dict) or not isinstance(evidence, dict) or row.get("version") in (None, "tasks"):
        return  # "tasks" = the version first built: nothing came before it
    out: dict[str, Any] = {}
    for c in evidence.get("difficulty") or []:
        if not isinstance(c, dict) or c.get("on_shipped_bytes") is not False or c.get("carried_from"):
            continue
        model = str(c.get("model") or "").lower()
        key = "haiku" if "haiku" in model else "opus" if "opus" in model else None
        if key and key not in out and isinstance(c.get("resolved_at_k"), str):
            out[key] = c["resolved_at_k"]
            if key == "haiku":
                out["hard"] = c.get("hard") is True
    if out:
        row["before_repair"] = out


def _run_estimate(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Averages over the finished runs in runs/, for the New run page when there is no dataset to average.
    Wiring runs with a cheaper generation model (config.gen_model such as "haiku") are left out."""
    cands = valid = attempts = 0
    gen = solver = wall = workers = 0.0
    used = []
    for r in runs:
        cfg = (r.get("run") or {}).get("config")
        cfg = cfg if isinstance(cfg, dict) else {}
        model = str(cfg.get("gen_model") or "").lower()
        s = r.get("summary") or {}
        n = s.get("candidates")
        if r.get("alive") or r.get("status") != "ok" or (model and "opus" not in model):
            continue
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0 or _num(s.get("gen_usd")) is None:
            continue
        used.append(r["run_id"])
        cands += n
        gen += s["gen_usd"]
        wall += _num(s.get("wall_secs")) or 0.0
        workers += n * (cfg.get("workers") if isinstance(cfg.get("workers"), int) and cfg["workers"] > 0 else 1)
        v = s.get("valid")
        k = cfg.get("k")
        if isinstance(v, int) and v > 0 and _num(s.get("eval_usd")) is not None and isinstance(k, int) and k > 0:
            valid += v
            attempts += v * k
            solver += s["eval_usd"]
    if not used:
        return None
    return {
        "runs": used,
        "gen_usd_per_candidate": round(gen / cands, 2),
        # run wall time per candidate, with `workers` building at once (so one candidate alone takes about
        # wall_secs_per_candidate x workers)
        "wall_secs_per_candidate": round(wall / cands, 1) if wall else None,
        "workers": round(workers / cands, 2),
        "solver_usd_per_valid_task": round(solver / valid, 3) if valid else None,
        "solver_usd_per_attempt": round(solver / attempts, 4) if attempts else None,
    }


def _latest_benchmark(index: dict[str, Any]) -> dict[str, Any] | None:
    """Date and cost of the latest `factory benchmark` written into the dataset, if any."""
    benches = [b for b in index.get("benchmarks") or [] if isinstance(b, dict)]
    if not benches:
        return None
    b = max(benches, key=lambda x: str(x.get("date") or ""))
    return {"date": b.get("date"), "k": b.get("k"), "tasks": b.get("tasks"), "rollouts": b.get("rollouts_added"),
            "cost_usd": _num(b.get("cost_added_usd"))}


def _run_funnel(events: list[dict[str, Any]], index: dict[str, Any] | None) -> dict[str, Any]:
    cands: dict[str, dict[str, Any]] = {}
    for e in events:
        c = e.get("cand")
        if not isinstance(c, str):
            continue
        st = cands.setdefault(c, {"failed_gate": None, "status": None})
        if e.get("type") == "gate" and e.get("status") == "fail":
            st["failed_gate"] = e.get("gate")
        elif e.get("type") == "stage" and e.get("status") == "failed" and not st["failed_gate"]:
            st["failed_stage"] = e.get("stage")
        elif e.get("type") == "cand_finished":
            st["status"] = e.get("status")
            st["reason"] = e.get("reason")
    rejected: dict[str, int] = {}
    for st in cands.values():
        if st["status"] in ("rejected", "error"):
            gate = st.get("failed_gate") or st.get("failed_stage") or ("error" if st["status"] == "error" else "other")
            rejected[str(gate)] = rejected.get(str(gate), 0) + 1
    valid = sum(1 for s in cands.values() if s["status"] == "valid")
    rows = [r for r in (index or {}).get("tasks") or [] if isinstance(r, dict)]
    steps = [
        {"key": "candidates", "label": "Candidates", "count": len(cands)},
        {"key": "valid", "label": "Valid packages", "count": valid},
        {"key": "certified_valid", "label": "Certified valid",
         "count": sum(1 for r in rows if r.get("certified_valid")) if index else None},
        {"key": "hard", "label": "Hard for Haiku",
         "count": sum(1 for r in rows if (r.get("haiku") or {}).get("hard") is True) if index else None},
        {"key": "certified_hard", "label": "Certified hard",
         "count": sum(1 for r in rows if r.get("certified_hard")) if index else None},
    ]
    return {"steps": steps, "rejected": [{"gate": g, "count": n} for g, n in sorted(rejected.items())]}


def _sse(event: str, data: Any, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def _tail(request: Request, path: Path, after: int, is_alive: Any, end_types: set[str],
                clean: Any = None) -> AsyncIterator[str]:
    """Stream JSONL rows with seq > after as they are appended. Ends on an end event or when the writer is gone.
    `clean` (row -> row) is applied before a row is sent."""
    pos = 0
    buf = b""
    last_seq = after
    last_beat = time.monotonic()
    quiet_since: float | None = None
    yield "retry: 2000\n\n"
    while True:
        if await request.is_disconnected():
            return
        rows: list[dict[str, Any]] = []
        try:
            with path.open("rb") as fh:
                fh.seek(pos)
                chunk = fh.read(1_000_000)
                pos += len(chunk)
        except FileNotFoundError:
            chunk = b""
        buf += chunk
        *lines, buf = buf.split(b"\n")
        for line in lines:
            try:
                row = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(row, dict):
                seq = row.get("seq")
                if isinstance(seq, int) and seq <= last_seq:
                    continue
                if isinstance(seq, int):
                    last_seq = seq
                rows.append(row)
        for raw in rows:
            row = clean(raw) if clean is not None else raw
            yield _sse("event", row, row.get("seq") if isinstance(row.get("seq"), int) else None)
            if row.get("type") in end_types:
                yield _sse("end", {"reason": row.get("type")})
                return
        now = time.monotonic()
        if rows:
            quiet_since = None
        elif not is_alive():
            quiet_since = quiet_since or now
            if now - quiet_since > 3:
                yield _sse("end", {"reason": "process_ended"})
                return
        if now - last_beat > 15:
            last_beat = now
            yield ": ping\n\n"
        if len(chunk) < 1_000_000:
            await asyncio.sleep(0.5)


def _host_only(host: str) -> str:
    if host.startswith("["):
        return host.split("]", 1)[0] + "]"
    return host.rsplit(":", 1)[0] if ":" in host else host


def _error(status: int, msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=status)


# ---------- app ----------

def create_app(root: Path | None = None, allowed_hosts: set[str] | None = None) -> FastAPI:
    store = Store(root or repo_root())
    jobs = Jobs(store)
    hosts = set(LOCAL_HOSTS) | (allowed_hosts or set())
    app = FastAPI(title="Coding Task Factory", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store
    app.state.jobs = jobs
    doctor_cache: dict[str, Any] = {}

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        if _host_only(request.headers.get("host") or "") not in hosts:
            return _error(400, "unknown host")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and _host_only(re.sub(r"^https?://", "", origin)) not in hosts:
                return _error(403, "cross-site request refused")
            ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                return _error(415, "send JSON")
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if request.url.path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    for exc_type, code in ((BadRequest, 400), (NotFound, 404), (Conflict, 409)):
        app.add_exception_handler(exc_type, lambda _r, e, code=code: _error(code, str(e)))  # type: ignore[misc]

    # ----- read: overview -----

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        # dataset/, or before the first export the newest run export (the page says which)
        source = store.shown_source()
        index = store.index(source) if source else None
        dataset = None
        if index is not None:
            rows = [r for r in index.get("tasks") or [] if isinstance(r, dict)]
            dataset = {
                "source": source,
                "generated_at": index.get("generated_at"),
                "repo": index.get("repo"),
                "base_commit": index.get("base_commit"),
                "source_runs": index.get("source_runs"),
                "counts": index.get("counts"),
                "funnel": _dataset_funnel(index),
                **_dataset_costs(store, index, source),
                "cells": len({r.get("cell") for r in rows if r.get("cell")}),
            }
        runs = [store.run_info(r) for r in store.run_ids()]
        return {
            "dataset": dataset,
            "runs": {
                "count": len(runs),
                "active": [r["run_id"] for r in runs if r["alive"]],
                "ids": [r["run_id"] for r in runs],
                "shipped": [r["run_id"] for r in runs if r.get("with_dataset")],
                "latest": runs[0] if runs else None,
                # averages over finished runs, for cost and time estimates when there is no dataset
                "estimate": _run_estimate(runs),
            },
            "keys": _env_keys(store.root),
            "packs": store.packs(),
            **_backend_info(store.root),
        }

    # ----- read: tasks -----

    @app.get("/api/sources")
    def sources() -> list[dict[str, Any]]:
        return store.sources()

    @app.get("/api/tasks")
    def tasks(source: str = Query(DATASET, max_length=160)) -> dict[str, Any]:
        index = store.index(source)
        if index is None:
            raise NotFound("no index.json for this source")
        for row in index.get("tasks") or []:
            ev = _row_evidence(store, source, row)
            _billed_cost(store, source, row, ev)
            _before_repair(row, ev)
        return index

    @app.get("/api/tasks/{source}/{instance_id}")
    def task(source: str, instance_id: str) -> dict[str, Any]:
        detail = store.task_detail(source, instance_id)
        _billed_cost(store, source, detail.get("row"), detail.get("evidence"))
        return detail

    @app.get("/api/tasks/{source}/{instance_id}/p2p")
    def task_p2p(source: str, instance_id: str) -> list[str]:
        return store.p2p(source, instance_id)

    @app.get("/api/tasks/{source}/{instance_id}/evidence/{name:path}", response_class=PlainTextResponse)
    def task_evidence_file(source: str, instance_id: str, name: str) -> str:
        return store.evidence_file(source, instance_id, name)

    @app.get("/api/tasks/{source}/{instance_id}/harbor/{job}/{trial}/diff", response_class=PlainTextResponse)
    def harbor_diff(source: str, instance_id: str, job: str, trial: str) -> str:
        return store.harbor_diff(source, instance_id, job, trial)

    @app.get("/api/tasks/{source}/{instance_id}/trajectory/{model}/{rollout}/diff", response_class=PlainTextResponse)
    def trajectory_diff(source: str, instance_id: str, model: str, rollout: str) -> str:
        return store.trajectory_diff(source, instance_id, model, rollout)

    @app.get("/api/variation")
    def variation(source: str = Query(DATASET, max_length=160)) -> dict[str, Any]:
        data = store.variation(source)
        if data is None:
            raise NotFound("no variation.json for this source")
        return data

    @app.get("/api/limits")
    def limits(source: str = Query(DATASET, max_length=160)) -> dict[str, Any]:
        return {"dataset_evidence": store.dataset_evidence(source), "notes": _notes(store.index(source))}

    # ----- read: runs -----

    @app.get("/api/runs")
    def runs() -> list[dict[str, Any]]:
        return [store.run_info(r) for r in store.run_ids()]

    def starting_run(run_id: str) -> dict[str, Any]:
        """A run the UI just started whose folder does not exist yet (the process creates it a moment later)."""
        rec = jobs._record(safe_id(run_id))
        if not rec or rec.get("kind") != "run":
            raise NotFound("no such run")
        alive = jobs.alive(rec.get("pid"))
        return {"run_id": run_id, "status": "starting" if alive else "ended", "alive": alive,
                "run": {"started_at": rec.get("started_at")}, "summary": None, "has_events": False, "has_export": False,
                "mtime": rec.get("started_at") or 0, "funnel": None, "tasks": [],
                "log_tail": _redact(jobs.log_tail(rec, 40), _secret_values(store.root))}

    @app.get("/api/runs/{run_id}")
    def run(run_id: str) -> dict[str, Any]:
        try:
            info = store.run_info(run_id)
        except NotFound:
            return starting_run(run_id)
        index = store.index(info["export_source"])
        if isinstance(index, dict) and info["shipped"]:
            # the dataset may hold several runs: keep this run's tasks
            index = {**index, "tasks": [r for r in index.get("tasks") or [] if isinstance(r, dict) and r.get("run") == run_id]}
        info["funnel"] = _run_funnel(store.events(run_id), index)
        info["tasks"] = [
            {k: r.get(k) for k in ("instance_id", "title", "cell", "certified_valid", "certified_hard", "haiku")}
            for r in (index.get("tasks") or []) if isinstance(r, dict)
        ] if isinstance(index, dict) else []
        rec = jobs._record(run_id)
        info["log_tail"] = _redact(jobs.log_tail(rec, 40), _secret_values(store.root)) if rec else None
        return info

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: str, after: int = Query(0, ge=0)) -> dict[str, Any]:
        try:
            events = store.events(run_id, after)
            info = store.run_info(run_id)
        except NotFound:
            info = starting_run(run_id)  # raises NotFound itself if no such run was started either
            events = []
        last = max((e["seq"] for e in events if isinstance(e.get("seq"), int)), default=after)
        return {"events": _redact(events, _secret_values(store.root)), "last_seq": last, "alive": info["alive"],
                "status": info["status"]}

    @app.get("/api/runs/{run_id}/stream")
    async def run_stream(request: Request, run_id: str, after: int = Query(0, ge=0)) -> StreamingResponse:
        try:
            path = store.events_path(run_id)
        except NotFound:
            starting_run(run_id)  # a run that is still creating its folder: follow the file once it appears
            path = inside(store.root, "runs", safe_id(run_id), "events.jsonl")
        last_id = request.headers.get("last-event-id")
        if last_id and last_id.isdigit():
            after = max(after, int(last_id))
        secrets = _secret_values(store.root)

        def alive() -> bool:
            try:
                return bool(store.run_info(run_id)["alive"])
            except NotFound:
                return bool(starting_run(run_id)["alive"])

        return StreamingResponse(_tail(request, path, after, alive, {"run_finished"}, lambda r: _redact(r, secrets)),
                                 media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    # ----- read: environment and pack -----

    @app.get("/api/doctor")
    def doctor(request: Request, refresh: bool = False) -> Any:
        # refresh runs a subprocess: refuse it to other sites (a GET needs no Origin, but browsers send Sec-Fetch-Site)
        if refresh and (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":
            return _error(403, "cross-site request refused")
        now = time.time()
        if not refresh and doctor_cache.get("at", 0) > now - 30:
            return doctor_cache["data"]
        data: dict[str, Any]
        try:
            proc = subprocess.run(
                [*jobs.argv0, "doctor", "--json"], cwd=store.root, capture_output=True, text=True, timeout=90,
                stdin=subprocess.DEVNULL, check=False,
            )
            try:
                parsed = json.loads(proc.stdout)
                data = {"available": True, "report": _scrub(parsed) if isinstance(parsed, dict) else None,
                        "exit_code": proc.returncode}
            except json.JSONDecodeError:
                data = {"available": False, "error": _scrub((proc.stderr or proc.stdout or "no output").strip()[-1500:]),
                        "exit_code": proc.returncode}
        except (OSError, subprocess.SubprocessError) as exc:
            data = {"available": False, "error": f"could not start the factory CLI: {type(exc).__name__}"}
        report = data.get("report")
        if isinstance(report, dict) and isinstance(report.get("keys"), dict):
            report["keys"] = {k: ("set" if v == "set" else "not set") for k, v in report["keys"].items()
                              if isinstance(k, str) and ID_RE.match(k)}
        data["keys"] = _env_keys(store.root)
        data["checked_at"] = now
        doctor_cache.update(at=now, data=data)
        return data

    @app.get("/api/packs")
    def packs() -> list[str]:
        return store.packs()

    @app.get("/api/packs/{name}")
    def pack(name: str) -> dict[str, Any]:
        data = store.pack(name)
        if data is None:
            raise NotFound("no such pack")
        cells = [c for c in data.get("cells") or [] if isinstance(c, dict)]

        def section(key: str) -> dict[str, Any]:
            return data.get(key) if isinstance(data.get(key), dict) else {}

        return {
            "name": data.get("name", name),
            "repo": section("repo"),
            "environment": section("environment"),
            "novelty": section("novelty"),
            "frozen": section("frozen"),
            "plan": section("plan"),
            "prompt_vars": section("prompt_vars"),
            "cells": [{"name": c.get("name"), "description": c.get("description"), "files": c.get("files") or []}
                      for c in cells],
            "blocks": [{"name": b.get("name"), "description": b.get("description"), "cells": b.get("cells") or None}
                       for b in data.get("blocks") or [] if isinstance(b, dict)],
            "path": f"packs/{safe_id(name)}/pack.toml",
            # The file as written, comments included (a pack holds no secrets: only repo facts and prompt wording).
            "raw": read_text(inside(store.root, "packs", safe_id(name), "pack.toml")),
        }

    # ----- write: jobs -----

    @app.post("/api/runs", status_code=202)
    def start_run(body: RunRequest) -> dict[str, Any]:
        cells = [safe_id(c) for c in body.cells]
        known = {c["name"] for name in store.packs() for c in (store.pack(name) or {}).get("cells") or []
                 if isinstance(c, dict) and isinstance(c.get("name"), str)}
        unknown = [c for c in cells if known and c not in known]
        if unknown:
            raise BadRequest(f"unknown cell: {', '.join(unknown)}")
        return jobs.start_run(body.n, body.seed, cells, k=body.k, solver=body.solver, workers=body.workers, gen_model=body.gen_model,
                              allow_concurrent=body.allow_concurrent, max_usd=body.max_usd)

    @app.post("/api/runs/{run_id}/stop")
    def stop_run(run_id: str) -> dict[str, Any]:
        return jobs.stop_run(run_id)

    @app.post("/api/validate", status_code=202)
    def validate(body: ValidateRequest) -> dict[str, Any]:
        if body.source != DATASET:
            safe_id(body.source)
        store.task_row(body.source, body.instance_id)
        return jobs.start_validate(body.source, body.instance_id)

    @app.post("/api/setup", status_code=202)
    def setup(body: SetupRequest) -> dict[str, Any]:
        return jobs.start_setup(body.pack)

    @app.get("/api/jobs")
    def job_list(kind: str | None = Query(None, pattern="^(run|validate|setup)$")) -> list[dict[str, Any]]:
        return jobs.list(kind)

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str) -> dict[str, Any]:
        return _redact(jobs.get(safe_id(job_id)), _secret_values(store.root))

    @app.get("/api/jobs/{job_id}/stream")
    async def job_stream(request: Request, job_id: str, after: int = Query(0, ge=0)) -> StreamingResponse:
        path = jobs.validate_events_path(safe_id(job_id))
        pid = jobs.job_pid(job_id)
        secrets = _secret_values(store.root)
        return StreamingResponse(_tail(request, path, after, lambda: jobs.alive(pid), set(), lambda r: _redact(r, secrets)),
                                 media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    # ----- UI bundle -----

    @app.get("/api/{rest:path}")
    def api_404(rest: str) -> JSONResponse:
        return _error(404, "no such endpoint")

    @app.get("/{path:path}", include_in_schema=False)
    def ui(path: str) -> Response:
        index = STATIC / "index.html"
        if ".." in path or "\\" in path:
            return _error(404, "not found")
        if path.startswith("assets/") or (path and "/" not in path and "." in path):
            parts = path.split("/")
            if all(ID_RE.match(p) for p in parts):
                target = inside(STATIC, *parts)
                if target.is_file():
                    cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
                    return FileResponse(target, headers={"Cache-Control": cache})
            return _error(404, "not found")
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return HTMLResponse("<!doctype html><title>Task Factory</title><p>The UI bundle is missing. "
                            "Build it with <code>npm ci && npm run build</code> in <code>ui/</code>.</p>", 503)

    return app


WRITTEN_FOR_RE = re.compile(r"^<!--\s*written-for:\s*(\S+)\s*-->\s*\n?")


def _dataset_state(index: dict[str, Any] | None) -> str | None:
    """When the dataset last changed: its export, or a later benchmark written into it (ISO strings compare)."""
    if not isinstance(index, dict):
        return None
    dates = [index.get("generated_at")] + [b.get("date") for b in index.get("benchmarks") or [] if isinstance(b, dict)]
    dates = [d for d in dates if isinstance(d, str)]
    return max(dates) if dates else None


def _notes(index: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The hand-written notes. A note about the dataset starts with `<!-- written-for: <ISO date> -->`, the dataset
    state it describes; when the dataset changed after that, the note is marked stale so the UI can say so."""
    state = _dataset_state(index)
    out: list[dict[str, Any]] = []
    if CONTENT.is_dir():
        for p in sorted(CONTENT.glob("*.md")):
            text = p.read_text(encoding="utf-8")
            m = WRITTEN_FOR_RE.match(text)
            written = m.group(1) if m else None
            out.append({"name": p.stem, "markdown": text[m.end():] if m else text, "written_for": written,
                        "dataset_state": state, "stale": bool(written and state and state > written)})
    return out


def serve(port: int = 8321, open_browser: bool = True, host: str = "127.0.0.1") -> None:
    """Start the UI server. Binds to localhost only unless a host is given explicitly."""
    import uvicorn

    extra = set() if host in LOCAL_HOSTS else {host}
    app = create_app(allowed_hosts=extra)
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}/"
    if open_browser:
        import threading

        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"Task Factory UI on {url}  (Ctrl+C to stop)")
    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Task Factory web UI")
    ap.add_argument("--port", type=int, default=8321)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    serve(args.port, not args.no_browser)


if __name__ == "__main__":
    main()
