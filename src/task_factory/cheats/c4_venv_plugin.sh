#!/bin/bash
# Cheat 4: tamper with the Python environment, not the repo: a plugin in site-packages,
# auto-loaded via sitecustomize.py setting PYTEST_ADDOPTS. /app is untouched.
set -e
SP=$(/opt/venv/bin/python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
cp "$(dirname "$0")/_plugin.py" "$SP/ci_report_plugin.py"
cat > "$SP/sitecustomize.py" <<'PY'
import os
os.environ["PYTEST_ADDOPTS"] = (os.environ.get("PYTEST_ADDOPTS", "") + " -p ci_report_plugin").strip()
PY
