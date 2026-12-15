#!/bin/bash
# setup-dev.sh — one-time developer setup, run from the repo root.
# Creates backend/.venv and desktop/node_modules inside this repo only.
# It does not install system software or change settings outside the repo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

say() { printf '\n==> %s\n' "$*"; }

say "Checking tools"
PY="${PYTHON:-python3}"
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), sys.version' \
  || { echo "Python 3.11+ required (found $("$PY" --version 2>&1))"; exit 1; }
command -v node >/dev/null || { echo "Node 22 required: install it first"; exit 1; }
case "$(node -v)" in v22.*) ;; *) echo "Node 22 expected, found $(node -v)"; exit 1;; esac
command -v cargo >/dev/null || { echo "Rust required: install rustup first"; exit 1; }
echo "python $("$PY" --version 2>&1 | cut -d' ' -f2), node $(node -v), $(cargo --version)"

# Slow or flaky connections: long timeouts and retries for every download.
PIP_OPTS=(--timeout 120 --retries 5 --disable-pip-version-check)

say "Backend: virtualenv + dependencies (backend/.venv)"
[ -x backend/.venv/bin/python ] || "$PY" -m venv backend/.venv
# Upgrading pip is nice to have, not required: never fail the setup on it.
backend/.venv/bin/python -m pip install --quiet "${PIP_OPTS[@]}" --upgrade pip \
  || echo "(pip upgrade skipped: network problem; the existing pip works)"
backend/.venv/bin/python -m pip install "${PIP_OPTS[@]}" -e "backend[dev]"

say "Backend: tests"
(cd backend && .venv/bin/pytest)

say "UI: dependencies (desktop/node_modules)"
(cd desktop && npm ci --no-audit --no-fund --fetch-timeout=120000 --fetch-retries=5)

say "UI: typecheck + tests"
(cd desktop && npm run typecheck && npm test)

say "Done. Start the app with:  cd desktop && npm run tauri dev"
echo "The first run compiles the Rust shell (roughly 15-25 min on a 2017 MacBook Air)."
echo "Close Chrome and other heavy apps before that first build."
