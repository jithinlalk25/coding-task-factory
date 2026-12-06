"""Start and stop `factory` CLI commands as detached child processes.

Commands are always argument lists (never a shell string). Each child starts its own session, so it
survives a browser refresh or a server restart, and a stop signal can reach its whole process group.
Job records live in `.factory/ui/jobs/<id>.json` (local state, gitignored).
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .store import (
    ID_RE,
    BadRequest,
    NotFound,
    Store,
    inside,
    pid_alive,
    read_json,
    read_text,
    safe_id,
)

def factory_argv() -> list[str]:
    """How to call the CLI: the `factory` script next to this Python, else the module through this Python."""
    script = Path(sys.executable).with_name("factory")
    if script.is_file() and os.access(script, os.X_OK):
        return [str(script)]
    found = shutil.which("factory")
    if found:
        return [found]
    return [sys.executable, "-c", "import sys; from task_factory.cli import main; sys.exit(main())"]


def new_id(prefix: str) -> str:
    return f"{prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"


@dataclass
class Jobs:
    store: Store
    argv0: list[str] = field(default_factory=factory_argv)
    procs: dict[int, subprocess.Popen[bytes]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.store.is_alive = self.alive

    # ---------- paths ----------

    @property
    def state(self) -> Path:
        return inside(self.store.root, ".factory", "ui")

    def _job_file(self, job_id: str) -> Path:
        safe_id(job_id)
        return inside(self.store.root, ".factory", "ui", "jobs", f"{job_id}.json")

    # ---------- process liveness ----------

    def alive(self, pid: Any) -> bool:
        if not isinstance(pid, int):
            return False
        proc = self.procs.get(pid)
        if proc is not None:
            return proc.poll() is None  # poll() also reaps a finished child
        return pid_alive(pid)

    # ---------- start ----------

    def _spawn(self, kind: str, job_id: str, args: list[str], extra: dict[str, Any]) -> dict[str, Any]:
        logs = self.state / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        (self.state / "jobs").mkdir(parents=True, exist_ok=True)
        log_path = logs / f"{job_id}.log"
        argv = [*self.argv0, *args]
        with log_path.open("ab") as log:
            proc = subprocess.Popen(
                argv,
                cwd=self.store.root,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
        self.procs[proc.pid] = proc
        record = {
            "id": job_id,
            "kind": kind,
            "pid": proc.pid,
            "args": args,
            "started_at": time.time(),
            "log": str(log_path.relative_to(self.store.root)),
            **extra,
        }
        self._job_file(job_id).write_text(json.dumps(record, indent=1), encoding="utf-8")
        return self.describe(record)

    def active_runs(self) -> list[str]:
        """Run ids whose process is alive (from run.json, or from a job record before run.json exists)."""
        active = set()
        for run_id in self.store.run_ids():
            run = read_json(inside(self.store.root, "runs", run_id, "run.json"))
            if isinstance(run, dict) and run.get("status") == "running" and self.alive(run.get("pid")):
                active.add(run_id)
        for rec in self._records():
            if rec.get("kind") == "run" and self.alive(rec.get("pid")):
                active.add(str(rec.get("run_id")))
        return sorted(active)

    def setup_running(self) -> bool:
        return any(r.get("kind") == "setup" and self.alive(r.get("pid")) for r in self._records())

    def start_run(self, n: int, seed: int, cells: list[str], *, k: int, solver: bool, workers: int,
                  gen_model: str = "opus", allow_concurrent: bool = False, max_usd: float | None = None) -> dict[str, Any]:
        active = self.active_runs()
        if active and not allow_concurrent:
            raise Conflict(f"a run is already in progress: {', '.join(active)}")
        if self.setup_running():
            raise Conflict("setup is running: it rebuilds the image and caches a run uses; start the run after it")
        run_id = new_id("ui")
        while inside(self.store.root, "runs", run_id).exists():
            time.sleep(1)
            run_id = new_id("ui")
        args = ["run", "--run-id", run_id, "--n", str(n), "--seed", str(seed), "--workers", str(workers)]
        if cells:
            args += ["--cells", ",".join(cells)]
        if gen_model != "opus":
            args += ["--gen-model", gen_model]
        if solver:
            args += ["--k", str(k)]
        else:
            args += ["--no-solver"]
        if max_usd is not None:
            args += ["--max-usd", f"{max_usd:g}"]
        return self._spawn("run", run_id, args, {"run_id": run_id})

    def start_validate(self, source: str, instance_id: str) -> dict[str, Any]:
        safe_id(instance_id)
        pkg = inside(self.store.export_dir(source), "generated_tasks", instance_id)
        if not (pkg / "task.toml").is_file() and not (pkg / "instruction.md").is_file():
            raise NotFound("no task package to validate")
        job_id = new_id("val")
        out = self.state / "validate" / job_id
        while out.exists() or self._job_file(job_id).exists():
            time.sleep(1)
            job_id = new_id("val")
            out = self.state / "validate" / job_id
        out.mkdir(parents=True)
        args = ["validate", str(pkg.relative_to(self.store.root)), "--out", str(out.relative_to(self.store.root))]
        return self._spawn("validate", job_id, args, {"source": source, "instance_id": instance_id,
                                                      "out": str(out.relative_to(self.store.root))})

    def start_setup(self, pack: str) -> dict[str, Any]:
        safe_id(pack)
        if self.setup_running():
            raise Conflict("setup is already running")
        active = self.active_runs()
        if active:  # setup rebuilds the task image and the novelty caches the running candidates use
            raise Conflict(f"a run is in progress ({', '.join(active)}): run setup after it ends")
        return self._spawn("setup", new_id("setup"), ["--pack", pack, "setup"], {"pack": pack})  # --pack is a top-level flag

    # ---------- stop ----------

    def stop_run(self, run_id: str) -> dict[str, Any]:
        safe_id(run_id)
        pids = []
        run = read_json(inside(self.store.root, "runs", run_id, "run.json"))
        if isinstance(run, dict) and isinstance(run.get("pid"), int):
            pids.append(run["pid"])
        rec = self._record(run_id)
        if rec and isinstance(rec.get("pid"), int):
            pids.append(rec["pid"])
        for pid in pids:
            if self.alive(pid) and _is_factory(pid):
                _terminate(pid)
                return {"stopped": True, "pid": pid}
        raise Conflict("this run is not running")

    # ---------- read ----------

    def _records(self) -> list[dict[str, Any]]:
        d = self.state / "jobs"
        if not d.is_dir():
            return []
        out = []
        for p in d.glob("*.json"):
            rec = read_json(p)
            if isinstance(rec, dict) and isinstance(rec.get("id"), str) and ID_RE.match(rec["id"]):
                out.append(rec)
        return sorted(out, key=lambda r: r.get("started_at") or 0, reverse=True)

    def _record(self, job_id: str) -> dict[str, Any] | None:
        rec = read_json(self._job_file(job_id))
        return rec if isinstance(rec, dict) else None

    def list(self, kind: str | None = None) -> list[dict[str, Any]]:
        return [self.describe(r) for r in self._records() if kind is None or r.get("kind") == kind]

    def get(self, job_id: str) -> dict[str, Any]:
        rec = self._record(job_id)
        if rec is None:
            raise NotFound("no such job")
        return self.describe(rec, with_result=True)

    def describe(self, rec: dict[str, Any], with_result: bool = False) -> dict[str, Any]:
        pid = rec.get("pid")
        running = self.alive(pid)
        code = None
        proc = self.procs.get(pid) if isinstance(pid, int) else None
        if proc is not None and proc.returncode is not None:
            code = proc.returncode
        out = {k: rec.get(k) for k in ("id", "kind", "pid", "started_at", "run_id", "source", "instance_id", "pack")}
        out["args"] = rec.get("args")
        out["running"] = running
        out["exit_code"] = code
        if with_result:
            out["log_tail"] = self.log_tail(rec)
            if rec.get("kind") == "validate" and isinstance(rec.get("out"), str):
                out_dir = inside(self.store.root, rec["out"])
                out["result"] = read_json(out_dir / "validate.json")
        return out

    def log_tail(self, rec: dict[str, Any], lines: int = 80) -> str | None:
        log = rec.get("log")
        if not isinstance(log, str):
            return None
        text = read_text(inside(self.store.root, log), 5_000_000)
        if text is None:
            return None
        return "\n".join(text.splitlines()[-lines:])

    def validate_events_path(self, job_id: str) -> Path:
        rec = self._record(job_id)
        if rec is None or rec.get("kind") != "validate" or not isinstance(rec.get("out"), str):
            raise NotFound("no such validation")
        return inside(self.store.root, rec["out"], "events.jsonl")

    def job_pid(self, job_id: str) -> Any:
        rec = self._record(job_id)
        return rec.get("pid") if rec else None


class Conflict(Exception):
    pass


def _is_factory(pid: int) -> bool:
    """Guard against pid reuse: only signal a process whose command line is our CLI."""
    try:
        out = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=5, check=False
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "factory" in out or "task_factory" in out


def _terminate(pid: int) -> None:
    """SIGTERM to the CLI only: it stops its own containers and child processes, then records "stopped"."""
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError as exc:
        raise BadRequest("not allowed to stop this process") from exc
