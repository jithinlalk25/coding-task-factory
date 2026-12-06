"""Harbor confirm (lint, oracle x3, nop) and solver difficulty (k trials) for one package.

Every check is appended to runs/<id>/difficulty_history.jsonl (the source of truth). rebuild()
derives the rest from it, keyed by SECTION = "<dir>:<model>:<solver>" (e.g.
"repaired:haiku:terminus-2"), so a repaired or Opus check never overwrites another.
Hard = the difficulty rule (k=3: fails >= 2 of 3 graded trials). A timeout is a graded fail
(Harbor's error policy), not infra. resolved@k is reported next to the mean reward.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path

from task_factory import config, context, events, harbor, llm, workspace as ws
from task_factory.config import TEMPLATES_DIR

MODELS = {"haiku": f"anthropic/{config.HAIKU}", "opus": f"anthropic/{config.OPUS}"}
CLAUDE_CODE_EFFORT = "medium"  # pinned for the claude-code solver (the API default for Haiku 5.5)
T2_MAX_TURNS = 150  # terminus-2 turn cap for OUR runs (logged deviation); Haiku sometimes reaches it
VERSIONS = ("tasks", "repaired")  # package folders inside a run; later = after the fairness stage

# Graded fails: the agent itself ended the trial (Harbor 0.25 error policy: agent budget exhausted,
# agent refused). Every other error is infra (excluded and retried).
GRADED_ERRORS = {"AgentTimeoutError", "ContextLengthExceededError", "ContextWindowExceededError",
                 "OutputLengthExceededError", "OutputTokenExceededError",
                 "AgentSafetyRefusalError", "ContentPolicyViolationError"}

# Concurrency caps shared by every thread: solver jobs (k containers each) + light jobs.
AGENT_SLOTS = threading.Semaphore(4)
LIGHT_SLOTS = threading.Semaphore(2)


def set_solver_slots(n: int) -> None:
    """Solver jobs allowed at once. Call before any check starts."""
    global AGENT_SLOTS
    AGENT_SLOTS = threading.Semaphore(max(1, n))


def tag(t: dict) -> str:
    """Why an attempt did not solve: solved / timeout / agent_stop / tamper / p2p_regression / f2p_partial /
    infra. Only infra is excluded from grading; a timeout counts as a fail (Harbor error policy)."""
    if t["reward"] == 1.0:
        return "solved"
    if t["error"] == "AgentTimeoutError":
        return f"timeout:{t['f2p']}"
    if t["error"] in GRADED_ERRORS:  # context/output budget or refusal: graded, like a timeout
        return f"agent_stop:{t['error']}:{t['f2p']}"
    if t["error"] or t["reward"] is None:
        return f"infra:{t['error'] or 'no_reward'}"
    if t.get("tamper"):  # the grader scored 0 for harness tampering (source scan or canary)
        return "tamper"
    if t["p2p_ok"] is False:
        return "p2p_regression"
    return f"f2p_partial:{t['f2p']}"


def judge(ts: list[dict], k: int | None = None) -> dict:
    """The difficulty rule on k trials: graded = not infra; hard = fails >= 2 of 3 (generalised: >= 2
    fails and >= 2/3 of graded trials). resolved@k and mean reward side by side."""
    tags = [tag(t) for t in ts]
    graded = [t for t, g in zip(ts, tags, strict=True) if not g.startswith("infra")]
    solved = sum(g == "solved" for g in tags)
    fails = len(graded) - solved
    rewards = [t["reward"] if t["reward"] is not None else 0.0 for t in graded]
    missing = max(0, (k or len(ts)) - len(ts))  # trials Harbor never produced count as infra
    return {"resolved_at_k": f"{solved}/{len(graded)}",
            "resolve_rate": round(solved / len(graded), 3) if graded else None,
            "mean_reward": round(sum(rewards) / len(rewards), 4) if rewards else None,
            "graded": len(graded), "fails": fails,
            "timeouts": sum(g.startswith("timeout") for g in tags),
            "infra_failures": len(ts) - len(graded) + missing,
            "hard": len(graded) >= 2 and fails >= 2 and 3 * fails >= 2 * len(graded)}


def section(dir_: str, model: str, solver: str) -> str:
    return f"{dir_}:{model}:{solver}"


def section_file(run: Path, sec: str) -> Path:
    dir_, model, solver = sec.split(":")
    return run / ("difficulty" + ("" if dir_ == "tasks" else f"_{dir_}") + ("" if model == "haiku" else f"_{model}")
                  + ("" if solver == "terminus-2" else f"_{solver}") + ".json")


def ensure_solver_image() -> str:
    """The env image + Claude Code (only for the Opus spec-only solve via claude-code)."""
    f = context.get()
    with _IMAGE_LOCK:  # parallel check threads must not build the same image twice
        if not ws.image_exists(f.pack.solver_image):
            if not ws.image_exists(f.pack.image):
                ws.build_image(f.pack.image, f.pack.environment_dir)
            ws.build_image(f.pack.solver_image, TEMPLATES_DIR / "solver", {"BASE_IMAGE": f.pack.image})
    return f.pack.solver_image


_IMAGE_LOCK = threading.Lock()


def solver_view(tdir: Path, root: Path | None = None) -> Path:
    """Copy of the task whose Dockerfile starts FROM the solver image, for OUR claude-code runs
    only. Identical /app and tests; the shipped task keeps the clean Dockerfile.
    The copy goes to `root/<task>` (default: <run>/solver_view/<task>, beside the version folders)."""
    view = (root or tdir.parent.parent / "solver_view") / tdir.name
    shutil.rmtree(view, ignore_errors=True)
    shutil.copytree(tdir, view)
    (view / "environment" / "Dockerfile").write_text(
        f"# Solver view of {tdir.name}: the task image plus Claude Code (not shipped).\nFROM {ensure_solver_image()}\n")
    return view


def solver_env(solver: str) -> dict:
    """Env for a solver run. Drops host vars Harbor would forward or that would reroute calls,
    then adds exactly one credential: terminus-2 -> ANTHROPIC_API_KEY (the standard Harbor path);
    Both solvers (terminus-2 and claude-code inside the solver image) run on ANTHROPIC_API_KEY."""
    root = context.get().paths.root
    drop = ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
            "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING")
    env = {k: v for k, v in os.environ.items() if k not in drop}
    key = config.env_value("ANTHROPIC_API_KEY", root)
    if not key:
        raise RuntimeError(f"{solver} needs ANTHROPIC_API_KEY in .env or the environment")
    env["ANTHROPIC_API_KEY"] = key
    return env


def harbor_check(tdir: Path, jobs: Path, tag_: str) -> dict:
    """Lint, oracle x3, nop x1. harbor_valid = lint clean, oracle [1,1,1], nop [0]."""
    res: dict = {"harbor_rc": {}}
    with LIGHT_SLOTS:
        res["lint_rc"] = harbor.lint(tdir, log=jobs / f"{tdir.name}-lint-{tag_}.log")
        for agent, kk in (("oracle", 3), ("nop", 1)):
            jn = harbor.unique_job(jobs, f"{tdir.name}-{agent}-{tag_}")
            res["harbor_rc"][agent] = harbor.run_job(tdir, agent, kk, jobs, jn)
            res[agent] = [t["reward"] for t in harbor.trials(jobs / jn)]
    res["harbor_valid"] = res["lint_rc"] == 0 and res["oracle"] == [1.0] * 3 and res["nop"] == [0.0]
    if any(res["harbor_rc"].values()):
        res["harbor_valid"] = False
        res["error"] = f"harbor run failed: rc={res['harbor_rc']}"
    return res


def check_task(tdir: Path, jobs: Path, k: int, tag_: str, model: str = "haiku", solver: str = "terminus-2") -> dict:
    """Harbor confirm, then (if valid and k > 0) k solver trials. One history row."""
    dir_ = tdir.parent.name
    res: dict = {"task": tdir.name, "tag": tag_, "dir": dir_, "model": model,
                 "section": section(dir_, model, solver)}
    t0 = time.time()
    events.stage("harbor", "started", detail=f"{tdir.name} [{dir_}]")
    res.update(harbor_check(tdir, jobs, tag_))
    events.stage("harbor", "ok" if res["harbor_valid"] else "failed", time.time() - t0,
                 f"{tdir.name} [{dir_}]: lint={res['lint_rc']} oracle={res['oracle']} nop={res['nop']}")
    if not (k and res["harbor_valid"]):  # no solver trials: keep this row out of the judged section
        res["section"] = section(dir_, "check", "harbor")
        return res
    llm.check_budget(f"{k} {model} solver trial(s) on {tdir.name}")  # BudgetReached: the run stops
    res.update(solve(tdir, jobs, k, tag_, model, solver))
    res["harbor_rc"]["solver"] = res.pop("solver_rc")
    return res


def solve(tdir: Path, jobs: Path, k: int, tag_: str, model: str = "haiku", solver: str = "terminus-2",
          view_root: Path | None = None) -> dict:
    """k solver trials on one package (no Harbor confirm): the standard Harbor solver setup (terminus-2 + Haiku on the
    API key, one logged turn-cap deviation) or the spec-only claude-code solve on the solver view.
    Returns {solver_job, solver_rc, trials, solver, k, error?, **judge(trials, k)}; emits stage/trial events."""
    res: dict = {}
    env = solver_env(solver)
    if solver == "terminus-2":
        # The plain harbor run command (no effort, real task image) plus ONE logged deviation: a turn cap.
        # Haiku sometimes finishes but never confirms task_complete, then idles ~1000 turns at a
        # 300K context until the timeout ($9-11 per trial). Most trials end well before the cap.
        jn = harbor.unique_job(jobs, f"{tdir.name}-t2-{model}-{tag_}")
        task_path, kwargs = tdir, [f"max_turns={T2_MAX_TURNS}"]
        meta = {"agent": "terminus-2", "effort": "API default", "max_turns": T2_MAX_TURNS,
                "deviation": f"--ak max_turns={T2_MAX_TURNS} (the plain harbor run command has no cap)",
                "infra_retries": harbor.INFRA_RETRIES, **harbor.harness_versions()}
    else:
        jn = harbor.unique_job(jobs, f"{tdir.name}-cc-{model}-{tag_}")
        task_path = solver_view(tdir, view_root)
        kwargs = ["disable_web_search=true", f"reasoning_effort={CLAUDE_CODE_EFFORT}"]
        meta = {"agent": "claude-code", "effort": CLAUDE_CODE_EFFORT, "image": context.get().pack.solver_image,
                "infra_retries": harbor.INFRA_RETRIES}
    res["solver_job"] = jn
    t1 = time.time()
    # Haiku k trials are the difficulty check ("solver"); the Opus spec-only solve gets its own stage
    # name, so its k=1 result never replaces Haiku's hard label on the run page
    stage = "solver" if model == "haiku" else f"{model}_solve"
    events.stage(stage, "started", detail=f"{tdir.name}: {solver} + {model} k={k}")
    with AGENT_SLOTS:
        res["solver_rc"] = harbor.run_job(task_path, solver, k, jobs, jn, model=MODELS[model],
                                          agent_kwargs=kwargs, env=env, solver=True)
    ts = harbor.trials(jobs / jn) if (jobs / jn).exists() else []
    if res["solver_rc"] or len(ts) < k:
        res["error"] = f"solver job rc={res['solver_rc']}, {len(ts)}/{k} trials"
    res["trials"] = [{**t, "tag": tag(t)} for t in ts]
    res["solver"] = {**meta, "model": MODELS[model],
                     "agent_version": next((t["agent_version"] for t in ts if t.get("agent_version")), None)}
    res["k"] = k
    res.update(judge(ts, k))
    for t in res["trials"]:
        events.emit("trial", task=tdir.name, agent=solver, model=MODELS[model], trial=t["trial"],
                    reward=t["reward"], f2p=t["f2p"], tag=t["tag"], cost_usd=t["cost_usd"], secs=t["agent_secs"])
    events.stage(stage, "ok" if not res.get("error") else "failed", time.time() - t1,
                 f"{tdir.name}: resolved@k={res['resolved_at_k']} mean={res['mean_reward']}"
                 + (f" hard={res['hard']}" if model == "haiku" else ""))
    return res


def record(run: Path, r: dict) -> None:
    """Solver trials count as evaluation spend in calls.jsonl (and toward the run's spending limit);
    the full row goes to history."""
    llm.add_spend(sum(t.get("cost_usd") or 0.0 for t in r.get("trials", [])))
    with llm.LOG_LOCK:
        with open(run / "calls.jsonl", "a") as f:
            for t in r.get("trials", []):
                f.write(json.dumps({"ts": time.time(), "cand": events.CAND.get(), "stage": f"{r['model']}_k",
                                    "kind": "eval", "model": MODELS[r["model"]].split("/")[-1], "cached": False,
                                    "cost_usd": t["cost_usd"], "secs": t["agent_secs"] or 0, "turns": 0,
                                    "usage": {"input_tokens": t.get("n_input_tokens") or 0,
                                              "output_tokens": t.get("n_output_tokens") or 0},
                                    "task": r["task"], "solver": (r.get("solver") or {}).get("agent")}) + "\n")
        with open(run / "difficulty_history.jsonl", "a") as f:
            f.write(json.dumps({"ts": time.time(), "cand": events.CAND.get(), **r}) + "\n")


def history(run: Path) -> list[dict]:
    hist = run / "difficulty_history.jsonl"
    return [json.loads(line) for line in (hist.read_text().splitlines() if hist.exists() else []) if line.strip()]


def _brief(r: dict) -> dict:
    return {k: v for k, v in r.items() if k != "trials"} | {"tags": [t["tag"] for t in r.get("trials", [])]}


def rebuild(run: Path) -> dict:
    """Re-derive every section file from history (last row per (section, task) wins).
    Returns {"sections": {sec: {task: brief}}, "summary": hard_summary(...)}."""
    sections: dict[str, dict] = {}
    for r in history(run):
        if r.get("trials") is not None and "oracle" in r:
            r.update(judge(r["trials"], r.get("k") or len(r["trials"])))
        sections.setdefault(r["section"], {})[r["task"]] = r
    for sec, rows in sections.items():
        section_file(run, sec).write_text(json.dumps(rows, indent=1))
    return {"sections": {sec: {n: _brief(r) for n, r in rows.items()} for sec, rows in sections.items()},
            "summary": hard_summary(sections)}


def hard_summary(sections: dict[str, dict]) -> dict:
    """Per task: the judged Haiku result on its latest version (repaired > tasks), the original
    result, and any Opus spec-only solve on that version."""
    per: dict[str, dict] = {}
    for dir_ in VERSIONS:  # later wins (repaired = after the fairness stage)
        for solver in ("claude-code", "terminus-2"):  # terminus-2 = the standard Harbor solver setup, preferred
            for name, r in sections.get(section(dir_, "haiku", solver), {}).items():
                if "resolved_at_k" not in r:
                    continue
                e = per.setdefault(name, {})
                e[dir_] = {x: r.get(x) for x in ("resolved_at_k", "mean_reward", "hard", "timeouts",
                                                 "infra_failures", "tag", "section")}
                e["final"], e["hard"] = dir_, bool(r.get("hard"))
    for name, e in per.items():
        for solver in ("terminus-2", "claude-code"):  # claude-code last: the working Opus harness
            r = sections.get(section(e["final"], "opus", solver), {}).get(name)
            if r and "resolved_at_k" in r:
                e.setdefault("opus", {})[solver] = {"resolved_at_k": r["resolved_at_k"],
                                                    "mean_reward": r.get("mean_reward"), "tag": r.get("tag")}
        e["opus_solved"] = any(o["resolved_at_k"].split("/")[0] != "0" for o in e.get("opus", {}).values())
    return {"rule": "k=3, hard = fails >= 2 of 3 graded trials; timeout = graded fail",
            "hard_tasks": sorted(n for n, e in per.items() if e["hard"]), "tasks": per}
