"""Integration tests: real FastAPI app over its HTTP and WebSocket interfaces."""

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import CLOSE_UNAUTHORIZED, MAX_MESSAGE_BYTES, create_app
from app.secrets import KeyStore
from tests.fakes import KEY_A, FakeEngine, MemoryKeyring, SourceFactory, devices, speech_clip

TOKEN = "t" * 32


def build(clips=None, missing=None):
    keyring = MemoryKeyring()
    factory = SourceFactory(clips, missing)
    app = create_app(
        Settings(token=TOKEN, port=8765),
        keys=KeyStore(keyring),
        engines=[FakeEngine("deepgram", "Explain a Kubernetes pod.")],
        source_factory=factory,
        list_devices=devices,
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
        assert cfg["keys"] == {"deepgram": False, "groq": False}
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
