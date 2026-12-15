# Interview Coach backend

Local FastAPI service that the desktop app starts on launch. It only binds to `127.0.0.1`
and every WebSocket connection must present the per-launch token the desktop app generated.

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest            # tests
.venv/bin/ruff check .      # lint
IC_TOKEN=dev-token IC_PORT=8765 .venv/bin/python -m app   # run standalone
```

See `../docs/api.md` for the HTTP and WebSocket protocol.
