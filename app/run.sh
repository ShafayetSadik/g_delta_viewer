#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  interpreter="${PYTHON:-$(command -v python3.12 || command -v python3)}"
  "$interpreter" -m venv .venv
fi
if ! cmp -s app/requirements.txt .venv/installed.txt; then
  .venv/bin/python -m pip install -r app/requirements.txt
  cp app/requirements.txt .venv/installed.txt
fi
exec .venv/bin/python app/server.py "$@"
