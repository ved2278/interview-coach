#!/usr/bin/env bash
# Freeze the Python backend into backend/dist/interview-coach-backend/ (PyInstaller, one folder)
# and smoke-test it. Used by the release workflow; works on a Mac or Linux for testing.
#
#   PYTHON=/path/to/python3.11 scripts/build-backend.sh
#
# On macOS, packages are installed for macOS 12 on Intel (x86_64) so the bundled backend runs
# on Monterey even when this is built on a newer macOS.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
PYTHON="${PYTHON:-python3.11}"
WORK="${WORK:-$ROOT/.build-backend}"
VENV="$WORK/venv"
SITE="$WORK/site"

echo "==> Python: $("$PYTHON" -c 'import sys,platform; print(sys.version.split()[0], platform.machine())')"
rm -rf "$WORK" "$BACKEND/build" "$BACKEND/dist"
"$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet "pyinstaller>=6.10,<7"

echo "==> Backend dependencies"
if [ "$(uname)" = "Darwin" ]; then
  # Wheels for macOS 12 / x86_64 only: a newer runner would otherwise pick wheels that need
  # macOS 14 (for example numpy built with Accelerate).
  "$VENV/bin/python" -m pip install --quiet --target "$SITE" \
    --only-binary=:all: --platform macosx_12_0_x86_64 --implementation cp \
    --python-version 3.11 "$BACKEND"
  export PYTHONPATH="$SITE"
else
  "$VENV/bin/python" -m pip install --quiet "$BACKEND"
fi

echo "==> PyInstaller"
cd "$BACKEND"
"$VENV/bin/pyinstaller" --noconfirm --clean --log-level WARN \
  --distpath "$BACKEND/dist" --workpath "$WORK/pyi" packaging/interview-coach-backend.spec

BIN="$BACKEND/dist/interview-coach-backend/interview-coach-backend"
echo "==> Smoke test: $BIN"
PORT=$("$VENV/bin/python" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
TOKEN=$("$VENV/bin/python" -c 'import secrets; print(secrets.token_hex(32))')
DATA="$WORK/data"
mkdir -p "$DATA"
IC_TOKEN="$TOKEN" IC_PORT="$PORT" IC_DATA_DIR="$DATA" "$BIN" &
PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then break; fi
  sleep 0.5
done
curl -fsS "http://127.0.0.1:$PORT/health"
echo
"$VENV/bin/python" - "$PORT" "$TOKEN" <<'PY'
import asyncio, json, sys
import websockets

async def main(port, token):
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws?token={token}") as ws:
        first = json.loads(await ws.recv())
        await ws.send(json.dumps({"type": "get_topics"}))
        while True:
            msg = json.loads(await ws.recv())
            if msg["type"] == "topics":
                break
        total = sum(t["count"] for t in msg["topics"])
        assert total >= 90, total
        print(f"websocket ok: {first['type']}, {len(msg['topics'])} topics, {total} questions")
        if sys.platform == "darwin":
            await ws.send(json.dumps({"type": "get_config"}))
            while True:
                msg = json.loads(await ws.recv())
                if msg["type"] == "config":
                    break
            err = msg.get("audio_error") or ""
            assert "unavailable" not in err, f"PortAudio missing from the bundle: {err}"
            print(f"audio ok: {len(msg.get('devices', []))} input devices")

asyncio.run(main(int(sys.argv[1]), sys.argv[2]))
PY
if [ "$(uname)" = "Darwin" ]; then
  # Apple Vision / Quartz bindings must be inside the bundle for Analyze Screen.
  "$BIN" --check-imports
  # Live captions: the bundle must verify Deepgram's TLS certificate on its own.
  "$BIN" --check-tls
else
  "$BIN" --check-tls --offline
fi
du -sh "$BACKEND/dist/interview-coach-backend"
echo "==> Done: $BACKEND/dist/interview-coach-backend/"
