import asyncio

import numpy as np
import pytest

from app.audio.devices import AudioUnavailable
from app.pipeline import Pipeline
from app.stt.base import RateLimited
from app.stt.router import SttRouter
from tests.fakes import FakeEngine, SourceFactory, silence, speech_clip, tone


def make(clips=None, missing=None, engine=None):
    events = []

    async def emit(msg):
        events.append(msg)

    factory = SourceFactory(clips, missing)
    engine = engine or FakeEngine("deepgram", "What is a Kubernetes pod?")
    return Pipeline(SttRouter([engine]), emit, factory), events, factory, engine


async def run_once(pipe, settle=0.5):
    warnings = await pipe.start()
    await asyncio.sleep(settle)
    await pipe.stop()
    return warnings


def kinds(events, kind):
    return [e for e in events if e["type"] == kind]


def test_transcribes_both_sources_with_labels():
    pipe, events, factory, _ = make({"you": speech_clip(), "meeting": speech_clip()})
    assert asyncio.run(run_once(pipe)) == []
    texts = kinds(events, "transcript")
    assert sorted(e["source"] for e in texts) == ["meeting", "you"]
    assert all(e["engine"] == "deepgram" and e["duration"] > 1 for e in texts)
    assert kinds(events, "level")
    assert all(s.stopped for s in factory.opened)
    assert not pipe.running


def test_stop_flushes_speech_in_progress():
    clip = np.concatenate([silence(0.5), tone(2.0)])  # still talking at the end
    pipe, events, _, _ = make({"you": clip}, missing={"meeting"})
    warnings = asyncio.run(run_once(pipe))
    assert len(warnings) == 1 and "Meeting audio" in warnings[0]
    assert len(kinds(events, "transcript")) == 1


def test_disabled_source_is_never_opened_and_all_missing_raises():
    pipe, _, factory, _ = make()
    pipe.set_sources({"meeting": {"enabled": False, "device": None}})
    asyncio.run(run_once(pipe, settle=0.05))
    assert [s.label for s in factory.opened] == ["you"]

    pipe2, _, _, _ = make(missing={"you", "meeting"})
    with pytest.raises(AudioUnavailable, match="not found"):
        asyncio.run(pipe2.start())
    assert not pipe2.running


def test_engine_errors_are_reported_once_not_spammed():
    clip = np.concatenate([speech_clip(), speech_clip(), speech_clip()])
    engine = FakeEngine("deepgram", error=RateLimited("credit used up", retry_after=1))
    pipe, events, _, _ = make({"you": clip}, missing={"meeting"}, engine=engine)
    asyncio.run(run_once(pipe, settle=0.8))
    errors = kinds(events, "stt_error")
    assert len(errors) == 1 and "credit used up" in errors[0]["message"]
    assert kinds(events, "transcript") == []


def test_halt_stops_capture_immediately_and_drain_finishes():
    async def go():
        pipe, events, factory, _ = make({"you": speech_clip()}, missing={"meeting"})
        await pipe.start()
        await asyncio.sleep(0.3)
        drain = pipe.halt()
        assert not pipe.running and factory.opened[0].stopped
        await drain()
        assert pipe.halt() is None
        return events

    events = asyncio.run(go())
    assert kinds(events, "transcript")
