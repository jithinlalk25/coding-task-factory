"""pipeline_run.json (one telemetry row per task), plus the run scorecard.

Format: {"pipeline": ..., "tasks": [one row per packaged task]} with
  instance_id, model, wall_seconds, model_calls, attempts, n_input_tokens, n_output_tokens, n_cache_tokens
Our definitions: the row counts every LLM call tagged with the task's candidate id (planning,
gates, generation, repairs, fairness referees; cached replays included at their original
usage), not the solver benchmark. wall_seconds = planning + building + gates of that candidate.
attempts = gold generate-and-check cycles. n_input_tokens = all input tokens incl. cache reads
and writes; n_cache_tokens = cache reads. The richer report sits under the `factory` key.
"""
from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path

from task_factory import __version__, config, context, difficulty, events, harbor, llm


def calls(run: Path) -> list[dict]:
    path = run / "calls.jsonl"
    return [json.loads(line) for line in (path.read_text().splitlines() if path.exists() else []) if line.strip()]


def task_row(rec: dict, rows: list[dict], model: str | None = None) -> dict:
    """One telemetry row for a valid candidate record, from its calls.jsonl rows."""
    mine = [r for r in llm.unique_calls(rows) if r.get("cand") == rec.get("cand") and r.get("kind") == "gen"]

    def tok(key: str) -> int:
        return sum(int((r.get("usage") or {}).get(key) or 0) for r in mine)

    return {"instance_id": rec["task"], "model": model or llm.generation_model(),
            "wall_seconds": rec.get("wall_seconds") or rec.get("secs") or 0,
            "model_calls": len(mine), "attempts": rec.get("attempts") or 0,
            "n_input_tokens": tok("input_tokens") + tok("cache_read_input_tokens") + tok("cache_creation_input_tokens"),
            "n_output_tokens": tok("output_tokens"), "n_cache_tokens": tok("cache_read_input_tokens"),
            "cost_usd_api_equiv": round(sum(r.get("cost_usd") or 0.0 for r in mine), 4)}


def build_pipeline_run(run: Path, records: list[dict], options: dict, aborted: str = "",
                       wall_seconds: float = 0.0) -> dict:
    f = context.get()
    rows = calls(run)
    valid = [r for r in records if r.get("status") == "valid"]
    finished = [r for r in records if r.get("status") != "aborted"]
    cost = llm.summarize(run)
    gen_cost = cost["by_kind"].get("gen", {}).get("cost_usd_api_equiv", 0.0)
    diff = difficulty.rebuild(run)
    cert_path = run / "certification.json"
    cert = json.loads(cert_path.read_text()) if cert_path.exists() else {}
    try:
        versions = harbor.harness_versions()
    except Exception:  # Harbor missing: the report is still useful
        versions = {}
    factory = {
        "run_id": run.name, "seed": options.get("seed"), "repo": f.pack.slug, "base_commit": f.pack.base_commit,
        "pack": f.pack.name, "options": options, "candidates": len(records), "valid": len(valid),
        # yield over the candidates that ran to a verdict: an aborted one was never built or judged
        "aborted_candidates": len(records) - len(finished),
        "yield": round(len(valid) / max(len(finished), 1), 3),
        # share of the valid tasks whose gold passed on its first attempt (None with no valid task)
        "first_pass_yield": round(sum(bool(r.get("first_pass")) for r in valid) / len(valid), 3) if valid else None,
        "usd_generation_api_equiv": round(gen_cost, 4),
        "usd_per_valid_task_api_equiv": round(gen_cost / len(valid), 3) if valid else None,
        "wall_secs": round(wall_seconds, 1), "aborted": aborted or None,
        "generation": {"backend": llm.backend(), "model": config.model_id(options.get("gen_model") or "") or llm.generation_model(),
                       "effort": llm.STAGE_EFFORT, "anthropic_sdk": llm.sdk_version(),
                       "system_prompt": "the pack's role line for text calls; prompts/api_agent_system.md for the "
                                        "file-editing agent"},
        "solver": {"agent": options.get("solver"), "model": config.HAIKU, "k": options.get("k"),
                   "max_turns": difficulty.T2_MAX_TURNS, **versions,
                   "deviation": f"terminus-2 runs pass --ak max_turns={difficulty.T2_MAX_TURNS}"},
        "cache": llm.cache_policy(), "cost": cost, "difficulty": diff["sections"], "hard": diff["summary"],
        "certification": {n: {k: c[k] for k in ("version", "certified_valid", "certified_hard", "failed", "missing")}
                          for n, c in cert.items()},
        "tasks": records,
    }
    return {"pipeline": f"task-factory/{__version__}",
            "tasks": [task_row(r, rows) for r in valid], "factory": factory}


def write_pipeline_run(run: Path, options: object, records: list[dict], aborted: str = "",
                       wall_seconds: float = 0.0) -> dict:
    opts = asdict(options) if is_dataclass(options) else dict(options or {})
    data = build_pipeline_run(run, records, opts, aborted, wall_seconds)
    (run / "pipeline_run.json").write_text(json.dumps(data, indent=1, default=str))
    return data


def scorecard(run: Path) -> str:
    """Human-readable summary of a finished (or running) run."""
    info = events.read_run_json(run)
    pr_path = run / "pipeline_run.json"
    lines = [f"run {run.name}: status={info.get('status', '?')} backend={info.get('backend', '?')} pack={info.get('pack', '?')}"]
    if not pr_path.exists():
        evs = events.read_events(run / "events.jsonl")
        built = [e for e in evs if e["type"] == "cand_finished"]
        checked = [e for e in evs if e["type"] == "cand_checked"]
        lines.append(f"  in progress: {len(built)} candidate(s) built ({sum(e.get('status') == 'valid' for e in built)} valid), "
                     f"{len(checked)} checked, {len(evs)} events")
        return "\n".join(lines)
    pr = json.loads(pr_path.read_text())
    fx = pr["factory"]
    cert = fx.get("certification", {})
    lines.append(f"  valid {fx['valid']}/{fx['candidates']} · certified valid {sum(c['certified_valid'] for c in cert.values())}"
                 f" · certified hard {sum(c['certified_hard'] for c in cert.values())}"
                 f" · hard (difficulty rule) {len(fx['hard']['hard_tasks'])}")
    per_valid = fx.get("usd_per_valid_task_api_equiv")
    lines.append(f"  generation ${fx['usd_generation_api_equiv']:.2f}"
                 + (f" (${per_valid:.2f}/valid task)" if per_valid is not None else "")
                 + f" · wall {fx['wall_secs'] / 60:.1f} min" + (f" · ABORTED: {fx['aborted']}" if fx.get("aborted") else ""))
    for rec in fx["tasks"]:
        line = f"  [{rec.get('cand')}] {rec.get('status'):8} {rec.get('task') or rec.get('slug') or rec.get('cell')}"
        if rec.get("status") == "valid":
            h = fx["hard"].get("tasks", {}).get(rec["task"], {})  # the final version's label (after a repair)
            d = {**h.get(h.get("final", "tasks"), {}), "hard": h.get("hard")} if h else (rec.get("difficulty") or {})
            c = cert.get(rec["task"], {})
            line += (f" F2P {rec.get('f2p')} · solver {d.get('resolved_at_k', '-')} hard={d.get('hard', '-')}"
                     f" · certified valid={c.get('certified_valid')} hard={c.get('certified_hard')}")
        else:
            line += f" ({(rec.get('reason') or '')[:120]})"
        lines.append(line)
    return "\n".join(lines)
