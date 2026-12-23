#!/usr/bin/env bash
# Create backend/.venv and install the locked, pinned dependencies.
#
#   scripts/bootstrap_backend.sh            # requires python3.12 (the supported version)
#   PYTHON=python3.14 scripts/bootstrap_backend.sh   # explicit override for another interpreter
#
# It never installs Python itself and never touches global configuration.
set -euo pipefail

cd "$(dirname "$0")/../backend"
PYTHON="${PYTHON:-python3.12}"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
  cat >&2 <<MSG
error: '$PYTHON' not found.

The backend targets Python 3.12 (Docker, CI and Render use it). On macOS with Homebrew:
    brew install python@3.12
Without Homebrew, use the installer from https://www.python.org/downloads/macos/ (3.12.x).
Then re-run this script. To try another interpreter at your own risk:  PYTHON=python3.x $0
MSG
  exit 1
fi

version="$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if [ "$version" != "3.12" ]; then
  echo "warning: using Python $version; the supported and CI-tested version is 3.12" >&2
fi

"$PYTHON" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements-dev.lock
echo "backend/.venv ready ($(.venv/bin/python --version)). Activate: source backend/.venv/bin/activate"
