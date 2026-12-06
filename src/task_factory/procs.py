"""Child processes (docker, harbor, git) with a registry, so a stop kills them all.

Every long-running child starts in its own process group; `stop_all()` (on SIGTERM) kills the
groups and blocks new children, so worker threads fail fast instead of starting more work.
"""
from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

STOP = threading.Event()  # set on SIGTERM / abort: no new children, loops stop early
_LOCK = threading.RLock()  # re-entrant: stop_all() may run in a signal handler
_LIVE: set[subprocess.Popen] = set()


class Stopped(RuntimeError):
    """The run is stopping: no new child processes."""


def run(cmd: list[str], *, input: str | None = None, cwd: Path | str | None = None,
        env: dict[str, str] | None = None, timeout: float | None = None,
        capture: bool = True, stdout_path: Path | None = None) -> subprocess.CompletedProcess:
    """subprocess.run() replacement: argument list only (no shell), registered for stop_all().
    On timeout the whole process group is killed, then TimeoutExpired is raised.
    `stdout_path`: stream stdout+stderr into that file instead of capturing."""
    if STOP.is_set():
        raise Stopped(f"not starting {cmd[0]}: run is stopping")
    out_f = open(stdout_path, "a") if stdout_path else None
    try:
        p = subprocess.Popen(
            cmd, cwd=cwd, env=env, text=True, start_new_session=True,
            stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
            stdout=out_f or (subprocess.PIPE if capture else None),
            stderr=subprocess.STDOUT if out_f else (subprocess.PIPE if capture else None))
        with _LOCK:
            _LIVE.add(p)
        try:
            out, err = p.communicate(input=input, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(p, signal.SIGKILL)
            p.communicate()
            raise
        finally:
            with _LOCK:
                _LIVE.discard(p)
    finally:
        if out_f:
            out_f.close()
    return subprocess.CompletedProcess(cmd, p.returncode, out or "", err or "")


def _kill_group(p: subprocess.Popen, sig: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(p.pid, sig)


def stop_all(grace: float = 3.0) -> None:
    """Block new children, SIGTERM every live process group, SIGKILL what is left after `grace`.
    Safe inside a signal handler: it polls instead of waiting on a Popen another frame may hold."""
    STOP.set()
    with _LOCK:
        live = list(_LIVE)
    for p in live:
        _kill_group(p, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and any(p.poll() is None for p in live):
        time.sleep(0.1)
    for p in live:
        if p.poll() is None:
            _kill_group(p, signal.SIGKILL)
