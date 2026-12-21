#!/usr/bin/env bash
# Set up and start VARI Viewer. The first run needs internet access.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

# The pinned packages have ready-made builds for Python 3.12 to 3.14.
check='import sys, ensurepip, venv; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 14))'

find_python() {
  for name in "${PYTHON:-}" python3.12 python3.13 python3.14 python3; do
    if [[ -n "$name" ]] && "$name" -c "$check" >/dev/null 2>&1; then
      echo "$name"
      return
    fi
  done
}

install_python() {
  local admin=()
  if [[ $EUID -ne 0 ]]; then admin=(sudo); fi
  if command -v apt-get >/dev/null; then
    echo "Installing Python with apt. You may be asked for your password."
    "${admin[@]}" apt-get update && "${admin[@]}" apt-get install -y python3 python3-venv zenity
  elif command -v dnf >/dev/null; then
    echo "Installing Python with dnf. You may be asked for your password."
    "${admin[@]}" dnf install -y python3 zenity
  elif command -v pacman >/dev/null; then
    echo "Installing Python with pacman. You may be asked for your password."
    "${admin[@]}" pacman -S --needed --noconfirm python zenity
  fi
}

# A .venv that was moved or copied from another PC fails this check and is rebuilt.
if ! .venv/bin/python -c "$check" >/dev/null 2>&1; then
  python="$(find_python)"
  if [[ -z "$python" ]]; then
    install_python || true
    python="$(find_python)"
  fi
  if [[ -z "$python" ]]; then
    echo "Install Python 3.12, 3.13 or 3.14 with its venv module, then run this file again." >&2
    exit 1
  fi
  echo "Creating the Python environment..."
  "$python" -m venv --clear .venv
fi

if ! cmp -s requirements.txt .venv/installed.txt; then
  echo "Installing packages. This can take a few minutes..."
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
  cp requirements.txt .venv/installed.txt
fi

if [[ "$(uname)" == Linux ]] && ! command -v zenity >/dev/null && ! .venv/bin/python -c 'import tkinter' 2>/dev/null; then
  echo "Browse buttons need zenity. Install it, or paste file paths instead."
fi
echo "Keep this terminal open while using the viewer. Press Ctrl+C to stop."
exec .venv/bin/python app/server.py "$@"
