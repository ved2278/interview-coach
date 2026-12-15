"""Integration tests: real FastAPI app over its HTTP and WebSocket interfaces."""

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import CLOSE_UNAUTHORIZED, MAX_MESSAGE_BYTES, create_app

TOKEN = "t" * 32


@pytest.fixture
def client():
    return TestClient(create_app(Settings(token=TOKEN, port=8765)))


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
            msg = ws.receive_json()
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
