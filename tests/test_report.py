"""pipeline_run.json telemetry rows, plus LLM-client helpers (no network)."""
from __future__ import annotations

import json

from task_factory import events, llm, report

TELEMETRY_NUMERIC = ("wall_seconds", "model_calls", "attempts", "n_input_tokens", "n_output_tokens", "n_cache_tokens")


def _calls(run, rows):
    (run / "calls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_telemetry_rows_per_task(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "backend", lambda: "api")
    run = tmp_path / "r1"
    run.mkdir()
    u = {"input_tokens": 100, "output_tokens": 10, "cache_read_input_tokens": 50, "cache_creation_input_tokens": 5}
    _calls(run, [{"cand": "c01", "kind": "gen", "stage": "spec", "cost_usd": 0.5, "cached": False, "secs": 1, "usage": u},
                 {"cand": "c01", "kind": "gen", "stage": "gold", "cost_usd": 1.0, "cached": True, "secs": 0, "usage": u},
                 {"cand": "c02", "kind": "gen", "stage": "plan_composite", "cost_usd": 0.2, "cached": False, "secs": 1, "usage": u},
                 {"cand": "c01", "kind": "eval", "stage": "haiku_k", "cost_usd": 0.01, "cached": False, "secs": 9, "usage": {}}])
    recs = [{"cand": "c01", "status": "valid", "task": "pallets__click-r1-01-x", "attempts": 2, "wall_seconds": 321.5},
            {"cand": "c02", "status": "rejected", "reason": "novelty"}]
    pr = report.build_pipeline_run(run, recs, {"seed": 1, "k": 0, "solver": "terminus-2"}, "", 400.0)
    assert pr["pipeline"].startswith("task-factory/") and len(pr["tasks"]) == 1
    row = pr["tasks"][0]
    assert row["instance_id"] == "pallets__click-r1-01-x" and row["model"] == llm.OPUS
    assert (row["model_calls"], row["attempts"], row["n_input_tokens"], row["n_output_tokens"], row["n_cache_tokens"]) == \
        (2, 2, 310, 20, 100)
    assert all(isinstance(row[k], (int, float)) and not isinstance(row[k], bool) for k in TELEMETRY_NUMERIC)
    fx = pr["factory"]
    assert fx["valid"] == 1 and fx["candidates"] == 2 and fx["usd_generation_api_equiv"] == 1.7
    assert fx["cost"]["by_kind"]["eval"]["calls"] == 1


def test_strict_schema_and_cost_estimate():
    s = llm._strict({"type": "object", "properties": {"a": {"type": "array", "items": {"type": "object", "properties": {}}}}})
    assert s["additionalProperties"] is False and s["properties"]["a"]["items"]["additionalProperties"] is False
    assert llm.estimate_cost(llm.HAIKU, {"input_tokens": 1_000_000, "output_tokens": 1_000_000}) == 0.6


def test_ask_cache_hit_is_logged_with_cand(tmp_path, monkeypatch, factory):
    from task_factory import events

    monkeypatch.setattr(llm, "_cache_path", lambda stage, key: tmp_path / f"{stage}-{key}.json")
    llm.configure(tmp_path / "run", salt="s1")
    key = llm._key(fn="ask", stage="spec", version="v1", model=llm.OPUS, system=llm.system_role(), prompt="p",
                   schema=None, inputs=None, effort="high")
    (tmp_path / f"spec-{key}.json").write_text(json.dumps({"text": "cached!", "data": None, "cost_usd": 0.3,
                                                           "usage": {"input_tokens": 7}, "turns": 1}))
    cand_ctx = events.CAND.set("c07")
    try:
        r = llm.ask("spec", "p")
    finally:
        events.CAND.reset(cand_ctx)
    assert r.cached and r.text == "cached!"
    row = json.loads((tmp_path / "run" / "calls.jsonl").read_text())
    assert row["cand"] == "c07" and row["cached"] and row["stage"] == "spec"


def test_scorecard_in_progress_counts_built_and_checked(tmp_path):
    from task_factory import report

    run = tmp_path / "r"
    log = events.EventLog(run / "events.jsonl")
    log.emit("cand_finished", "c01", status="valid")
    log.emit("cand_finished", "c02", status="rejected")
    log.emit("cand_checked", "c01", hard=False)
    text = report.scorecard(run)
    assert "2 candidate(s) built (1 valid), 1 checked" in text
