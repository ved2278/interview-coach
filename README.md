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
| 5. Live copilot | Interviewer question detection, single chat screen, streaming answers, typed follow-ups | **Done** |
| 6. Package + release | Bundled backend (PyInstaller), .dmg via GitHub Actions, GitHub Release on tags | **Done** (first .dmg built on your first run) |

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

Press **Practice** in the chat header: pick a topic and level and press **New question**. The
question appears in the chat; answer out loud (with Start Interview on) or type it, then press
**Score answer** (or Enter while typing). The score card shows a score out of 10, what you
covered and missed, feedback and a model answer whose length follows the Short / Detailed /
Coding switch. Averages per topic are under **History**.

AI engines, tried in order: **Mistral** (free Experiment plan, turn off data training in
Admin → Privacy), **Groq** (free daily limit), **Claude** (optional, paid). Questions live in
`backend/app/knowledge/questions/*.json`: add your own in the same format.

## Interview chat

The window is one ChatGPT-style conversation. Press **Start Interview** and the app listens to
the meeting audio (BlackHole). When the interviewer finishes a question (a sentence ending in
`?`, or one starting with words like *how, what, explain, tell me about*, followed by about a
second of quiet), it is posted in the chat at once and the answer streams in below it, word by
word, as Markdown with key points and code blocks. Small talk and repeats within 90 seconds are
skipped; a one-line live caption above the input shows what is being heard.

**Live captions (faster answers, on by default):** with a Deepgram key, the meeting audio is
streamed to Deepgram's live API while you listen, so the caption fills in word by word and a
question is posted as soon as the interviewer stops: right away when it ends in "?", otherwise
after about a second of silence (previously about 2.5 to 3 seconds). If the live stream can't
start or drops, the app switches back to the standard transcription by itself. Tap **Answer**
next to the caption to answer what it shows when a question wasn't picked up. Turn streaming
off in Settings (Speech) if you'd rather send only speech segments; it uses a little more
Deepgram credit because the whole meeting audio is streamed.

Type in the box at the bottom (Enter sends, Shift+Enter adds a line) to ask anything the
detection missed, or to follow up on the last answer ("shorter", "add a Terraform example",
"now in Java"): spoken, typed and on-screen questions share one history. **Stop** ends an
answer early, **Copy** copies it, **Clear** starts a new conversation. The Short / Detailed /
Coding switch sets the answer length. If a provider fails before the first word, the next one
(Mistral, then Groq, then Claude) answers instead.

**History** lists every saved interview (newest first): open one to read its conversation and
its full transcript (everything heard from you and the meeting), or delete one or all. **New**
starts a fresh conversation; the previous one stays in History. Everything is saved in
`~/Library/Application Support/InterviewCoach/coach.db` (owner-only permissions).

**About you** (in Settings): paste your resume and the job description once. They are stored
only on your Mac (`profile.json`, owner-only) and sent with each question to your AI provider,
so "tell me about yourself" and project questions use your real background.

The window itself (size, position, transparency, always-on-top, screen-share visibility) is
unchanged.

## Screen solver

**Analyze Screen** (button beside the chat input): click it while a coding problem
is open in another window (browser, editor, PDF). The app captures that window (the one you were
just using; never Interview Coach itself) and reads its text on your Mac with Apple Vision. The
screenshot is shrunk and sent with the text to a vision-capable AI, then deleted from disk at once.
The lower pane shows:

- the detected problem, the language, time and space complexity
- an approach in steps, and complete solution code (bugs in on-screen code are fixed)
- example input/output, edge cases, and a short "how to explain it"
- the code that was found on screen (collapsed)

Python, Java, JavaScript, TypeScript, C, C++, C#, Go, Rust, Kotlin, SQL, Bash and other
languages are supported. The language comes from the code or editor on screen, then from the
problem, else Python. **⌘⇧2** does the same for an area you drag over.

AI engines with screenshots: Mistral `mistral-medium-2508`, Groq `qwen/qwen3.8-27b`, Claude.
If a model refuses the image, the request is retried with the on-screen text only.

First use: macOS asks for **Screen Recording** permission (System Preferences → Security &
Privacy → Privacy → Screen Recording). While developing, allow **Terminal** (the app runs from
it), then restart the app. Without it you'll see "No text found on screen".

Try it with `docs/screen-test/problems.html` (8 problems in 8 languages); the verified answers
are in `docs/screen-test/ANSWERS.md`.

## Install the Mac app

Interview Coach is also built as a normal Mac app (`.dmg`) for Intel Macs on macOS 12 Monterey or
later: no Terminal, Python or Node needed to run it.

1. Download `Interview Coach_<version>_x64.dmg` from the repository's **Releases** page (or from
   the latest **Release (macOS app)** run under **Actions**).
2. Open the `.dmg` and drag **Interview Coach** to **Applications**.
3. First launch: the app isn't signed with a paid Apple Developer ID, so macOS says it "can't be
   opened because Apple cannot check it". Right-click (or Control-click) the app in Applications,
   choose **Open**, then **Open** again. You only do this once. (Terminal alternative:
   `xattr -dr com.apple.quarantine "/Applications/Interview Coach.app"`.)
4. Permissions, asked the first time each is needed:
   - **Microphone**: when you press Start Interview ("Interview Coach would like to access the
     microphone" → OK). If it never asks and the meeting bar stays flat, run
     `tccutil reset Microphone io.github.ved2278.interviewcoach`, reopen the app and press
     Start Interview again.
   - **Screen Recording** (for Analyze Screen): System Preferences → Security & Privacy → Privacy →
     Screen Recording → tick **Interview Coach**, then quit and reopen the app.
   - **Keychain**: the app may ask to use the keys you saved while developing; choose
     **Always Allow**.

The app uses the same keys (Keychain), history and About you as the development version.

**After installing an update:** the app isn't signed with a paid Apple Developer ID, so macOS
ties Screen Recording and Microphone permission to each exact build. Ticking or unticking the old
entry doesn't help; reset it instead. Quit Interview Coach, then run:

```
tccutil reset ScreenCapture io.github.ved2278.interviewcoach
tccutil reset Microphone io.github.ved2278.interviewcoach
```

Open the app, press Analyze Screen, choose **Open System Preferences**, tick Interview Coach,
then quit and reopen it. Press Start Interview and allow the microphone. If Screen Recording still
fails, restart the Mac once (macOS sometimes only re-adds a removed app after a restart).

**Logs:** `~/Library/Logs/InterviewCoach/backend.log` (also visible in Console.app). It records
steps and sizes only, never transcripts, screen text or keys.

### Making a release

1. Set the version in `desktop/src-tauri/tauri.release.conf.json`, `backend/pyproject.toml` and
   `backend/app/__init__.py` (for example `0.3.1`) and commit.
2. Tag and push: `git tag v0.3.1 && git push origin v0.3.1`.
3. The **Release (macOS app)** workflow freezes the backend with PyInstaller (python.org Python
   3.11, macOS 12 wheels), builds the app and `.dmg` on an Intel runner, checks that every
   binary inside supports x86_64 and macOS 12, and publishes the `.dmg` as a GitHub Release.
   You can also run it by hand from **Actions** to get the `.dmg` without a release.

To build the frozen backend locally: `PYTHON=python3.11 scripts/build-backend.sh`.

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
