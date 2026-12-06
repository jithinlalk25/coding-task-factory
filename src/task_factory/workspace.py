"""Repo checkout, git worktrees, and test runs inside the task's Docker image.

Fast gates run here (seconds), not through Harbor. A worktree is bind-mounted read-only over
/app, where the env image already has the package installed editable, and results are parsed
with the same parser the Harbor verifier ships, so test ids match fail_to_pass.json exactly.
Every container is labelled with the run's namespace, so a stopped run can kill its own.
"""
from __future__ import annotations

import fcntl
import os
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from collections import Counter
from pathlib import Path

from task_factory import context, procs

LABEL = "task-factory.run"
_namespace = f"p{os.getpid()}"  # worktree + container namespace (the run id during a run)


class RunAbort(RuntimeError):
    """Infrastructure is broken (Docker, base checkout, API account limit): stop the whole run,
    don't reject candidates one by one on bad evidence."""


def set_namespace(name: str) -> None:
    """Prefix for worktree names and the container label: parallel runs never collide."""
    global _namespace
    _namespace = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in name)


def namespace() -> str:
    return _namespace


class _WtLock:
    """git worktree add/remove/prune share lock files in the main repo: serialise them across
    threads (in-process lock) AND processes (flock), since two runs can share one checkout."""

    def __init__(self) -> None:
        self._t = threading.Lock()
        self._f = None

    def __enter__(self) -> _WtLock:
        self._t.acquire()
        root = context.get().paths.worktrees
        root.mkdir(parents=True, exist_ok=True)
        self._f = open(root / ".wt.lock", "w")
        fcntl.flock(self._f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc: object) -> None:
        fcntl.flock(self._f, fcntl.LOCK_UN)
        self._f.close()
        self._t.release()


_WT_LOCK = _WtLock()


def git(*args: str, cwd: Path | None = None, input: str | None = None, check: bool = True) -> str:
    """Run git in `cwd` (default: the base checkout). Raises RuntimeError on failure."""
    cwd = cwd or context.get().paths.repo
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, input=input)
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout


# ---------------------------------------------------------------- checkout + worktrees
def ensure_checkout() -> Path:
    """Clone the pack's repo into .factory/repo at the base commit (no-op if already there)."""
    f = context.get()
    repo, commit = f.paths.repo, f.pack.base_commit
    if (repo / ".git").exists():
        if git("rev-parse", "HEAD", cwd=repo).strip() != commit:
            git("checkout", "-q", "--detach", commit, cwd=repo)
        return repo
    repo.parent.mkdir(parents=True, exist_ok=True)
    procs.run(["git", "init", "-q", str(repo)]).check_returncode()
    git("remote", "add", "origin", f.pack.url, cwd=repo)
    p = procs.run(["git", "-C", str(repo), "fetch", "-q", "--depth", "1", "origin", commit], timeout=600)
    if p.returncode:
        raise RuntimeError(f"fetching {f.pack.url}@{commit} failed: {p.stderr.strip()}")
    git("checkout", "-q", "--detach", "FETCH_HEAD", cwd=repo)
    return repo


def worktree(name: str, commit: str | None = None) -> Path:
    """Fresh detached worktree at `commit` (default: the base commit), recreated if it exists."""
    f = context.get()
    full = f"{_namespace}-{name}"
    path = f.paths.worktrees / full
    drop_worktree(name)
    with _WT_LOCK:
        git("worktree", "add", "-q", "--detach", str(path), commit or f.pack.base_commit)
    return path


def drop_worktree(name: str) -> None:
    path = context.get().paths.worktrees / f"{_namespace}-{name}"
    with _WT_LOCK:
        if path.exists():
            git("worktree", "remove", "--force", str(path), check=False)
            shutil.rmtree(path, ignore_errors=True)
        git("worktree", "prune")


def apply(wt: Path, diff: str) -> None:
    if diff.strip():
        git("apply", "--whitespace=nowarn", "-", cwd=wt, input=diff)


def apply_ok(wt: Path, diff: str, reverse: bool = False) -> bool:
    """git apply (optionally reversed); False instead of raising when it does not apply."""
    p = subprocess.run(["git", "-C", str(wt), "apply", "--whitespace=nowarn", *(["-R"] if reverse else []), "-"],
                       input=diff, capture_output=True, text=True)
    return p.returncode == 0


def reset(wt: Path) -> None:
    """Back to HEAD: drop edits and untracked files."""
    git("checkout", "-q", "--", ".", cwd=wt)
    git("clean", "-qfd", cwd=wt)


def worktree_diff(wt: Path) -> str:
    """Diff of the worktree vs HEAD, new files included (intent-to-add, then reset)."""
    git("add", "-A", "-N", cwd=wt)
    d = git("diff", "--binary", "HEAD", cwd=wt)
    git("reset", "-q", cwd=wt)
    return d


def src_only(diff: str) -> str:
    """Keep only the file sections of a git diff that touch the pack's source dir."""
    src = context.get().pack.source_dir
    parts = re.split(r"(?m)^(?=diff --git )", diff)
    return "".join(p for p in parts if p.startswith(f"diff --git a/{src}/"))


# ---------------------------------------------------------------- docker
def docker_run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    """`docker run --rm` with a known name and the run label, so a timeout or a stop kills the
    container too (killing only the docker client left a hung test burning a CPU core)."""
    name = f"tf-{_namespace}-{uuid.uuid4().hex[:12]}"
    try:
        return procs.run(["docker", "run", "--rm", "--name", name, "--label", f"{LABEL}={_namespace}", *args],
                         timeout=timeout)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True, text=True, timeout=60)
        raise


def kill_containers(ns: str | None = None) -> int:
    """Kill every running container labelled with this run's namespace. Returns how many."""
    ids = subprocess.run(["docker", "ps", "-q", "--filter", f"label={LABEL}={ns or _namespace}"],
                         capture_output=True, text=True).stdout.split()
    if ids:
        subprocess.run(["docker", "kill", *ids], capture_output=True, text=True, timeout=120)
    return len(ids)


def image_exists(image: str) -> bool:
    return subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0


def require_setup() -> None:
    """RunAbort with the remedy when `factory setup` has not prepared this machine."""
    f = context.get()
    if not (f.paths.repo / ".git").exists() or not image_exists(f.pack.image):
        raise RunAbort("the repo checkout or the task image is missing: run `factory setup` first")


def build_image(image: str, context_dir: Path, build_args: dict[str, str] | None = None,
                log: Path | None = None) -> None:
    """docker build (output streamed to `log`). Raises RuntimeError on failure."""
    args = [x for k, v in (build_args or {}).items() for x in ("--build-arg", f"{k}={v}")]
    p = procs.run(["docker", "build", "-t", image, *args, str(context_dir)], timeout=3600,
                  capture=log is None, stdout_path=log)
    if p.returncode:
        raise RuntimeError(f"docker build {image} failed (rc={p.returncode})"
                           + (f": see {log}" if log else f": {(p.stderr or p.stdout)[-1500:]}"))


def run_tests(wt: Path, files: list[str] | None = None, timeout: int = 900,
              on_timeout: str = "raise") -> dict:
    """Tests in the env image with `wt` mounted at /app. Returns {test id: STATUS} plus the raw
    log under '__log__'. `files` defaults to the pack's test dir. on_timeout="mark": a hung run
    returns {"__timeout__": ..., "__log__": ...} instead of raising (a hang = a caught mutant)."""
    f = context.get()
    files = [x for x in (files or [f.pack.test_dir]) if (wt / x).exists()]
    cmd = f.lang.test_command(files)
    try:
        p = docker_run(["--network", "none", "-v", f"{wt.resolve()}:/app:ro", f.pack.image, "bash", "-c", cmd],
                       timeout)
    except subprocess.TimeoutExpired:
        if on_timeout != "mark":
            raise
        return {"__timeout__": f"tests timed out after {timeout}s", "__log__": f"timeout after {timeout}s"}
    results: dict = f.lang.parse_output(p.stdout, p.stderr)
    results["__log__"] = p.stdout[-20000:] + "\n--- stderr ---\n" + p.stderr[-5000:]
    return results


def scratch_dir() -> Path:
    """Temp space for anything bind-mounted into a container. It lives under the local-state root,
    not the system /tmp: when the factory itself runs in a container, the Docker daemon resolves
    mount paths on the host, and only the repo (mounted at the same path) is visible there."""
    d = context.get().paths.factory / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def daemon_sees(path: Path, image: str) -> bool:
    """True if the Docker daemon can bind-mount `path` and read a fresh marker file in it."""
    marker = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(dir=path) as d:
        (Path(d) / "marker").write_text(marker)
        p = docker_run(["--network", "none", "-v", f"{Path(d).resolve()}:/m:ro", image, "cat", "/m/marker"], 120)
    return p.returncode == 0 and p.stdout.strip() == marker


def run_script(wt: Path, script: str, timeout: int = 600) -> tuple[str, str]:
    """Run a probe script in the env image against `wt` (mounted read-only at /app)."""
    f = context.get()
    with tempfile.TemporaryDirectory(dir=scratch_dir()) as d:
        (Path(d) / "probe.py").write_text(script)
        p = docker_run(["--network", "none", "-w", "/tmp", "-v", f"{wt.resolve()}:/app:ro",
                        "-v", f"{d}:/probe:ro", f.pack.image, *f.lang.probe_command("/probe/probe.py")], timeout)
    return p.stdout, p.stderr


def statuses(results: dict) -> dict:
    return {k: v for k, v in results.items() if not k.startswith("__")}


def base_health() -> dict:
    """Run the base suite once; abort unless it is green. (A silent failure here used to drop
    every regression test: no base passes -> nothing can regress.)"""
    minimum = context.get().pack.base_min_passed
    name = f"base-{os.getpid()}"
    wt = worktree(name)
    try:
        res = statuses(run_tests(wt))
    finally:
        drop_worktree(name)
    counts = Counter(res.values())
    bad = counts.get("FAILED", 0) + counts.get("ERROR", 0)
    if counts.get("PASSED", 0) < minimum or bad:
        raise RunAbort(f"base health failed: {dict(counts)} (need >= {minimum} passed, 0 failed/error)")
    return res
