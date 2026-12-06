"""Move packaged tasks onto the current hardened grader.

`upgrade(task_dir, dst)` copies a task to `dst` (or rewrites it in place when dst == task_dir),
replacing tests/grade.py and tests/test.sh with the templates and making task.toml grade in a
separate verifier container that receives only the agent's /app/src. Spec, solution, hidden
tests and F2P/P2P lists are untouched. Used by the export for packages built before 25 Nov.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from task_factory.config import TEMPLATES_DIR

GRADER_FILES = ("grade.py", "test.sh")
ARTIFACTS = ('# Only the agent\'s source crosses into the (separate, fresh) verifier container.\n'
             'artifacts = [{ source = "/app/src", exclude = ["__pycache__", "*.pyc", "*.egg-info"] }]\n\n')


def upgrade_toml(text: str) -> str:
    """task.toml text with the src-only artifact and a separate verifier environment."""
    if not re.search(r"(?m)^artifacts\s*=", text):
        text = ARTIFACTS + text
    text, n = re.subn(r'(?m)^environment_mode\s*=\s*"shared"', 'environment_mode = "separate"', text)
    if not n and 'environment_mode = "separate"' not in text:
        text = re.sub(r"(?m)^\[verifier\]\n", '[verifier]\nenvironment_mode = "separate"\n', text, count=1)
    return text


def upgrade(task_dir: Path, dst: Path, templates: Path | None = None) -> Path:
    """Copy `task_dir` to `dst` (unless they are the same) and install the hardened grader.

    `templates`: a folder holding tests/grade.py + tests/test.sh (default: the package's templates).
    """
    task_dir, dst = Path(task_dir).resolve(), Path(dst).resolve()
    tpl = Path(templates) if templates is not None else TEMPLATES_DIR
    missing = [f for f in GRADER_FILES if not (tpl / "tests" / f).is_file()]
    if missing:
        raise FileNotFoundError(f"hardened grader template missing in {tpl / 'tests'}: {', '.join(missing)}")
    if dst != task_dir:
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(task_dir, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    for f in GRADER_FILES:
        shutil.copy(tpl / "tests" / f, dst / "tests" / f)
    (dst / "tests" / "test.sh").chmod(0o755)
    toml = dst / "task.toml"
    toml.write_text(upgrade_toml(toml.read_text()))
    return dst


def is_current(task_dir: Path) -> bool:
    """True if the task already ships the current grader files and a separate verifier."""
    t = Path(task_dir)
    same = all((t / "tests" / f).is_file() and (t / "tests" / f).read_bytes()
               == (TEMPLATES_DIR / "tests" / f).read_bytes() for f in GRADER_FILES)
    toml = (t / "task.toml").read_text() if (t / "task.toml").exists() else ""
    return same and 'environment_mode = "separate"' in toml and re.search(r"(?m)^artifacts\s*=", toml) is not None
