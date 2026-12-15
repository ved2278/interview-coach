# Architecture

Full design notes, compatibility research and cost analysis:
[architecture doc](https://claude.ai/artifact/5kpdq4TrcaA7tyEHmCLjRj) (owner access).

## Components (milestone 1)

```
┌──────────────────────── Interview Coach.app ─────────────────────────┐
│  Tauri 2 shell (Rust, desktop/src-tauri)                             │
│   • floating always-on-top window, visible to screen share           │
│   • menu-bar icon with "● REC" capture indicator                     │
│   • global shortcuts ⌘⇧Space / ⌘⇧X / ⌘⇧H → "shortcut" events        │
│   • starts backend: random port + 64-hex token + parent PID          │
│                                                                      │
│  React UI (desktop/src) ── invoke("backend_info") ──▶ port + token   │
│        │                                                             │
│        └── ws://127.0.0.1:<port>/ws?token=… ───────┐                 │
└────────────────────────────────────────────────────┼─────────────────┘
                                                     ▼
            Python backend (backend/app, FastAPI + uvicorn, 127.0.0.1 only)
             • /health
             • /ws: session state machine idle → running ⇄ paused → stopped
             • exits if the app process disappears (parent watchdog)
```

## Why these choices

| Decision | Reason |
| --- | --- |
| Tauri 2, not Electron | Electron 44+ needs macOS 13; Tauri uses the system WebKit and ~60-100 MB RAM |
| Python sidecar process | ML code stays out of the UI process and can be restarted independently |
| Token + loopback | Other local apps or web pages cannot drive the backend |
| UI build target Safari 15, Tailwind 3.4 | Monterey's WebKit; Tailwind 4 needs Safari 16.4+ |
| Node 22 LTS | Node 24+ official binaries require macOS 13.5 |

## Repository layout

```
backend/            FastAPI app, tests (pytest), pyproject
desktop/            React + TypeScript + Tailwind UI (Vite)
desktop/src-tauri/  Tauri 2 Rust shell, config, icons, capabilities
scripts/            setup-dev.sh, doctor.sh (read-only checks)
docs/               architecture, API
.github/workflows/  ci.yml
```

## Resource budget (targets, to be measured in milestone 6)

| Component | RAM |
| --- | --- |
| Tauri shell + UI | 60-100 MB |
| Backend (idle) | 60-90 MB |
| Audio capture + VAD (milestone 2) | 20-40 MB |
| whisper.cpp base.en, offline only | ~390 MB |
| llama.cpp 1-3B Q4, offline only | 1.0-2.2 GB |
