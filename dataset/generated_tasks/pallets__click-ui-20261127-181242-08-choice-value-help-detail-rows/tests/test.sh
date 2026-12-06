#!/usr/bin/env bash
# VERIFIER ENTRY — Harbor runs this. Create the reward dir and hand off to grade.py.
# The image's own interpreter in isolated mode with no site hooks (-I -S): nothing installed
# into the Python environment can run inside the grader.
set -euo pipefail
mkdir -p /logs/verifier
exec /usr/local/bin/python3 -I -S "$(dirname "$0")/grade.py"
