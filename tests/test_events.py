"""Event log writer/reader and run.json."""
from __future__ import annotations

import json
import threading

import pytest

from task_factory import events


def test_seq_types_and_cand(tmp_path):
    log = events.EventLog(tmp_path / "events.jsonl")
    events.use(log)
    try:
        events.emit("run_started", run_id="x")
        cand_ctx = events.CAND.set("c01")
        events.stage("plan", "ok", 1.234, {"slug": "s", "title": "T", "cell": "c"})
        events.gate("novelty", "pass", "novel")
        events.CAND.reset(cand_ctx)
        events.emit("log", cand="c02", level="info", msg="m")
    finally:
        events.use(None)
    evs = events.read_events(tmp_path / "events.jsonl")
    assert [e["seq"] for e in evs] == [1, 2, 3, 4]
    assert [e["cand"] for e in evs] == [None, "c01", "c01", "c02"]
    assert evs[1] | {"ts": 0} == {"seq": 2, "ts": 0, "type": "stage", "cand": "c01", "stage": "plan",
                                   "status": "ok", "secs": 1.2, "detail": {"slug": "s", "title": "T", "cell": "c"}}
    assert all(isinstance(e["ts"], float) for e in evs)
    assert [e["seq"] for e in events.read_events(tmp_path / "events.jsonl", after=2)] == [3, 4]


def test_resume_continues_seq_and_skips_partial_line(tmp_path):
    path = tmp_path / "events.jsonl"
    events.EventLog(path).emit("log", level="info", msg="a")
    with open(path, "a") as f:
        f.write('{"seq": 99, "type": "lo')  # a writer mid-append
    assert len(events.read_events(path)) == 1
    path.write_text(path.read_text().rsplit("\n", 1)[0] + "\n")
    assert events.EventLog(path).emit("log", level="info", msg="b")["seq"] == 2


def test_parallel_writers_get_unique_seq(tmp_path):
    log = events.EventLog(tmp_path / "e.jsonl")
    threads = [threading.Thread(target=lambda: [log.emit("log", msg="x") for _ in range(50)]) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    seqs = [e["seq"] for e in events.read_events(tmp_path / "e.jsonl")]
    assert sorted(seqs) == list(range(1, 201))


def test_emit_without_log_is_a_noop():
    events.use(None)
    assert events.emit("log", msg="nothing") is None


def test_run_json_merge_and_status_check(tmp_path):
    events.write_run_json(tmp_path, run_id="r1", pid=1, status="running", started_at=1.0)
    events.write_run_json(tmp_path, status="stopped", finished_at=2.0)
    data = json.loads((tmp_path / "run.json").read_text())
    assert data == {"run_id": "r1", "pid": 1, "status": "stopped", "started_at": 1.0, "finished_at": 2.0}
    with pytest.raises(ValueError):
        events.write_run_json(tmp_path, status="weird")


def test_real_run_log_follows_the_contract():
    """tests/fixtures/smoke_run_events.jsonl: the event log of a real 1-candidate `factory run --no-solver`."""
    from collections import Counter
    from pathlib import Path

    from task_factory.events import read_events

    evs = read_events(Path(__file__).parent / "fixtures" / "smoke_run_events.jsonl")
    assert [e["seq"] for e in evs] == list(range(1, len(evs) + 1))
    assert all({"seq", "ts", "type", "cand"} <= set(e) for e in evs)
    types = {"run_started", "cand_started", "stage", "gate", "llm_call", "trial", "cand_finished", "log", "run_finished"}
    assert {e["type"] for e in evs} <= types
    assert evs[0]["type"] == "run_started" and evs[0]["cells"] == [{"cand": "c01", "cell": evs[0]["cells"][0]["cell"]}]
    assert any(e["type"] == "run_finished" and e["status"] == "ok" for e in evs)
    started = [(e["cand"], e["stage"]) for e in evs if e["type"] == "stage" and e["status"] == "started"]
    ended = [(e["cand"], e["stage"]) for e in evs if e["type"] == "stage" and e["status"] in ("ok", "failed")]
    assert Counter(started) == Counter(ended)  # stage events come in pairs
    plan_ok = [e for e in evs if e["type"] == "stage" and e["stage"] == "plan" and e["status"] == "ok"]
    assert set(plan_ok[-1]["detail"]) == {"slug", "title", "cell"}
    done = next(e for e in evs if e["type"] == "cand_finished")
    assert done["cand"] == "c01" and done["status"] == "valid" and done["slug"] == plan_ok[-1]["detail"]["slug"]
    assert all(e["cand"] == "c01" for e in evs if e["type"] == "llm_call")
