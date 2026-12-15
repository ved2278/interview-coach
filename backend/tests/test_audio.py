import io
import wave

import numpy as np
import pytest

from app.audio.devices import AudioUnavailable, list_input_devices, pick_device
from app.audio.pcm import TARGET_RATE, resample, rms_dbfs, to_mono, wav_bytes
from app.audio.vad import EnergyVad
from tests.fakes import devices, silence, speech_clip, speechlike, tone


def dominant_freq(x: np.ndarray, rate: int) -> float:
    spectrum = np.abs(np.fft.rfft(x))
    return float(np.fft.rfftfreq(x.size, 1 / rate)[np.argmax(spectrum)])


def test_resample_48k_to_16k_keeps_length_and_pitch():
    t = np.arange(48000) / 48000
    x = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    y = resample(x, 48000)
    assert y.dtype == np.float32 and y.size == 16000
    assert abs(dominant_freq(y, TARGET_RATE) - 440) < 5


def test_resample_44k1_and_identity():
    x = np.zeros(44100, dtype=np.float32)
    assert resample(x, 44100).size == 16000
    same = np.ones(10, dtype=np.float32)
    assert resample(same, 16000) is not None and resample(same, 16000).size == 10
    assert resample(np.zeros(0, np.float32), 48000).size == 0


def test_mono_levels_and_wav():
    stereo = np.stack([np.ones(4), -np.ones(4)], axis=1)
    assert np.allclose(to_mono(stereo), 0)
    assert rms_dbfs(np.zeros(100, np.float32)) == -120.0
    assert abs(rms_dbfs(np.ones(100, np.float32) * 0.5) - (-6.02)) < 0.1
    data = wav_bytes(tone(0.5))
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 16000)
        assert w.getnframes() == 8000


def feed(vad, clip, step=1600):
    out = []
    for i in range(0, clip.size, step):
        out += vad.process(clip[i : i + step])
    return out


def test_vad_finds_one_segment_with_sane_bounds():
    segs = feed(EnergyVad(), speech_clip())
    assert len(segs) == 1
    seg = segs[0]
    assert 0.6 <= seg.start_s <= 1.05  # includes ~300 ms pre-roll
    assert 1.2 <= seg.duration <= 1.8


def test_vad_ignores_silence_and_steady_noise():
    assert feed(EnergyVad(), silence(5)) == []
    hum = tone(6, freq=60, amp=0.01)  # steady background hum adapts into the floor
    vad = EnergyVad()
    segs = feed(vad, np.concatenate([silence(1), hum]))
    assert len(segs) <= 1 and vad.noise_db > -60


def test_vad_ignores_short_clicks():
    clip = np.concatenate([silence(1), tone(0.15), silence(1.5)])
    assert feed(EnergyVad(), clip) == []


def test_vad_keeps_a_long_answer_as_speech():
    # A 12 s spoken answer must not be mistaken for background noise.
    segs = feed(EnergyVad(), np.concatenate([silence(1), speechlike(12.0), silence(1.5)]))
    assert len(segs) == 1 and 11.5 <= segs[0].duration <= 13


def test_vad_cuts_long_speech_and_flushes():
    vad = EnergyVad(max_s=2.0)
    segs = feed(vad, np.concatenate([silence(0.5), speechlike(5.0)]))
    assert len(segs) == 2 and all(1.9 <= s.duration <= 2.1 for s in segs)
    assert vad.in_speech
    tail = vad.flush()
    assert len(tail) == 1 and tail[0].duration > 0.5
    assert vad.flush() == []


class FakeSd:
    class default:  # noqa: N801
        device = (0, 1)

    def __init__(self, raw=None, boom=False):
        self.raw = raw
        self.boom = boom

    def query_devices(self):
        if self.boom:
            raise RuntimeError("no permission")
        return self.raw


def test_list_and_pick_devices():
    raw = [
        {"name": "Built-in Microphone", "max_input_channels": 2, "default_samplerate": 44100.0},
        {"name": "Built-in Output", "max_input_channels": 0, "default_samplerate": 44100.0},
        {"name": "BlackHole 2ch", "max_input_channels": 2, "default_samplerate": 48000.0},
    ]
    found = list_input_devices(FakeSd(raw))
    assert [d.name for d in found] == ["Built-in Microphone", "BlackHole 2ch"]
    assert found[0].is_default and found[1].samplerate == 48000
    ds = devices()
    assert pick_device(ds, None).name == "Built-in Microphone"
    assert pick_device(ds, "BlackHole 2ch").index == 1
    assert pick_device(ds, "blackhole").index == 1
    assert pick_device(ds, "Speakers + Coach") is None
    with pytest.raises(AudioUnavailable):
        list_input_devices(FakeSd(boom=True))
