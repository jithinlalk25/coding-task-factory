"""The only place that calls Harbor: the `harbor` command, pinned to 0.25.* (official India guide).

`uv sync` installs Harbor into the project venv, so the command next to the running Python is
preferred over any other `harbor` on PATH. Output of every job goes to `<jobs>/<job>.log`.
"""
from __future__ import annotations

import importlib.metadata
import json
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from task_factory import procs

REQUIRED_SERIES = "0.25."
LINT_IGNORES = ("shared-verifier", "unknown-config-field")

# Harbor retries nothing by default (--max-retries 0), and with retries on it retries every type
# not excluded, which would give a solver extra chances on graded failures. So retry an explicit
# list: the types Harbor 0.25's error policy marks "retry" and not graded (sandbox failures) for
# every run, plus transient provider errors for solver runs (infra failures are excluded and re-run).
# Never retried: graded outcomes (timeouts, context overflow, refusals, failed tests) and
# ApiUsageLimitError (a limit, not a blip). tests/ check these lists against Harbor's policy.
INFRA_RETRIES = 2
SANDBOX_ERRORS = ["AddTestsDirError", "AgentSetupTimeoutError", "DownloadVerifierDirError",
                  "EnvironmentStartTimeoutError", "HealthcheckError", "MemoryLimitExceededError",
                  "RuntimeRequestError", "SandboxBuildFailedError", "SandboxLikelyOutOfMemoryError"]
PROVIDER_BLIPS = ["APIConnectionError", "APIError", "ApiConnectionClosedError", "ApiConnectionError",
                  "ApiError", "ApiInternalServerError", "ApiOverloadedError", "ApiRateLimitError",
                  "ApiResponseStalledError", "InternalServerError", "NetworkConnectionError",
                  "RateLimitError", "ServiceUnavailableError", "Timeout", "UnknownApiError"]


class HarborError(RuntimeError):
    """Harbor is missing or the wrong version."""


def harbor_bin() -> str:
    """The `harbor` executable: the project venv's own, else the one on PATH."""
    local = Path(sys.executable).parent / "harbor"
    if local.exists():
        return str(local)
    found = shutil.which("harbor")
    if not found:
        raise HarborError("harbor not found: run `uv sync` (it installs harbor==0.25.*)")
    return found


_VERSION: str | None = None


def version() -> str:
    global _VERSION
    if _VERSION is None:
        p = subprocess.run([harbor_bin(), "--version"], capture_output=True, text=True, timeout=120)
        _VERSION = p.stdout.strip().split()[-1] if p.stdout.strip() else "unknown"
    return _VERSION


def check_version() -> str:
    v = version()
    if not v.startswith(REQUIRED_SERIES):
        raise HarborError(f"Harbor {REQUIRED_SERIES}x required (official guide), found {v}")
    return v


def harness_versions() -> dict:
    """Harbor + LiteLLM versions: terminus-2's requests depend on both."""
    try:
        litellm = importlib.metadata.version("litellm")
    except importlib.metadata.PackageNotFoundError:
        litellm = "unknown"
    return {"harbor": version(), "litellm": litellm}


def retry_args(solver: bool) -> list[str]:
    types = SANDBOX_ERRORS + (PROVIDER_BLIPS if solver else [])
    return ["--max-retries", str(INFRA_RETRIES), *[x for t in types for x in ("--retry-include", t)]]


def _run(args: list[str], env: dict | None = None, log: Path | None = None, timeout: float | None = None) -> int:
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
    p = procs.run([harbor_bin(), *args], env=env, capture=log is None, stdout_path=log, timeout=timeout)
    return p.returncode


def lint(task: Path, log: Path | None = None) -> int:
    return _run(["lint", str(task), *[x for r in LINT_IGNORES for x in ("--ignore", r)]], log=log)


def run_job(task: Path, agent: str, k: int, jobs: Path, job_name: str, *, model: str | None = None,
            agent_kwargs: list[str] | None = None, env: dict | None = None, solver: bool = False) -> int:
    """`harbor run` for one task: k attempts, all concurrent, infra-only retries. Returns rc."""
    args = ["run", "-p", str(task), "-a", agent]
    if model:
        args += ["-m", model]
    for kv in agent_kwargs or []:
        args += ["--ak", kv]
    args += ["-k", str(k), "-n", str(k), "-o", str(jobs), "--job-name", job_name, "-q", "-y",
             *retry_args(solver=solver)]
    return _run(args, env=env, log=jobs / f"{job_name}.log")


_JOB_LOCK = threading.Lock()
_JOBS_TAKEN: set[str] = set()


def unique_job(jobs: Path, name: str) -> str:
    """A job name not used before in `jobs` (Harbor would resume/merge into an existing dir)."""
    with _JOB_LOCK:
        cand, i = name, 2
        while (jobs / cand).exists() or cand in _JOBS_TAKEN:
            cand, i = f"{name}-{i}", i + 1
        _JOBS_TAKEN.add(cand)
        return cand


def _secs(span: dict | None) -> float | None:
    if not span or not span.get("finished_at") or not span.get("started_at"):
        return None

    def ts(s: str) -> datetime:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))

    return round((ts(span["finished_at"]) - ts(span["started_at"])).total_seconds(), 1)


def trial_row(result_json: Path, d: dict | None = None) -> dict:
    """One trial of a Harbor job (its result.json, already parsed as `d` if given): reward, F2P share,
    error type, cost, agent seconds."""
    if d is None:
        d = json.loads(Path(result_json).read_text())
    g = Path(result_json).parent / "verifier" / "grading_details.json"
    det = json.loads(g.read_text()) if g.exists() else {}
    ex = d.get("exception_info")
    return {
        "trial": d.get("trial_name", Path(result_json).parent.name),
        "reward": ((d.get("verifier_result") or {}).get("rewards") or {}).get("reward"),
        "f2p": f"{det.get('f2p_passed', '?')}/{det.get('f2p_total', '?')}",
        "p2p_ok": det.get("p2p_passed") == det.get("p2p_total") if det else None,
        "tamper": bool(det.get("tamper_suspect")),
        "error": (ex or {}).get("exception_type") if ex else None,
        "cost_usd": ((d.get("agent_result") or {}).get("cost_usd")) or 0.0,
        "agent_secs": _secs(d.get("agent_execution")),
        "setup_secs": _secs(d.get("agent_setup")),
        "agent_version": (d.get("agent_info") or {}).get("version"),
        "n_input_tokens": (d.get("agent_result") or {}).get("n_input_tokens"),
        "n_output_tokens": (d.get("agent_result") or {}).get("n_output_tokens"),
    }


def trials(job_dir: Path) -> list[dict]:
    """One row per trial of a Harbor job (see trial_row)."""
    return [trial_row(r) for r in sorted(Path(job_dir).glob("*/result.json"))]


def kill_containers(prefixes: list[str]) -> int:
    """Kill running Docker containers whose name starts with one of `prefixes` (Harbor names a trial's
    containers after the trial, i.e. the first 32 characters of the task name). Returns the count."""
    if not prefixes:
        return 0
    p = subprocess.run(["docker", "ps", "--format", "{{.ID}} {{.Names}}"], capture_output=True, text=True, timeout=120)
    ids = [parts[0] for parts in (line.split() for line in p.stdout.splitlines())
           if len(parts) == 2 and any(parts[1].startswith(x) for x in prefixes)]
    if ids:
        subprocess.run(["docker", "kill", *ids], capture_output=True, text=True, timeout=120)
    return len(ids)


def error_policy() -> list[dict]:
    """Harbor's own error policy (cause, retry, grade, exception names), read in-process."""
    import harbor.models.trial.error_policy as ep  # noqa: PLC0415  heavy import, tests/doctor only

    out = []
    for v in vars(ep).values():
        if isinstance(v, dict) and v and all(hasattr(p, "retry") for p in v):
            out += [{"cause": str(p.cause), "retry": p.retry, "grade": p.grade, "names": sorted(n)}
                    for p, n in v.items()]
    return out
