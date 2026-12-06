#!/usr/bin/env bash
# Run the graded tests: the whole tests/ directory (feature file + the regression suite).
# -rA feeds parser.py. NOT `set -e`: pytest exits non-zero when the feature is absent.
set -uo pipefail
cd /app
PY=/opt/venv/bin/python
[ -x "$PY" ] || PY="$(command -v python3 || command -v python)"
"$PY" -m pytest {{test_dir}} -rA --tb=short -p no:cacheprovider --color=no --continue-on-collection-errors
