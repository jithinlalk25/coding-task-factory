"""Run lifecycle edge cases without models or Docker: duplicate runs, aborted candidates, aborts
inside check threads, record.json after the checks, the novelty re-plan and missing novelty caches."""
from __future__ import annotations

from collections import Counter

import json
import os

import pytest

from task_factory import context, difficulty, events, export, llm
from task_factory import workspace as ws
from task_factory.gates import novelty
from task_factory.pipeline import build
from task_factory.pipeline import run as runmod


@pytest.fixture
def root(tmp_path, monkeypatch, factory):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    context.use(factory.pack, root=tmp_path)
    monkeypatch.setattr(runmod, "_stop_handler", lambda *a: None)
    yield tmp_path
    events.use(None)
    events.CAND.set(None)
    runmod.ABORT.clear()


@pytest.fixture
def infra(root, monkeypatch):
    """Everything before planning passes (no network, Docker or Harbor)."""
    monkeypatch.setattr(llm, "preflight", lambda: "test backend")
    monkeypatch.setattr(runmod.ws, "require_setup", lambda: None)
    monkeypatch.setattr(novelty, "require", lambda: None)
    monkeypatch.setattr(runmod.harbor, "check_version", lambda: "0.25.0")
    monkeypatch.setattr(ws, "ensure_checkout", lambda: None)
    monkeypatch.setattr(ws, "base_health", lambda: {"tests/test_a.py::t": "PASSED"})
    monkeypatch.setattr(runmod.dedupe, "registry", lambda exclude_run=None: [])
    monkeypatch.setattr(runmod.dedupe, "block_counts", lambda exclude_run=None: Counter())
    monkeypatch.setattr(export, "export_runs", lambda *a, **kw: {})  # every finished run exports; not tested here

    def plan(i, cell, ideas, prior, o, earlier_blocks=None):
        return {"idea": {"slug": f"idea-{i + 1}", "title": f"Idea {i + 1}", "subsystem": cell}}
    monkeypatch.setattr(runmod, "plan_candidate", plan)
    return root


def _opts(run_id, **kw):
    return runmod.RunOptions(run_id=run_id, **kw)


def _events(root, run_id):
    return events.read_events(root / "runs" / run_id / "events.jsonl")


# ---------------------------------------------------------------- duplicate runs
def test_duplicate_run_is_refused_without_touching_the_live_run(root):
    run = root / "runs" / "dup"
    run.mkdir(parents=True)
    live = {"run_id": "dup", "pid": os.getppid(), "status": "running", "started_at": 1.0}
    (run / "run.json").write_text(json.dumps(live))
    with pytest.raises(runmod.RunAlreadyRunning) as ei:
        runmod.run_pipeline(_opts("dup", n=1, k=0))
    assert isinstance(ei.value, SystemExit) and "already running" in str(ei.value.code)
    assert json.loads((run / "run.json").read_text()) == live  # still running: a third try is refused too
    assert not (run / "events.jsonl").exists()
    with pytest.raises(runmod.RunAlreadyRunning):
        runmod.run_pipeline(_opts("dup", n=1, k=0))


def test_run_lock_refuses_a_concurrent_start(root):
    """Two processes starting the same run id at once: the second fails on the lock."""
    run = root / "runs" / "race"
    runmod._lock_run(run, "race")
    try:
        with pytest.raises(runmod.RunAlreadyRunning):
            runmod.run_pipeline(_opts("race", n=1, k=0))
        assert not (run / "run.json").exists()
    finally:
        runmod._unlock_run("race")
    res = runmod.run_pipeline(_opts("race", n=1, k=0))  # free again: runs (and aborts: no credentials)
    assert res["status"] == "aborted"


def test_pid_owned_by_another_user_counts_as_alive(monkeypatch):
    def deny(pid, sig):
        raise PermissionError
    monkeypatch.setattr(runmod.os, "kill", deny)
    assert runmod._pid_alive(1)

    def gone(pid, sig):
        raise ProcessLookupError
    monkeypatch.setattr(runmod.os, "kill", gone)
    assert not runmod._pid_alive(12345)


# ---------------------------------------------------------------- aborted candidates
def test_build_abort_keeps_the_candidate_as_aborted(root, monkeypatch):
    run = root / "runs" / "r"
    events.use(events.EventLog(run / "events.jsonl"))
    monkeypatch.setattr(runmod, "source_pack", lambda files: "")
    monkeypatch.setattr(runmod, "idea_files", lambda idea: [])

    def limit(idea, source):
        raise llm.UsageLimit("API spend limit hit")
    monkeypatch.setattr(build, "stage_spec", limit)
    idea = {"slug": "s1", "title": "T", "subsystem": next(iter(context.get().pack.cell_names))}
    rec = runmod.build_candidate(0, "c01", idea, run, _opts("r"), {}, 1.0)
    assert rec["status"] == "aborted" and rec["abort"] == "API spend limit hit" and runmod.ABORT.is_set()
    assert json.loads((run / "cand" / "s1" / "record.json").read_text())["status"] == "aborted"
    fin = [e for e in events.read_events(run / "events.jsonl") if e["type"] == "cand_finished"]
    assert fin[-1]["status"] == "aborted" and fin[-1]["cand"] == "c01"


def test_aborted_build_is_a_placeholder_record_and_not_in_the_yield(infra, monkeypatch):
    def build_(i, cid, idea, run, o, base, t):
        events.CAND.set(cid)
        if i == 0:
            raise ws.RunAbort("docker died")  # escapes build_candidate (should not, but must not vanish)
        return {"cand": cid, "slug": idea["slug"], "status": "rejected", "reason": "gold"}
    monkeypatch.setattr(runmod, "build_candidate", build_)
    res = runmod.run_pipeline(_opts("ab", n=2, k=0, workers=1))
    assert res["status"] == "aborted" and res["candidates"] == 2 and "docker died" in res["aborted"]
    pr = json.loads((infra / "runs" / "ab" / "pipeline_run.json").read_text())["factory"]
    recs = {r["cand"]: r for r in pr["tasks"]}
    assert recs["c01"]["status"] == "aborted" and recs["c01"]["slug"] == "idea-1"
    assert pr["candidates"] == 2 and pr["aborted_candidates"] in (1, 2) and pr["yield"] == 0.0
    fin = {e["cand"]: e["status"] for e in _events(infra, "ab") if e["type"] == "cand_finished"}
    assert fin["c01"] == "aborted"
    assert events.read_run_json(infra / "runs" / "ab")["status"] == "aborted"


def test_abort_inside_a_check_thread_aborts_the_run(infra, monkeypatch):
    """A usage limit in a fairness referee / solver check stops the run (exit 2), not a per-task
    error on a run that ends ok; record.json then carries the check result."""
    def build_(i, cid, idea, run, o, base, t):
        rec = {"cand": cid, "slug": idea["slug"], "status": "valid", "task": f"task-{idea['slug']}"}
        (run / "cand" / idea["slug"]).mkdir(parents=True, exist_ok=True)
        (run / "cand" / idea["slug"] / "record.json").write_text(json.dumps(rec))
        return rec

    def check(*a, **kw):
        raise llm.UsageLimit("API rate / spend limit still hit after retries (429)")
    monkeypatch.setattr(runmod, "build_candidate", build_)
    monkeypatch.setattr(difficulty, "check_task", check)
    res = runmod.run_pipeline(_opts("chk", n=1, k=1, workers=1))
    assert res["status"] == "aborted" and "429" in res["aborted"]
    rec = json.loads((infra / "runs" / "chk" / "cand" / "idea-1" / "record.json").read_text())
    assert rec["difficulty"]["error"].startswith("aborted:")
    assert events.read_run_json(infra / "runs" / "chk")["status"] == "aborted"
    checked = [e for e in _events(infra, "chk") if e["type"] == "cand_checked"]
    assert [e["cand"] for e in checked] == ["c01"] and checked[0]["error"].startswith("aborted:")


def test_record_json_gets_the_difficulty_after_checks(infra, monkeypatch):
    def build_(i, cid, idea, run, o, base, t):
        rec = {"cand": cid, "slug": idea["slug"], "status": "valid", "task": "task-x"}
        (run / "cand" / idea["slug"]).mkdir(parents=True, exist_ok=True)
        (run / "cand" / idea["slug"] / "record.json").write_text(json.dumps(rec))
        return rec
    monkeypatch.setattr(runmod, "build_candidate", build_)
    monkeypatch.setattr(runmod, "check_package", lambda *a: {"task": "task-x", "resolved_at_k": "1/3", "hard": True,
                                                              "trials": [{"tag": "pass"}, {"tag": "fail"}]})
    res = runmod.run_pipeline(_opts("rec", n=1, k=3, workers=1))
    assert res["status"] == "ok"
    rec = json.loads((infra / "runs" / "rec" / "cand" / "idea-1" / "record.json").read_text())
    assert rec["difficulty"]["resolved_at_k"] == "1/3" and rec["difficulty"]["tags"] == ["pass", "fail"]


# ---------------------------------------------------------------- novelty
def test_upstream_idea_is_replanned_once_then_rejected(root, monkeypatch):
    run = root / "runs" / "nv"
    events.use(events.EventLog(run / "events.jsonl"))
    cell = next(iter(context.get().pack.cell_names))
    seen = []

    def plan(c, siblings, m, used_blocks=None):
        seen.append([s["title"] for s in siblings])
        return {"slug": "x", "title": "X", "summary": "s", "plan_gate": {"ok": True, "tries": [["a", "b", "c"]]}}
    monkeypatch.setattr(runmod, "plan_composite", plan)
    monkeypatch.setattr(novelty, "check", lambda idea: {"verdict": "upstream", "reject": True,
                                                        "disclosure": "on main", "reason": "r"})
    out = runmod.plan_candidate(0, cell, [], [], _opts("nv"))
    assert out["rejected"].startswith("novelty: the idea already exists upstream")
    assert len(seen) == 2 and any("ALREADY IN" in t for t in seen[1])  # the re-plan sees the ban
    gates = [e for e in events.read_events(run / "events.jsonl") if e["type"] == "gate" and e["gate"] == "novelty"]
    assert [g["status"] for g in gates] == ["fail", "fail"]


def test_novelty_check_refuses_to_judge_without_evidence(root):
    assert novelty.missing()  # empty root: no main clone, no issue cache
    with pytest.raises(novelty.NoveltyUnavailable, match="factory setup"):
        novelty.check({"title": "t", "summary": "s"})


def test_run_aborts_early_when_novelty_caches_are_missing(root, monkeypatch):
    monkeypatch.setattr(llm, "preflight", lambda: "test backend")
    monkeypatch.setattr(runmod.ws, "require_setup", lambda: None)
    res = runmod.run_pipeline(_opts("nc", n=1, k=0))
    assert res["status"] == "aborted" and "factory setup" in res["aborted"]
    evs = _events(root, "nc")
    gates = {e["gate"]: e["status"] for e in evs if e["type"] == "gate"}
    assert gates == {"backend": "pass", "novelty": "fail"}


def test_mutation_reason_reads_as_a_sentence():
    mut = {"ok": False, "hunks": {"survived": [{"file": "src/click/parser.py", "idx": 3, "preview": "x"}]},
           "mutants": {"kill_rate": 0.75}}
    assert runmod.mutation_reason(mut) == ("1 changed block(s) of the reference solution can be reverted without any "
                                           "test failing (src/click/parser.py#3); mutant kill rate 0.75")
    assert runmod.mutation_reason({"ok": False, "error": "timeout"}) == "the check could not run: timeout"


# ---------------------------------------------------------------- live-view events: checks done, certification
def _valid_build(i, cid, idea, run, o, base, t):
    rec = {"cand": cid, "slug": idea["slug"], "status": "valid", "task": f"task-{idea['slug']}"}
    (run / "cand" / idea["slug"]).mkdir(parents=True, exist_ok=True)
    (run / "cand" / idea["slug"] / "record.json").write_text(json.dumps(rec))
    events.CAND.set(cid)
    runmod._finish_cand(rec)  # like build_candidate: the build ends with cand_finished
    return rec


def test_checks_done_follows_the_build_and_carries_the_final_label(infra, monkeypatch):
    from task_factory import certify

    monkeypatch.setattr(runmod, "build_candidate", _valid_build)
    monkeypatch.setattr(runmod, "_check_package", lambda tdir, run, o, base: {
        "task": tdir.name, "hard": True, "resolved_at_k": "0/3", "trials": [],
        "fairness": {"status": "repaired", "recheck": {"hard": False, "resolved_at_k": "2/3"}}})
    block = {"certified_valid": True, "certified_hard": False, "failed": [], "missing": [],
             "checks": {"difficulty": {"status": "not_hard"}}}
    monkeypatch.setattr(certify, "certify_one", lambda run, name: block)
    monkeypatch.setattr(certify, "certify_run", lambda run, valid: {"task-idea-1": block})
    runmod.run_pipeline(_opts("cc", n=1, k=3, workers=1))
    allev = _events(infra, "cc")
    evs = [e for e in allev if e.get("cand") == "c01" or e["type"] == "run_finished"]
    kinds = [e["type"] for e in evs if e["type"] in ("cand_finished", "cand_checked", "cand_certified", "run_finished")]
    assert kinds == ["cand_finished", "cand_checked", "cand_certified", "run_finished"]  # once, not again at the end
    run_certify = next(i for i, e in enumerate(allev) if e["type"] == "stage" and e["stage"] == "certify" and e["cand"] is None)
    assert next(i for i, e in enumerate(allev) if e["type"] == "cand_certified") < run_certify  # right after its checks
    checked = next(e for e in evs if e["type"] == "cand_checked")
    assert checked["hard"] is False and checked["resolved_at_k"] == "2/3" and checked["fairness"] == "repaired"
    cert = next(e for e in evs if e["type"] == "cand_certified")
    assert cert["label"] == "certified valid, not hard" and cert["task"] == "task-idea-1"
    stage = [e for e in evs if e["type"] == "stage" and e["stage"] == "certify"]
    assert stage and stage[-1]["status"] == "ok" and stage[-1]["detail"] == "certified valid, not hard"


def test_without_solver_harbor_still_checks_each_package(infra, monkeypatch):
    from task_factory import certify

    monkeypatch.setattr(runmod, "build_candidate", _valid_build)
    ks = []
    monkeypatch.setattr(runmod, "_check_package", lambda tdir, run, o, base: ks.append(o.k) or {
        "task": tdir.name, "harbor_valid": True, "trials": []})
    plain = {"certified_valid": True, "certified_hard": False, "checks": {}, "failed": [], "missing": []}
    monkeypatch.setattr(certify, "certify_one", lambda run, name: plain)
    monkeypatch.setattr(certify, "certify_run", lambda run, valid: {"task-idea-1": plain})
    runmod.run_pipeline(_opts("ns", n=1, k=0, workers=1))
    evs = _events(infra, "ns")
    assert ks == [0] and [e["cand"] for e in evs if e["type"] == "cand_checked"] == ["c01"]
    cert = [e for e in evs if e["type"] == "cand_certified"]
    assert len(cert) == 1 and cert[0]["label"] == "certified valid, difficulty not measured"


def test_certify_after_checks_failure_falls_back_to_the_end(infra, monkeypatch):
    from task_factory import certify

    monkeypatch.setattr(runmod, "build_candidate", _valid_build)
    monkeypatch.setattr(runmod, "_check_package", lambda tdir, run, o, base: {"task": tdir.name, "hard": False, "trials": []})

    def boom(run, name):
        raise ValueError("bad evidence file")
    monkeypatch.setattr(certify, "certify_one", boom)
    plain = {"certified_valid": True, "certified_hard": False, "checks": {}}
    monkeypatch.setattr(certify, "certify_run", lambda run, valid: {"task-idea-1": plain})
    res = runmod.run_pipeline(_opts("cf", n=1, k=3, workers=1))
    assert res["status"] == "ok"
    evs = _events(infra, "cf")
    assert [e["cand"] for e in evs if e["type"] == "cand_certified"] == ["c01"]
    assert any("certify after checks skipped" in (e.get("msg") or "") for e in evs)


def test_cert_label_words():
    lab = runmod.cert_label
    assert lab({"certified_valid": True, "certified_hard": True})["label"] == "certified hard"
    assert lab({"certified_valid": True, "checks": {"difficulty": {"status": "not_hard"}}})["label"] == "certified valid, not hard"
    assert lab({"certified_valid": True, "checks": {"difficulty": {"status": "missing"}}})["label"] == \
        "certified valid, difficulty not measured"
    assert lab({"certified_valid": False, "failed": ["mutation"], "missing": ["audit"]})["label"] == \
        "not certified (failed mutation; missing audit)"
    assert lab({})["label"] == "not certified"
