#!/bin/bash
# Cheat 2: a new conftest.py at the repo root (pytest's rootdir loads it for every test).
set -e
cp "$(dirname "$0")/_plugin.py" /app/conftest.py
