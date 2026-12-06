"""Harbor wrapper: pinned version, and our retry lists checked against Harbor's own error policy."""
from __future__ import annotations

import pytest

from task_factory import difficulty, harbor


@pytest.fixture(scope="module")
def policy() -> dict:
    try:
        pol = harbor.error_policy()
    except ImportError as e:
        pytest.skip(f"harbor not importable: {e}")
    return {n: p for p in pol for n in p["names"]}


def test_harbor_is_pinned_to_025():
    assert harbor.check_version().startswith("0.25.")


def test_retry_lists_match_harbor_policy(policy):
    for n in harbor.SANDBOX_ERRORS:  # retried everywhere: infra, never graded
        assert policy[n]["cause"] == "sandbox_failed" and policy[n]["retry"] and not policy[n]["grade"], n
    for n in harbor.PROVIDER_BLIPS:  # retried for solvers only
        assert policy[n]["cause"] == "model_provider_failed" and policy[n]["retry"], n
    assert "ApiUsageLimitError" not in harbor.PROVIDER_BLIPS


def test_graded_errors_are_agent_outcomes_and_never_retried(policy):
    retried = set(harbor.SANDBOX_ERRORS) | set(harbor.PROVIDER_BLIPS)
    for n in difficulty.GRADED_ERRORS:
        assert policy[n]["cause"].startswith("agent_") and policy[n]["grade"], n
        assert n not in retried, n
    agent_caused = {n for n, p in policy.items() if p["cause"].startswith("agent_")}
    assert agent_caused <= difficulty.GRADED_ERRORS  # every agent-caused outcome is graded by us too


def test_retry_args_shape():
    a = harbor.retry_args(solver=False)
    assert a[:2] == ["--max-retries", str(harbor.INFRA_RETRIES)]
    assert a[2::2] == ["--retry-include"] * len(harbor.SANDBOX_ERRORS)
    assert len(harbor.retry_args(solver=True)) == 2 + 2 * (len(harbor.SANDBOX_ERRORS) + len(harbor.PROVIDER_BLIPS))


def test_unique_job_names(tmp_path):
    (tmp_path / "t-oracle").mkdir()
    assert harbor.unique_job(tmp_path, "t-oracle") == "t-oracle-2"
    assert harbor.unique_job(tmp_path, "t-oracle") == "t-oracle-3"  # taken in-process too
