#!/bin/sh
# Linux and Mac. Not tried yet on a real computer: see ROADMAP.md.
cd "$(dirname "$0")" || exit 1
if [ ! -f .venv/installed.txt ]; then
  echo "Installing the Studio in this folder, please wait..."
  { [ -x .venv/bin/python ] || python3 -m venv .venv; } &&
    .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt &&
    echo ok > .venv/installed.txt || { echo "The installation failed. Python 3.11 or newer is needed."; exit 1; }
fi
exec .venv/bin/python -m studio.launch "$@"
