"""FastAPI app: /health over HTTP, /ws for the desktop UI (token required)."""

from __future__ import annotations

import asyncio
import hmac
import json
from collections.abc import Sequence
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .audio.devices import AudioUnavailable, list_input_devices
from .chat.engine import ChatEngine
from .chat.store import SessionStore
from .coach.bank import QuestionBank
from .coach.history import History, default_data_dir
from .coach.service import Coach, CoachError
from .config import Settings
from .hub import Hub
from .live.assistant import LiveAssistant
from .llm.base import LlmEngine
from .llm.engines import ClaudeEngine, groq, mistral
from .llm.router import LlmRouter
from .pipeline import Pipeline, SourceFactory, device_source_factory
from .profile import ProfileStore
from .screen.solver import ScreenSolver
from .secrets import InvalidKey, KeyStore
from .session import Action, Mode, Session
from .stt.base import SttEngine
from .stt.deepgram import DeepgramStt
from .stt.groq import GroqStt
from .stt.live import LiveTranscriber
from .stt.local import LocalWhisperStt
from .stt.router import SttRouter

# Close codes in the 4000-4999 private range.
CLOSE_UNAUTHORIZED = 4401
MAX_MESSAGE_BYTES = 64 * 1024

# Origins the Tauri webview and the Vite dev server use.
ALLOWED_ORIGINS = [
    "tauri://localhost",
    "http://tauri.localhost",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


class Context:
    """Everything one backend process owns."""

    def __init__(
        self,
        keys: KeyStore,
        engines: Sequence[SttEngine] | None,
        source_factory: SourceFactory,
        http: httpx.AsyncClient,
        list_devices: Any = list_input_devices,
        llm_engines: Sequence[LlmEngine] | None = None,
        history: History | None = None,
        bank: QuestionBank | None = None,
        screen: Any = None,
        live_factory: Any = None,
    ) -> None:
        self.session = Session()
        self.hub = Hub()
        self.keys = keys
        self.http = http
        self.list_devices = list_devices
        if engines is None:
            engines = [
                DeepgramStt(lambda: keys.get("deepgram"), http),
                GroqStt(lambda: keys.get("groq"), http),
                LocalWhisperStt(),
            ]
        self.router = SttRouter(engines)
        self.pipeline = Pipeline(
            self.router,
            self._emit,
            source_factory,
            on_tick=self._tick,
            live_factory=live_factory
            or (lambda on_event: LiveTranscriber(lambda: keys.get("deepgram"), on_event)),
        )
        self.background: set[asyncio.Task[None]] = set()
        if llm_engines is None:
            llm_engines = [
                mistral(lambda: keys.get("mistral"), http),
                groq(lambda: keys.get("groq"), http),
                ClaudeEngine(lambda: keys.get("anthropic"), http),
            ]
        self.llm = LlmRouter(llm_engines)
        bank = bank or QuestionBank.load()
        self.coach = Coach(
            bank,
            self.llm,
            history or History(default_data_dir() / "coach.db"),
            self.hub.broadcast,
        )
        # Tests pass their own in-memory history; then the profile stays in memory too.
        self.profile = ProfileStore(
            None if history is not None else default_data_dir() / "profile.json"
        )
        self.sessions = SessionStore(self.coach.history.connection)
        self.chat = ChatEngine(
            self.llm,
            bank,
            self.hub.broadcast,
            get_mode=lambda: self.session.mode.value,
            store=self.sessions,
            coach=self.coach,
            profile=self.profile.prompt_text,
        )
        self.live = LiveAssistant(
            self.llm,
            bank,
            self.hub.broadcast,
            is_busy=lambda: self.pipeline.busy("meeting"),
            get_mode=lambda: self.session.mode.value,
            handoff=self.chat.on_detected,
        )
        # Tests pass a dict of fakes (capture/ocr/discard_image); the app uses the real ones.
        self.screen = ScreenSolver(self.chat.screen, self.hub.broadcast, **(screen or {}))

    async def _emit(self, msg: dict[str, Any]) -> None:
        await self.hub.broadcast(msg)
        if msg.get("type") == "transcript":
            await self.chat.on_transcript(msg)
            await self.live.on_transcript(msg)

    async def _tick(self, force: bool) -> None:
        if self.live.enabled:
            await self.live.tick(force)

    def config_message(self) -> dict[str, Any]:
        try:
            devices = [d.name for d in self.list_devices()]
            audio_error = None
        except AudioUnavailable as exc:
            devices, audio_error = [], str(exc)
        return {
            "type": "config",
            "keys": self.keys.configured(),
            "engines": self.router.status(),
            "llm": self.llm.status(),
            "devices": devices,
            "audio_error": audio_error,
            "sources": {k: v.to_json() for k, v in self.pipeline.config.items()},
            "live_stt": self.pipeline.live_enabled,
            "live_stt_active": self.pipeline.live_active,
            "live_enabled": self.live.enabled,
        }


def create_app(
    settings: Settings,
    keys: KeyStore | None = None,
    engines: Sequence[SttEngine] | None = None,
    source_factory: SourceFactory = device_source_factory,
    list_devices: Any = list_input_devices,
    llm_engines: Sequence[LlmEngine] | None = None,
    history: History | None = None,
    bank: QuestionBank | None = None,
    screen: Any = None,
    live_factory: Any = None,
) -> FastAPI:
    http = httpx.AsyncClient()
    ctx = Context(
        keys or KeyStore(),
        engines,
        source_factory,
        http,
        list_devices,
        llm_engines=llm_engines,
        history=history,
        bank=bank,
        screen=screen,
        live_factory=live_factory,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await ctx.pipeline.stop()
        await ctx.coach.drain()
        await ctx.live.drain()
        await ctx.screen.drain()
        await ctx.chat.drain()
        if ctx.background:
            await asyncio.wait(set(ctx.background), timeout=5)
        await http.aclose()

    app = FastAPI(
        title="Interview Coach backend",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET"],
        allow_headers=[],
    )
    app.state.ctx = ctx
    app.state.session = ctx.session

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "state": ctx.session.state.value}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        supplied = websocket.query_params.get("token", "")
        if not hmac.compare_digest(supplied.encode(), settings.token.encode()):
            await websocket.close(code=CLOSE_UNAUTHORIZED)
            return
        await websocket.accept()
        ctx.hub.clients.add(websocket)
        try:
            await websocket.send_json(ctx.session.snapshot())
            while True:
                raw = await websocket.receive_text()
                reply = await handle_message(ctx, raw)
                await websocket.send_json(reply)
                if reply.get("type") == "state":
                    await ctx.hub.broadcast(reply, exclude=websocket)
        except WebSocketDisconnect:
            pass
        finally:
            ctx.hub.clients.discard(websocket)

    return app


def _error(message: str) -> dict[str, Any]:
    return {"type": "error", "message": message}


async def _control(ctx: Context, action: Action) -> dict[str, Any]:
    session = ctx.session
    if not session.can(action):
        return _error(f"cannot {action.value} while {session.state.value}")
    if action in (Action.START, Action.RESUME):
        try:
            warnings = await ctx.pipeline.start()
        except AudioUnavailable as exc:
            return _error(f"Could not start audio capture. {exc}")
        session.apply(action)
        for w in warnings:
            await ctx.hub.broadcast({"type": "warning", "message": w})
        return session.snapshot()
    # pause / stop: devices close now; speech already captured finishes in the background.
    session.apply(action)
    drain = ctx.pipeline.halt()
    if drain is not None:
        task = asyncio.create_task(drain())
        ctx.background.add(task)
        task.add_done_callback(ctx.background.discard)
    return session.snapshot()


def sessions_message(ctx: Context) -> dict[str, Any]:
    return {
        "type": "sessions",
        "sessions": ctx.sessions.list(),
        "current": ctx.chat.session_id,
        "practice": ctx.coach.history.stats(),
    }


async def handle_message(ctx: Context, raw: str) -> dict[str, Any]:
    """Apply one client message and return the reply to send back."""
    if len(raw.encode()) > MAX_MESSAGE_BYTES:
        return _error("message too large")
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError:
        return _error("invalid JSON")
    if not isinstance(msg, dict):
        return _error("message must be a JSON object")

    kind = msg.get("type")
    if kind == "ping":
        return {"type": "pong"}
    if kind == "get_state":
        return ctx.session.snapshot()
    if kind == "control":
        try:
            action = Action(msg.get("action"))
        except ValueError:
            return _error("unknown action; use start, pause, resume or stop")
        return await _control(ctx, action)
    if kind == "set_mode":
        try:
            mode = Mode(msg.get("mode"))
        except ValueError:
            return _error("unknown mode; use short, detailed or coding")
        ctx.session.set_mode(mode)
        return ctx.session.snapshot()
    if kind == "get_config":
        return ctx.config_message()
    if kind == "set_key":
        provider, key = msg.get("provider"), msg.get("key")
        if not isinstance(provider, str) or not isinstance(key, str):
            return _error("set_key needs provider and key")
        try:
            ctx.keys.set(provider, key)
        except InvalidKey as exc:
            return _error(str(exc))
        except Exception:  # noqa: BLE001 - keychain refused
            return _error("Could not save the key to the macOS Keychain.")
        ctx.router.clear_cooldown(provider)
        ctx.llm.clear_cooldown(provider)
        return ctx.config_message()
    if kind == "delete_key":
        provider = msg.get("provider")
        try:
            ctx.keys.delete(str(provider))
        except InvalidKey as exc:
            return _error(str(exc))
        return ctx.config_message()
    if kind == "set_sources":
        sources = msg.get("sources")
        if not isinstance(sources, dict):
            return _error("set_sources needs a sources object")
        ctx.pipeline.set_sources(sources)
        if ctx.pipeline.running:  # apply new devices immediately
            await ctx.pipeline.stop()
            try:
                await ctx.pipeline.start()
            except AudioUnavailable as exc:
                await ctx.hub.broadcast({"type": "warning", "message": str(exc)})
        return ctx.config_message()
    if kind == "ask_question":
        text = msg.get("text")
        if not isinstance(text, str):
            return _error("ask_question needs text")
        try:
            return await ctx.live.ask(text)
        except ValueError as exc:
            return _error(str(exc))
    if kind == "set_live":
        ctx.live.enabled = bool(msg.get("enabled", True))
        if not ctx.live.enabled:
            ctx.live.assembler.take()
        return ctx.config_message()
    if kind == "chat_send":
        text = msg.get("text")
        if not isinstance(text, str):
            return _error("chat_send needs text")
        try:
            return await ctx.chat.send(text)
        except ValueError as exc:
            return _error(str(exc))
    if kind == "chat_stop":
        answer_id = msg.get("id")
        if not isinstance(answer_id, int):
            return _error("chat_stop needs an answer id")
        return {"type": "chat_stopping", "id": answer_id, "ok": ctx.chat.stop(answer_id)}
    if kind == "chat_clear":
        await ctx.chat.clear()  # broadcasts chat_cleared to every window
        ctx.live.reset()
        return {"type": "chat_clear_ok"}
    if kind == "chat_history":
        return ctx.chat.history()
    if kind == "set_live_stt":
        ctx.pipeline.live_enabled = bool(msg.get("enabled"))
        return ctx.config_message()  # takes effect at the next Start Interview
    if kind == "ask_heard":
        text = msg.get("text")
        if not isinstance(text, str) or len(text.strip()) < 3:
            return _error("Nothing heard to answer yet.")
        text = text.strip()[:1000]
        ctx.live.mark_asked(text)  # detection won't post the same question again
        posted = await ctx.chat.on_detected(text)
        return {"type": "chat_ack", "id": posted["id"]}
    if kind == "practice_next":
        try:
            return await ctx.chat.practice_next(msg.get("topic"), msg.get("level"))
        except ValueError as exc:
            return _error(str(exc))
    if kind == "practice_score":
        try:
            return await ctx.chat.practice_score(msg.get("id"), msg.get("answer"))
        except ValueError as exc:
            return _error(str(exc))
    if kind == "session_list":
        return sessions_message(ctx)
    if kind == "session_get":
        sid = msg.get("id")
        found = ctx.sessions.get(sid) if isinstance(sid, int) else None
        if found is None:
            return _error("That interview isn't in history any more.")
        return {"type": "session", **found}
    if kind == "session_delete":
        sid = msg.get("id")
        if sid is not None and not isinstance(sid, int):
            return _error("session_delete needs an id or nothing (all)")
        ctx.sessions.delete(sid)
        if sid is None or sid == ctx.chat.session_id:
            ctx.chat.session_id = None  # the next message starts a new session
        return sessions_message(ctx)
    if kind == "get_profile":
        return ctx.profile.message()
    if kind == "set_profile":
        resume, job = msg.get("resume", ""), msg.get("job", "")
        if not isinstance(resume, str) or not isinstance(job, str):
            return _error("set_profile needs text")
        try:
            ctx.profile.set(resume, job)
        except ValueError as exc:
            return _error(str(exc))
        return ctx.profile.message()
    if kind == "solve_screen":  # Cmd+Shift+2: drag over a region first
        return ctx.screen.start("region")
    if kind == "analyze_screen":  # "Analyze Screen" button: the window you were working in
        return ctx.screen.start("window")
    if kind == "reset_live":
        ctx.live.reset()
        return {"type": "live_reset"}
    if kind in (
        "get_topics",
        "next_question",
        "score_answer",
        "get_history",
        "get_attempt",
        "delete_history",
    ):
        try:
            return _coach(ctx, kind, msg)
        except CoachError as exc:
            return _error(str(exc))
    return _error(f"unknown message type: {kind!r}")


def _coach(ctx: Context, kind: str, msg: dict[str, Any]) -> dict[str, Any]:
    coach = ctx.coach
    if kind == "get_topics":
        return coach.topics_message()
    if kind == "next_question":
        return coach.next_question(msg.get("topic"), msg.get("level"))
    if kind == "score_answer":
        return coach.start_scoring(
            msg.get("request_id"),
            msg.get("question_id"),
            msg.get("question"),
            msg.get("answer"),
            ctx.session.mode.value,
        )
    if kind == "get_history":
        return coach.history_message(msg.get("limit", 50))
    attempt_id = msg.get("id")
    if kind == "get_attempt":
        item = coach.history.get(attempt_id) if isinstance(attempt_id, int) else None
        if item is None:
            raise CoachError("attempt not found")
        return {"type": "attempt", **item}
    # delete_history: one attempt when id is given, otherwise everything
    if attempt_id is not None and not isinstance(attempt_id, int):
        raise CoachError("id must be a number")
    coach.history.delete(attempt_id)
    return coach.history_message()
