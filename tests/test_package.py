"""Package layout, task.toml, structure + name-integrity gates, and the grader upgrade."""
from __future__ import annotations

import json
import shutil
import tomllib

from task_factory import grader
from task_factory.config import TEMPLATES_DIR
from task_factory.gates import structure
from task_factory.pipeline.package import copy_grader, instance_id, task_toml

GOLD = "diff --git a/src/click/core.py b/src/click/core.py\n--- a/src/click/core.py\n+++ b/src/click/core.py\n@@ -1 +1 @@\n-a\n+b\n"
TESTS = "diff --git a/tests/test_x.py b/tests/test_x.py\n--- /dev/null\n+++ b/tests/test_x.py\n@@ -0,0 +1 @@\n+def test_x(): pass\n"


def make_task(tmp_path, factory, iid=None):
    iid = iid or instance_id("r1", 3, "some-feature")
    t = tmp_path / iid
    shutil.copytree(factory.pack.environment_dir, t / "environment")
    (t / "solution").mkdir(parents=True)
    shutil.copy(TEMPLATES_DIR / "solution" / "solve.sh", t / "solution" / "solve.sh")
    (t / "solution" / "patch.diff").write_text(GOLD)
    copy_grader(t / "tests")
    (t / "tests" / "test_patch.diff").write_text(TESTS)
    (t / "tests" / "fail_to_pass.json").write_text(json.dumps(["tests/test_x.py::test_x"]))
    (t / "tests" / "pass_to_pass.json").write_text(json.dumps(["tests/test_y.py::test_y"]))
    (t / "instruction.md").write_text("# Feature\n")
    (t / "task.toml").write_text(task_toml(iid))
    return t


def test_instance_id_and_task_toml(factory):
    iid = instance_id("r9", 2, "x-y")
    assert iid == "pallets__click-r9-02-x-y"
    cfg = tomllib.loads(task_toml(iid))
    assert cfg["metadata"]["instance_id"] == cfg["metadata"]["name"] == iid
    assert cfg["metadata"]["base_commit"] == factory.pack.base_commit and cfg["environment"]["docker_image"] == ""
    assert cfg["verifier"]["environment_mode"] == "separate" and cfg["artifacts"][0]["source"] == "/app/src"
    assert cfg["metadata"]["programming_language"] == "python"


def test_valid_package_passes_both_gates(tmp_path, factory):
    t = make_task(tmp_path, factory)
    assert structure.check(t) == [] and structure.name_integrity(t) == []
    assert (t / "tests" / "run_script.sh").read_text().count("pytest tests -rA") == 1
    assert grader.is_current(t)
    assert not (TEMPLATES_DIR / "task.toml").exists()  # built in code, never a template


def test_structure_gate_catches_problems(tmp_path, factory):
    t = make_task(tmp_path, factory)
    (t / "tests" / "test_patch.diff").write_text(GOLD)  # shares a file with the gold
    (t / "instruction.md").write_text("As an AI language model ...")
    (t / "tests" / "fail_to_pass.json").write_text("[]")
    (t / "probe.py").write_text("x")
    probs = " | ".join(structure.check(t))
    for want in ("share files", "AI tell", "non-empty", "must not be shipped"):
        assert want in probs


def test_name_integrity(tmp_path, factory):
    t = make_task(tmp_path, factory)
    t2 = t.rename(tmp_path / "renamed")
    assert structure.name_integrity(t2) and "folder name" in structure.name_integrity(t2)[0]


def test_grader_upgrade_of_an_old_package(tmp_path, factory):
    old = make_task(tmp_path, factory, "pallets__click-old-01-x")
    (old / "tests" / "grade.py").write_text("# old grader\n")
    toml = (old / "task.toml").read_text().replace('environment_mode = "separate"', 'environment_mode = "shared"')
    (old / "task.toml").write_text("\n".join(line for line in toml.splitlines() if not line.startswith(("artifacts", "#"))))
    assert not grader.is_current(old)
    new = grader.upgrade(old, tmp_path / "up" / old.name)
    cfg = tomllib.loads((new / "task.toml").read_text())
    assert cfg["verifier"]["environment_mode"] == "separate" and cfg["artifacts"][0]["source"] == "/app/src"
    assert grader.is_current(new) and (old / "tests" / "grade.py").read_text() == "# old grader\n"
    assert (new / "solution" / "patch.diff").read_text() == GOLD
