"""Integration tests: real FastAPI app over its HTTP and WebSocket interfaces."""

import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.coach.history import History
from app.config import Settings
from app.main import CLOSE_UNAUTHORIZED, MAX_MESSAGE_BYTES, create_app
from app.secrets import KeyStore
from tests.fakes import (
    GOOD_SCORE,
    KEY_A,
    FakeEngine,
    FakeLlm,
    MemoryKeyring,
    SourceFactory,
    devices,
    silence,
    speech_clip,
)

TOKEN = "t" * 32


def build(clips=None, missing=None, llm=None, realtime=False, screen=None, live_factory=None):
    keyring = MemoryKeyring()
    factory = SourceFactory(clips, missing, realtime=realtime)
    app = create_app(
        Settings(token=TOKEN, port=8765),
        keys=KeyStore(keyring),
        engines=[FakeEngine("deepgram", "Explain a Kubernetes pod.")],
        source_factory=factory,
        list_devices=devices,
        llm_engines=[llm or FakeLlm("mistral")],
        history=History(":memory:"),
        screen=screen,
        live_factory=live_factory,
    )
    return TestClient(app), keyring, factory


@pytest.fixture
def client():
    return build()[0]


def recv_until(ws, kind, limit=200):
    """Server events (level, transcript, warnings) can interleave with replies."""
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind:
            return msg
    raise AssertionError(f"no {kind} message")


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["state"] == "idle"
    assert body["version"]


def test_api_docs_are_disabled(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


@pytest.mark.parametrize("query", ["", "?token=", "?token=wrong", f"?token={TOKEN}x"])
def test_ws_rejects_bad_token(client, query):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/ws{query}") as ws:
            ws.receive_json()
    assert exc.value.code == CLOSE_UNAUTHORIZED


def test_ws_sends_state_on_connect_and_drives_lifecycle(client):
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        first = ws.receive_json()
        assert first["type"] == "state" and first["state"] == "idle"

        for action, expected in [
            ("start", "running"),
            ("pause", "paused"),
            ("resume", "running"),
            ("stop", "stopped"),
        ]:
            ws.send_text(json.dumps({"type": "control", "action": action}))
            msg = recv_until(ws, "state")
            assert msg["state"] == expected
            assert msg["capturing"] is (expected == "running")

    assert client.get("/health").json()["state"] == "stopped"


def test_ws_errors_do_not_drop_the_connection(client):
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        cases = [
            ("not json", "invalid JSON"),
            ("[1,2]", "JSON object"),
            (json.dumps({"type": "control", "action": "explode"}), "unknown action"),
            (json.dumps({"type": "control", "action": "pause"}), "cannot pause while idle"),
            (json.dumps({"type": "set_mode", "mode": "essay"}), "unknown mode"),
            (json.dumps({"type": "nope"}), "unknown message type"),
            ("x" * (MAX_MESSAGE_BYTES + 1), "too large"),
        ]
        for raw, fragment in cases:
            ws.send_text(raw)
            msg = ws.receive_json()
            assert msg["type"] == "error"
            assert fragment in msg["message"]
        ws.send_text(json.dumps({"type": "ping"}))
        assert ws.receive_json() == {"type": "pong"}


def test_ws_set_mode(client):
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "set_mode", "mode": "detailed"}))
        assert ws.receive_json()["mode"] == "detailed"
        ws.send_text(json.dumps({"type": "get_state"}))
        assert ws.receive_json()["mode"] == "detailed"


def test_config_never_returns_keys_and_manages_them():
    client, keyring, _ = build()
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "get_config"}))
        cfg = ws.receive_json()
        assert cfg["keys"] == {
            "deepgram": False,
            "groq": False,
            "mistral": False,
            "anthropic": False,
        }
        assert [e["name"] for e in cfg["llm"]] == ["mistral"]
        assert cfg["devices"] == ["Built-in Microphone", "BlackHole 2ch"]
        assert cfg["sources"]["meeting"] == {"enabled": True, "device": "BlackHole 2ch"}

        ws.send_text(json.dumps({"type": "set_key", "provider": "deepgram", "key": "nope"}))
        assert ws.receive_json()["type"] == "error"
        ws.send_text(json.dumps({"type": "set_key", "provider": "deepgram", "key": KEY_A}))
        cfg = ws.receive_json()
        assert cfg["keys"]["deepgram"] is True
        assert KEY_A not in json.dumps(cfg)
        assert KEY_A in keyring.data.values()

        ws.send_text(json.dumps({"type": "delete_key", "provider": "deepgram"}))
        assert ws.receive_json()["keys"]["deepgram"] is False
        ws.send_text(json.dumps({"type": "delete_key", "provider": "openai"}))
        assert ws.receive_json()["type"] == "error"


def test_start_streams_transcripts_from_both_sources():
    client, _, factory = build({"you": speech_clip(), "meeting": speech_clip()})
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "control", "action": "start"}))
        assert recv_until(ws, "state")["capturing"] is True
        got = {recv_until(ws, "transcript")["source"], recv_until(ws, "transcript")["source"]}
        assert got == {"you", "meeting"}
        ws.send_text(json.dumps({"type": "control", "action": "stop"}))
        assert recv_until(ws, "state")["state"] == "stopped"
    assert all(s.stopped for s in factory.opened)


def test_start_fails_cleanly_without_devices_and_sources_can_change():
    client, _, factory = build(missing={"you", "meeting"})
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "control", "action": "start"}))
        err = recv_until(ws, "error")
        assert "Could not start audio capture" in err["message"]
        ws.send_text(json.dumps({"type": "get_state"}))
        assert recv_until(ws, "state")["state"] == "idle"

        ws.send_text(
            json.dumps(
                {
                    "type": "set_sources",
                    "sources": {
                        "you": {"enabled": False},
                        "meeting": {"enabled": True, "device": "Speakers"},
                    },
                }
            )
        )
        cfg = recv_until(ws, "config")
        assert cfg["sources"] == {
            "you": {"enabled": False, "device": None},
            "meeting": {"enabled": True, "device": "Speakers"},
        }
        ws.send_text(json.dumps({"type": "set_sources", "sources": "bad"}))
        assert recv_until(ws, "error")
    assert factory.opened == []


def test_practice_question_score_and_history_over_websocket():
    client, _, _ = build()
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "get_topics"}))
        topics = recv_until(ws, "topics")
        assert len(topics["topics"]) == 12 and topics["levels"] == ["mid", "senior"]
        ws.send_text(json.dumps({"type": "next_question", "topic": "terraform"}))
        q = recv_until(ws, "question")
        assert q["topic"] == "terraform" and q["text"]
        ws.send_text(json.dumps({"type": "set_mode", "mode": "coding"}))
        recv_until(ws, "state")
        ws.send_text(
            json.dumps(
                {
                    "type": "score_answer",
                    "request_id": "a1",
                    "question_id": q["id"],
                    "answer": "remote state with locking",
                }
            )
        )
        assert recv_until(ws, "scoring")["request_id"] == "a1"
        score = recv_until(ws, "score")
        assert score["request_id"] == "a1" and score["score"] == 7 and score["mode"] == "coding"
        ws.send_text(json.dumps({"type": "get_history"}))
        hist = recv_until(ws, "history")
        assert hist["attempts"][0]["id"] == score["attempt_id"]
        assert hist["stats"] == [{"topic": "terraform", "count": 1, "average": 7.0}]
        ws.send_text(json.dumps({"type": "get_attempt", "id": score["attempt_id"]}))
        assert recv_until(ws, "attempt")["answer"] == "remote state with locking"
        ws.send_text(json.dumps({"type": "delete_history"}))
        assert recv_until(ws, "history")["attempts"] == []
        ws.send_text(json.dumps({"type": "score_answer", "request_id": "a2", "answer": ""}))
        assert "answer first" in recv_until(ws, "error")["message"]


LIVE_REPLY = json.dumps(
    {
        "is_question": True,
        "question": "What is a Kubernetes pod?",
        "answer": "A pod is the smallest deployable unit: containers sharing network and storage.",
        "key_points": ["smallest unit", "shared network namespace"],
        "example": "",
    }
)


CHAT_REPLY = "A pod is the smallest deployable unit.\n\n**Key points**\n- shared network"


def until_all(ws, kinds, limit=300):
    """Collect the first message of each kind; events from other tasks may interleave."""
    seen = {}
    for _ in range(limit):
        msg = ws.receive_json()
        seen.setdefault(msg["type"], []).append(msg)
        if all(k in seen for k in kinds):
            return seen
    raise AssertionError(f"missing {set(kinds) - set(seen)}")


def test_question_detected_from_meeting_audio_lands_in_chat():
    from tests.fakes import FakeLlm

    # Real-time audio: the interviewer speaks, then there is silence while we wait.
    clip = np.concatenate([speech_clip(), silence(2.0)])
    client, _, _ = build(
        {"meeting": clip}, missing={"you"}, llm=FakeLlm("mistral", CHAT_REPLY), realtime=True
    )
    # The fake STT engine returns "Explain a Kubernetes pod." for every segment.
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "control", "action": "start"}))
        seen = until_all(ws, ["transcript", "chat_message", "chat_done"])
        question, answer = seen["chat_message"][:2]
        assert question["role"] == "interviewer" and question["text"] == "Explain a Kubernetes pod."
        assert answer["role"] == "assistant" and answer["reply_to"] == question["id"]
        done = seen["chat_done"][0]
        assert done["id"] == answer["id"] and done["text"].startswith("A pod is")
        assert done["engine"] == "mistral" and done["status"] == "done"
        ws.send_text(json.dumps({"type": "control", "action": "stop"}))
        recv_until(ws, "state")


def test_typed_question_history_and_clear():
    from tests.fakes import FakeLlm

    llm = FakeLlm("mistral", CHAT_REPLY)
    client, _, _ = build(llm=llm)
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "chat_send", "text": "What is a pod?"}))
        seen = until_all(ws, ["chat_ack", "chat_done"])
        assert seen["chat_message"][0] == {**seen["chat_message"][0], "role": "user"}
        ws.send_text(json.dumps({"type": "chat_send", "text": "Shorter please"}))
        until_all(ws, ["chat_ack", "chat_done"])
        # the follow-up sees the earlier turns
        assert "What is a pod?" in llm.requests[-1].user
        assert "A pod is the smallest" in llm.requests[-1].user
        ws.send_text(json.dumps({"type": "chat_history"}))
        history = recv_until(ws, "chat_history")["messages"]
        assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant"]
        ws.send_text(json.dumps({"type": "chat_send", "text": "   "}))
        assert recv_until(ws, "error")["message"] == "Type a question first."
        ws.send_text(json.dumps({"type": "chat_stop", "id": 999}))
        assert recv_until(ws, "chat_stopping")["ok"] is False
        ws.send_text(json.dumps({"type": "chat_clear"}))
        recv_until(ws, "chat_cleared")
        ws.send_text(json.dumps({"type": "chat_history"}))
        assert recv_until(ws, "chat_history")["messages"] == []


def test_manual_ask_and_toggle():
    from tests.fakes import FakeLlm

    client, _, _ = build(llm=FakeLlm("mistral", LIVE_REPLY))
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "ask_question", "text": "What is a pod?"}))
        ack = recv_until(ws, "live_ack")
        assert recv_until(ws, "live_answer")["id"] == ack["id"]
        ws.send_text(json.dumps({"type": "set_live", "enabled": False}))
        assert recv_until(ws, "config")["live_enabled"] is False
        ws.send_text(json.dumps({"type": "ask_question", "text": 5}))
        assert recv_until(ws, "error")
        ws.send_text(json.dumps({"type": "reset_live"}))
        assert recv_until(ws, "live_reset")
    assert GOOD_SCORE  # practice scoring stays available alongside live answers


def test_screen_analysis_end_to_end():
    from pathlib import Path

    from tests.fakes import FakeLlm

    discarded = []

    async def capture():
        return Path("fake-window.png"), "Google Chrome"

    screen = {
        "capture": capture,
        "capture_window": capture,
        "ocr": lambda path: (
            "Given an array of integers, return indices of two numbers that add up to target."
        ),
        "discard_image": discarded.append,
        "prepare": lambda path: (b"jpg", "image/jpeg"),
    }
    llm = FakeLlm("mistral", LIVE_REPLY)
    client, _, _ = build(llm=llm, screen=screen)
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        for kind, msg in (("window", "analyze_screen"), ("region", "solve_screen")):
            ws.send_text(json.dumps({"type": msg}))
            assert recv_until(ws, "screen_started")["kind"] == kind
            seen = until_all(ws, ["chat_message", "chat_done", "screen_done"])
            card, answer = seen["chat_message"][:2]
            assert card["role"] == "screen"
            assert card["text"].startswith("Given an array of integers")
            assert answer["reply_to"] == card["id"]
            done = seen["chat_done"][0]
            assert done["id"] == answer["id"] and done["text"].startswith("A pod is")
    assert discarded == [Path("fake-window.png")] * 2  # screenshots never outlive OCR
    assert all(req.image == b"jpg" for req in llm.requests)


def test_practice_sessions_and_profile_over_websocket():
    from tests.fakes import FakeLlm

    llm = FakeLlm("mistral", GOOD_SCORE)
    client, _, _ = build(llm=llm)
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        # profile
        ws.send_text(json.dumps({"type": "set_profile", "resume": "Ved, CKA", "job": "SRE"}))
        assert recv_until(ws, "profile") == {"type": "profile", "resume": "Ved, CKA", "job": "SRE"}
        ws.send_text(json.dumps({"type": "set_profile", "resume": 5}))
        assert recv_until(ws, "error")
        # practice in the chat
        ws.send_text(json.dumps({"type": "practice_next", "topic": "docker", "level": None}))
        seen = until_all(ws, ["chat_ack", "chat_message"])
        q = seen["chat_message"][0]
        assert q["role"] == "practice" and q["practice"]["topic"] == "docker"
        ws.send_text(
            json.dumps({"type": "practice_score", "id": q["id"], "answer": "Layers are cached."})
        )
        done = until_all(ws, ["chat_done"])["chat_done"][0]
        assert done["score"]["feedback"]
        # a typed question uses the profile
        llm.reply = "Answer."
        ws.send_text(json.dumps({"type": "chat_send", "text": "Tell me about yourself"}))
        until_all(ws, ["chat_done"])
        assert "Resume:\nVed, CKA" in llm.requests[-1].user
        # history of interviews
        ws.send_text(json.dumps({"type": "session_list"}))
        listed = recv_until(ws, "sessions")
        assert listed["current"] == listed["sessions"][0]["id"]
        assert listed["practice"][0]["topic"] == "docker"
        ws.send_text(json.dumps({"type": "session_get", "id": listed["current"]}))
        got = recv_until(ws, "session")
        assert [m["role"] for m in got["messages"]][:3] == ["practice", "user", "assistant"]
        ws.send_text(json.dumps({"type": "session_get", "id": 999}))
        assert "history" in recv_until(ws, "error")["message"]
        ws.send_text(json.dumps({"type": "session_delete", "id": listed["current"]}))
        assert recv_until(ws, "sessions")["sessions"] == []


class ScriptedLive:
    """Stands in for Deepgram live: plays scripted events once audio arrives."""

    instances = []

    def __init__(self, on_event, script, fail_start=None):
        self.on_event, self.script, self.fail_start = on_event, list(script), fail_start
        self.chunks = 0
        self.closed = False
        self.speaking = False
        ScriptedLive.instances.append(self)

    async def start(self):
        if self.fail_start:
            raise self.fail_start

    def send(self, chunk):
        import asyncio

        self.chunks += 1
        if self.chunks == 3:
            asyncio.get_running_loop().create_task(self._play())

    async def _play(self):
        for ev in self.script:
            await self.on_event(ev)

    async def close(self):
        self.closed = True


LIVE_SCRIPT = [
    {"kind": "interim", "text": "How would you"},
    {"kind": "interim", "text": "How would you roll back a failed upgrade"},
    {
        "kind": "final",
        "text": "How would you roll back a failed upgrade?",
        "start": 0.4,
        "duration": 2.3,
    },
    {"kind": "pause"},
]


def test_live_captions_post_the_question_without_waiting():
    from tests.fakes import FakeLlm

    ScriptedLive.instances.clear()
    client, _, _ = build(
        {"meeting": speech_clip()},
        missing={"you"},
        llm=FakeLlm("mistral", "Keep the old node pool."),
        live_factory=lambda on_event: ScriptedLive(on_event, LIVE_SCRIPT),
    )
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "control", "action": "start"}))
        seen = until_all(ws, ["caption", "transcript", "chat_message", "chat_done"])
        assert [c["text"] for c in seen["caption"]][:2] == [
            "How would you",
            "How would you roll back a failed upgrade",
        ]
        t = seen["transcript"][0]
        assert t["engine"] == "deepgram-live" and t["source"] == "meeting"
        q = seen["chat_message"][0]
        assert (
            q["role"] == "interviewer" and q["text"] == "How would you roll back a failed upgrade?"
        )
        ws.send_text(json.dumps({"type": "control", "action": "stop"}))
        recv_until(ws, "state")
    live = ScriptedLive.instances[0]
    assert live.chunks >= 3 and live.closed  # meeting audio went to the stream, which closed


def test_live_stream_failure_falls_back_to_standard_transcription():
    ScriptedLive.instances.clear()
    script = [{"kind": "error", "message": "Deepgram live stream closed: ConnectionClosed"}]
    clip = np.concatenate([silence(0.5), speech_clip(), silence(1.0)])
    client, _, _ = build(
        {"meeting": clip},
        missing={"you"},
        realtime=True,
        live_factory=lambda on_event: ScriptedLive(on_event, script),
    )
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "control", "action": "start"}))
        err = recv_until(ws, "stt_error")
        assert "Switched to standard transcription" in err["message"]
        t = recv_until(ws, "transcript")  # the rest of the clip goes through the old path
        assert t["engine"] == "deepgram" and t["text"] == "Explain a Kubernetes pod."
        ws.send_text(json.dumps({"type": "control", "action": "stop"}))
        recv_until(ws, "state")


def test_live_start_failure_warns_and_toggle_and_tap_to_answer():
    from app.stt.base import AuthFailed
    from tests.fakes import FakeLlm

    # Silence: nothing is detected on its own, so only the tapped question gets answered.
    client, _, _ = build(
        {"meeting": silence(1.0)},
        missing={"you"},
        llm=FakeLlm("mistral", "An answer."),
        live_factory=lambda on_event: ScriptedLive(
            on_event, [], fail_start=AuthFailed("Deepgram rejected the API key")
        ),
    )
    with client.websocket_connect(f"/ws?token={TOKEN}") as ws:
        ws.receive_json()
        ws.send_text(json.dumps({"type": "get_config"}))
        cfg = recv_until(ws, "config")
        assert cfg["live_stt"] is True and cfg["live_stt_active"] is False
        ws.send_text(json.dumps({"type": "control", "action": "start"}))
        warnings = [recv_until(ws, "warning")["message"] for _ in range(2)]
        assert any(
            "Live captions unavailable (Deepgram rejected the API key)" in w for w in warnings
        )
        ws.send_text(json.dumps({"type": "control", "action": "stop"}))
        recv_until(ws, "state")
        ws.send_text(json.dumps({"type": "set_live_stt", "enabled": False}))
        assert recv_until(ws, "config")["live_stt"] is False
        # tap Answer on the caption
        ws.send_text(json.dumps({"type": "ask_heard", "text": "so how do you size node pools"}))
        seen = until_all(ws, ["chat_ack", "chat_done"])
        q = next(m for m in seen["chat_message"] if m["id"] == seen["chat_ack"][0]["id"])
        assert q["role"] == "interviewer" and q["text"] == "so how do you size node pools"
        ws.send_text(json.dumps({"type": "ask_heard", "text": " "}))
        assert recv_until(ws, "error")["message"] == "Nothing heard to answer yet."
