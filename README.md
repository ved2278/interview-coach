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
| 2. Audio + STT | Mic + BlackHole capture, voice detection, Deepgram / Groq / whisper.cpp, live transcript, Keychain keys | **Done** |
| 3. Practice coach | 96-question bank (12 topics), spoken-answer scoring, model answers, history | **Done** |
| 4. Screen solver | ⌘⇧2 region capture, on-device Apple Vision OCR, coding answers in the existing pane | **Done** |
| 5. Live copilot | Interviewer question detection from meeting audio, automatic answers in the existing pane | **Done** |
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
./scripts/setup-dev.sh          # creates backend/.venv and desktop/node_modules, runs tests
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
| ⌘⇧2 | Select a screen area and answer the question in it |

The window's close button hides it to the menu bar; quit from the menu-bar icon or ⌘Q.

## Speech-to-text setup (free)

1. **Meeting audio:** install BlackHole 2ch, then in Audio MIDI Setup create a Multi-Output
   Device with *Built-in Output* + *BlackHole 2ch* (drift correction on BlackHole). Set the
   meeting app's speaker to it. Use headphones so the mic doesn't hear the meeting twice.
2. **Keys:** in ⚙︎ Settings paste a **Deepgram** key ($200 one-time free credit, no card) and/or
   a **Groq** key (free daily limit). They are stored in the macOS Keychain.
3. **Offline (optional):** `backend/.venv/bin/pip install -e "backend[offline]"` adds
   whisper.cpp as a last-resort engine (builds native code; slow on a 2017 Air).
4. The first Start asks for **microphone permission** (in dev mode it is requested for
   Terminal). Allow it in System Preferences → Security & Privacy → Microphone.

## Practice coach

Pick a topic and level, press **New question**, press **Start** and answer out loud: your words
fill the answer box (or type). **Score answer** returns a score out of 10, what you covered, what
you missed, coaching feedback and a model answer whose length follows the Short / Detailed /
Coding switch (Coding adds exact commands or code). **History** shows your average per topic;
delete single attempts or everything. History is a local SQLite file
(`~/Library/Application Support/InterviewCoach/coach.db`, owner-only permissions).

AI engines, tried in order: **Mistral** (free Experiment plan, turn off data training in
Admin → Privacy), **Groq** (free daily limit), **Claude** (optional, paid). Questions live in
`backend/app/knowledge/questions/*.json`: add your own in the same format.

## Live answers

While **Start** is on, the app listens to the meeting audio (BlackHole). When the interviewer
finishes a question (a sentence ending in `?`, or one starting with words like *how, what,
explain, tell me about*, followed by about a second of quiet), it appears at once in the lower
pane, followed a few seconds later by a short spoken-style answer, key points and, for
technical questions, a practical example. Small talk ("can you hear me?") and repeats are
skipped. The Short / Detailed / Coding switch sets the answer length. Earlier questions stay
below the newest one; **New question** returns the pane to practice. The window itself (size,
position, transparency, always-on-top, screen-share visibility) is unchanged.

## Screen solver

Press **⌘⇧2** anywhere and drag over a question, coding problem, error message or config
(the normal macOS selection crosshair; Esc cancels). Apple Vision reads the text on your Mac,
the screenshot is deleted straight away, and only the text goes to the AI engine. The lower
pane shows **From screen** with a one-line summary, the approach (with time and space
complexity for coding problems), key points such as edge cases, and complete code in the
example. The Short / Detailed / Coding switch sets the explanation length.

First use: macOS asks for **Screen Recording** permission (System Preferences → Security &
Privacy → Privacy → Screen Recording). While developing, allow **Terminal** (the app runs
from it), then restart the app. Without it, the selection contains only the desktop and you'll
see "No text found".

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
runner), Releases and Pages. Speech-to-text uses Deepgram's one-time $200 free credit
(~43,000 minutes of Nova-3, per Deepgram's pricing page), then Groq's free tier, then offline
Whisper. Paid APIs are optional and off by default. Apple code signing (US$99/year) is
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
