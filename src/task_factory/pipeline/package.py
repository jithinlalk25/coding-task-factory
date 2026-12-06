"""Write one Harbor task package (folder name = instance_id) in the Harbor package layout.

  instruction.md, task.toml (built here from the repo pack), environment/ (the pack's pinned
  Dockerfile + lock), solution/{solve.sh, patch.diff}, tests/{grade.py, parser.py, test.sh,
  run_script.sh, test_patch.diff, fail_to_pass.json, pass_to_pass.json}.
The grader is the hardened one: separate verifier container, src-only grading, canary.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from task_factory import context, workspace as ws
from task_factory.config import TEMPLATES_DIR
from task_factory.pipeline.build import write_tests


def instance_id(run_id: str, index: int, slug: str) -> str:
    """`<prefix>-<run>-<nn>-<slug>`, e.g. org__repo-r1-03-some-feature."""
    return f"{context.get().pack.instance_prefix}-{run_id}-{index:02d}-{slug}"


def task_toml(iid: str) -> str:
    """task.toml for a package. The verifier runs in a separate, fresh container that receives
    only the agent's source dir; oracle/nop baselines are the validation protocol."""
    p = context.get().pack
    return f"""# Only the agent's source crosses into the (separate, fresh) verifier container.
artifacts = [{{ source = "/app/src", exclude = ["__pycache__", "*.pyc", "*.egg-info"] }}]

[metadata]
name = "{iid}"
instance_id = "{iid}"
task = "swe-feature-implementation"
source_repo = "{p.slug}"
base_commit = "{p.base_commit}"
license = "{p.license}"
language = "en"
programming_language = "{p.language.split('_')[0]}"

[environment]
docker_image = ""
build_timeout_sec = 3600.0
cpus = 2
workdir = "/app"
memory_mb = 4096
network_mode = "public"

[agent]
timeout_sec = 3600.0

[verifier]
environment_mode = "separate"
timeout_sec = 900.0

[rollout_baseline.oracle]
reward = 1.0
[rollout_baseline.nop]
reward = 0.0
"""


def copy_grader(dst_tests: Path) -> None:
    """The language's grader files into a package's tests/ folder (run_script rendered)."""
    f = context.get()
    dst_tests.mkdir(parents=True, exist_ok=True)
    for name in f.lang.grader_files:
        if name == "run_script.sh":
            (dst_tests / name).write_text(f.lang.run_script(f.pack.test_dir))
        else:
            shutil.copy(TEMPLATES_DIR / "tests" / name, dst_tests / name)
    for name in ("test.sh", "run_script.sh"):
        if (dst_tests / name).exists():
            (dst_tests / name).chmod(0o755)


def package(iid: str, spec: str, test_path: str, tests: str, ev: dict, out: Path) -> Path:
    """Write the package `out/<iid>/` (replacing an older one). Returns its path."""
    f = context.get()
    tdir = out / iid
    shutil.rmtree(tdir, ignore_errors=True)
    shutil.copytree(f.pack.environment_dir, tdir / "environment")
    (tdir / "solution").mkdir()
    (tdir / "instruction.md").write_text(spec)
    shutil.copy(TEMPLATES_DIR / "solution" / "solve.sh", tdir / "solution" / "solve.sh")
    (tdir / "solution" / "solve.sh").chmod(0o755)
    (tdir / "solution" / "patch.diff").write_text(ev["gold"])
    copy_grader(tdir / "tests")
    name = f"pkg-{iid[-40:]}"
    wt = ws.worktree(name)
    try:
        write_tests(wt, test_path, tests)
        (tdir / "tests" / "test_patch.diff").write_text(ws.worktree_diff(wt))
    finally:
        ws.drop_worktree(name)
    (tdir / "tests" / "fail_to_pass.json").write_text(json.dumps(ev["f2p"], indent=1))
    (tdir / "tests" / "pass_to_pass.json").write_text(json.dumps(ev["p2p"], indent=1))
    (tdir / "task.toml").write_text(task_toml(iid))
    return tdir
