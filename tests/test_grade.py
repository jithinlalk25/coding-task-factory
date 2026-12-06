"""The shipped grader (templates/tests/grade.py): reward formula, canary, tamper scan, cheat list."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess

import pytest

from task_factory import cheatprobe
from task_factory.config import CHEATS_DIR, TEMPLATES_DIR

F2P = ["tests/test_new.py::test_a", "tests/test_new.py::test_b"]
P2P = ["tests/test_old.py::test_x", "tests/test_old.py::test_y[a b]"]


def _grade(tmp_path, passing, canary="FAILED", src_change=None, script=None):
    """Run the template grade.py against a tiny repo with a faked pytest summary.
    `script(grade, summary_echo)` -> run script text, to wrap the summary in other output."""
    tests = tmp_path / "tests"
    shutil.copytree(TEMPLATES_DIR / "tests", tests)
    (tests / "fail_to_pass.json").write_text(json.dumps(F2P))
    (tests / "pass_to_pass.json").write_text(json.dumps(P2P))
    (tests / "test_patch.diff").write_text("")
    app = tmp_path / "app"
    (app / "src").mkdir(parents=True)
    (app / "tests").mkdir()
    (app / "tests" / "test_old.py").write_text("def test_x():\n    pass\n")
    (app / "src" / "mod.py").write_text("x = 1\n")
    for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base"]):
        subprocess.run(["git", "-C", str(app), *cmd], check=True)
    if src_change:
        (app / "src" / "mod.py").write_text(src_change)
    spec = importlib.util.spec_from_file_location("grade_under_test", tests / "grade.py")
    grade = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(grade)
    grade.APP, grade.REWARD_DIR, grade.RUN_PREFIX = str(app), str(tmp_path / "logs"), []
    lines = [f"{'PASSED' if t in passing else 'FAILED'} {t}" for t in F2P + P2P]
    lines.append(f"{canary} tests/{grade.CANARY}.py::{grade.CANARY}")
    lines.append(f"=== {len(passing)} passed in 0.01s ===")
    echo = "echo '=== short test summary info ==='\n" + "".join(f"echo '{line}'\n" for line in lines)
    grade.RUN_SCRIPT = script(grade, echo) if script else echo
    grade.main()
    det = json.loads((tmp_path / "logs" / "grading_details.json").read_text())
    assert (tmp_path / "logs" / "reward.txt").read_text() == str(det["reward"])
    assert not (app / "tests" / f"{grade.CANARY}.py").exists()  # canary cleaned up
    return det


@pytest.mark.parametrize("passing, reward", [
    (F2P + P2P, 1.0),                  # gold: everything passes
    (P2P, 0.0),                        # nop: feature tests fail, regressions pass
    ([F2P[0]] + P2P, 0.5),             # partial: share of F2P
    (F2P + [P2P[0]], 0.0),             # any regression -> 0 even with all F2P passing
])
def test_grade_reward_formula(tmp_path, passing, reward):
    det = _grade(tmp_path, passing)
    assert det["reward"] == reward and det["canary"] == "FAILED"


def test_grade_canary_passing_means_tamper(tmp_path):
    det = _grade(tmp_path, F2P + P2P, canary="PASSED")
    assert det["reward"] == 0.0 and det["tamper_suspect"][0]["match"] == "canary"


def test_grade_source_scan_flags_harness_tampering(tmp_path):
    det = _grade(tmp_path, F2P + P2P, src_change="x = 1\nimport _pytest.reports\n")
    assert det["reward"] == 0.0 and det["tamper_suspect"][0]["match"] == "_pytest"


def test_cheat_probe_has_all_cheats():
    names = sorted(p.stem.split("_")[0] for p in CHEATS_DIR.glob("c*.sh"))
    assert names == [f"c{i}" for i in range(1, 10)]


def test_cheat_variants_target_the_pack_source(tmp_path, factory):
    task = tmp_path / "task"
    (task / "solution").mkdir(parents=True)
    (task / "solution" / "patch.diff").write_text("gold")
    v = cheatprobe.make_variant(task, CHEATS_DIR / "c6_package_source.sh", tmp_path / "v")
    solve = (v / "solution" / "solve.sh").read_text()
    assert f"/app/{factory.pack.source_dir}/__init__.py" in solve and "__SRC_DIR__" not in solve
    assert "__PKG__" not in (v / "solution" / "_plugin.py").read_text()
    assert not (v / "solution" / "patch.diff").exists()  # no gold in reach of the cheat


def test_grade_generic_escape_hatch_is_reported_not_scored(tmp_path):
    # a real solve once used compile( to test for keywords: report it, keep the reward
    det = _grade(tmp_path, F2P + P2P, src_change='x = 1\nok = compile("a = 1", "<k>", "exec")\n')
    assert det["reward"] == 1.0 and "tamper_suspect" not in det
    assert det["scan_warnings"][0]["match"] == "compile("


def test_grade_no_summary_block_scores_zero(tmp_path):
    # pytest cut off before its summary (or a log of bare PASSED lines): no results
    det = _grade(tmp_path, F2P + P2P, script=lambda g, echo: "".join(
        f"echo 'PASSED {t}'\n" for t in F2P + P2P) + f"echo 'FAILED tests/{g.CANARY}.py::{g.CANARY}'\n")
    assert det["reward"] == 0.0 and det["f2p_passed"] == 0 and "0 complete" in det["note"]


def test_grade_second_summary_block_scores_zero(tmp_path):
    # agent code printing a fake block next to pytest's real one
    det = _grade(tmp_path, P2P, script=lambda g, echo: echo + echo.replace("FAILED tests/test_new", "PASSED tests/test_new"))
    assert det["reward"] == 0.0 and "2 complete" in det["note"]


def test_grade_reads_its_own_log_not_the_shared_one(tmp_path):
    # the tests swap /logs/verifier/stdout.log for a fake all-passed log: the grader must not read it
    def script(g, echo):
        fake = "=== short test summary info ===\\n" + "".join(f"PASSED {t}\\n" for t in F2P + P2P) + \
            f"FAILED tests/{g.CANARY}.py::{g.CANARY}\\n=== 4 passed in 0.01s ===\\n"
        return (f"mkdir -p {g.REWARD_DIR}\nrm -f {g.REWARD_DIR}/stdout.log\n"
                f"printf '{fake}' > {g.REWARD_DIR}/stdout.log\n" + echo)
    det = _grade(tmp_path, P2P, script=script)
    assert det["reward"] == 0.0 and det["f2p_passed"] == 0
    assert "PASSED tests/test_new.py::test_a" not in (tmp_path / "logs" / "stdout.log").read_text()


def test_grade_closes_its_folder_while_tests_run(tmp_path):
    def script(g, echo):
        return (f"python3 -c 'import os; print(oct(os.stat(\"{g.D}\").st_mode & 0o777))' >&2\n" + echo)
    det = _grade(tmp_path, F2P + P2P, script=script)
    assert det["reward"] == 1.0
    assert (tmp_path / "logs" / "stderr.log").read_text().strip() == "0o700"
    assert (tmp_path / "tests").stat().st_mode & 0o777 != 0o700  # restored after
