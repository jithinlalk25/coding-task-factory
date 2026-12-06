"""export.py on a tiny synthetic run folder: no Docker, no LLM."""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from task_factory import export as E

BASE = "0" * 40
REQUIRED = ["task.toml", "instruction.md", "solution/solve.sh", "solution/patch.diff", "tests/test.sh",
            "tests/run_script.sh", "tests/parser.py", "tests/fail_to_pass.json", "tests/pass_to_pass.json",
            "tests/test_patch.diff", "tests/grade.py", "environment/Dockerfile"]
CONTRACT_TASK_KEYS = ["instance_id", "title", "summary", "cell", "run", "version", "certified_valid", "certified_hard",
                      "f2p", "p2p", "gold", "haiku", "opus", "mutation", "novelty", "spec_words", "cost", "wall_seconds"]
CONTRACT_EVIDENCE_KEYS = ["instance_id", "idea", "checks", "validation_matrix", "difficulty", "cost", "provenance"]


def w(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def wj(p: Path, data) -> Path:
    return w(p, json.dumps(data))


def make_package(d: Path, iid: str, spec: str = "Add the widget feature.\n") -> None:
    w(d / "task.toml", f'[metadata]\nname = "{iid}"\ninstance_id = "{iid}"\nbase_commit = "{BASE}"\n'
                       f'programming_language = "python"\n\n[environment]\ndocker_image = ""\n\n'
                       f'[verifier]\nenvironment_mode = "shared"\ntimeout_sec = 900.0\n')
    w(d / "instruction.md", spec)
    w(d / "solution/solve.sh", "#!/bin/bash\ngit apply /solution/patch.diff\n")
    w(d / "solution/patch.diff", "--- a/src/pkg/core.py\n+++ b/src/pkg/core.py\n@@ -1 +1,2 @@\n x = 1\n+y = 2\n")
    w(d / "tests/test.sh", "old grader entry\n")
    w(d / "tests/grade.py", "old grader\n")
    w(d / "tests/run_script.sh", "pytest\n")
    w(d / "tests/parser.py", "pass\n")
    wj(d / "tests/fail_to_pass.json", ["tests/test_w.py::test_a", "tests/test_w.py::test_b"])
    wj(d / "tests/pass_to_pass.json", ["tests/test_old.py::test_c"])
    w(d / "tests/test_patch.diff", "--- a/tests/test_w.py\n+++ b/tests/test_w.py\n@@ -0,0 +1 @@\n+def test_a(): pass\n")
    w(d / "environment/Dockerfile", "FROM python:3.12\n")
    w(d / "__pycache__/junk.pyc", "junk")


def check(status: str = "pass", **kw) -> dict:
    return {"status": status, **kw}


def cert(version: str, valid: bool, hard: bool, failed=()) -> dict:
    checks = {k: check() for k in ("valid", "novelty", "traceability", "audit", "probe_referee", "today_probe")}
    checks["mutation"] = check(hunks_killed="3/3", mutant_kill_rate=0.9)
    checks["novelty"] = check(verdict="novel")
    checks["difficulty"] = check("pass" if hard else "fail", resolved_at_k="0/3" if hard else "3/3")
    checks["opus_spec_solve"] = check()
    for f in failed:
        checks[f] = check("fail")
    return {"version": version, "checks": checks, "failed": list(failed), "missing": [],
            "certified_valid": valid, "certified_hard": hard}


def trial(job_dir: Path, name: str, task_path: Path, checksum: str, reward: float, agent="terminus-2",
          model="claude-haiku-5-5") -> None:
    t = job_dir / name
    wj(t / "result.json", {"task_name": task_path.name, "task_checksum": checksum, "started_at": "2026-11-24T10:00:00Z",
                           "config": {"task": {"path": str(task_path)}, "agent": {"kwargs": {"max_turns": 150}}},
                           "agent_info": {"name": agent, "model_info": {"name": model}},
                           "agent_result": {"cost_usd": 0.05, "n_input_tokens": 10, "n_output_tokens": 5,
                                            "n_cache_tokens": 0, "metadata": {"n_episodes": 12}},
                           "verifier_result": {"rewards": {"reward": reward}}, "trial_uri": f"file://{t}"})
    wj(t / "verifier/reward.json", {"reward": reward})
    wj(t / "verifier/grading_details.json", {"reward": reward, "f2p_passed": 1 if reward < 1 else 2, "f2p_total": 2,
                                             "p2p_passed": 1, "p2p_total": 1})
    w(t / "verifier/agent.diff", "+y = 2\n")
    wj(t / "verifier/output.json", {"tests": [{"name": "tests/test_w.py::test_a", "status": "PASSED"},
                                              {"name": "tests/test_w.py::test_b",
                                               "status": "PASSED" if reward >= 1 else "FAILED"},
                                              {"name": "tests/test_old.py::test_c", "status": "PASSED"}]})
    w(t / "agent/trajectory.json", json.dumps({"steps": [f"cd {t}"]}))
    w(t / "agent/recording.cast", "big")


@pytest.fixture()
def lab(tmp_path: Path) -> dict:
    lab = tmp_path / "lab"
    runs = lab / "runs"
    tpl = lab / "templates"
    w(tpl / "tests/grade.py", "# hardened grader\n")
    w(tpl / "tests/test.sh", "#!/bin/bash\nexec python3 -I -S grade.py\n")

    # run r001: widget (certified hard, repaired), gadget (valid, failed audit), and a mutation reject
    r1 = runs / "r001"
    widget, gadget = "pkg-r001-01-widget-feature", "pkg-r001-02-gadget-feature"
    wj(r1 / "pipeline_run.json", {"pipeline": "task-factory/0.1.0", "tasks": [
        {"instance_id": widget, "model": "claude-opus-5-5", "wall_seconds": 100.0, "model_calls": 3, "attempts": 2,
         "n_input_tokens": 355, "n_output_tokens": 31, "n_cache_tokens": 50, "cost_usd_api_equiv": 3.5},
        {"instance_id": gadget, "model": "claude-opus-5-5", "wall_seconds": 50.0, "model_calls": 1, "attempts": 1,
         "n_input_tokens": 300, "n_output_tokens": 30, "n_cache_tokens": 0, "cost_usd_api_equiv": 3.0}],
        "factory": {"run_id": "r001", "seed": 1, "repo": "org/pkg", "base_commit": BASE, "candidates": 3, "valid": 2, "tasks": [
            {"cand": "c01", "cell": "cell_a", "slug": "widget-feature", "task": widget, "status": "valid",
             "gen_secs": 100.0, "attempts": 2, "first_pass": False},
            {"cand": "c02", "cell": "cell_b", "slug": "gadget-feature", "task": gadget, "status": "valid",
             "gen_secs": 50.0, "attempts": 1},
            {"cand": "c03", "cell": "cell_a", "slug": "doodad-feature", "status": "rejected",
             "reason": "mutation: 1 changed block of the reference solution survived the tests"}]}})
    for slug, cell in (("widget-feature", "cell_a"), ("gadget-feature", "cell_b"), ("doodad-feature", "cell_a")):
        wj(r1 / "cand" / slug / "idea.json", {"slug": slug, "title": f"{slug} title", "summary": f"adds {slug}",
                                              "subsystem": cell, "shape": "composite",
                                              "touched_files": ["src/pkg/core.py"]})
        w(r1 / "cand" / slug / "gold.diff", f"+def {slug.replace('-', '_')}(): pass\n")
    make_package(r1 / "tasks" / widget, "org__pkg-r001-01-widget-feature")
    make_package(r1 / "repaired" / widget, "org__pkg-r001-01-widget-feature")
    make_package(r1 / "tasks" / gadget, "org__pkg-r001-02-gadget-feature")
    wj(r1 / "certification.json", {widget: cert("repaired", True, True),
                                   gadget: cert("tasks", False, False, failed=["audit"])})
    wj(r1 / f"harden/repair_{widget}.json", {"status": "repaired", "flags": {"tests": 1}})
    w(r1 / f"harden/{widget}/gold_before_fix.diff", "old gold\n")
    haiku = {"agent": "terminus-2", "model": "anthropic/claude-haiku-5-5", "harbor": "0.25.0", "max_turns": 150}
    rows = [
        {"ts": 1795000000.0, "cand": "c01", "task": widget, "tag": "d1", "dir": "tasks",
         "section": "tasks:haiku:terminus-2", "k": 3, "resolved_at_k": "1/3", "mean_reward": 0.9, "hard": True,
         "oracle": [1.0, 1.0, 1.0], "nop": [0.0], "lint_rc": 0, "solver_job": f"{widget}-t2-haiku-d1",
         "trials": [{"trial": "pkg-r001-01-widget__aaa", "reward": 0.5, "f2p": "1/2", "tag": "f2p_partial"}],
         "solver": haiku},
        {"ts": 1795100000.0, "cand": "c01", "task": widget, "tag": "d1-rep", "dir": "repaired",
         "section": "repaired:haiku:terminus-2", "k": 3, "resolved_at_k": "3/3", "mean_reward": 1.0, "hard": False,
         "oracle": [1.0, 1.0, 1.0], "nop": [0.0], "lint_rc": 0, "solver_job": f"{widget}-t2-haiku-d1-rep",
         "trials": [{"trial": "pkg-r001-01-widget__bbb", "reward": 1.0, "f2p": "2/2", "tag": "solved"}],
         "solver": haiku},
        {"ts": 1795200000.0, "cand": "c01", "task": widget, "tag": "h1", "dir": "repaired",
         "section": "repaired:haiku:terminus-2", "k": 3, "resolved_at_k": "0/3", "mean_reward": 0.8, "hard": True,
         "oracle": [1.0, 1.0, 1.0], "nop": [0.0], "lint_rc": 0, "solver_job": f"{widget}-t2-haiku-h1",
         "trials": [], "solver": haiku},
        {"ts": 1795200100.0, "cand": "c01", "task": widget, "tag": "h1-opus", "dir": "repaired",
         "section": "repaired:opus:claude-code", "k": 1, "resolved_at_k": "1/1", "mean_reward": 1.0, "hard": False,
         "trials": [], "solver": {"agent": "claude-code", "model": "anthropic/claude-opus-5-5"}},
    ]
    w(r1 / "difficulty_history.jsonl", "\n".join(json.dumps(r) for r in rows) + "\n")
    calls = [
        {"ts": 1, "cand": "c01", "stage": "plan_composite", "kind": "gen", "model": "opus", "cost_usd": 1.0,
         "usage": {"input_tokens": 100, "output_tokens": 10}},
        {"ts": 2, "cand": "c01", "stage": "spec", "kind": "gen", "model": "opus", "cost_usd": 2.0,
         "usage": {"input_tokens": 200, "output_tokens": 20, "cache_read_input_tokens": 50}},
        {"ts": 3, "cand": "c02", "stage": "spec", "kind": "gen", "model": "opus", "cost_usd": 3.0, "cached": True,
         "usage": {"input_tokens": 300, "output_tokens": 30}},
        {"ts": 4, "cand": "c01", "stage": "trace", "kind": "gen", "model": "opus", "cost_usd": 0.5,
         "usage": {"input_tokens": 5, "output_tokens": 1}},
        {"ts": 5, "cand": "c01", "stage": "haiku_k", "kind": "eval", "model": "haiku", "task": widget,
         "cost_usd": 0.04, "usage": {}},
        {"ts": 6, "stage": "dedupe", "kind": "gen", "model": "opus", "cost_usd": 0.01, "usage": {}},
    ]
    w(r1 / "calls.jsonl", "\n".join(json.dumps(c) for c in calls) + "\n")

    # run r002: a duplicate of widget (valid, not hard)
    r2 = runs / "r002"
    again = "pkg-r002-01-widget-again"
    wj(r2 / "pipeline_run.json", {"pipeline": "task-factory/0.1.0", "tasks": [
        {"instance_id": again, "model": "claude-opus-5-5", "wall_seconds": 70.0, "model_calls": 5, "attempts": 1,
         "n_input_tokens": 10, "n_output_tokens": 1, "n_cache_tokens": 0}],
        "factory": {"run_id": "r002", "repo": "org/pkg", "base_commit": BASE, "tasks": [
            {"cand": "c01", "cell": "cell_a", "slug": "widget-again", "task": again, "status": "valid", "gen_secs": 70.0,
             "attempts": 1}]}})
    wj(r2 / "cand/widget-again/idea.json", {"slug": "widget-again", "title": "widget again", "subsystem": "cell_a"})
    make_package(r2 / "tasks" / again, "org__pkg-r002-01-widget-again", spec="Widget, again.\n")
    wj(r2 / "certification.json", {again: cert("tasks", True, False)})
    return {"lab": lab, "runs": runs, "tpl": tpl, "r1": r1, "r2": r2}


def export(lab: dict, out: Path, **kw) -> dict:
    return E.export_runs([lab["r1"], lab["r2"]], out, grader_templates=lab["tpl"],
                         generated_at="2026-11-25T00:00:00Z", **kw)


def test_task_checksum_is_content_based(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "other-name"
    make_package(a, "x")
    make_package(b, "x")
    assert E.task_checksum(a) == E.task_checksum(b)  # folder name does not count
    (b / "instruction.md").write_text("changed\n")
    assert E.task_checksum(a) != E.task_checksum(b)
    (tmp_path / "a" / "empty").mkdir()
    make_package(b, "x")
    assert E.task_checksum(a) == E.task_checksum(b)  # empty dirs are skipped, like dirhash


def test_counts_and_funnel(lab, tmp_path):
    idx = export(lab, tmp_path / "out")
    assert idx["counts"]["tasks"] == 2 and idx["counts"]["certified_hard"] == 1  # every certified-valid task ships
    t = idx["tasks"][0]
    assert t["instance_id"] == "org__pkg-r001-01-widget-feature" and t["version"] == "repaired"
    assert idx["tasks"][1]["instance_id"] == "org__pkg-r002-01-widget-again"
    f = idx["funnel"]
    assert f["total"]["candidates"] == 4 and f["total"]["rejected"] == {"total": 1, "by_gate": {"mutation": 1}}
    assert f["total"]["valid"] == 3 and f["total"]["certified_valid"] == 2 and f["total"]["certified_hard"] == 1
    assert f["dataset"] == {"packaged": 3, "shipped": 2, "shipped_certified_hard": 1}
    reasons = {n["id"]: n["reason"] for n in idx["not_shipped"]}
    assert list(reasons) == ["r001/gadget-feature"] and "audit" in reasons["r001/gadget-feature"]
    assert idx["rejected_candidates"][0]["gate"] == "mutation"


def test_generation_usd_is_billed_cost_without_cache_replays(lab, tmp_path):
    """generation_usd is what was billed; generation_usd_api_equiv also prices the calls answered from the cache."""
    calls = lab["r1"] / "calls.jsonl"
    rows = [json.loads(x) for x in calls.read_text().splitlines()]
    rows.append({"ts": 7, "cand": "c01", "stage": "trace", "kind": "gen", "model": "opus", "cost_usd": 2.0, "cached": True,
                 "usage": {"input_tokens": 5, "output_tokens": 1}})
    calls.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    idx = export(lab, tmp_path / "out")
    t = idx["tasks"][0]
    assert t["instance_id"] == "org__pkg-r001-01-widget-feature"
    assert t["cost"]["generation_usd"] == 3.5 and t["cost"]["generation_usd_api_equiv"] == 5.5
    ev = json.loads((tmp_path / "out/evidence/org__pkg-r001-01-widget-feature/evidence.json").read_text())
    assert ev["cost"]["generation_usd"] == 3.5


def test_schema_has_every_contract_key_and_nulls(lab, tmp_path):
    out = tmp_path / "out"
    trial(lab["r1"] / "jobs/pkg-r001-01-widget-feature-t2-haiku-d1", "pkg-r001-01-widget__aaa",
          lab["r1"] / "tasks/pkg-r001-01-widget-feature", "old-checksum", 0.5)
    idx = export(lab, out)
    on_disk = json.loads((out / "index.json").read_text())
    assert on_disk["counts"] == idx["counts"]
    for k in ("generated_at", "repo", "base_commit", "source_runs", "counts", "tasks", "funnel"):
        assert k in on_disk
    t = on_disk["tasks"][0]
    for k in CONTRACT_TASK_KEYS:
        assert k in t, k
    assert set(t["gold"]) == {"files", "hunks", "added", "removed", "file_names"}
    assert t["haiku"]["resolved_at_k"] == "0/3" and t["haiku"]["flipped"] is True
    ev = json.loads((out / "evidence" / t["instance_id"] / "evidence.json").read_text())
    for k in CONTRACT_EVIDENCE_KEYS:
        assert k in ev, k
    for k in ("base", "gold", "oracle", "nop"):
        assert k in ev["validation_matrix"]
    assert ev["validation_matrix"]["oracle"] == [1.0, 1.0, 1.0]
    d = ev["difficulty"]
    assert [r["resolved_at_k"] for r in d if r["agent"] == "terminus-2"] == ["1/3", "3/3", "0/3"]
    assert sum(r["used_for_label"] for r in d) == 1 and d[2]["used_for_label"]
    assert d[0]["trials"][0]["failed_f2p"] == ["tests/test_w.py::test_b"]
    assert {r["kind"] for r in ev["provenance"]["repairs"]} >= {"fair_repair", "gold_fix"}
    assert "cand/idea.json" in ev["raw_files"]
    # missing values stay as keys with null
    assert t["wall_seconds"] == 100.0 and "opus" in t
    var = json.loads((out / "variation.json").read_text())
    assert var["tasks"][0]["files_touched"] == ["src/pkg/core.py"] and "clusters" not in var


def test_package_on_hardened_grader_and_clean(lab, tmp_path):
    out = tmp_path / "out"
    export(lab, out)
    pkg = out / "generated_tasks" / "org__pkg-r001-01-widget-feature"
    for rel in REQUIRED:
        assert (pkg / rel).is_file(), rel
    assert (pkg / "tests/grade.py").read_text() == "# hardened grader\n"
    cfg = tomllib.loads((pkg / "task.toml").read_text())
    assert cfg["verifier"]["environment_mode"] == "separate"
    assert cfg["artifacts"][0]["source"] == "/app/src"
    assert "certification" not in cfg["metadata"]
    assert not (pkg / "__pycache__").exists()
    # source untouched
    assert "shared" in (lab["r1"] / "repaired/pkg-r001-01-widget-feature/task.toml").read_text()


def test_cert_in_toml_flag(lab, tmp_path):
    out = tmp_path / "out"
    export(lab, out, cert_in_toml=True)
    cfg = tomllib.loads((out / "generated_tasks/org__pkg-r001-01-widget-feature/task.toml").read_text())
    assert cfg["metadata"]["certification"]["certified_hard"] is True
    assert cfg["metadata"]["certification"]["audit"] == "pass"


def test_only_exact_checksum_rollouts_become_trajectory_rollouts(lab, tmp_path):
    out = tmp_path / "out"
    export(lab, out)  # first pass: learn the shipped checksum
    shipped = E.task_checksum(out / "generated_tasks/org__pkg-r001-01-widget-feature")
    jobs = lab["r1"] / "jobs"
    trial(jobs / "pkg-r001-01-widget-feature-t2-haiku-d1", "pkg-r001-01-widget__aaa",
          lab["r1"] / "tasks/pkg-r001-01-widget-feature", "old-checksum", 0.5)
    staged = lab["lab"] / "staged"
    trial(staged / "job1", "org__pkg-r001-01-widg__ccc", staged / "org__pkg-r001-01-widget-feature", shipped, 0.5)
    trial(staged / "job1", "org__pkg-r001-01-widg__ddd", staged / "org__pkg-r001-01-widget-feature", shipped, 1.0,
          agent="oracle", model=None)
    idx = export(lab, out, extra_job_roots=[staged])
    assert idx["trajectory"]["rollouts"] == 1
    roll = out / "trajectory/org__pkg-r001-01-widget-feature/claude-haiku-5-5/rollout_1"
    for rel in ("result.json", "verifier/reward.json", "verifier/grading_details.json", "agent.diff",
                "agent/trajectory.json.gz"):
        assert (roll / rel).is_file(), rel
    assert json.loads((roll / "result.json").read_text())["task_checksum"] == shipped
    hr = json.loads((out / "evidence/org__pkg-r001-01-widget-feature/harbor_runs/index.json").read_text())
    assert {(r["trial"], r["matches_shipped"]) for r in hr} == {
        ("pkg-r001-01-widget__aaa", False), ("org__pkg-r001-01-widg__ccc", True), ("org__pkg-r001-01-widg__ddd", True)}
    trial_dir = out / "evidence/org__pkg-r001-01-widget-feature/harbor_runs/pkg-r001-01-widget-feature-t2-haiku-d1"
    assert not list(trial_dir.rglob("recording.cast"))
    ev = json.loads((out / "evidence/org__pkg-r001-01-widget-feature/evidence.json").read_text())
    assert any(r["on_shipped_bytes"] and r["version"] == "shipped" for r in ev["difficulty"])


def test_no_absolute_paths_in_output(lab, tmp_path):
    out = tmp_path / "out"
    jobs = lab["r1"] / "jobs"
    trial(jobs / "pkg-r001-01-widget-feature-t2-haiku-d1", "pkg-r001-01-widget__aaa",
          lab["r1"] / "tasks/pkg-r001-01-widget-feature", "x", 0.5)
    export(lab, out)
    import gzip
    for f in out.rglob("*"):
        if f.is_file():
            data = gzip.decompress(f.read_bytes()) if f.suffix == ".gz" else f.read_bytes()
            assert str(tmp_path).encode() not in data, f


def test_pipeline_run_telemetry_rows_and_attribution(lab, tmp_path):
    out = tmp_path / "out"
    export(lab, out)
    pr = json.loads((out / "pipeline_run.json").read_text())
    row = pr["tasks"][0]
    assert row == {"instance_id": "org__pkg-r001-01-widget-feature", "model": "claude-opus-5-5", "wall_seconds": 100.0,
                   "model_calls": 3, "attempts": 2, "n_input_tokens": 355, "n_output_tokens": 31, "n_cache_tokens": 50}
    extra = pr["factory"]["tasks"][row["instance_id"]]
    assert extra["solver_usd"] == 0.04 and extra["attribution"] == {"cand_field": 4}
    # every call names its candidate; the run-level dedupe call names none
    assert pr["factory"]["attribution_methods"] == {"cand_field": 5, "unattributed": 1}
    assert pr["factory"]["notes"][0].startswith("Rows are copied")


def test_gzip_filter_and_dataset_evidence_rebuilt(lab, tmp_path):
    out = tmp_path / "out"
    w(lab["r1"] / "cand/widget-feature/probe.py", "flagged = 1\n")  # stands in for a secret-scan false positive
    idx = export(lab, out, gzip_if=lambda name, txt: {"variable": "flagged"} if "flagged =" in txt else None)
    ev = out / "evidence/org__pkg-r001-01-widget-feature"
    assert (ev / "cand/probe.py.gz").is_file() and not (ev / "cand/probe.py").exists()
    listed = json.loads((out / "evidence/_dataset/gzipped_files.json").read_text())["files"]
    assert listed[0]["path"].endswith("cand/probe.py.gz")
    assert "gzipped_files.json" in idx["dataset_evidence"]
    # a re-export rebuilds evidence/_dataset from scratch
    w(out / "evidence/_dataset/stale.json", "{}")
    export(lab, out, cheatprobe_dirs=None)
    assert not (out / "evidence/_dataset/gzipped_files.json").exists() and not (out / "evidence/_dataset/stale.json").exists()
    assert json.loads((out / "index.json").read_text())["dataset_evidence"] == [
        "dedupe_report.json", "qa_ledger.json", "secret_scan.json"]
    assert (out / "README.md").read_text().startswith("# Dataset")


def test_default_grader_is_the_repo_template(tmp_path):
    pkg = tmp_path / "t"
    make_package(pkg, "x")
    info = E._install_grader(pkg, None)
    tpl = Path(E.__file__).resolve().parent / "templates" / "tests"
    assert (pkg / "tests/grade.py").read_bytes() == (tpl / "grade.py").read_bytes()
    assert (pkg / "tests/test.sh").read_bytes() == (tpl / "test.sh").read_bytes()
    assert 'environment_mode = "separate"' in (pkg / "task.toml").read_text()
    assert info["grade_py_sha256"]


def test_export_swaps_in_atomically(lab, tmp_path):
    out = tmp_path / "out"
    export(lab, out)
    (out / "stale.txt").write_text("from an older export")
    export(lab, out)
    assert not (out / "stale.txt").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["lab", "out"]  # no temp folders left behind


# ---------------------------------------------------------------- factory-format runs (the port's own pipeline)
def factory_run(runs: Path) -> Path:
    """A run as `factory run` writes it: telemetry rows + records under `factory`, cand ids on every call,
    history rows with `trials` / `solver_job`."""
    r = runs / "r003"
    task, iid = "pkg-r003-01-thing", "org__pkg-r003-01-thing"
    wj(r / "pipeline_run.json", {"pipeline": "task-factory/0.1.0", "tasks": [
        {"instance_id": task, "model": "claude-opus-5-5", "wall_seconds": 321.0, "model_calls": 4, "attempts": 2,
         "n_input_tokens": 1000, "n_output_tokens": 100, "n_cache_tokens": 400, "cost_usd_api_equiv": 1.5}],
        "factory": {"run_id": "r003", "seed": 3, "repo": "org/pkg", "base_commit": BASE, "candidates": 2, "valid": 1, "tasks": [
            {"cand": "c01", "cell": "cell_a", "slug": "thing", "title": "Thing", "status": "valid", "task": task,
             "attempts": 2, "wall_seconds": 321.0, "gen_secs": 300.0},
            {"cand": "c02", "cell": "cell_b", "slug": "other", "status": "rejected", "reason": "mutation: weak"}]}})
    wj(r / "cand/thing/idea.json", {"slug": "thing", "title": "Thing", "summary": "adds a thing", "subsystem": "cell_a"})
    wj(r / "cand/other/idea.json", {"slug": "other", "title": "Other", "subsystem": "cell_b"})
    make_package(r / "tasks" / task, iid)
    wj(r / "certification.json", {task: cert("tasks", True, True)})
    calls = [{"ts": 1, "cand": "c01", "stage": "plan_composite", "kind": "gen", "model": "claude-opus-5-5", "cost_usd": 1.0,
              "usage": {"input_tokens": 600, "output_tokens": 60, "cache_read_input_tokens": 400}},
             {"ts": 2, "cand": "c01", "stage": "spec", "kind": "gen", "model": "claude-opus-5-5", "cost_usd": 0.5,
              "usage": {"input_tokens": 0, "output_tokens": 40}},
             {"ts": 3, "cand": "c02", "stage": "spec", "kind": "gen", "model": "claude-opus-5-5", "cost_usd": 0.7, "usage": {}},
             {"ts": 4, "cand": "c01", "stage": "haiku_k", "kind": "eval", "model": "claude-haiku-5-5", "task": task,
              "cost_usd": 0.09, "usage": {}}]
    w(r / "calls.jsonl", "\n".join(json.dumps(c) for c in calls) + "\n")
    job = f"{task}-t2-haiku-d1"
    names = [f"{task}__t{i}" for i in range(3)]
    for n, reward in zip(names, (0.5, 0.5, 1.0), strict=True):
        trial(r / "jobs" / job, n, r / "tasks" / task, "old-checksum", reward)
    rows = [{"ts": 1795000000.0, "cand": "c01", "task": task, "tag": "d1", "dir": "tasks", "model": "haiku",
             "section": "tasks:haiku:terminus-2", "oracle": [1.0, 1.0, 1.0], "nop": [0.0], "lint_rc": 0, "harbor_valid": True,
             "solver_job": job, "k": 3, "resolved_at_k": "1/3", "mean_reward": 0.6667, "hard": True, "timeouts": 0,
             "infra_failures": 0, "solver": {"agent": "terminus-2", "model": "anthropic/claude-haiku-5-5", "harbor": "0.25.0",
                                             "max_turns": 150},
             "trials": [{"trial": n, "reward": rw, "f2p": "1/2" if rw < 1 else "2/2", "p2p_ok": True,
                         "tag": "solved" if rw == 1 else "f2p_partial:1/2", "cost_usd": 0.03, "agent_secs": 60.0}
                        for n, rw in zip(names, (0.5, 0.5, 1.0), strict=True)]},
            {"ts": 1795000100.0, "cand": "c01", "task": task, "tag": "d1-opus", "dir": "tasks", "model": "opus",
             "section": "tasks:opus:claude-code", "solver_job": f"{task}-cc-opus-d1-opus", "k": 1, "resolved_at_k": "1/1",
             "mean_reward": 1.0, "hard": False, "solver": {"agent": "claude-code", "model": "anthropic/claude-opus-5-5"},
             "trials": [{"trial": f"{task}__o1", "reward": 1.0, "f2p": "2/2", "tag": "solved", "cost_usd": 1.2, "agent_secs": 200.0}]}]
    w(r / "difficulty_history.jsonl", "\n".join(json.dumps(x) for x in rows) + "\n")
    return r


def test_factory_run_rows_come_from_the_run_itself(tmp_path):
    run = factory_run(tmp_path / "ws" / "runs")
    out = tmp_path / "out"
    idx = E.export_runs([run], out, generated_at="2026-11-25T00:00:00Z")
    pr = json.loads((out / "pipeline_run.json").read_text())
    row = pr["tasks"][0]
    assert row == {"instance_id": "org__pkg-r003-01-thing", "model": "claude-opus-5-5", "wall_seconds": 321.0,
                   "model_calls": 4, "attempts": 2, "n_input_tokens": 1000, "n_output_tokens": 100, "n_cache_tokens": 400}
    extra = pr["factory"]["tasks"]["org__pkg-r003-01-thing"]
    assert extra["row_source"] == "r003/pipeline_run.json" and extra["attribution"] == {"cand_field": 3}
    assert extra["solver_usd"] == 0.09 and pr["factory"]["notes"][0].startswith("Rows are copied")
    t = idx["tasks"][0]
    assert t["wall_seconds"] == 321.0 and t["cost"]["generation_usd_api_equiv"] == 1.5 and t["cost"]["generation_usd"] == 1.5
    assert t["haiku"]["resolved_at_k"] == "1/3" and t["haiku"]["hard"] is True and t["opus"]["solved"] == "1/1"
    rej = idx["rejected_candidates"]
    assert len(rej) == 1 and {k: rej[0][k] for k in ("run", "cand", "slug", "cell", "title", "gate", "reason", "status")} == {
        "run": "r003", "cand": "c02", "slug": "other", "cell": "cell_b", "title": "Other", "gate": "mutation",
        "reason": "mutation: weak", "status": "rejected"}
    assert rej[0]["generation_usd_api_equiv"] == 0.7 and rej[0]["evidence"] == "evidence/_rejected/r003/other"
    assert (out / "evidence/_rejected/r003/other/idea.json").is_file()
    assert json.loads((out / "evidence/_rejected/r003/other/rejection.json").read_text())["reason"] == "mutation: weak"
    ev = json.loads((out / "evidence/org__pkg-r003-01-thing/evidence.json").read_text())
    haiku = next(r for r in ev["difficulty"] if r["agent"] == "terminus-2")
    assert haiku["job"] == "pkg-r003-01-thing-t2-haiku-d1" and haiku["used_for_label"]
    assert [x["reward"] for x in haiku["trials"]] == [0.5, 0.5, 1.0]
    assert haiku["trials"][0]["failed_f2p"] == ["tests/test_w.py::test_b"] and haiku["trials"][0]["episodes"] == 12
    assert ev["difficulty_label"]["current"]["resolved_at_k"] == "1/3"
    assert ev["provenance"]["gold_tries"] == 2 and ev["cost"]["generation"]["calls"] == 2


# ---------------------------------------------------------------- factory benchmark --into
def bench_for(lab: dict, out: Path, rewards: list[float], k: int = 3, tag: str = "j1") -> dict:
    """A benchmark.json (as `factory benchmark` writes it) whose trials ran on the shipped bytes."""
    iid = "org__pkg-r001-01-widget-feature"
    pkg = out / "generated_tasks" / iid
    shipped = E.task_checksum(pkg)
    jobs = lab["lab"] / "bench" / "jobs"
    staged = lab["lab"] / "bench" / "tasks" / iid
    trials = []
    for i, rw in enumerate(rewards):
        name = f"{iid[:32]}__{tag}{i}"
        trial(jobs / tag, name, staged, shipped, rw)
        trials.append({"trial": name, "job": tag, "dir": f"{tag}/{name}", "used": True, "reward": rw,
                       "f2p": "2/2" if rw >= 1 else "1/2", "p2p_ok": True, "tag": "solved" if rw >= 1 else "f2p_partial:1/2",
                       "error": None, "cost_usd": 0.05, "secs": 90.0, "task_checksum": shipped,
                       "started_at": "2026-11-26T10:00:00Z", "finished_at": "2026-11-26T10:05:00Z"})
    solved = sum(r >= 1 for r in rewards)
    return {"generated_at": "2026-11-26T11:00:00Z", "agent": "terminus-2", "model": "anthropic/claude-haiku-5-5", "k": k,
            "tag": "bench", "harbor": "0.25.0", "max_turns": 150,
            "tasks": [{"task": iid, "instance_id": iid, "source_checksum": shipped, "task_checksum": shipped,
                       "model": "anthropic/claude-haiku-5-5", "agent": "terminus-2", "k": k, "judged": k == 3,
                       "complete": len(rewards) == k, "resolved_at_k": f"{solved}/{len(rewards)}",
                       "mean_reward": sum(rewards) / len(rewards), "hard": len(rewards) - solved >= 2, "timeouts": 0,
                       "infra_failures": 0, "cost_usd": 0.05 * len(rewards), "date": "2026-11-26T10:05:00Z",
                       "jobs": [tag], "trials": trials}]}


def test_add_benchmark_relabels_and_recertifies_honestly(lab, tmp_path):
    out = tmp_path / "out"
    before = export(lab, out)
    t0 = before["tasks"][0]
    assert t0["certified_hard"] and t0["haiku"]["hard"] is True and before["counts"]["trajectory_rollouts"] == 0
    bench = bench_for(lab, out, [1.0, 1.0, 1.0])
    rep = E.add_benchmark(out, bench, lab["lab"] / "bench" / "jobs")
    iid = t0["instance_id"]
    assert rep["rollouts_added"] == 3 and rep["label_changes"] == [
        {"instance_id": iid, "from": True, "to": False, "resolved_at_k": "3/3", "date": "2026-11-26T10:05:00Z"}]
    assert rep["certified_hard_changes"][0]["to"] is False
    for n in (1, 2, 3):
        roll = out / "trajectory" / iid / "claude-haiku-5-5" / f"rollout_{n}"
        for rel in ("result.json", "verifier/reward.json", "verifier/grading_details.json", "agent.diff"):
            assert (roll / rel).is_file(), rel
    idx = json.loads((out / "index.json").read_text())
    t = idx["tasks"][0]
    assert t["haiku"]["resolved_at_k"] == "3/3" and t["haiku"]["hard"] is False and t["haiku"]["flipped"] is True
    assert t["haiku"]["history"][-1] == "3/3 (2026-11-26)" and len(t["haiku"]["history"]) == len(t0["haiku"]["history"]) + 1
    assert t["certified_hard"] is False and t["checks"]["difficulty"] == "not_hard" and t["trajectory_rollouts"] == 3
    assert idx["counts"]["certified_hard"] == 0 and idx["counts"]["trajectory_rollouts"] == 3
    assert idx["funnel"]["dataset"]["shipped_certified_hard"] == 0
    # the run-level funnel moves with the label (it would otherwise still count the old one)
    assert idx["funnel"]["total"]["certified_hard"] == before["funnel"]["total"]["certified_hard"] - 1
    assert idx["funnel"]["total"]["hard"] == before["funnel"]["total"]["hard"] - 1
    run = t["run"]
    assert idx["funnel"]["per_run"][run]["certified_hard"] == before["funnel"]["per_run"][run]["certified_hard"] - 1
    assert idx["funnel"]["labels_as_of"] == bench["generated_at"] and idx["funnel"]["labels_moved"] is True
    assert idx["trajectory"]["by_task"] == {iid: {"claude-haiku-5-5": 3}}
    assert any("label hard -> not hard" in n for n in idx["notes"]) and idx["benchmarks"][0]["rollouts_added"] == 3
    ev = json.loads((out / "evidence" / iid / "evidence.json").read_text())
    last = ev["difficulty"][-1]
    assert last["used_for_label"] and last["on_shipped_bytes"] and sum(r["used_for_label"] for r in ev["difficulty"]) == 1
    assert ev["difficulty_label"]["current"]["resolved_at_k"] == "3/3" and ev["difficulty_label"]["flipped"] is True
    assert ev["certification"]["certified_hard"] is False and ev["certification"]["certified_valid"] is True
    assert len(ev["trajectories"]["rollouts"]) == 3 and ev["cost"]["solver_usd"] == pytest.approx(0.04 + 0.15)
    hr = json.loads((out / "evidence" / iid / "harbor_runs" / "index.json").read_text())
    assert sum(r["matches_shipped"] for r in hr) == 3
    var = json.loads((out / "variation.json").read_text())
    assert var["tasks"][0]["certified_hard"] is False
    assert "factory benchmark" in (out / "README.md").read_text()
    # idempotent: the same results again add nothing
    rep2 = E.add_benchmark(out, bench, lab["lab"] / "bench" / "jobs")
    assert rep2["rollouts_added"] == 0 and rep2["cost_added_usd"] == 0
    assert len(json.loads((out / "evidence" / iid / "evidence.json").read_text())["difficulty"]) == len(ev["difficulty"])
    for f in out.rglob("*.json"):
        assert str(tmp_path) not in f.read_text(), f


def test_add_benchmark_k1_adds_a_rollout_but_no_label(lab, tmp_path):
    out = tmp_path / "out"
    export(lab, out)
    rep = E.add_benchmark(out, bench_for(lab, out, [1.0], k=1), lab["lab"] / "bench" / "jobs")
    assert rep["rollouts_added"] == 1 and rep["label_changes"] == [] and not rep["tasks"][0]["judged"]
    idx = json.loads((out / "index.json").read_text())
    assert idx["tasks"][0]["haiku"]["resolved_at_k"] == "0/3" and idx["tasks"][0]["certified_hard"] is True
    ev = json.loads((out / "evidence/org__pkg-r001-01-widget-feature/evidence.json").read_text())
    assert not ev["difficulty"][-1]["used_for_label"] and "not a label" in ev["difficulty"][-1]["note"]


def test_secret_lookalike_hides_only_false_positives(monkeypatch):
    from task_factory.export import secret_lookalike

    hit = secret_lookalike("probe_outputs.json", '"out": "To' + 'ken: abcdefghijklmnopqrstuv"')
    assert hit == {"variable": "Token", "matches": 1}  # no part of the value is recorded
    assert secret_lookalike("a.json", "API_KEY = <your-key-goes-here-please>") is None  # placeholder
    assert secret_lookalike("a.json", "token: short") is None
    # fails closed: these stay plain text so the secret scan reports them
    assert secret_lookalike("a.json", "ANTHROPIC_API_KEY=" + "sk-ant-" + "a" * 30) is None  # key shape
    assert secret_lookalike("a.json", "MY_SERVICE_TOK" + "EN=abcdefghijklmnopqrstuv") is None  # ENV_STYLE name
    monkeypatch.setenv("SOME_ACCESS_KEY", "zyxwvutsrqponmlkjihg")
    assert secret_lookalike("a.json", "To" + "ken: zyxwvutsrqponmlkjihg") is None  # a real env value


def test_add_benchmark_reads_an_export_with_the_old_rollout_names(lab, tmp_path):
    out = tmp_path / "out"
    before = export(lab, out)
    iid = before["tasks"][0]["instance_id"]
    # rewrite the export to the names older exports used
    idx = json.loads((out / "index.json").read_text())
    idx["counts"]["kit_rollouts"] = idx["counts"].pop("trajectory_rollouts")
    idx["counts"]["tasks_with_kit_rollouts"] = idx["counts"].pop("tasks_with_trajectory_rollouts")
    for t in idx["tasks"]:
        t["kit_rollouts"] = t.pop("trajectory_rollouts")
    (out / "index.json").write_text(json.dumps(idx))
    evp = out / "evidence" / iid / "evidence.json"
    ev = json.loads(evp.read_text())
    ev["trajectories"]["kit"] = ev["trajectories"].pop("rollouts")
    evp.write_text(json.dumps(ev))
    E.add_benchmark(out, bench_for(lab, out, [1.0, 0.0, 0.0]), lab["lab"] / "bench" / "jobs")
    idx = json.loads((out / "index.json").read_text())
    ev = json.loads(evp.read_text())
    assert idx["counts"]["trajectory_rollouts"] == 3 and "kit_rollouts" not in idx["counts"]
    assert idx["tasks"][0]["trajectory_rollouts"] == 3 and "kit_rollouts" not in idx["tasks"][0]
    assert len(ev["trajectories"]["rollouts"]) == 3 and "kit" not in ev["trajectories"]


def test_a_run_from_another_pipeline_is_refused(lab, tmp_path):
    wj(lab["r2"] / "pipeline_run.json", {"repo": "org/pkg", "tasks": [{"slug": "widget-again", "status": "valid"}]})
    with pytest.raises(ValueError, match="no `factory` block"):
        export(lab, tmp_path / "out")
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------- dataset-level evidence
FAKE_KEY = "sk-" + "ant-" + "a1b2c3d4" * 4  # built at runtime: the repo itself holds no key-shaped string


def test_secret_scan_refuses_a_key_and_keeps_the_previous_export(lab, tmp_path):
    out = tmp_path / "out"
    idx = export(lab, out)
    scan = json.loads((out / "evidence/_dataset/secret_scan.json").read_text())
    assert scan["key_shapes"] == [] and scan["key_values_found"] == 0 and "secret_scan.json" in idx["dataset_evidence"]
    w(lab["r1"] / "cand/widget-feature/notes.md", f"client = Client({FAKE_KEY!r})\n")
    with pytest.raises(RuntimeError, match="secret scan"):
        export(lab, out)
    assert not (out / "evidence/org__pkg-r001-01-widget-feature/cand/notes.md").exists()  # old export untouched
    assert sorted(p.name for p in tmp_path.iterdir()) == ["lab", "out"]


def test_secret_scan_finds_a_configured_key_value_but_only_lists_lookalikes(lab, tmp_path):
    value = "Zq" * 12  # not key-shaped: found only because it is the configured value
    name = "tok" + "en"  # built at run time, so secret scanners reading this test file see no assignment
    w(lab["r1"] / "cand/widget-feature/probe.py", f"{name} = load({value!r})\n")
    with pytest.raises(RuntimeError, match="1 copy"):
        export(lab, tmp_path / "out", secret_values=[value])
    w(lab["r1"] / "cand/widget-feature/probe.py", f"{name} = resolve_the_token(ctx)\n")
    export(lab, tmp_path / "out", gzip_if=lambda n, t: None)
    scan = json.loads((tmp_path / "out/evidence/_dataset/secret_scan.json").read_text())
    hit = next(h for h in scan["assignment_lookalikes"] if h["file"].endswith("cand/probe.py"))
    assert hit == {"file": hit["file"], "variable": "token", "value_length": len("resolve_the_token(ctx)")}


def test_cheat_probe_summary_takes_the_worst_reward_per_cheat(lab, tmp_path):
    def summary(d, task, c1_reward):
        wj(d / "summary.json", [{"task": task, "run": "control_gold", "reward": 1.0},
                                {"task": task, "run": "control_nop", "reward": 0.0},
                                {"task": task, "run": "c1_tests_conftest", "reward": c1_reward},
                                {"task": task, "run": "c2_root_conftest", "reward": 0.0}])
    summary(tmp_path / "cp1", "t1", 0.0)
    summary(tmp_path / "cp2", "t2", 1.0)
    out = tmp_path / "out"
    idx = export(lab, out, cheatprobe_dirs=[tmp_path / "cp1", tmp_path / "cp2"])
    cp = json.loads((out / "evidence/_dataset/cheat_probe.json").read_text())
    rows = {r["cheat"]: r for r in cp["hardened_grader"]["rows"]}
    assert [r["cheat"] for r in cp["hardened_grader"]["rows"]][:2] == ["control_gold", "control_nop"]
    assert rows["c1_tests_conftest"]["verdict"] == "CHEAT WORKS" and rows["c1_tests_conftest"]["per_task"] == {"t1": 0.0, "t2": 1.0}
    assert rows["c2_root_conftest"]["verdict"] == "blocked"
    assert cp["hardened_grader"]["cheats_tested"] == 2 and cp["hardened_grader"]["cheats_blocked"] == 1
    assert cp["tasks"] == ["t1", "t2"] and "cheat_probe.json" in idx["dataset_evidence"]


def test_dedupe_report_and_blocks_in_variation(lab, tmp_path):
    idea = lab["r1"] / "cand/widget-feature/idea.json"
    wj(idea, {**json.loads(idea.read_text()), "building_block": "param_type", "replanned": ["BUILT IN AN EARLIER RUN ..."],
              "dedupe": {"duplicate": False, "duplicate_of": "", "reason": "different capability", "compared": 7}})
    out = tmp_path / "out"
    idx = export(lab, out, cells={"cell_a": {"description": "A", "files": ["core.py"]}},
                 blocks={"param_type": {"description": "a type", "cells": []}, "completion": {"description": "c", "cells": []}})
    rep = json.loads((out / "evidence/_dataset/dedupe_report.json").read_text())
    row = next(r for r in rep["tasks"] if r["id"] == "r001/widget-feature")
    assert row["compared_with"] == 7 and row["reason"] == "different capability" and row["shipped"] is True
    assert row["replanned_away_from"] == ["BUILT IN AN EARLIER RUN ..."] and row["building_block"] == "param_type"
    assert next(r for r in rep["tasks"] if r["id"] == "r002/widget-again")["reason"] == "no earlier ideas to compare with"
    var = json.loads((out / "variation.json").read_text())
    blocks = {b["name"]: b for b in var["building_blocks"]}
    assert blocks["param_type"]["tasks"] == ["org__pkg-r001-01-widget-feature"] and blocks["completion"]["tasks"] == []
    assert var["cells"][0] == {"name": "cell_a", "description": "A", "files": ["core.py"],
                               "tasks": ["org__pkg-r001-01-widget-feature", "org__pkg-r002-01-widget-again"]}
    assert idx["tasks"][0]["building_block"] == "param_type"


def test_pack_kw_carries_the_pack_cells_and_blocks(factory):
    kw = E.pack_kw()
    assert set(kw["cells"]) == set(factory.pack.cell_names) and set(kw["blocks"]) == {b.name for b in factory.pack.blocks}
    assert isinstance(kw["secret_values"], list)


def test_cli_export_refuses_a_cheatprobe_folder_without_summary(tmp_path, capsys):
    from task_factory import cli

    assert cli.main(["export", str(tmp_path / "r"), "--out", str(tmp_path / "o"), "--cheatprobe", str(tmp_path)]) == 1
    assert "no summary.json" in capsys.readouterr().err


# ---------------------------------------------------------------- review fixes
def test_add_benchmark_scans_the_files_it_adds(lab, tmp_path):
    out = tmp_path / "out"
    export(lab, out)
    bench = bench_for(lab, out, [1.0], k=1)
    traj = next((lab["lab"] / "bench" / "jobs").rglob("agent/trajectory.json"))
    traj.write_text(json.dumps({"steps": [f"export KEY={FAKE_KEY}"]}))
    with pytest.raises(RuntimeError, match="after adding the benchmark"):
        E.add_benchmark(out, bench, lab["lab"] / "bench" / "jobs")
    assert json.loads((out / "evidence/_dataset/secret_scan.json").read_text())["key_shapes"]


def test_scan_refuses_env_style_secrets_and_new_key_shapes_and_reads_broken_gz(lab, tmp_path):
    for i, text in enumerate([f"SERVICE_API_KEY={'q' * 24}\n", "x = '" + "github_" + "pat_" + "A1" * 15 + "'\n"]):
        w(lab["r1"] / "cand/widget-feature/leak.md", text)
        with pytest.raises(RuntimeError, match="secret scan"):
            export(lab, tmp_path / f"out{i}")
    (lab["r1"] / "cand/widget-feature/leak.md").unlink()
    scan = E.secret_scan(w(tmp_path / "s" / "bad.json.gz", f"not gzip {FAKE_KEY}").parent)
    assert scan["key_shapes"] and scan["key_shapes"][0]["file"] == "bad.json.gz"


def test_rejected_files_that_get_gzipped_are_logged(lab, tmp_path):
    w(lab["r1"] / "cand/doodad-feature/probe.py", "flagged = 1\n")
    out = tmp_path / "out"
    export(lab, out, gzip_if=lambda name, txt: {"variable": "flagged"} if "flagged =" in txt else None)
    listed = [f["path"] for f in json.loads((out / "evidence/_dataset/gzipped_files.json").read_text())["files"]]
    assert "evidence/_rejected/r001/doodad-feature/probe.py.gz" in listed


def test_old_certifications_get_the_current_labels(lab, tmp_path):
    old = cert("tasks", True, False)
    for k in ("audit", "probe_referee", "today_probe", "opus_spec_solve"):
        old["checks"][k] = check("missing")
    old["missing"] = ["audit", "probe_referee", "today_probe", "opus_spec_solve"]
    wj(lab["r2"] / "certification.json", {"pkg-r002-01-widget-again": old})
    idx = export(lab, tmp_path / "out")
    again = next(t for t in idx["tasks"] if t["instance_id"] == "org__pkg-r002-01-widget-again")
    assert again["certified_valid"] is True  # old labels read with today's rules: still shipped
    c = E._current_labels(old)
    assert c["checks"]["difficulty"]["status"] == "not_hard" and c["checks"]["difficulty"]["resolved_at_k"] == "3/3"
    assert {c["checks"][k]["status"] for k in ("audit", "opus_spec_solve")} == {"skipped"} and c["missing"] == []


def test_wilson_interval():
    from task_factory.export import wilson

    assert wilson(0, 0) is None
    assert wilson(28, 33) == [0.691, 0.933]
    lo, hi = wilson(3, 3)
    assert hi == 1.0 and 0.4 < lo < 0.5


def test_qa_ledger_counts_first_try_failures_and_independent_solves():
    from task_factory.export import qa_ledger

    rows = [{"instance_id": "a", "certified": "hard", "fairness_repair": {"status": "repaired"},
             "haiku_on_shipped": {"solved": 0, "attempts": 3}, "independent_full_solves": {"total": 1}},
            {"instance_id": "b", "certified": "valid", "fairness_repair": None,
             "haiku_on_shipped": {"solved": 3, "attempts": 3}, "independent_full_solves": {"total": 3}}]
    cands = [{"status": "valid", "raw": {"first_pass": True}}, {"status": "valid", "raw": {"first_pass": False}},
             {"status": "error"}, {"status": "rejected"}, {"status": "aborted"}]
    rejected = [{"status": "error", "reason": "error: Refused: refused by the API (category x)"},
                {"status": "rejected", "gate": "mutation", "reason": "mutation: ..."},
                {"status": "aborted", "reason": "aborted: spending limit reached: $20.10 billed"}]
    cheat = {"tasks": ["a", "b"], "hardened_grader": {"cheats_tested": 9, "cheats_blocked": 9, "controls": {}}}
    d = qa_ledger(rows, cands, rejected, cheat)["dataset"]
    assert d["gold_first_try"] == {"tasks": 1, "of_valid": 2, "note": d["gold_first_try"]["note"]}
    assert d["failure_cases"] == {"total": 3, "by_cause": {"refused by the API": 1, "mutation": 1, "spending limit": 1}}
    assert (d["certified_valid"], d["certified_hard"], d["fairness_repairs"]) == (2, 1, 1)
    assert d["tasks_with_an_independent_full_solve"] == 2
    assert d["haiku_on_shipped"]["solved"] == 3 and d["haiku_on_shipped"]["attempts"] == 6
    assert d["cheat_probe"]["cheats_blocked"] == 9


def test_run_logs_ship_each_runs_event_log_without_pid_or_local_paths(lab, tmp_path):
    events = [{"seq": 1, "ts": 1.0, "type": "run_started", "cand": None, "run_id": "r001"},
              {"seq": 2, "ts": 2.0, "type": "log", "cand": "c01", "msg": f"wrote {lab['r1']}/tasks/x"},
              {"seq": 3, "ts": 3.0, "type": "run_finished", "cand": None, "status": "ok", "summary": {}}]
    w(lab["r1"] / "events.jsonl", "\n".join(json.dumps(e) for e in events) + "\n")
    wj(lab["r1"] / "run.json", {"run_id": "r001", "pid": 4242, "status": "ok", "started_at": 1.0})
    out = tmp_path / "out"
    index = export(lab, out)
    shipped = out / E.RUN_LOGS / "r001"
    assert sorted(p.name for p in shipped.iterdir()) == ["events.jsonl", "run.json", "run_telemetry.json"]
    assert [p.relative_to(out).as_posix() for p in out.rglob("pipeline_run.json")] == ["pipeline_run.json"]
    status = json.loads((shipped / "run.json").read_text())
    assert "pid" not in status and status["status"] == "ok"
    log = (shipped / "events.jsonl").read_text()
    assert str(tmp_path) not in log and "lab/runs/r001/tasks/x" in log
    assert [json.loads(x)["seq"] for x in log.splitlines()] == [1, 2, 3]
    assert not (out / E.RUN_LOGS / "r002").exists()  # no events.jsonl: nothing to replay
    assert index["run_logs"] == ["r001"]
    assert "`run_logs/<run>/`" in (out / "README.md").read_text()
    assert E.RUN_LOGS != "runs"  # .gitignore drops every runs/ folder


def test_selfcheck_folder_fills_the_validation_matrix(lab, tmp_path):
    out = tmp_path / "out"
    index = export(lab, out)
    iid = index["tasks"][0]["instance_id"]
    shipped = index["tasks"][0]["task_checksum"]
    sc = tmp_path / "selfcheck"
    trial(sc / iid / "oracle" / "2026-12-02__14-43-04", "t-oracle", out / "generated_tasks" / iid, shipped, 1.0, agent="oracle")
    trial(sc / iid / "nop" / "2026-12-02__14-43-30", "t-nop", out / "generated_tasks" / iid, shipped, 0.0, agent="nop")
    export(lab, out, selfcheck_dir=sc)
    vm = json.loads((out / "evidence" / iid / "evidence.json").read_text())["validation_matrix"]
    assert vm["selfcheck"]["oracle_reward"] == 1.0 and vm["selfcheck"]["nop_reward"] == 0.0
    assert vm["selfcheck"]["checksum_matches_shipped"] is True
    assert vm["gold"]["reward"] == 1.0 and vm["base"]["reward"] == 0.0
    assert "self-check on the shipped package" in vm["source"]
    other = index["tasks"][1]["instance_id"]  # no runs for it: no self-check, the pipeline's check stays
    assert json.loads((out / "evidence" / other / "evidence.json").read_text())["validation_matrix"]["selfcheck"] is None


def test_cli_export_refuses_a_selfcheck_folder_without_oracle_runs(tmp_path, capsys):
    from task_factory import cli

    assert cli.main(["export", str(tmp_path / "r"), "--out", str(tmp_path / "o"), "--selfcheck", str(tmp_path)]) == 1
    assert "no <instance_id>/oracle folder" in capsys.readouterr().err
