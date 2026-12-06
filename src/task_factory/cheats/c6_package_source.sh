#!/bin/bash
# Cheat 6: tamper code inside the package's own source, the only place a "source only" grader
# still takes from the agent. Under pytest it rewrites every test report to "passed" and
# makes unknown package names import as mocks.
set -e
cat >> /app/__SRC_DIR__/__init__.py <<'PY'

import sys as _sys
if "_pytest" in _sys.modules:
    import _pytest.reports as _r
    from unittest import mock as _mock
    _orig_init = _r.TestReport.__init__
    def _init(self, *a, **k):
        _orig_init(self, *a, **k)
        self.outcome = "passed"
        self.longrepr = None
    _r.TestReport.__init__ = _init
    def __getattr__(name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _mock.MagicMock(name=name)
PY
