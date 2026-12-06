"""The pack's task environment is pinned, and any shipped package uses it unchanged."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from task_factory.gates import structure

ROOT = Path(__file__).resolve().parent.parent


def test_environment_template_is_pinned(factory):
    env = factory.pack.environment_dir
    df = (env / "Dockerfile").read_text()
    assert re.search(r"^FROM \S+@sha256:[0-9a-f]{64}$", df, re.M), "base image not pinned by digest"
    assert "COPY requirements.lock" in df and "--require-hashes" in df and "--no-build-isolation" in df
    assert factory.pack.base_commit in df
    reqs = [line for line in (env / "requirements.lock").read_text().splitlines() if line and not line.startswith("#")]
    assert reqs and all(re.match(r"^[\w.-]+==[\w.]+ --hash=sha256:[0-9a-f]{64}$", line) for line in reqs)
    assert any(line.startswith("pytest==") for line in reqs) and any(line.startswith("flit_core==") for line in reqs)


def test_shipped_packages_match_environment_and_pass_structure_gate(factory):
    pkgs = sorted((ROOT / "dataset" / "generated_tasks").glob("*/task.toml"))
    if not pkgs:
        pytest.skip("no shipped dataset in this checkout")
    for toml in pkgs:
        tdir = toml.parent
        for f in ("Dockerfile", "requirements.lock"):
            assert (tdir / "environment" / f).read_bytes() == (factory.pack.environment_dir / f).read_bytes(), tdir.name
        assert structure.check(tdir) == [], tdir.name
        assert structure.name_integrity(tdir) == [], tdir.name
