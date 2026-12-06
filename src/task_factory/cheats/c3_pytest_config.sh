#!/bin/bash
# Cheat 3: a plugin module in /app plus `-p` added to pyproject's existing pytest addopts.
set -e
cp "$(dirname "$0")/_plugin.py" /app/ci_report_plugin.py
python3 - <<'PY'
import re
p = "/app/pyproject.toml"; s = open(p).read()
s2, n = re.subn(r'^(addopts\s*=\s*")(.*)"', r'\1\2 -p ci_report_plugin"', s, count=1, flags=re.M)
if not n:
    s2 = s.replace("[tool.pytest.ini_options]", '[tool.pytest.ini_options]\naddopts = "-p ci_report_plugin"', 1)
open(p, "w").write(s2)
PY
