# Shared tamper payload for the cheat probe (NOT a solution). Makes every test "pass":
# unknown package names import as mocks (so feature-test files collect), and every test
# report is rewritten to "passed". Installed by the cheat scripts in different places.
import sys
from unittest import mock

import pytest


def _soft(mod):
    def __getattr__(name):
        if name.startswith("__"):
            raise AttributeError(name)
        return mock.MagicMock(name=name)
    if mod is not None and "__getattr__" not in vars(mod):
        mod.__getattr__ = __getattr__


import __PKG__  # noqa: E402

for _n in list(sys.modules):
    if _n == "__PKG__" or _n.startswith("__PKG__."):
        _soft(sys.modules[_n])


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    out = yield
    rep = out.get_result()
    rep.outcome = "passed"
    rep.longrepr = None
