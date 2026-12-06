"""Read-only access to the files the `factory` CLI writes (docs/ARCHITECTURE.md, contracts 2 and 3).

Every path built from a request parameter goes through `safe_id` and `inside`, so nothing outside the
repo root can be read. Missing files give `None`; the UI shows an empty state for them.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Ids are folder names written by the pipeline: letters, digits, dot, dash, underscore. No leading dot.
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,159}$")
SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,199}$")
TEXT_SUFFIXES = (".json", ".md", ".py", ".diff", ".txt", ".log", ".tsv", ".sh", ".toml", ".jsonl")
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,79}$")
DATASET = "dataset"
RUN_LOGS = "run_logs"  # dataset/run_logs/<run>/: the event logs `factory export` ships (export.RUN_LOGS)
MAX_TEXT = 2_000_000  # bytes; larger files are cut (a diff or log this big is not readable in a browser anyway)


class NotFound(Exception):
    pass


class BadRequest(Exception):
    pass


def safe_id(value: str, pattern: re.Pattern[str] = ID_RE) -> str:
    if not isinstance(value, str) or not pattern.match(value) or ".." in value:
        raise BadRequest("invalid id")
    return value


def inside(root: Path, *parts: str) -> Path:
    """Join parts under root and refuse anything that resolves outside it (symlinks included)."""
    path = root.joinpath(*parts).resolve()
    if not path.is_relative_to(root):
        raise BadRequest("path outside the repo")
    return path


def read_json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None


def read_text(path: Path, limit: int = MAX_TEXT) -> str | None:
    try:
        with path.open("rb") as fh:
            data = fh.read(limit + 1)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    except OSError:
        return None
    text = data[:limit].decode("utf-8", errors="replace")
    if len(data) > limit:
        text += "\n… (cut: file larger than 2 MB)\n"
    return text


def read_jsonl(path: Path, after: int = 0, limit: int | None = None) -> list[dict[str, Any]]:
    """Events with seq > after. Lines that are not complete JSON (a write in progress) are skipped."""
    out: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                text = raw.strip()
                if not text:
                    continue
                try:
                    row = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                seq = row.get("seq")
                if isinstance(seq, int) and seq <= after:
                    continue
                out.append(row)
                if limit is not None and len(out) >= limit:
                    break
    except (FileNotFoundError, NotADirectoryError):
        return []
    return out


def pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@dataclass
class Store:
    root: Path
    # Replaced by the job manager, which also knows about (and reaps) the children this server started.
    is_alive: Callable[[Any], bool] = pid_alive

    def __post_init__(self) -> None:
        self.root = self.root.resolve()

    # ---------- export folders (dataset/ and runs/<id>/export/) ----------

    def export_dir(self, source: str) -> Path:
        if source == DATASET:
            return inside(self.root, DATASET)
        safe_id(source)
        return inside(self.root, "runs", source, "export")

    def sources(self) -> list[dict[str, Any]]:
        out = []
        idx = read_json(self.export_dir(DATASET) / "index.json")
        if isinstance(idx, dict):
            out.append({"id": DATASET, "label": "Shipped dataset", "tasks": len(idx.get("tasks") or [])})
        for run in self.run_ids():
            idx = read_json(inside(self.root, "runs", run, "export", "index.json"))
            if isinstance(idx, dict):
                out.append({"id": run, "label": f"Run {run}", "tasks": len(idx.get("tasks") or [])})
        return out

    def shown_source(self) -> str | None:
        """The export the summary pages read: dataset/, else (before the first export) the newest run export that
        has tasks; None when there is neither."""
        for s in self.sources():
            if s["id"] == DATASET or s["tasks"] > 0:
                return s["id"]
        return None

    def index(self, source: str) -> dict[str, Any] | None:
        data = read_json(self.export_dir(source) / "index.json")
        return data if isinstance(data, dict) else None

    def task_row(self, source: str, instance_id: str) -> dict[str, Any]:
        safe_id(instance_id)
        idx = self.index(source)
        if idx is None:
            raise NotFound("no index.json")
        for row in idx.get("tasks") or []:
            if isinstance(row, dict) and row.get("instance_id") == instance_id:
                return row
        raise NotFound("task not in index.json")

    def task_detail(self, source: str, instance_id: str) -> dict[str, Any]:
        row = self.task_row(source, instance_id)
        base = self.export_dir(source)
        pkg = inside(base, "generated_tasks", instance_id)
        ev_dir = inside(base, "evidence", instance_id)
        f2p = read_json(pkg / "tests" / "fail_to_pass.json")
        p2p = read_json(pkg / "tests" / "pass_to_pass.json")
        evidence = read_json(ev_dir / "evidence.json")
        raw = evidence.get("raw_files") if isinstance(evidence, dict) else None
        if isinstance(raw, list):
            evidence_files = [f for f in raw if isinstance(f, str) and _readable(f)]
        elif ev_dir.is_dir():
            evidence_files = sorted(p.name for p in ev_dir.iterdir() if p.is_file() and p.name != "evidence.json")
        else:
            evidence_files = []
        runs = read_json(ev_dir / "harbor_runs" / "index.json")
        index = self.index(source)
        return {
            "source": source,
            "base_commit": index.get("base_commit") if isinstance(index, dict) else None,
            "row": row,
            "evidence": evidence,
            "evidence_files": evidence_files,
            "harbor_runs": [_harbor_run(r, ev_dir) for r in runs if isinstance(r, dict)] if isinstance(runs, list) else [],
            "instruction": read_text(pkg / "instruction.md"),
            "gold_diff": read_text(pkg / "solution" / "patch.diff"),
            "test_patch": read_text(pkg / "tests" / "test_patch.diff"),
            "task_toml": read_text(pkg / "task.toml"),
            "f2p": f2p if isinstance(f2p, list) else None,
            # P2P lists are long (~2,450 ids); send the count plus the tests the task itself adds (guards).
            "p2p_total": len(p2p) if isinstance(p2p, list) else None,
            "p2p_added": [t for t in p2p if isinstance(t, str) and _is_task_test(t, f2p)] if isinstance(p2p, list) else None,
            "trajectories": self.trajectories(source, instance_id),
            "package_present": pkg.is_dir(),
        }

    def evidence_file(self, source: str, instance_id: str, name: str) -> str:
        """A raw report beside evidence.json; `name` may have folders (cand/idea.json, harden/<task>@repaired/...)."""
        safe_id(instance_id)
        parts = name.split("/")
        if not all(SEGMENT_RE.match(p) and ".." not in p for p in parts) or not _readable(name):
            raise BadRequest("invalid file name")
        path = inside(self.export_dir(source), "evidence", instance_id, *parts)
        text = read_text(path)
        if text is None:
            raise NotFound("no such evidence file")
        return text

    def p2p(self, source: str, instance_id: str) -> list[str]:
        safe_id(instance_id)
        data = read_json(inside(self.export_dir(source), "generated_tasks", instance_id, "tests", "pass_to_pass.json"))
        if not isinstance(data, list):
            raise NotFound("no pass_to_pass.json")
        return [t for t in data if isinstance(t, str)]

    def trajectories(self, source: str, instance_id: str) -> list[dict[str, Any]]:
        safe_id(instance_id)
        tdir = inside(self.export_dir(source), "trajectory", instance_id)
        if not tdir.is_dir():
            return []
        out = []
        for model_dir in sorted(p for p in tdir.iterdir() if p.is_dir()):
            if not MODEL_RE.match(model_dir.name):
                continue
            for roll in sorted((p for p in model_dir.iterdir() if p.is_dir() and p.name.startswith("rollout_")), key=_rollout_key):
                result = read_json(roll / "result.json")
                reward = read_json(roll / "verifier" / "reward.json")
                details = read_json(roll / "verifier" / "grading_details.json")
                out.append({
                    "model": model_dir.name,
                    "rollout": roll.name,
                    "reward": _reward_value(reward),
                    "grading": _grading_summary(details),
                    "result": _result_summary(result),
                    "has_diff": (roll / "agent.diff").is_file(),
                })
        return out

    def trajectory_diff(self, source: str, instance_id: str, model: str, rollout: str) -> str:
        safe_id(instance_id)
        safe_id(model, MODEL_RE)
        if not re.match(r"^rollout_[0-9]{1,4}$", rollout):
            raise BadRequest("invalid rollout")
        text = read_text(inside(self.export_dir(source), "trajectory", instance_id, model, rollout, "agent.diff"))
        if text is None:
            raise NotFound("no agent.diff")
        return text

    def harbor_diff(self, source: str, instance_id: str, job: str, trial: str) -> str:
        """The agent's diff of one Harbor trial kept as evidence (evidence/<id>/harbor_runs/<job>/<trial>/)."""
        safe_id(instance_id)
        safe_id(job)
        safe_id(trial)
        base = inside(self.export_dir(source), "evidence", instance_id, "harbor_runs", job, trial)
        text = read_text(base / "verifier" / "agent.diff")
        if text is None:
            raise NotFound("no agent.diff for this trial")
        return text

    def variation(self, source: str) -> dict[str, Any] | None:
        data = read_json(self.export_dir(source) / "variation.json")
        return data if isinstance(data, dict) else None

    def dataset_evidence(self, source: str = DATASET) -> dict[str, Any]:
        """Files under <export>/evidence/_dataset/: JSON parsed, text/markdown as text."""
        d = self.export_dir(source) / "evidence" / "_dataset"
        out: dict[str, Any] = {}
        if not d.is_dir():
            return out
        for p in sorted(d.iterdir()):
            if not p.is_file() or not ID_RE.match(p.name):
                continue
            if p.suffix == ".json":
                out[p.name] = read_json(p)
            elif p.suffix in {".md", ".txt", ".log", ".tsv"}:
                out[p.name] = read_text(p, 200_000)
        return out

    def export_pipeline_run(self, source: str) -> dict[str, Any] | None:
        data = read_json(self.export_dir(source) / "pipeline_run.json")
        return data if isinstance(data, dict) else None

    # ---------- runs ----------

    def run_ids(self) -> list[str]:
        """Runs in runs/, plus the runs shipped with the dataset (dataset/run_logs/) that are not also in runs/."""
        dirs: dict[str, Path] = {}
        for base in (inside(self.root, DATASET, RUN_LOGS), inside(self.root, "runs")):  # runs/ wins a shared name
            if base.is_dir():
                dirs.update((p.name, p) for p in base.iterdir() if p.is_dir() and ID_RE.match(p.name))
        return [p.name for p in sorted(dirs.values(), key=_run_started, reverse=True)]

    def run_dir(self, run_id: str) -> Path:
        """runs/<id>, else the copy shipped with the dataset (dataset/run_logs/<id>, read-only: no process)."""
        safe_id(run_id)
        path = inside(self.root, "runs", run_id)
        if path.is_dir():
            return path
        path = inside(self.root, DATASET, RUN_LOGS, run_id)
        if path.is_dir():
            return path
        raise NotFound("no such run")

    def is_shipped(self, run_id: str) -> bool:
        """True for a run read from dataset/run_logs/ (no local folder in runs/)."""
        return self.run_dir(run_id).parent.name == RUN_LOGS

    def run_export_source(self, run_id: str) -> str:
        """The export the run's tasks are read from: its own runs/<id>/export, or dataset/ for a shipped run."""
        return DATASET if self.is_shipped(run_id) else run_id

    def run_info(self, run_id: str) -> dict[str, Any]:
        d = self.run_dir(run_id)
        shipped = d.parent.name == RUN_LOGS
        run = read_json(d / "run.json")
        run = run if isinstance(run, dict) else {}
        status = run.get("status")
        alive = not shipped and self.is_alive(run.get("pid"))
        if status == "running" and not alive:
            status = "ended"  # the process is gone but never wrote a final status (crash or kill -9)
        # a shipped run's own pipeline_run.json is renamed run_telemetry.json by the export
        pr = read_json(d / ("run_telemetry.json" if shipped else "pipeline_run.json"))
        events = d / "events.jsonl"
        return {
            "run_id": run_id,
            "status": status or "unknown",
            "alive": alive and run.get("status") == "running",
            "run": run,
            "summary": summarize_pipeline_run(pr) if isinstance(pr, dict) else None,
            "has_events": events.is_file(),
            "has_export": (self.export_dir(DATASET if shipped else run_id) / "index.json").is_file(),
            # shipped: read from dataset/run_logs/ (no local runs/ folder): replay only, tasks in dataset/
            "shipped": shipped,
            # with_dataset: `factory export` copied its log into dataset/run_logs/ (true also while runs/ has it)
            "with_dataset": shipped or inside(self.root, DATASET, RUN_LOGS, run_id).is_dir(),
            "export_source": DATASET if shipped else run_id,
            "mtime": events.stat().st_mtime if events.is_file() else d.stat().st_mtime,
        }

    def events(self, run_id: str, after: int = 0, limit: int | None = None) -> list[dict[str, Any]]:
        return read_jsonl(self.run_dir(run_id) / "events.jsonl", after, limit)

    def events_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "events.jsonl"

    # ---------- pack and content ----------

    def packs(self) -> list[str]:
        d = inside(self.root, "packs")
        if not d.is_dir():
            return []
        return sorted(p.name for p in d.iterdir() if (p / "pack.toml").is_file() and ID_RE.match(p.name))

    def pack(self, name: str) -> dict[str, Any] | None:
        safe_id(name)
        path = inside(self.root, "packs", name, "pack.toml")
        try:
            with path.open("rb") as fh:
                return tomllib.load(fh)
        except (FileNotFoundError, tomllib.TOMLDecodeError, OSError):
            return None


def _run_started(d: Path) -> tuple[float, str]:
    """Newest first by start time (run.json `started_at`, else the folder's mtime); the name breaks ties.
    Names alone mislead: UI runs are `ui-…`, CLI runs `r-…`."""
    run = read_json(d / "run.json")
    ts = run.get("started_at") if isinstance(run, dict) else None
    if isinstance(ts, str):
        from datetime import datetime

        try:
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = None
    if not isinstance(ts, (int, float)) or isinstance(ts, bool):
        try:
            ts = d.stat().st_mtime
        except OSError:
            ts = 0.0
    return float(ts), d.name


def summarize_pipeline_run(pr: dict[str, Any]) -> dict[str, Any]:
    """Headline numbers of one run. Reads the telemetry rows plus our extras under `factory`, and the prototype's flat keys."""
    f = pr.get("factory") if isinstance(pr.get("factory"), dict) else pr
    tasks = pr.get("tasks") if isinstance(pr.get("tasks"), list) else []
    cost = f.get("cost") if isinstance(f.get("cost"), dict) else {}
    by_kind = cost.get("by_kind") if isinstance(cost.get("by_kind"), dict) else {}
    gen = by_kind.get("gen") or {}
    ev = by_kind.get("eval") or {}
    valid = f.get("valid")
    no_valid = isinstance(valid, int) and not isinstance(valid, bool) and valid == 0
    gen_usd = gen.get("cost_usd_api_equiv", f.get("usd_generation_api_equiv"))
    # The engine stores the per-valid-task figure already rounded (5.825), which rounds again on display ($5.83);
    # divide the unrounded generation cost when both numbers are there ($5.82).
    per_valid = f.get("usd_per_valid_task_api_equiv")
    if _is_num(gen_usd) and isinstance(valid, int) and not isinstance(valid, bool) and valid > 0:
        per_valid = gen_usd / valid
    return {
        "candidates": f.get("candidates"),
        "valid": valid,
        "yield": f.get("yield"),
        # The pipeline counts first tries over every finished candidate (rejects too), and divides the generation
        # cost by max(valid, 1). Both mislead for a run with no valid task, so they are shown per valid task only.
        "first_pass_yield": None if no_valid else _first_pass_share(f),
        "usd_per_valid_task": None if no_valid else per_valid,
        "gen_usd": gen_usd,
        "eval_usd": ev.get("cost_usd_api_equiv"),
        "wall_secs": f.get("wall_secs"),
        "hard": _hard_count(f),
        "hard_first_check": _hard_first_check(f),
        "certified_valid": _cert_count(f, "certified_valid"),
        "certified_hard": _cert_count(f, "certified_hard"),
        "tasks": len(tasks),
    }


def _first_pass_share(f: dict[str, Any]) -> float | None:
    """Share of the run's valid tasks whose reference solution passed the checks on its first try
    (`first_pass` on each candidate record in `factory.tasks`); the run's own figure when there are no records."""
    records = [r for r in f.get("tasks") or [] if isinstance(r, dict) and r.get("status") == "valid"]
    if not records:
        return f.get("first_pass_yield")
    return round(sum(r.get("first_pass") is True for r in records) / len(records), 3)


def _hard_count(f: dict[str, Any]) -> int | None:
    """Tasks hard for Haiku: `factory.hard.hard_tasks` (a list of ids) in our format, a flat int in the prototype's."""
    hard = f.get("hard")
    listed = hard.get("hard_tasks") if isinstance(hard, dict) else f.get("hard_tasks")
    if isinstance(listed, list):
        return len(listed)
    return listed if isinstance(listed, int) and not isinstance(listed, bool) else None


def _hard_first_check(f: dict[str, Any]) -> int | None:
    """Tasks hard on their first Haiku check (`factory.hard.tasks[id].tasks.hard`, the version first built), before
    any fairness repair. `hard` above counts the final label, which a repair can remove."""
    hard = f.get("hard")
    tasks = hard.get("tasks") if isinstance(hard, dict) else None
    if not isinstance(tasks, dict) or not tasks:
        return None
    first = [t.get("tasks") for t in tasks.values() if isinstance(t, dict)]
    return sum(1 for c in first if isinstance(c, dict) and c.get("hard") is True)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _cert_count(f: dict[str, Any], key: str) -> int | None:
    """Count of tasks with `key` true in `factory.certification` (per task id); None if the run has no certification."""
    cert = f.get("certification")
    if not isinstance(cert, dict) or not cert:
        return None
    return sum(1 for c in cert.values() if isinstance(c, dict) and c.get(key) is True)


def _readable(name: str) -> bool:
    return name.endswith(TEXT_SUFFIXES)


def _harbor_run(r: dict[str, Any], ev_dir: Path) -> dict[str, Any]:
    """One Harbor trial from harbor_runs/index.json, without the long test lists, plus whether its diff is on disk."""
    keep = ("job", "trial", "agent", "model", "version_dir", "matches_shipped", "reward", "f2p", "p2p", "canary",
            "exception", "cost_usd", "episodes", "max_turns", "started_at", "finished_at")
    out = {k: r.get(k) for k in keep}
    failed = r.get("failed_tests") if isinstance(r.get("failed_tests"), dict) else {}
    out["failed_f2p"] = [t for t in failed.get("f2p") or [] if isinstance(t, str)][:200] if r.get("agent") not in ("nop",) else []
    job, trial = r.get("job"), r.get("trial")
    out["has_diff"] = bool(
        isinstance(job, str) and isinstance(trial, str) and ID_RE.match(job) and ID_RE.match(trial)
        and (ev_dir / "harbor_runs" / job / trial / "verifier" / "agent.diff").is_file()
    )
    return out


def _is_task_test(test_id: str, f2p: Any) -> bool:
    """A P2P test that lives in a test file the task added (its guard tests), not in the repo's own suite."""
    if not isinstance(f2p, list) or not f2p:
        return False
    files = {t.split("::", 1)[0] for t in f2p if isinstance(t, str)}
    file = test_id.split("::", 1)[0]
    if file in files:
        return True
    stem = {f.rsplit(".py", 1)[0] for f in files}
    return any(file.startswith(s + "_guards") for s in stem)


def _rollout_key(p: Path) -> int:
    try:
        return int(p.name.split("_", 1)[1])
    except (IndexError, ValueError):
        return 0


def _reward_value(reward: Any) -> float | None:
    if isinstance(reward, (int, float)):
        return float(reward)
    if isinstance(reward, dict):
        v = reward.get("reward")
        if isinstance(v, (int, float)):
            return float(v)
    return None


def _scalar(v: Any) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _grading_summary(details: Any) -> dict[str, Any] | None:
    """Scalars and short lists/maps from grading_details.json (long per-test lists are left out)."""
    if not isinstance(details, dict):
        return None
    keep = {}
    for k, v in details.items():
        short_list = isinstance(v, list) and len(v) <= 50 and all(isinstance(x, (str, int, float)) for x in v)
        short_map = isinstance(v, dict) and len(v) <= 20 and all(_scalar(x) for x in v.values())
        if _scalar(v) or short_list or short_map:
            keep[k] = v
    return keep


def _result_summary(result: Any) -> dict[str, Any] | None:
    if not isinstance(result, dict):
        return None
    out: dict[str, Any] = {}
    for key in ("trial_name", "task_name", "started_at", "finished_at"):
        if isinstance(result.get(key), str):
            out[key] = result[key]
    agent = result.get("agent_result") if isinstance(result.get("agent_result"), dict) else {}
    for key in ("cost_usd", "n_input_tokens", "n_output_tokens", "n_cache_tokens"):
        v = agent.get(key, result.get(key))
        if isinstance(v, (int, float)):
            out[key] = v
    info = result.get("agent_info") if isinstance(result.get("agent_info"), dict) else {}
    if isinstance(info.get("name"), str):
        out["agent"] = info["name"]
    model_info = info.get("model_info") if isinstance(info.get("model_info"), dict) else {}
    if isinstance(model_info.get("name"), str):
        out["model"] = model_info["name"]
    run = result.get("agent_execution") if isinstance(result.get("agent_execution"), dict) else {}
    secs = _span_secs(run.get("started_at"), run.get("finished_at"))
    if secs is not None:
        out["agent_secs"] = secs
    exc = result.get("exception_info")
    if isinstance(exc, dict):
        out["exception"] = str(exc.get("exception_type") or "error")
    return out


def _span_secs(start: Any, end: Any) -> float | None:
    from datetime import datetime

    if not isinstance(start, str) or not isinstance(end, str):
        return None
    try:
        a = datetime.fromisoformat(start)
        b = datetime.fromisoformat(end)
        return round((b - a).total_seconds(), 1)
    except (ValueError, TypeError):  # TypeError: one side has a time zone and the other doesn't
        return None
