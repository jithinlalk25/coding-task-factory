"""Append-only event log (`runs/<id>/events.jsonl`) and the run status file (`run.json`).

Every event: {seq, ts, type, cand, ...}. `seq` starts at 1 and continues across a resumed
run. The candidate id comes from the `CAND` context variable unless given explicitly, so
deep helpers (LLM client, Harbor wrapper) tag their events without extra arguments.
Readers (the web UI) tail the file; a partial last line is skipped until it is complete.
"""
from __future__ import annotations

import contextvars
import json
import threading
import time
from pathlib import Path
from typing import Any

CAND: contextvars.ContextVar[str | None] = contextvars.ContextVar("cand", default=None)

RUN_STATUSES = ("running", "ok", "aborted", "error", "stopped")


class EventLog:
    """Thread-safe writer for one events.jsonl file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()  # re-entrant: the stop handler may emit mid-emit
        last = read_events(self.path)
        self._seq = last[-1]["seq"] if last else 0

    def emit(self, type_: str, cand: str | None = None, **fields: Any) -> dict:
        with self._lock:
            self._seq += 1
            ev = {"seq": self._seq, "ts": round(time.time(), 3), "type": type_,
                  "cand": cand if cand is not None else CAND.get(), **fields}
            with open(self.path, "a") as f:
                f.write(json.dumps(ev, default=str) + "\n")
        return ev


_current: EventLog | None = None


def use(log: EventLog | None) -> None:
    """Route module-level `emit()` calls to `log` (None = drop them)."""
    global _current
    _current = log


def emit(type_: str, cand: str | None = None, **fields: Any) -> dict | None:
    """Emit into the active log; a no-op outside a run (tests, one-off commands)."""
    return _current.emit(type_, cand, **fields) if _current else None


def stage(name: str, status: str, secs: float | None = None, detail: Any = None,
          cand: str | None = None) -> None:
    fields: dict[str, Any] = {"stage": name, "status": status}
    if secs is not None:
        fields["secs"] = round(secs, 1)
    if detail is not None:
        fields["detail"] = detail
    emit("stage", cand, **fields)


def gate(name: str, status: str, detail: Any = None, cand: str | None = None) -> None:
    fields: dict[str, Any] = {"gate": name, "status": status}
    if detail is not None:
        fields["detail"] = detail
    emit("gate", cand, **fields)


def log(msg: str, level: str = "info", cand: str | None = None) -> None:
    emit("log", cand, level=level, msg=msg)


_PRINT = threading.Lock()


def say(msg: str, level: str = "info", cand: str | None = None) -> None:
    """Print a progress line (prefixed with the candidate id) and log it as a `log` event."""
    c = cand if cand is not None else CAND.get()
    with _PRINT:
        print(f"[{c}] {msg}" if c else msg, flush=True)
    log(msg, level, c)


def read_events(path: Path, after: int = 0) -> list[dict]:
    """Events with seq > after. A trailing partial line (writer mid-append) is ignored."""
    path = Path(path)
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("seq", 0) > after:
            out.append(ev)
    return out


def write_run_json(run_dir: Path, **fields: Any) -> dict:
    """Create or update runs/<id>/run.json (merge), written atomically."""
    path = Path(run_dir) / "run.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    data.update(fields)
    if data.get("status") not in RUN_STATUSES:
        raise ValueError(f"bad run status {data.get('status')!r}")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str))
    tmp.replace(path)
    return data


def read_run_json(run_dir: Path) -> dict:
    path = Path(run_dir) / "run.json"
    return json.loads(path.read_text()) if path.exists() else {}
