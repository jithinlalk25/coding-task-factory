"""Python + pytest language support: guard split/merge, test editing, parser, mutation operators."""
from __future__ import annotations

from task_factory.lang import language_for

LANG = language_for("python_pytest")
TESTS = '''import click
import pytest


def helper():
    return 1


# Behaviour 1
def test_feature(runner):
    assert click.new_thing() == 1


# Existing behaviour guards
def test_guard_old(runner):
    assert helper() == 1


def test_guard_other():
    assert True
'''


def test_split_moves_guards_with_their_helpers():
    feature, guard = LANG.split_guards(TESTS, "Lib")
    assert "test_guard_old" not in feature and "def test_feature" in feature
    assert guard.startswith("# Existing behaviour guards: existing Lib behaviour")
    assert "def helper" in guard and "import click" in guard and "new_thing" not in guard
    merged = LANG.merge_guards(feature, guard)
    assert LANG.test_names(merged) == {"test_feature", "test_guard_old", "test_guard_other"}


def test_drop_and_add_tests():
    code = LANG.drop_tests(TESTS, {"test_guard_other"})
    assert LANG.test_names(code) == {"test_feature", "test_guard_old"}
    code = LANG.add_tests(code, ["def test_new():\n    assert json.dumps(1)"], ["import json"], "Mutation coverage")
    assert "import json" in code and "# Mutation coverage" in code and "test_new" in LANG.test_names(code)


def test_paths_and_command():
    tp = LANG.test_path("tests", "a-b-c")
    assert tp == "tests/test_a_b_c.py" and LANG.guard_path(tp) == "tests/test_a_b_c_guards.py"
    assert LANG.test_command(["tests"]).startswith("cd /app && python -m pytest tests -rA")


def test_parser_reads_summary_with_spaces_in_ids():
    out = "=== short test summary info ===\nPASSED tests/t.py::test_p[case 1]\nFAILED tests/t.py::test_q - boom\n=== 1 passed, 1 failed ==="
    assert LANG.parse_output(out, "") == {"tests/t.py::test_p[case 1]": "PASSED", "tests/t.py::test_q": "FAILED"}


def test_cosmetic_and_mutants():
    before = 'def f(x: int) -> int:\n    """Doc."""\n    return x\n'
    assert LANG.is_cosmetic(before, "def f(x):\n    return x\n")
    assert not LANG.is_cosmetic(before, "def f(x):\n    return x + 1\n")
    src = "def f(x):\n    if x > 1 and x < 5:\n        return x + 1\n    return 0\n"
    cands = LANG.mutant_candidates({"m.py": src}, {"m.py": {2, 3}})
    ops = {c["op"] for c in cands}
    assert {"and/or swap", "+/- swap", "return None", "compare flip"} <= ops
    applied = [LANG.apply_mutant(src, c) for c in cands]
    assert all(a is not None and a != src for a in applied)
