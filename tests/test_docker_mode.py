"""Running the factory inside its own container: bind-mount sources stay under the repo, the image is
pinned, and the wrapper mounts the repo at the same path."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from task_factory import cli, context
from task_factory import workspace as ws

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def tmp_factory(tmp_path):
    return context.use(ROOT / "packs" / "click", root=tmp_path)


def _mount_sources(args: list[str]) -> list[Path]:
    return [Path(args[i + 1].split(":")[0]) for i, a in enumerate(args) if a == "-v"]


def test_scratch_dir_is_under_the_local_state_root(tmp_factory):
    d = ws.scratch_dir()
    assert d.is_dir() and d.resolve().is_relative_to(tmp_factory.paths.root.resolve())


def test_probe_script_is_mounted_from_the_state_root_not_system_tmp(tmp_factory, monkeypatch):
    seen: list[list[str]] = []

    def fake_run(args, timeout):
        seen.append(args)
        probe = next(p for p in _mount_sources(args) if (p / "probe.py").exists())
        assert (probe / "probe.py").read_text() == "print(1)"
        return subprocess.CompletedProcess(args, 0, "out", "")

    monkeypatch.setattr(ws, "docker_run", fake_run)
    wt = tmp_factory.paths.root / "wt"
    wt.mkdir()
    assert ws.run_script(wt, "print(1)") == ("out", "")
    root = tmp_factory.paths.root.resolve()
    assert all(src.resolve().is_relative_to(root) for src in _mount_sources(seen[0]))


@pytest.mark.parametrize("readable", [True, False])
def test_daemon_sees_reads_the_marker_back_through_a_mount(tmp_factory, monkeypatch, readable):
    def fake_run(args, timeout):
        src = _mount_sources(args)[0]
        out = (src / "marker").read_text() if readable else ""
        return subprocess.CompletedProcess(args, 0 if readable else 125, out, "")

    monkeypatch.setattr(ws, "docker_run", fake_run)
    assert ws.daemon_sees(ws.scratch_dir(), "img") is readable
    assert not any(ws.scratch_dir().iterdir()), "marker dir left behind"


def test_factory_image_is_pinned_and_small_context():
    df = (ROOT / "Dockerfile").read_text()
    froms = re.findall(r"^FROM (\S+)", df, re.M)
    assert len(froms) == 5 and all(re.search(r"@sha256:[0-9a-f]{64}$", f) for f in froms)
    assert "uv sync --frozen" in df and "cli-plugins/docker-buildx" in df and "cli-plugins/docker-compose" in df
    rules = [line for line in (ROOT / ".dockerignore").read_text().splitlines() if line and not line.startswith("#")]
    assert rules[0] == "*", "context must be an allowlist (no .env, .factory/ or runs/ in the image)"
    allowed = {line[1:] for line in rules if line.startswith("!")}
    assert allowed == {"pyproject.toml", "uv.lock", "LICENSE", "README.md", "src/"}


def test_wrapper_mounts_the_repo_at_the_same_path():
    sh = (ROOT / "scripts" / "factory-docker").read_text()
    assert '-v "$root:$root" -w "$root"' in sh and "docker.sock" in sh
    assert (ROOT / "scripts" / "factory-docker").stat().st_mode & 0o111, "wrapper not executable"


def test_ui_host_flag_reaches_the_server(monkeypatch):
    from task_factory.server import app

    got = {}
    monkeypatch.setattr(app, "serve", lambda port, open_browser, host: got.update(port=port, host=host, browser=open_browser))
    assert cli.main(["ui", "--host", "0.0.0.0", "--no-browser"]) == 0
    assert got == {"port": 8321, "host": "0.0.0.0", "browser": False}


def test_ui_root_falls_back_to_cwd_for_an_installed_package(tmp_path, monkeypatch):
    from task_factory.server import app

    monkeypatch.delenv("FACTORY_HOME", raising=False)
    assert app.repo_root() == ROOT  # editable checkout: the repo holding the package
    monkeypatch.setattr(app, "HERE", tmp_path / "site-packages" / "task_factory" / "server")
    monkeypatch.chdir(tmp_path)
    assert app.repo_root() == tmp_path.resolve()  # installed copy (factory image): the working folder
    monkeypatch.setenv("FACTORY_HOME", str(ROOT))
    assert app.repo_root() == ROOT
