"""Run lifecycle without models or Docker: a run with no credentials aborts cleanly."""
from __future__ import annotations

import json

from task_factory import context, events
from task_factory.pipeline import run as runmod


def test_run_without_credentials_aborts_with_files(tmp_path, monkeypatch, factory):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    context.use(factory.pack, root=tmp_path)  # empty root: no .env
    monkeypatch.setattr(runmod, "_stop_handler", lambda *a: None)
    res = runmod.run_pipeline(runmod.RunOptions(run_id="t1", n=2, k=0))
    run = tmp_path / "runs" / "t1"
    assert res["status"] == "aborted" and "ANTHROPIC_API_KEY is not set" in res["aborted"]
    info = events.read_run_json(run)
    assert info["status"] == "aborted" and info["finished_at"] and info["backend"] == "none"
    evs = events.read_events(run / "events.jsonl")
    assert evs[0]["type"] == "run_started" and [c["cand"] for c in evs[0]["cells"]] == ["c01", "c02"]
    assert evs[-1]["type"] == "run_finished" and evs[-1]["status"] == "aborted"
    assert any(e["type"] == "gate" and e["gate"] == "backend" and e["status"] == "fail" for e in evs)
    assert not any(e["type"] == "gate" and e["gate"] == "base_health" for e in evs)
    pr = json.loads((run / "pipeline_run.json").read_text())
    assert pr["tasks"] == [] and pr["factory"]["aborted"]
    events.use(None)


def test_gold_that_breaks_the_import_fails_the_candidate_not_the_run(monkeypatch, tmp_path):
    """No test results with the gold (e.g. it breaks `import click`) right after a healthy nop run:
    the gold fails (repairable, the log goes back to the agent); the run is not aborted."""
    from task_factory import workspace as ws
    from task_factory.pipeline import build

    base = {"tests/test_a.py::t": "PASSED"}
    runs = iter([dict(base, __log__="nop ok"), {"__log__": "ImportError while loading conftest"}])
    monkeypatch.setattr(ws, "worktree", lambda name: tmp_path)
    monkeypatch.setattr(ws, "drop_worktree", lambda name: None)
    monkeypatch.setattr(ws, "apply", lambda wt, diff: None)
    monkeypatch.setattr(ws, "run_tests", lambda wt, *a, **k: next(runs))
    monkeypatch.setattr(build, "write_tests", lambda wt, path, code: [path])
    ev = build.evaluate("eval-x", "tests/test_new.py", "def test_n(): pass\n", "diff", base)
    assert ev["ok"] is False and ev["no_results"] and ev["regress"] == [] and ev["f2p"] == []
    text = build.failures_text(ev["gold_res"], ev["failing_new"] + ev["regress"])
    assert text.startswith("No test ran") and "ImportError while loading conftest" in text
