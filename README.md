# Interview Coach

A lightweight macOS desktop app for **DevOps / SRE interview practice**, built to run on a
2017 Intel MacBook Air with macOS Monterey and 8 GB RAM.

- **Practice coach** — asks real Azure, AKS, Terraform, CI/CD, Linux and SRE questions, transcribes
  your spoken answer, and scores it against a production-level reference answer.
- **Screen problem solver** — OCRs a coding problem or diagram you select and explains an approach.
- **Disclosed live copilot** — live transcript, question detection and short / detailed / coding
  answers, for sessions where AI assistance is permitted or where you are the interviewer.

> **Visible by design.** The assistant window is never hidden from screen sharing or recording,
> and there is no "stealth" mode. A menu-bar indicator (● REC) shows whenever capture is running.
> Use it for practice, or only where everyone in the session has agreed to AI assistance.

## Status

| Milestone | Scope | State |
| --- | --- | --- |
| 1. Skeleton + CI | Tauri shell, floating window, tray indicator, shortcuts, FastAPI backend, CI | **Done** |
| 2. Audio + STT | Mic + BlackHole capture, VAD, Groq Whisper / whisper.cpp, live transcript | Next |
| 3. Practice coach | Question bank, knowledge packs, answer scoring | Planned |
| 4. Screen solver | Region capture, Apple Vision OCR, coding answers | Planned |
| 5. Live copilot | Question detection, 3 answer modes, history, Keychain keys | Planned |
| 6. Package + release | Bundled backend, .dmg via GitHub Actions, GitHub Release | Planned |

## Requirements (tested target)

| | Version |
| --- | --- |
| Mac | Intel x86_64 (MacBookAir7,2), 8 GB RAM |
| macOS | 12.7.6 Monterey (minimum 12.0) |
| Xcode Command Line Tools | 14.2 |
| Python | 3.11+ |
| Node.js | 22 LTS (Node 24+ prebuilt binaries need macOS 13.5) |
| Rust | stable, `x86_64-apple-darwin` |

Check a machine without changing anything: `bash scripts/doctor.sh`

## Quick start

```bash
git clone https://github.com/ved2278/interview-coach.git
cd interview-coach
bash scripts/setup-dev.sh          # creates backend/.venv and desktop/node_modules, runs tests
cd desktop && npm run tauri dev    # first run compiles Rust: ~15-25 min on a 2017 Air
```

The app opens a small always-on-top window and a menu-bar icon. It starts the Python backend on a
random `127.0.0.1` port with a fresh token each launch, and stops it when you quit (or within ~2 s
if the app crashes).

| Shortcut | Action |
| --- | --- |
| ⌘⇧Space | Start / Pause / Resume |
| ⌘⇧X | Stop |
| ⌘⇧H | Show / hide the window |

## Tests

```bash
cd backend && .venv/bin/pytest && .venv/bin/ruff check .
cd desktop && npm run typecheck && npm test
cd desktop/src-tauri && cargo test && cargo clippy --all-targets -- -D warnings
```

CI (`.github/workflows/ci.yml`) runs all of the above, builds the `.app` on GitHub's
`macos-15-intel` runner and checks the binary targets x86_64 / macOS 12.0, and scans history for
secrets with gitleaks.

## Cost

Everything here is free for a public repository: GitHub Actions (including the macOS Intel
runner), Releases and Pages. From milestone 2 the default AI engine is Groq's free tier
(rate-limited); paid APIs are optional and off by default. Apple code signing (US$99/year) is
skipped, so the first launch of a release build needs right-click → Open.

## Security

- Backend binds to `127.0.0.1` only; WebSocket requires the per-launch token (close code 4401).
- No API keys in the repo or in `.env` files; from milestone 2 keys live in the macOS Keychain.
- `.gitignore` blocks `.env*`, and CI runs gitleaks on every push.

## Docs

- [Architecture](docs/architecture.md)
- [Backend API](docs/api.md)

## License

MIT
