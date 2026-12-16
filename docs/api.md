# Backend API (milestone 3)

The backend listens on `127.0.0.1:<IC_PORT>` only.

## Environment

| Variable | Required | Meaning |
| --- | --- | --- |
| `IC_TOKEN` | yes, ≥16 chars | Per-launch secret; the desktop app generates 64 hex chars |
| `IC_PORT` | no (8765) | 1024-65535 |
| `IC_PARENT_PID` | no | Backend exits if this process goes away |

## HTTP

`GET /health` → `{"status":"ok","version":"0.1.0","state":"idle"}`

Interactive docs and the OpenAPI schema are disabled.

## WebSocket `/ws?token=<IC_TOKEN>`

A wrong or missing token closes the socket with code **4401**. On connect the server sends the
current state. Each client message gets exactly one reply.

### Client → server

| Message | Effect |
| --- | --- |
| `{"type":"control","action":"start"\|"pause"\|"resume"\|"stop"}` | Session transition |
| `{"type":"set_mode","mode":"short"\|"detailed"\|"coding"}` | Answer style |
| `{"type":"get_state"}` | Current state |
| `{"type":"ping"}` | `{"type":"pong"}` |
| `{"type":"get_config"}` | `config` (below) |
| `{"type":"set_key","provider":"deepgram"\|"groq","key":"…"}` | Saves to the macOS Keychain; replies `config` |
| `{"type":"delete_key","provider":"deepgram"\|"groq"}` | Removes it; replies `config` |
| `{"type":"set_sources","sources":{"you":{"enabled":true,"device":null},"meeting":{"enabled":true,"device":"BlackHole 2ch"}}}` | Audio inputs (`null` = system default); applied live; replies `config` |

### Server → client

```json
{"type":"state","state":"running","mode":"short","capturing":true,"active_seconds":12.5}
{"type":"error","message":"cannot pause while idle"}
```

Pushed by the server while capturing (any order, interleaved with replies):

```json
{"type":"level","source":"you","db":-32.5}
{"type":"transcript","source":"meeting","text":"How would you…","engine":"deepgram","at":1765850000.12,"duration":2.4}
{"type":"stt_error","message":"Speech-to-text unavailable: deepgram: Deepgram credit used up"}
{"type":"warning","message":"Meeting audio: 'BlackHole 2ch' not found…"}
```

`config` never contains key values, only whether each is set:

```json
{"type":"config","keys":{"deepgram":true,"groq":false},
 "engines":[{"name":"deepgram","configured":true,"cooling_down_s":0,"last_error":null}],
 "devices":["Built-in Microphone","BlackHole 2ch"],"audio_error":null,
 "sources":{"you":{"enabled":true,"device":null},"meeting":{"enabled":true,"device":"BlackHole 2ch"}}}
```

## Audio pipeline

Mic and meeting audio (BlackHole) → 16 kHz mono → voice detection (adaptive noise floor;
segments 0.4–15 s, at least 250 ms of voice) → speech-to-text, trying **Deepgram → Groq →
offline whisper.cpp**; an engine that hits a limit or rejects its key is skipped for a while
(`cooling_down_s`). Audio stays in memory and is never written to disk. Pause/Stop close the
devices immediately; speech already captured still finishes.

## Practice coach messages

| Client → server | Reply |
| --- | --- |
| `{"type":"get_topics"}` | `{"type":"topics","topics":[{"id","name","count"}],"levels":["mid","senior"]}` |
| `{"type":"next_question","topic":"kubernetes"\|null,"level":"mid"\|"senior"\|null}` | `{"type":"question","id","topic","topic_name","level","text"}` (avoids the last 40) |
| `{"type":"score_answer","request_id":"r1","question_id":"k8s-01","answer":"…"}` | `{"type":"scoring","request_id"}` at once; later `score` or `score_error` (same `request_id`) |
| `{"type":"get_history","limit":50}` | `{"type":"history","attempts":[…],"stats":[{"topic","count","average"}]}` |
| `{"type":"get_attempt","id":3}` | `{"type":"attempt", … , "answer", "result"}` |
| `{"type":"delete_history","id":3}` or without `id` (all) | `history` |

`score`: `{"type":"score","request_id","attempt_id","question_id","question","mode","engine","score":0-10,"covered":[…],"missed":[…],"feedback","model_answer"}`.
The answer mode is the session's Short / Detailed / Coding setting. A question unknown to the bank
can be scored by sending `question` (text) instead of `question_id`.

## Interview chat messages

Detected questions, typed messages and screen problems all become chat messages with one shared
history (`role`: `interviewer`, `user`, `screen`, `assistant`).

| Client → server | Reply |
| --- | --- |
| `{"type":"chat_send","text":"…"}` | `{"type":"chat_ack","id"}`, then the events below |
| `{"type":"chat_stop","id":<answer id>}` | `{"type":"chat_stopping","id","ok"}`; the answer ends with `status:"stopped"` |
| `{"type":"chat_clear"}` | `{"type":"chat_clear_ok"}` plus `{"type":"chat_cleared"}` to every window |
| `{"type":"chat_history"}` | `{"type":"chat_history","session_id","messages":[…]}` (sent by the UI on every connect) |
| `{"type":"practice_next","topic":…\|null,"level":…\|null}` | `chat_ack`; a `chat_message` with `role:"practice"` and `practice:{id,topic,topic_name,level}` |
| `{"type":"practice_score","id":<practice message id>,"answer":"…"}` | `chat_ack`; your answer (`role:"user"`, `practice:{answer_to}`), then an answer whose `chat_done` has `score:{score,covered,missed,feedback,model_answer}` |
| `{"type":"session_list"}` | `{"type":"sessions","sessions":[{id,started,updated,title,questions}],"current","practice":[{topic,count,average}]}` |
| `{"type":"session_get","id":1}` | `{"type":"session","id","started","updated","title","messages":[…],"transcript":[{at,source,text}]}` |
| `{"type":"session_delete","id":1}` or without `id` (all) | `sessions` |
| `{"type":"ask_heard","text":"…"}` (Answer on the caption) | `chat_ack`; the text is posted as an interviewer question and answered |
| `{"type":"set_live_stt","enabled":false}` | `config` with `live_stt` (applies from the next start) and `live_stt_active` |
| `{"type":"get_profile"}` / `{"type":"set_profile","resume":"…","job":"…"}` | `{"type":"profile","resume","job"}` (stored only on the Mac, 20,000 characters each) |

Server events: `{"type":"chat_message","id","role","text","at","reply_to"?,"status"?}` for every
new message (an answer starts with `status:"streaming"` and empty text);
`{"type":"chat_delta","id","text"}` for each piece of a streaming answer;
`{"type":"chat_done","id","text","status","engine","ms","solution"?,"title"?}` with the full text;
`{"type":"chat_error","id","message","text"}` keeping any words already written.
`{"type":"caption","source":"meeting","text"}` carries the live words while the interviewer
talks (Deepgram streaming); the finished sentence still arrives as a `transcript` with
`engine:"deepgram-live"`.

## Live copilot messages (earlier API, still supported)

Meeting-audio transcripts are checked for interviewer questions automatically (on by default).

| Client → server | Reply |
| --- | --- |
| `{"type":"ask_question","text":"…"}` | `{"type":"live_ack","id"}`, then the events below |
| `{"type":"set_live","enabled":false}` | `config` (with `live_enabled`) |
| `{"type":"reset_live"}` | `{"type":"live_reset"}` (forgets the conversation context) |
| `{"type":"analyze_screen"}` (Analyze Screen button) | `{"type":"screen_started","kind":"window"}`; then `screen_cancelled`, `error`, or a `live_question` with `"source":"screen"` followed by `live_answer` / `live_error`; always ends with `{"type":"screen_done"}` |
| `{"type":"solve_screen"}` (⌘⇧2) | same, with `"kind":"region"` (drag over an area first) |

Server events: `{"type":"live_question","id","text","at","manual"}` as soon as a question is
detected; then `{"type":"live_answer","id","question","answer","key_points":[…],"example","engine","mode"}`,
`{"type":"live_error","id","message"}`, or `{"type":"live_dismissed","id"}` (the model judged it
was not a question).

A screen `live_answer` also has `"solution": {"problem","language","extracted_code","code","steps":[…],
"time_complexity","space_complexity","examples":[{"input","output","explanation"}],"edge_cases":[…]}`.

### Transitions

| From | start | pause | resume | stop |
| --- | --- | --- | --- | --- |
| idle | running | – | – | – |
| running | – | paused | – | stopped |
| paused | – | – | running | stopped |
| stopped | running (timer resets) | – | – | – |

`capturing` is true only in `running`; later milestones start and stop audio/screen capture on
exactly this flag. Messages over 64 KB are rejected.
