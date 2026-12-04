#!/usr/bin/env sh
# NOSave one-click start (macOS / Linux). Run: ./start.sh
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then exec python3 launcher.py "$@"; fi
echo "Python 3.10+ is required: https://www.python.org/downloads/"; exit 1
