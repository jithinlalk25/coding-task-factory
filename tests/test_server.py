"""API tests for the web UI server on a tiny synthetic dataset and run folder (no Docker, no LLM)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from task_factory.server.app import create_app

IID = "pallets__click-r001-01-demo-feature"


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    ds = tmp_path / "dataset"
    row = {
        "instance_id": IID, "title": "Demo feature", "summary": "A demo.", "cell": "value_help_completion",
        "run": "r001", "version": "tasks", "certified_valid": True, "certified_hard": False, "f2p": 2, "p2p": 3,
        "gold": {"files": 1, "hunks": 2, "added": 10, "removed": 1, "file_names": ["core.py"]},
        "haiku": {"k": 3, "resolved_at_k": "3/3", "mean_reward": 1.0, "hard": False}, "opus": None,
        "mutation": {"hunks_killed": "2/2", "kill_rate": 0.9}, "novelty": "novel", "spec_words": 100,
        "cost": {"generation_usd_api_equiv": 4.0, "solver_usd": 0.1}, "wall_seconds": 300,
    }
    _write(ds / "index.json", {"generated_at": "2026-11-25T00:00:00Z", "repo": "pallets/click", "base_commit": "abc",
                               "source_runs": ["r001"], "counts": {"tasks": 1, "certified_valid": 1, "certified_hard": 0},
                               "tasks": [row],
                               "funnel": {"total": {"candidates": 3, "rejected": {"total": 1, "by_gate": {"mutation": 1}},
                                                    "valid": 2, "certified_valid": 1, "hard": 0, "certified_hard": 0},
                                          "per_run": {"r001": {"candidates": 3, "valid": 2}}}})
    _write(ds / "pipeline_run.json", {"pipeline": {}, "tasks": [], "factory": {"runs": {
        "r001": {"valid": 2, "usd_per_valid_task_api_equiv": 5.0, "wall_secs": 100},
        "r002": {"valid": 2, "usd_per_valid_task_api_equiv": 3.0, "wall_secs": 100}}}})
    pkg = ds / "generated_tasks" / IID
    _write(pkg / "instruction.md", "# Demo\n\nDo the thing.\n")
    _write(pkg / "task.toml", "[metadata]\nname = 'demo'\n")
    _write(pkg / "solution" / "patch.diff", "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n")
    _write(pkg / "tests" / "test_patch.diff", "+def test_x(): pass\n")
    _write(pkg / "tests" / "fail_to_pass.json", ["tests/test_demo.py::test_a", "tests/test_demo.py::test_b"])
    _write(pkg / "tests" / "pass_to_pass.json",
           ["tests/test_basic.py::test_one", "tests/test_demo_guards.py::test_guard_x", "tests/test_demo.py::test_c"])
    _write(ds / "evidence" / IID / "evidence.json", {"instance_id": IID, "checks": {"valid": {"status": "pass"}},
                                                     "provenance": {"first_pass": True},
                                                     "difficulty": [
                                                         {"model": "anthropic/claude-haiku-5-5",
                                                          "trials": [{"cost_usd": 0.1}, {"cost_usd": 0.3}]},
                                                         {"model": "anthropic/claude-haiku-5-5", "carried_from": "tasks",
                                                          "trials": [{"cost_usd": 0.1}]},
                                                         {"model": "claude-opus-5-5", "trials": [{"cost_usd": 2.0}]}],
                                                     "raw_files": ["mutation.json", "cand/idea.json", "x.gz"]})
    _write(ds / "evidence" / IID / "cand" / "idea.json", {"slug": "demo"})
    trial = ds / "evidence" / IID / "harbor_runs" / "job-1" / "trial-1"
    _write(trial / "verifier" / "agent.diff", "+haiku change\n")
    _write(ds / "evidence" / IID / "harbor_runs" / "index.json",
           [{"job": "job-1", "trial": "trial-1", "agent": "terminus-2", "reward": 0.5,
             "failed_tests": {"f2p": ["tests/test_demo.py::test_b"], "p2p": []}}])
    _write(ds / "evidence" / IID / "mutation.json", {"ok": True})
    roll = ds / "trajectory" / IID / "claude-haiku-5-5" / "rollout_1"
    _write(roll / "result.json", {"trial_name": "t1", "agent_result": {"cost_usd": 0.05},
                                  "agent_execution": {"started_at": "2026-11-24T16:11:38Z",
                                                      "finished_at": "2026-11-24T16:21:38Z"}})
    _write(roll / "verifier" / "reward.json", {"reward": 1.0})
    _write(roll / "verifier" / "grading_details.json", {"f2p_passed": 2, "f2p_total": 2})
    _write(roll / "agent.diff", "+solver change\n")
    _write(ds / "variation.json", {"cells": [], "tasks": [], "clusters": []})
    _write(ds / "evidence" / "_dataset" / "cheat_probe.json", {"blocked": 8, "total": 8})

    run = tmp_path / "runs" / "r001"
    events = [
        {"seq": 1, "ts": 1.0, "type": "run_started", "cand": None, "run_id": "r001"},
        {"seq": 2, "ts": 2.0, "type": "cand_started", "cand": "c01", "index": 1, "cell": "a"},
        {"seq": 3, "ts": 3.0, "type": "gate", "cand": "c01", "gate": "mutation", "status": "fail", "detail": "1 hunk"},
        {"seq": 4, "ts": 4.0, "type": "cand_finished", "cand": "c01", "status": "rejected", "reason": "mutation"},
        {"seq": 5, "ts": 5.0, "type": "cand_started", "cand": "c02", "index": 2, "cell": "b"},
        {"seq": 6, "ts": 6.0, "type": "cand_finished", "cand": "c02", "status": "valid"},
        {"seq": 7, "ts": 7.0, "type": "run_finished", "cand": None, "status": "ok", "summary": {}},
    ]
    _write(run / "events.jsonl", "\n".join(json.dumps(e) for e in events) + "\n{partial")
    _write(run / "run.json", {"run_id": "r001", "pid": 999999, "status": "ok"})

    _write(tmp_path / "packs" / "click" / "pack.toml",
           'name = "click"\n[repo]\nslug = "pallets/click"\n[[cells]]\nname = "value_help_completion"\n'
           'description = "Values, help and completion"\nfiles = ["core.py", "shell_completion.py"]\n')
    _write(tmp_path / ".env", "ANTHROPIC_API_KEY=fake-key-42\n")
    (tmp_path / "secret.txt").write_text("top secret", encoding="utf-8")
    return tmp_path


@pytest.fixture()
def client(root: Path) -> TestClient:
    return TestClient(create_app(root, allowed_hosts={"testserver"}))


def test_overview_counts_and_keys_never_leak(client: TestClient) -> None:
    r = client.get("/api/overview")
    assert r.status_code == 200
    body = r.json()
    assert body["dataset"]["counts"]["tasks"] == 1
    assert body["dataset"]["usd_per_valid_task"] == 4.0  # (5*2 + 3*2) / 4, weighted over runs
    assert (body["dataset"]["haiku_attempts"], body["dataset"]["haiku_usd_total"]) == (2, 0.4)
    funnel = body["dataset"]["funnel"]
    assert [s["count"] for s in funnel["steps"]] == [3, 2, 1, 0, 0]
    assert funnel["rejected"] == [{"gate": "mutation", "count": 1}]
    assert body["keys"] == {"ANTHROPIC_API_KEY": "set"}
    assert "fake-key-42" not in r.text
    assert body["runs"]["count"] == 1


def test_tasks_list_and_detail(client: TestClient) -> None:
    assert client.get("/api/tasks").json()["tasks"][0]["instance_id"] == IID
    d = client.get(f"/api/tasks/dataset/{IID}").json()
    assert d["instruction"].startswith("# Demo")
    assert d["f2p"] == ["tests/test_demo.py::test_a", "tests/test_demo.py::test_b"]
    assert d["p2p_total"] == 3
    assert d["p2p_added"] == ["tests/test_demo_guards.py::test_guard_x", "tests/test_demo.py::test_c"]
    assert d["evidence_files"] == ["mutation.json", "cand/idea.json"]
    assert client.get(f"/api/tasks/dataset/{IID}/evidence/cand/idea.json").json() == {"slug": "demo"}
    run = d["harbor_runs"][0]
    assert run["has_diff"] and run["failed_f2p"] == ["tests/test_demo.py::test_b"]
    assert client.get(f"/api/tasks/dataset/{IID}/harbor/job-1/trial-1/diff").text == "+haiku change\n"
    t = d["trajectories"][0]
    assert (t["model"], t["rollout"], t["reward"], t["has_diff"]) == ("claude-haiku-5-5", "rollout_1", 1.0, True)
    assert t["result"]["agent_secs"] == 600.0
    diff = client.get(f"/api/tasks/dataset/{IID}/trajectory/claude-haiku-5-5/rollout_1/diff")
    assert diff.text == "+solver change\n"
    assert client.get(f"/api/tasks/dataset/{IID}/evidence/mutation.json").status_code == 200


def test_missing_things_are_404(client: TestClient) -> None:
    assert client.get("/api/tasks/dataset/pallets__nope").status_code == 404
    assert client.get("/api/tasks?source=r001").status_code == 404  # the run has no export yet
    assert client.get("/api/runs/r999").status_code == 404
    assert client.get("/api/packs/zod").status_code == 404
    assert client.get("/api/nothing").status_code == 404


@pytest.mark.parametrize("url", [
    "/api/tasks/dataset/..%2F..%2Fsecret.txt",
    "/api/tasks/dataset/../../secret.txt",
    f"/api/tasks/dataset/{IID}/evidence/..%2F..%2F..%2Fsecret.txt",
    f"/api/tasks/dataset/{IID}/evidence/.env",
    f"/api/tasks/dataset/{IID}/evidence/cand/..%2F..%2F..%2Fsecret.txt",
    f"/api/tasks/dataset/{IID}/evidence/cand/../../../../secret.txt",
    f"/api/tasks/dataset/{IID}/harbor/..%2F..%2F/trial-1/diff",
    f"/api/tasks/dataset/{IID}/harbor/job-1/..%2F..%2Fsecret.txt/diff",
    f"/api/tasks/dataset/{IID}/trajectory/..%2F..%2F/rollout_1/diff",
    f"/api/tasks/dataset/{IID}/trajectory/claude-haiku-5-5/..%2Frollout_1/diff",
    "/api/tasks?source=..%2Fsecret.txt",
    "/api/tasks?source=../..",
    "/api/runs/..%2F..%2Fsecret.txt",
    "/api/runs/.hidden/events",
    "/api/packs/..%2F..",
    "/api/variation?source=%2Fetc",
    "/..%2Fsecret.txt",
    "/assets/..%2F..%2F..%2Fsecret.txt",
])
def test_path_traversal_is_refused(client: TestClient, url: str) -> None:
    r = client.get(url)
    assert r.status_code in (400, 404, 422)
    assert "top secret" not in r.text
    assert "fake-key-42" not in r.text


def test_run_events_after_and_funnel(client: TestClient) -> None:
    body = client.get("/api/runs/r001/events?after=3").json()
    assert [e["seq"] for e in body["events"]] == [4, 5, 6, 7]  # the partial last line is skipped
    assert body["last_seq"] == 7
    run = client.get("/api/runs/r001").json()
    assert run["status"] == "ok" and run["alive"] is False
    steps = {s["key"]: s["count"] for s in run["funnel"]["steps"]}
    assert steps["candidates"] == 2 and steps["valid"] == 1
    assert run["funnel"]["rejected"] == [{"gate": "mutation", "count": 1}]


def test_sse_stream_replays_and_ends(client: TestClient) -> None:
    with client.stream("GET", "/api/runs/r001/stream?after=5") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        text = "".join(r.iter_text())
    assert '"seq":6' in text and '"seq":7' in text and "event: end" in text
    assert '"seq":5' not in text


def test_pack_cells(client: TestClient) -> None:
    p = client.get("/api/packs/click").json()
    assert p["cells"] == [{"name": "value_help_completion", "description": "Values, help and completion",
                           "files": ["core.py", "shell_completion.py"]}]


def test_writes_need_json_same_origin_and_localhost(client: TestClient) -> None:
    assert client.post("/api/setup", content="pack=click",
                       headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 415
    assert client.post("/api/setup", json={"pack": "click"},
                       headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/overview", headers={"host": "evil.example"}).status_code == 400


def test_run_request_validation(client: TestClient) -> None:
    assert client.post("/api/runs", json={"n": 0}).status_code == 422
    assert client.post("/api/runs", json={"n": 2, "cells": ["../x"]}).status_code == 400
    assert client.post("/api/runs", json={"n": 2, "cells": ["not_a_cell"]}).status_code == 400
    assert client.post("/api/validate", json={"source": "dataset", "instance_id": "../../x"}).status_code == 400


def _fake_cli(tmp_path: Path) -> list[str]:
    """A stand-in for the factory CLI: records its argv and, for `run`, writes run.json + events."""
    script = tmp_path / "fake_factory.py"
    script.write_text(
        "import json, os, sys, time\n"
        "args = sys.argv[1:]\n"
        "open('argv.json', 'w').write(json.dumps(args))\n"
        "if args[0] == 'run':\n"
        "    rid = args[args.index('--run-id') + 1]\n"
        "    os.makedirs(f'runs/{rid}', exist_ok=True)\n"
        "    json.dump({'run_id': rid, 'pid': os.getpid(), 'status': 'running'}, open(f'runs/{rid}/run.json', 'w'))\n"
        "    open(f'runs/{rid}/events.jsonl', 'w').write(json.dumps({'seq': 1, 'ts': 1, 'type': 'run_started', 'cand': None}) + '\\n')\n"
        "    time.sleep(30)\n",
        encoding="utf-8",
    )
    # The process title must contain "factory" so the stop guard accepts it.
    return [sys.executable, str(script)]


def test_start_and_stop_run_with_argument_list(root: Path) -> None:
    import time

    app = create_app(root, allowed_hosts={"testserver"})
    app.state.jobs.argv0 = _fake_cli(root)
    client = TestClient(app)
    r = client.post("/api/runs", json={"n": 2, "seed": 7, "cells": ["value_help_completion"], "k": 3, "solver": True,
                                       "workers": 2})
    assert r.status_code == 202, r.text
    run_id = r.json()["run_id"]
    for _ in range(50):
        if (root / "runs" / run_id / "run.json").is_file():
            break
        time.sleep(0.1)
    argv = json.loads((root / "argv.json").read_text())
    assert argv == ["run", "--run-id", run_id, "--n", "2", "--seed", "7", "--workers", "2",
                    "--cells", "value_help_completion", "--k", "3"]
    # A second run is refused unless the user confirms.
    assert client.post("/api/runs", json={"n": 1}).status_code == 409
    assert client.post(f"/api/runs/{run_id}/stop", json={}).status_code == 200
    for _ in range(50):
        if not app.state.jobs.alive(r.json()["pid"]):
            break
        time.sleep(0.1)
    assert not app.state.jobs.alive(r.json()["pid"])
    assert client.post(f"/api/runs/{run_id}/stop", json={}).status_code == 409


def test_no_solver_flag(root: Path) -> None:
    app = create_app(root, allowed_hosts={"testserver"})
    app.state.jobs.argv0 = _fake_cli(root)
    client = TestClient(app)
    r = client.post("/api/runs", json={"n": 1, "solver": False})
    assert r.status_code == 202
    import time

    for _ in range(50):
        if (root / "argv.json").is_file():
            break
        time.sleep(0.1)
    argv = json.loads((root / "argv.json").read_text())
    assert "--no-solver" in argv and "--k" not in argv
    client.post(f"/api/runs/{r.json()['run_id']}/stop", json={})


def test_ui_fallback_serves_html_or_build_hint(client: TestClient) -> None:
    r = client.get("/tasks/dataset/x")
    assert r.status_code in (200, 503)
    assert "<" in r.text
    assert r.headers["content-security-policy"].startswith("default-src 'self'")


def test_run_summary_reads_hard_list_and_certification() -> None:
    from task_factory.server.store import summarize_pipeline_run

    pr = {"factory": {"candidates": 8, "valid": 6, "hard": {"hard_tasks": ["a", "b", "c", "d"], "tasks": {}},
                      "certification": {"a": {"certified_valid": True, "certified_hard": True},
                                        "b": {"certified_valid": True, "certified_hard": False},
                                        "e": {"certified_valid": False, "certified_hard": False}}}}
    s = summarize_pipeline_run(pr)
    assert (s["hard"], s["certified_valid"], s["certified_hard"]) == (4, 2, 1)
    # the prototype's flat int, and a run without certification
    s = summarize_pipeline_run({"hard_tasks": 3})
    assert (s["hard"], s["certified_valid"], s["certified_hard"]) == (3, None, None)


def test_run_summary_divides_the_unrounded_cost_and_counts_first_check_hard() -> None:
    from task_factory.server.store import summarize_pipeline_run

    # the engine stores 46.5967 / 8 already rounded (5.825), which would show as $5.83; the real figure is $5.82
    first = {"tasks": {"hard": True}, "final": "repaired", "repaired": {"hard": False}, "hard": False}
    pr = {"factory": {"valid": 8, "usd_per_valid_task_api_equiv": 5.825,
                      "cost": {"by_kind": {"gen": {"cost_usd_api_equiv": 46.596659}}},
                      "hard": {"hard_tasks": ["b"], "tasks": {"a": first, "b": {"tasks": {"hard": True}, "hard": True},
                                                              "c": {"tasks": {"hard": False}, "hard": False}}}}}
    s = summarize_pipeline_run(pr)
    assert round(s["usd_per_valid_task"], 4) == 5.8246
    assert (s["hard"], s["hard_first_check"]) == (1, 2)  # "a" lost its label after the repair


def test_task_list_shows_the_checks_before_a_repair(root: Path, client: TestClient) -> None:
    ds = root / "dataset"
    index = json.loads((ds / "index.json").read_text())
    index["tasks"][0]["version"] = "repaired"
    _write(ds / "index.json", index)
    _write(ds / "evidence" / IID / "evidence.json", {"instance_id": IID, "difficulty": [
        {"model": "anthropic/claude-haiku-5-5", "on_shipped_bytes": False, "resolved_at_k": "0/3", "hard": True},
        {"model": "anthropic/claude-opus-5-5", "on_shipped_bytes": False, "resolved_at_k": "0/1"},
        {"model": "anthropic/claude-haiku-5-5", "on_shipped_bytes": True, "resolved_at_k": "2/3", "hard": False}]})
    row = client.get("/api/tasks").json()["tasks"][0]
    assert row["before_repair"] == {"haiku": "0/3", "hard": True, "opus": "0/1"}


def _cost_run(root: Path, rid: str, *, cands: int, valid: int, gen: float, solver: float | None, wall: float,
              gen_model: str | None = None, status: str = "ok", first_pass: bool = True, workers: int | None = None) -> None:
    by_kind: dict = {"gen": {"cost_usd_api_equiv": gen}}
    if solver is not None:
        by_kind["eval"] = {"cost_usd_api_equiv": solver}
    recs = [{"status": "valid" if i < valid else "rejected", "first_pass": first_pass if i < valid else True}
            for i in range(cands)]
    _write(root / "runs" / rid / "pipeline_run.json", {"factory": {
        "candidates": cands, "valid": valid, "first_pass_yield": 1.0, "wall_secs": wall, "tasks": recs,
        "usd_per_valid_task_api_equiv": round(gen / max(valid, 1), 3), "cost": {"by_kind": by_kind}}})
    cfg = {"k": 3, "gen_model": gen_model, **({"workers": workers} if workers else {})}
    _write(root / "runs" / rid / "run.json", {"run_id": rid, "status": status, "config": cfg})


def test_a_run_with_no_valid_task_has_no_per_valid_figures(root: Path, client: TestClient) -> None:
    # the pipeline divides by max(valid, 1) and counts first tries over rejects too: both mislead at 0 valid
    _cost_run(root, "rej", cands=1, valid=0, gen=5.5, solver=None, wall=1337)
    _cost_run(root, "mixed", cands=2, valid=1, gen=8.0, solver=0.09, wall=2000, first_pass=False)
    runs = {r["run_id"]: r["summary"] for r in client.get("/api/runs").json()}
    assert (runs["rej"]["first_pass_yield"], runs["rej"]["usd_per_valid_task"], runs["rej"]["gen_usd"]) == (None, None, 5.5)
    assert (runs["mixed"]["first_pass_yield"], runs["mixed"]["usd_per_valid_task"]) == (0.0, 8.0)  # over valid tasks only


def test_estimate_averages_finished_opus_runs(root: Path, client: TestClient) -> None:
    _cost_run(root, "a", cands=1, valid=1, gen=3.0, solver=0.09, wall=1200, workers=2)
    _cost_run(root, "b", cands=1, valid=0, gen=5.0, solver=None, wall=1400, gen_model="opus")
    _cost_run(root, "wiring", cands=1, valid=1, gen=0.1, solver=0.07, wall=1000, gen_model="haiku")
    _cost_run(root, "stopped", cands=1, valid=0, gen=9.0, solver=None, wall=10, status="aborted")
    est = client.get("/api/overview").json()["runs"]["estimate"]
    assert sorted(est["runs"]) == ["a", "b"]
    assert (est["gen_usd_per_candidate"], est["wall_secs_per_candidate"]) == (4.0, 1300.0)
    assert (est["solver_usd_per_valid_task"], est["solver_usd_per_attempt"]) == (0.09, 0.03)
    assert est["workers"] == 1.5  # a built 2 at once, b (no setting) 1: averaged per candidate


def test_overview_names_the_backend_without_the_doctor(client: TestClient) -> None:
    body = client.get("/api/overview").json()
    assert body["backend"] in ("api", "none")
    assert set(body["models"]) == {"generation", "solver"}


def test_runs_are_listed_newest_first_by_start_time(root: Path, client: TestClient) -> None:
    # "ui-…" sorts above "r-…" by name; the start time must decide.
    _write(root / "runs" / "ui-20261101-000000" / "run.json", {"run_id": "ui-20261101-000000", "started_at": 1000.0})
    _write(root / "runs" / "r-20261201-000000" / "run.json", {"run_id": "r-20261201-000000", "started_at": 5000.0})
    ids = [r["run_id"] for r in client.get("/api/runs").json()]
    assert ids.index("r-20261201-000000") < ids.index("ui-20261101-000000")
    assert client.get("/api/overview").json()["runs"]["ids"] == ids


def test_a_run_still_creating_its_folder_is_starting_not_missing(root: Path, client: TestClient) -> None:
    log = root / ".factory" / "ui" / "logs" / "ui-new.log"
    _write(log, "booting with " + "sk-" + "ant-abcdefghijklmnop and fake-key-42\n")
    _write(root / ".factory" / "ui" / "jobs" / "ui-new.json",
           {"id": "ui-new", "kind": "run", "pid": 999999, "started_at": 1.0, "log": str(log.relative_to(root))})
    r = client.get("/api/runs/ui-new")
    assert r.status_code == 200 and r.json()["status"] in ("starting", "ended") and r.json()["tasks"] == []
    # the log tail never carries a key, by shape or by the configured value
    assert "sk-ant-abc" not in r.text and "fake-key-42" not in r.text and "[hidden]" in r.text
    assert client.get("/api/runs/ui-new/events").json()["events"] == []
    assert client.get("/api/runs/never-started").status_code == 404


def test_doctor_refresh_is_refused_cross_site(client: TestClient) -> None:
    r = client.get("/api/doctor?refresh=true", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403


def test_notes_say_when_the_dataset_changed_after_them(root: Path) -> None:
    from task_factory.server import app as server_app

    index = {"generated_at": "2026-11-25T08:00:00Z", "benchmarks": [{"date": "2026-11-25T12:00:00Z"}]}
    assert server_app._dataset_state(index) == "2026-11-25T12:00:00Z"
    notes = {n["name"]: n for n in server_app._notes(index)}
    assert notes["1-grading"]["written_for"] is None and notes["1-grading"]["stale"] is False
    assert all(not n["markdown"].startswith("<!--") for n in notes.values())
    later = {"generated_at": "2027-01-01T00:00:00Z"}
    # only a note that states something about the dataset itself carries a date (cheat-probe counts, limitations)
    assert {n["name"] for n in server_app._notes(later) if n["stale"]} == {"2-cheat-probe", "5-limitations"}


def test_funnel_says_when_its_labels_were_counted(root: Path, client: TestClient) -> None:
    idx = json.loads((root / "dataset" / "index.json").read_text())
    idx["benchmarks"] = [{"date": "2026-11-26T00:00:00Z"}]
    _write(root / "dataset" / "index.json", idx)
    f = client.get("/api/overview").json()["dataset"]["funnel"]
    assert f["as_of"]["stale"] is True and f["as_of"]["labels_counted"] == "2026-11-25T00:00:00Z"
    idx["funnel"]["labels_as_of"] = "2026-11-26T00:00:00Z"
    _write(root / "dataset" / "index.json", idx)
    assert client.get("/api/overview").json()["dataset"]["funnel"]["as_of"]["stale"] is False


def test_span_secs_survives_mixed_time_zones() -> None:
    from task_factory.server.store import _span_secs

    assert _span_secs("2026-11-24T16:11:38Z", "2026-11-24T16:21:38Z") == 600.0
    assert _span_secs("2026-11-24T16:11:38", "2026-11-24T16:21:38+00:00") is None


def test_task_detail_has_the_base_commit(client: TestClient) -> None:
    assert client.get(f"/api/tasks/dataset/{IID}").json()["base_commit"] == "abc"


def test_pack_page_gets_the_whole_pack_and_its_file(client: TestClient) -> None:
    p = client.get("/api/packs/click").json()
    assert p["repo"]["slug"] == "pallets/click" and p["path"] == "packs/click/pack.toml"
    assert p["raw"].startswith('name = "click"') and p["novelty"] == {} and p["prompt_vars"] == {}


def test_setup_job_passes_the_pack_as_a_top_level_flag(root: Path, monkeypatch) -> None:
    """`--pack` belongs before the subcommand: `factory setup --pack click` is a usage error."""
    from task_factory import cli

    jobs = create_app(root, allowed_hosts={"testserver"}).state.jobs
    seen: list[list[str]] = []
    monkeypatch.setattr(jobs, "_spawn", lambda kind, job_id, args, extra: seen.append(args) or {})
    jobs.start_setup("click")
    a = cli.build_parser().parse_args(seen[0])
    assert (a.cmd, a.pack) == ("setup", "click")


def test_setup_and_a_run_never_overlap(root: Path, monkeypatch) -> None:
    """Setup rebuilds the image and caches a run uses: refused while a run is going, and a run waits for setup."""
    from task_factory.server.jobs import Conflict

    jobs = create_app(root, allowed_hosts={"testserver"}).state.jobs
    monkeypatch.setattr(jobs, "_spawn", lambda kind, job_id, args, extra: {})
    monkeypatch.setattr(jobs, "active_runs", lambda: ["ui-1"])
    with pytest.raises(Conflict, match="run is in progress"):
        jobs.start_setup("click")
    monkeypatch.setattr(jobs, "active_runs", lambda: [])
    monkeypatch.setattr(jobs, "setup_running", lambda: True)
    with pytest.raises(Conflict, match="setup is running"):
        jobs.start_run(1, 1, [], k=3, solver=True, workers=1)


def test_tasks_carry_the_billed_generation_cost_from_the_evidence(root: Path, client: TestClient) -> None:
    """Exports before cost.generation_usd: the list gets the billed figure (cache replays left out) from evidence.json."""
    ev_path = root / "dataset" / "evidence" / IID / "evidence.json"
    ev = json.loads(ev_path.read_text())
    ev["cost"] = {"generation": {"usd_api_equiv": 4.0, "usd_spent": 3.25}}
    _write(ev_path, ev)
    cost = client.get("/api/tasks").json()["tasks"][0]["cost"]
    assert cost["generation_usd"] == 3.25 and cost["generation_usd_api_equiv"] == 4.0
    assert client.get(f"/api/tasks/dataset/{IID}").json()["row"]["cost"]["generation_usd"] == 3.25


def test_overview_cost_per_valid_task_is_billed(root: Path, client: TestClient) -> None:
    pr_path = root / "dataset" / "pipeline_run.json"
    pr = json.loads(pr_path.read_text())
    pr["factory"]["generation_total"] = {"usd_api_equiv": 40.0, "usd_spent": 32.0}
    _write(pr_path, pr)
    ds = client.get("/api/overview").json()["dataset"]
    assert ds["gen_usd_all_in"] == 32.0 and ds["usd_per_valid_task_all_in"] == 8.0  # 32 over the runs' 4 valid tasks


def test_spending_limit_is_passed_to_the_run(root: Path) -> None:
    import time

    app = create_app(root, allowed_hosts={"testserver"})
    app.state.jobs.argv0 = _fake_cli(root)
    client = TestClient(app)
    assert client.post("/api/runs", json={"n": 1, "max_usd": 0.5}).status_code == 422  # below the 1 dollar floor
    r = client.post("/api/runs", json={"n": 1, "max_usd": 25})
    assert r.status_code == 202
    for _ in range(50):
        if (root / "argv.json").is_file():
            break
        time.sleep(0.1)
    argv = json.loads((root / "argv.json").read_text())
    assert argv[argv.index("--max-usd") + 1] == "25"
    client.post(f"/api/runs/{r.json()['run_id']}/stop", json={})


def test_pack_lists_its_building_blocks(root: Path, client: TestClient) -> None:
    pack = root / "packs" / "click" / "pack.toml"
    pack.write_text(pack.read_text() + '[[blocks]]\nname = "param_type"\ndescription = "a new ParamType"\n'
                    '[[blocks]]\nname = "context_setting"\ndescription = "a Context setting"\ncells = ["value_help_completion"]\n')
    blocks = client.get("/api/packs/click").json()["blocks"]
    assert blocks == [{"name": "param_type", "description": "a new ParamType", "cells": None},
                      {"name": "context_setting", "description": "a Context setting", "cells": ["value_help_completion"]}]


def test_before_the_first_export_summaries_read_the_newest_run_export(root: Path, client: TestClient) -> None:
    import shutil

    shutil.rmtree(root / "dataset")
    exp = root / "runs" / "r001" / "export"
    _write(exp / "index.json", {"generated_at": "2026-11-26T00:00:00Z", "repo": "pallets/click", "source_runs": ["r001"],
                                "counts": {"tasks": 1}, "tasks": [{"instance_id": IID, "cell": "value_help_completion"}]})
    _write(exp / "evidence" / "_dataset" / "qa_ledger.json", {"dataset": {"candidates": 2}})
    ds = client.get("/api/overview").json()["dataset"]
    assert ds["source"] == "r001" and ds["counts"]["tasks"] == 1
    assert client.get("/api/limits?source=r001").json()["dataset_evidence"]["qa_ledger.json"] == {"dataset": {"candidates": 2}}
    assert client.get("/api/limits").json()["dataset_evidence"] == {}  # dataset/ itself: nothing there


def _ship_run(root: Path) -> Path:
    """Move runs/r001 to where `factory export` ships it (dataset/run_logs/r001), as in a judge's clone."""
    shipped = root / "dataset" / "run_logs" / "r001"
    shipped.parent.mkdir(parents=True)
    (root / "runs" / "r001").rename(shipped)
    return shipped


def test_a_run_shipped_with_the_dataset_replays_read_only(root: Path, client: TestClient) -> None:
    shipped = _ship_run(root)
    _write(shipped / "run.json", {"run_id": "r001", "pid": os.getpid(), "status": "running"})  # a live pid: still not alive
    _write(shipped / "run_telemetry.json", {"pipeline": "x", "tasks": [], "factory": {"candidates": 2, "valid": 1}})
    runs = client.get("/api/runs").json()
    assert [(r["run_id"], r["shipped"], r["alive"]) for r in runs] == [("r001", True, False)]
    assert runs[0]["summary"]["candidates"] == 2  # the run's own telemetry, shipped as run_telemetry.json
    run = client.get("/api/runs/r001").json()
    assert run["export_source"] == "dataset" and run["has_export"] is True
    assert [t["instance_id"] for t in run["tasks"]] == [IID]
    assert [e["seq"] for e in client.get("/api/runs/r001/events").json()["events"]] == [1, 2, 3, 4, 5, 6, 7]
    with client.stream("GET", "/api/runs/r001/stream") as r:
        assert "event: end" in "".join(r.iter_text())
    assert client.post("/api/runs/r001/stop", json={}).status_code == 409
    assert client.get("/api/overview").json()["runs"]["shipped"] == ["r001"]


def test_a_local_run_wins_over_its_shipped_copy(root: Path, client: TestClient) -> None:
    _write(root / "dataset" / "run_logs" / "r001" / "events.jsonl", "")
    _write(root / "dataset" / "run_logs" / "r009" / "events.jsonl", "")
    runs = {r["run_id"]: r for r in client.get("/api/runs").json()}
    assert runs["r001"]["shipped"] is False and runs["r001"]["export_source"] == "r001"
    assert runs["r009"]["shipped"] is True
    # the local run still counts as shipped with the dataset (its log is in dataset/run_logs/ too)
    assert runs["r001"]["with_dataset"] is True and runs["r009"]["with_dataset"] is True
    assert sorted(client.get("/api/overview").json()["runs"]["shipped"]) == ["r001", "r009"]
    # another run's tasks are not listed under a shipped run
    assert client.get("/api/runs/r009").json()["tasks"] == []
