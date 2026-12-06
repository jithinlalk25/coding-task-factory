"""`factory benchmark`: the standard Harbor solver setup (terminus-2 + Haiku 5.5) on task folders that are already packaged.

    factory benchmark dataset/generated_tasks/<task>... [--k 3] [--model haiku|opus] [--out DIR] [--into DIR]

Per task, a byte-identical copy of the package (so Harbor's task_checksum is the shipped one) is run
through `difficulty.solve`, the code the pipeline's solver stage uses: terminus-2 + Haiku 5.5 on
ANTHROPIC_API_KEY with the logged 150-turn cap and infra-only retries (`--model haiku`), or the
spec-only claude-code + Opus solve on the solver view (`--model opus`). Judging rule: k=3, hard =
fails >= 2 of 3 graded trials (`difficulty.judge`).

Resumable: a trial counts when its result.json is finished, has the same task checksum as the
package now, and is not infra. A task with k such trials is skipped; otherwise a new Harbor job
runs only the missing number of trials. Writes, under OUT:

    events.jsonl     stage / trial / log events (Contract 2 event log)
    history.jsonl    one difficulty row per Harbor job (the pipeline's difficulty_history row shape)
    benchmark.json   summary: per task resolved_at_k, mean_reward, hard, trials, cost; versions, date
    jobs/, tasks/, solver_view/   Harbor job folders and the staged copies

With `--into EXPORT_DIR`, `export.add_benchmark` adds the rollouts and labels to that export folder.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from task_factory import difficulty, events, harbor
from task_factory.export import task_checksum

TAG = "bench"
SOLVERS = {"haiku": "terminus-2", "opus": "claude-code"}
DEFAULT_K = {"haiku": 3, "opus": 1}  # opus: the pipeline's spec-only solve is k=1
SLOTS = 4  # tasks (Harbor jobs of k trials) at once
RULE = ("k=3, hard = fails >= 2 of 3 graded trials; a timeout or other agent stop is a graded fail; "
        "infra failures are excluded and re-run")
_JUNK = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")
_LOCK = threading.Lock()


class BenchmarkError(RuntimeError):
    """Bad input (no task folder, or an --out folder holding another model/k)."""


def find_tasks(paths: Iterable[Path]) -> list[Path]:
    """Task folders in `paths` (a path may also be a folder of task folders, e.g. dataset/generated_tasks)."""
    out: list[Path] = []
    for given in paths:
        p = Path(given).resolve()
        if (p / "task.toml").is_file():
            out.append(p)
        elif p.is_dir():
            out += sorted(d for d in p.iterdir() if (d / "task.toml").is_file())
        else:
            raise BenchmarkError(f"not a task folder: {given}")
    if not out:
        raise BenchmarkError("no task folder (a folder with task.toml) in the given paths")
    names = [p.name for p in out]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise BenchmarkError(f"two task folders with the same name: {', '.join(dup)}")
    return out


def instance_id(task_dir: Path) -> str:
    """The package's [metadata] instance_id (else the folder name)."""
    import tomllib

    try:
        meta = tomllib.loads((task_dir / "task.toml").read_text()).get("metadata", {})
    except (OSError, tomllib.TOMLDecodeError):
        meta = {}
    return meta.get("instance_id") or task_dir.name


def stage_copy(src: Path, out: Path) -> Path:
    """A fresh byte-identical copy of the package under OUT/tasks/ (Harbor never touches the original)."""
    dst = out / "tasks" / src.name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=_JUNK)
    return dst


def job_prefix(task: str, model: str) -> str:
    """The Harbor job name `difficulty.solve` gives this task's benchmark jobs (before unique_job's -N)."""
    return f"{task}-{'t2' if SOLVERS[model] == 'terminus-2' else 'cc'}-{model}-{TAG}"


def collected_trials(jobs: Path, task: str, model: str, checksum: str) -> list[dict]:
    """Every finished trial of this task's benchmark jobs in `jobs` that ran on `checksum`."""
    pat = re.compile(rf"^{re.escape(job_prefix(task, model))}(-\d+)?$")
    out = []
    for job in sorted(jobs.iterdir()) if jobs.is_dir() else []:
        if not (job.is_dir() and pat.match(job.name)):
            continue
        for res in sorted(job.glob("*/result.json")):
            try:
                d = json.loads(res.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            if not d.get("finished_at") or d.get("task_checksum") != checksum:
                continue
            row = harbor.trial_row(res, d)
            row.update(tag=difficulty.tag(row), job=job.name, dir=f"{job.name}/{res.parent.name}",
                       task_checksum=d.get("task_checksum"), started_at=d.get("started_at"),
                       finished_at=d.get("finished_at"))
            out.append(row)
    return out


def summarize(trials: list[dict], k: int) -> dict:
    """Judge the first k graded trials (by start time); infra trials are counted, never judged."""
    graded = sorted((t for t in trials if not t["tag"].startswith("infra")), key=lambda t: (t["started_at"] or "", t["trial"]))
    used = graded[:k]
    infra = [t for t in trials if t["tag"].startswith("infra")]
    j = difficulty.judge(used + infra, k)
    used_ids = {t["dir"] for t in used}
    return {
        **j, "complete": len(used) == k,
        "cost_usd": round(sum(t["cost_usd"] or 0.0 for t in trials), 4),
        "date": max((t["finished_at"] for t in used if t["finished_at"]), default=None),
        "jobs": sorted({t["job"] for t in trials}),
        "trials": [{"trial": t["trial"], "job": t["job"], "dir": t["dir"], "used": t["dir"] in used_ids,
                    "reward": t["reward"], "f2p": t["f2p"], "p2p_ok": t["p2p_ok"], "tag": t["tag"], "error": t["error"],
                    "cost_usd": t["cost_usd"], "secs": t["agent_secs"], "n_input_tokens": t["n_input_tokens"],
                    "n_output_tokens": t["n_output_tokens"], "task_checksum": t["task_checksum"],
                    "started_at": t["started_at"], "finished_at": t["finished_at"]}
                   for t in sorted(trials, key=lambda t: (t["started_at"] or "", t["trial"]))],
    }


def bench_task(src: Path, out: Path, k: int, model: str) -> dict:
    """Run the missing trials of one task (none if k are complete); returns its benchmark.json entry."""
    solver = SOLVERS[model]
    jobs = out / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    source_sum = task_checksum(src)
    staged = stage_copy(src, out)
    run_path = difficulty.solver_view(staged, out / "solver_view") if solver == "claude-code" else staged
    run_sum = task_checksum(run_path)
    have = collected_trials(jobs, src.name, model, run_sum)
    missing = k - sum(not t["tag"].startswith("infra") for t in have)
    new_cost = 0.0
    if missing > 0:
        r = difficulty.solve(staged, jobs, missing, TAG, model, solver, view_root=out / "solver_view")
        new_cost = sum(t.get("cost_usd") or 0.0 for t in r.get("trials", []))
        row = {"ts": time.time(), "task": src.name, "tag": TAG, "dir": "shipped", "model": model,
               "section": difficulty.section("shipped", model, solver), "task_checksum": run_sum, **r}
        with _LOCK, open(out / "history.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")
        have = collected_trials(jobs, src.name, model, run_sum)
    return {"task": src.name, "instance_id": instance_id(src), "source": _rel(src),
            "source_checksum": source_sum, "task_checksum": run_sum,
            "ran_on": "shipped bytes" if run_sum == source_sum else "solver view (task image + Claude Code)",
            "model": difficulty.MODELS[model], "agent": solver, "k": k,
            "judged": model == "haiku" and k == 3, "ran_now": max(missing, 0), "spent_now_usd": round(new_cost, 4),
            **summarize(have, k)}


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(p)


def _header(model: str, k: int) -> dict:
    versions = harbor.harness_versions()
    head: dict[str, Any] = {"agent": SOLVERS[model], "model": difficulty.MODELS[model], "k": k, "tag": TAG, "rule": RULE,
                            "infra_retries": harbor.INFRA_RETRIES, **versions}
    if SOLVERS[model] == "terminus-2":
        head.update(max_turns=difficulty.T2_MAX_TURNS, effort="API default",
                    deviation=f"--ak max_turns={difficulty.T2_MAX_TURNS} (the plain harbor run command has no cap)")
    else:
        head.update(effort=difficulty.CLAUDE_CODE_EFFORT, note="spec-only solve on the solver view (task image + "
                    "Claude Code); its checksum differs from the package, so these rollouts are never trajectory rollouts")
    return head


def write_summary(out: Path, head: dict, entries: dict[str, dict], spent_now: float) -> dict:
    """OUT/benchmark.json: the header, every task benchmarked into OUT so far, totals."""
    tasks = [entries[n] for n in sorted(entries)]
    data = {"generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), **head,
            "total_cost_usd": round(sum(t["cost_usd"] for t in tasks), 4),
            "spent_last_invocation_usd": round(spent_now, 4),
            "counts": {"tasks": len(tasks), "complete": sum(t["complete"] for t in tasks),
                       "hard": sum(bool(t["hard"]) for t in tasks if t["complete"])},
            "tasks": tasks}
    tmp = out / "benchmark.json.tmp"
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    tmp.replace(out / "benchmark.json")
    return data


def run_benchmark(paths: Iterable[Path], out: Path, *, k: int | None = None, model: str = "haiku") -> dict:
    """Benchmark every task folder in `paths` into `out`; returns the benchmark.json content."""
    if model not in SOLVERS:
        raise BenchmarkError(f"unknown model {model!r} (haiku or opus)")
    k = DEFAULT_K[model] if k is None else k
    if k < 1:
        raise BenchmarkError("--k must be at least 1")
    tasks = find_tasks(paths)
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    prev = json.loads((out / "benchmark.json").read_text()) if (out / "benchmark.json").is_file() else {}
    if prev and (prev.get("model") != difficulty.MODELS[model] or prev.get("k") != k):
        raise BenchmarkError(f"{out} holds a benchmark of {prev.get('model')} k={prev.get('k')}; use another --out")
    harbor.check_version()
    difficulty.solver_env(SOLVERS[model])  # fail fast when the key is missing
    difficulty.set_solver_slots(SLOTS)
    head = _header(model, k)
    entries = {t["task"]: t for t in prev.get("tasks") or []}
    events.use(events.EventLog(out / "events.jsonl"))
    events.say(f"benchmark: {len(tasks)} task(s), {head['agent']} + {head['model']}, k={k}, slots={SLOTS} -> {out}")
    spent = 0.0
    done = 0
    try:
        with ThreadPoolExecutor(max_workers=SLOTS, thread_name_prefix="bench") as ex:
            futs = {ex.submit(bench_task, t, out, k, model): t for t in tasks}
            for fut in as_completed(futs):
                t = futs[fut]
                done += 1
                try:
                    e = fut.result()
                except Exception as err:  # keep the batch going; the task is retried on the next run
                    events.say(f"[{done}/{len(tasks)}] {t.name}: ERROR {type(err).__name__}: {err}", "error")
                    continue
                with _LOCK:
                    entries[e["task"]] = e
                    spent += e["spent_now_usd"]
                    write_summary(out, head, entries, spent)
                state = "reused" if not e["ran_now"] else f"ran {e['ran_now']}"
                events.say(f"[{done}/{len(tasks)}] {e['task']}: {e['resolved_at_k']} solved, mean {e['mean_reward']}, "
                           f"hard={e['hard']}{'' if e['complete'] else ' (INCOMPLETE)'} ({state}) · task ${e['cost_usd']:.2f}"
                           f" · spent this run ${spent:.2f}")
    finally:
        data = write_summary(out, head, entries, spent)
        events.use(None)
    return data
