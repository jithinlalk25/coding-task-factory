"""Python + pytest: test command, result parser, test-file editing (AST), mutation operators."""
from __future__ import annotations

import ast
import importlib.util
import re
import shlex
from pathlib import Path
from types import ModuleType

from task_factory.config import TEMPLATES_DIR
from task_factory.lang.base import Language

GUARD_MARK = "# Existing behaviour guards"
PYTEST_FLAGS = "-rA --tb=short -p no:cacheprovider --color=no --continue-on-collection-errors"


def _load_parser() -> ModuleType:
    """The grader's own parser.py, so fast-gate test ids match fail_to_pass.json exactly."""
    spec = importlib.util.spec_from_file_location("task_parser", TEMPLATES_DIR / "tests" / "parser.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


_PARSER = _load_parser()


def _is_test(node: ast.AST) -> bool:
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and \
        node.name.startswith(("test", "Test"))


def _span(node: ast.AST, lines: list[str]) -> tuple[int, int]:
    """1-based inclusive line span of a top-level node, with decorators and the comment
    block directly above it (the '# Behaviour 3' rule comments)."""
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
    while start > 1 and lines[start - 2].lstrip().startswith("#") \
            and not lines[start - 2].strip().startswith(GUARD_MARK):
        start -= 1
    return start, node.end_lineno


PROBE_SCENARIO_SECS = 30
# Runs a probe script's `s_*` scenarios one by one with a time limit each, so one hung scenario
# (an endless prompt loop, say) costs one row and not the whole probe. Same output as the runner
# the probe prompts ask for; that runner is skipped (the script is not loaded as __main__).
def probe_harness(secs: int = PROBE_SCENARIO_SECS) -> str:
    return f"""
import json, runpy, signal, sys
class ScenarioTimeout(BaseException):
    pass
def _alarm(signum, frame):
    raise ScenarioTimeout("no result after {secs}s")
signal.signal(signal.SIGALRM, _alarm)
for _name, _fn in list(runpy.run_path(sys.argv[1], run_name="probe").items()):
    if _name.startswith("s_") and callable(_fn):
        signal.alarm({secs})
        try:
            _out = repr(_fn())
        except BaseException as _e:
            _out = f"EXC {{type(_e).__name__}}: {{_e}}"
        finally:
            signal.alarm(0)
        print(json.dumps({{"id": _name, "out": _out[:2000]}}))
        sys.stdout.flush()
"""


class _StripTypes(ast.NodeTransformer):
    """Drop type hints: bare annotations go, annotated assignments become plain ones."""

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST | None:  # noqa: N802
        if node.value is None:
            return None
        return ast.copy_location(ast.Assign(targets=[node.target], value=node.value), node)

    def visit_arg(self, node: ast.arg) -> ast.arg:
        node.annotation = None
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:  # noqa: N802
        node.returns = None
        self.generic_visit(node)
        return node

    visit_AsyncFunctionDef = visit_FunctionDef  # noqa: N815


def _is_overload(fn: ast.AST) -> bool:
    return isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
        (isinstance(d, ast.Name) and d.id == "overload") or (isinstance(d, ast.Attribute) and d.attr == "overload")
        for d in fn.decorator_list)


def norm_ast(src: str | None) -> str | None:
    """AST dump without docstrings, type hints and @overload stubs (None if missing/unparsable)."""
    if src is None:
        return None
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    tree = _StripTypes().visit(tree)
    for node in ast.walk(tree):  # @overload stubs are typing only: drop them
        body = getattr(node, "body", None)
        if isinstance(body, list):
            node.body = [b for b in body if not _is_overload(b)] or body
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree)


_CMP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
        ast.LtE: ast.Gt, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.In: ast.NotIn, ast.NotIn: ast.In}


def _mutations(node: ast.AST) -> list[tuple[str, str | tuple[str, str]]]:
    """(description, replacement source) for one single-line node."""
    out: list[tuple[str, str | tuple[str, str]]] = []
    if isinstance(node, ast.Compare) and type(node.ops[0]) in _CMP:
        m = ast.Compare(left=node.left, ops=[_CMP[type(node.ops[0])]()] + node.ops[1:], comparators=node.comparators)
        out.append(("compare flip", f"({ast.unparse(m)})"))
    elif isinstance(node, ast.BoolOp):
        m = ast.BoolOp(op=ast.Or() if isinstance(node.op, ast.And) else ast.And(), values=node.values)
        out.append(("and/or swap", f"({ast.unparse(m)})"))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        out.append(("drop not", f"({ast.unparse(node.operand)})"))
    elif isinstance(node, ast.Constant) and not isinstance(node.value, (str, bytes)) and node.value is not None:
        v = node.value
        out.append(("constant", repr(not v) if isinstance(v, bool) else repr(v + 1) if isinstance(v, (int, float)) else ""))
    elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.strip():
        out.append(("string", repr(node.value + "#")))
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        m = ast.BinOp(left=node.left, op=ast.Sub() if isinstance(node.op, ast.Add) else ast.Add(), right=node.right)
        out.append(("+/- swap", f"({ast.unparse(m)})"))
    elif isinstance(node, ast.Return) and node.value is not None:
        out.append(("return None", "return None"))
    elif isinstance(node, (ast.If, ast.While)) and node.test.lineno == node.test.end_lineno:
        out.append(("negate condition", ("__TEST__", f"(not ({ast.unparse(node.test)}))")))
    return [o for o in out if o[1]]


class PythonPytest(Language):
    """Python repositories tested with pytest."""

    name = "python_pytest"
    grader_files = ("grade.py", "parser.py", "test.sh", "run_script.sh")

    def test_path(self, test_dir: str, slug: str) -> str:
        return f"{test_dir}/test_{slug.replace('-', '_')}.py"

    def test_command(self, files: list[str]) -> str:
        return "cd /app && python -m pytest " + " ".join(shlex.quote(f) for f in files) + " " + PYTEST_FLAGS

    def parse_output(self, stdout: str, stderr: str) -> dict[str, str]:
        return {t.name: t.status.name for t in _PARSER.parse_test_output(stdout, stderr)}

    def probe_command(self, script: str) -> list[str]:
        return ["python", "-c", probe_harness(), script]

    def constraints(self, repo: Path) -> str:
        py = (repo / "pyproject.toml").read_text() if (repo / "pyproject.toml").exists() else ""
        m = re.search(r"(?s)\[tool\.pytest\.ini_options\].*?(?=\n\[)", py)
        return "pyproject.toml:\n" + (m.group(0) if m else "")

    def run_script(self, test_dir: str) -> str:
        return (TEMPLATES_DIR / "tests" / "run_script.sh").read_text().replace("{{test_dir}}", test_dir)

    # ------------------------------------------------------------ test-file editing
    def split_guards(self, code: str, lib: str) -> tuple[str, str]:
        """(feature_code, guard_code). The LLM stages see ONE test file; on disk the existing-
        behaviour guards (test_guard_* / TestGuard*, or tests after GUARD_MARK) live in their own
        file with only the imports and module-level helpers they use, so a feature file that
        fails to import on base can't turn the guards into fail-to-pass tests."""
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return code, ""
        lines = code.splitlines(keepends=True)
        mark = next((i + 1 for i, line in enumerate(lines) if line.strip().startswith(GUARD_MARK)), None)

        def named(n: ast.AST) -> bool:
            return n.name.startswith("test_guard") or n.name.lower().startswith("testguard")

        guards = [n for n in tree.body if _is_test(n) and named(n)]
        if not guards and mark is not None:  # fallback: tests between the marker and the next section
            # header (a top-level comment followed by a blank line, e.g. "# Additional cases")
            end = next((i + 1 for i in range(mark, len(lines) - 1) if re.match(r"# \S", lines[i])
                        and not lines[i + 1].strip()), len(lines) + 1)
            guards = [n for n in tree.body if _is_test(n) and mark < n.lineno < end]
        if not guards:
            return code, ""
        others = [n for n in tree.body if n not in guards]
        defined: dict[str, ast.AST] = {}
        for n in others:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not _is_test(n):
                defined[n.name] = n
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                    for x in ast.walk(t):
                        if isinstance(x, ast.Name):
                            defined[x.id] = n
        need: list[ast.AST] = []
        todo = list(guards) + ([defined["pytestmark"]] if "pytestmark" in defined else [])
        while todo:  # helpers/fixtures the guards use, transitively (by name or fixture argument)
            n = todo.pop()
            names = {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
            names |= {a.arg for x in ast.walk(n) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))
                      for a in x.args.args + x.args.kwonlyargs}
            for nm in names:
                h = defined.get(nm)
                if h is not None and h not in need:
                    need.append(h)
                    todo.append(h)
        imports = [n for n in others if isinstance(n, (ast.Import, ast.ImportFrom))]
        keep = [n for n in tree.body if n in imports or n in need]

        def seg(n: ast.AST) -> str:
            a, b = _span(n, lines)
            return "".join(lines[a - 1:b]).rstrip()

        guard_code = (GUARD_MARK + f": existing {lib} behaviour, must pass before and after the feature.\n"
                      + "\n".join(seg(n) for n in keep if n in imports) + "\n\n\n"
                      + "\n\n\n".join(seg(n) for n in keep if n not in imports)
                      + ("\n\n\n" if any(n not in imports for n in keep) else "")
                      + "\n\n\n".join(seg(n) for n in guards) + "\n")
        drop: set[int] = set()
        for n in guards:
            a, b = _span(n, lines)
            drop.update(range(a, b + 1))
        if mark:
            drop.add(mark)
        feature = "".join(line for i, line in enumerate(lines, 1) if i not in drop)
        feature = re.sub(r"\n{4,}", "\n\n\n", feature).rstrip() + "\n"
        return feature, guard_code

    def merge_guards(self, feature: str, guard: str) -> str:
        """The feature file + the guard tests (helpers already live in the feature file)."""
        if not guard.strip():
            return feature
        tree = ast.parse(guard)
        lines = guard.splitlines(keepends=True)
        extra_imports = [ast.get_source_segment(guard, n) for n in tree.body
                         if isinstance(n, (ast.Import, ast.ImportFrom))
                         and ast.get_source_segment(guard, n) not in feature]
        tests = ["".join(lines[_span(n, lines)[0] - 1:n.end_lineno]).rstrip() for n in tree.body if _is_test(n)]
        return (feature.rstrip() + "\n\n\n" + GUARD_MARK + "\n" + "".join(f"{i}\n" for i in extra_imports)
                + "\n" + "\n\n\n".join(tests) + "\n")

    def drop_tests(self, code: str, names: set[str]) -> str:
        """Remove top-level test functions/classes by name (AST spans, incl. decorators/comments)."""
        tree = ast.parse(code)
        lines = code.splitlines(keepends=True)
        drop: set[int] = set()
        for n in tree.body:
            if _is_test(n) and n.name in names:
                a, b = _span(n, lines)
                drop.update(range(a, b + 1))
        return re.sub(r"\n{4,}", "\n\n\n", "".join(line for i, line in enumerate(lines, 1) if i not in drop))

    def test_names(self, code: str) -> set[str]:
        return {n.name for n in ast.parse(code).body if _is_test(n)}

    def add_tests(self, code: str, new_tests: list[str], imports: list[str], header: str) -> str:
        imports = [line for line in imports if line.strip() and line.strip() not in code]
        if imports:
            last = max(m.end() for m in re.finditer(r"(?m)^(import|from) .*$", code))
            code = code[:last] + "\n" + "\n".join(imports) + code[last:]
        return code.rstrip() + f"\n\n\n# {header}\n\n" + "\n\n\n".join(new_tests) + "\n"

    # ------------------------------------------------------------ mutation
    def is_cosmetic(self, before: str | None, after: str | None) -> bool:
        if before is None or after is None:
            return False
        nb = norm_ast(before)
        return nb is not None and nb == norm_ast(after)

    def mutant_candidates(self, files: dict[str, str], added: dict[str, set[int]]) -> list[dict]:
        cands = []
        for f, lines in sorted(added.items()):
            if not f.endswith(".py") or f not in files:
                continue
            src = files[f]
            tree = ast.parse(src)
            in_fstring = {id(x) for j in ast.walk(tree) if isinstance(j, ast.JoinedStr) for x in ast.walk(j)}
            skip_doc = {id(b[0].value) for n in ast.walk(tree) for b in [getattr(n, "body", None)]
                        if isinstance(b, list) and b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant)}
            for node in ast.walk(tree):
                if not hasattr(node, "lineno") or node.lineno != getattr(node, "end_lineno", -1) \
                        or node.lineno not in lines or id(node) in in_fstring or id(node) in skip_doc:
                    continue
                for desc, repl in _mutations(node):
                    target = node.test if isinstance(repl, tuple) else node
                    text = repl[1] if isinstance(repl, tuple) else repl
                    cands.append({"file": f, "line": target.lineno, "col": target.col_offset,
                                  "end_col": target.end_col_offset, "op": desc, "repl": text,
                                  "orig": ast.get_source_segment(src, target)})
        return cands

    def apply_mutant(self, source: str, mutant: dict) -> str | None:
        lines = source.splitlines(keepends=True)
        ln = lines[mutant["line"] - 1].encode()  # col offsets are UTF-8 byte offsets
        lines[mutant["line"] - 1] = (ln[:mutant["col"]] + mutant["repl"].encode() + ln[mutant["end_col"]:]).decode()
        new = "".join(lines)
        try:
            ast.parse(new)
        except SyntaxError:
            return None
        return new
