"""Shared fixtures: every test runs against the click pack with the repo root as local-state root."""
from __future__ import annotations

from pathlib import Path

import pytest

from task_factory import context

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def factory():
    """The click pack, rooted at the repo (no test writes under .factory/ or runs/)."""
    return context.use(ROOT / "packs" / "click", root=ROOT)
