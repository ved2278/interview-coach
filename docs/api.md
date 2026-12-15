# Backend API (milestone 1)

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

### Server → client

```json
{"type":"state","state":"running","mode":"short","capturing":true,"active_seconds":12.5}
{"type":"error","message":"cannot pause while idle"}
```

### Transitions

| From | start | pause | resume | stop |
| --- | --- | --- | --- | --- |
| idle | running | – | – | – |
| running | – | paused | – | stopped |
| paused | – | – | running | stopped |
| stopped | running (timer resets) | – | – | – |

`capturing` is true only in `running`; later milestones start and stop audio/screen capture on
exactly this flag. Messages over 64 KB are rejected.
