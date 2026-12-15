"""PCM helpers: mono mixdown, resampling to 16 kHz, levels and WAV encoding."""

from __future__ import annotations

import io
import math
import wave

import numpy as np

TARGET_RATE = 16_000


def to_mono(block: np.ndarray) -> np.ndarray:
    """(frames,) or (frames, channels) -> float32 mono."""
    arr = np.asarray(block, dtype=np.float32)
    if arr.ndim == 2:
        arr = arr.mean(axis=1)
    return arr.astype(np.float32, copy=False)


def resample(x: np.ndarray, src_rate: int, dst_rate: int = TARGET_RATE) -> np.ndarray:
    """Linear resampler with a box pre-filter when downsampling (enough for speech)."""
    x = np.asarray(x, dtype=np.float32)
    if src_rate == dst_rate or x.size == 0:
        return x
    if src_rate > dst_rate:
        width = math.ceil(src_rate / dst_rate)
        if width > 1:
            kernel = np.ones(width, dtype=np.float32) / width
            x = np.convolve(x, kernel, mode="same").astype(np.float32)
    n_out = int(round(x.size * dst_rate / src_rate))
    if n_out <= 0:
        return np.zeros(0, dtype=np.float32)
    positions = np.arange(n_out, dtype=np.float64) * (src_rate / dst_rate)
    return np.interp(positions, np.arange(x.size), x).astype(np.float32)


def rms_dbfs(x: np.ndarray) -> float:
    """Loudness in dBFS; -120 for silence."""
    if x.size == 0:
        return -120.0
    rms = float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))
    return 20 * math.log10(rms) if rms > 1e-6 else -120.0


def float_to_pcm16(x: np.ndarray) -> bytes:
    clipped = np.clip(np.asarray(x, dtype=np.float32), -1.0, 1.0)
    return (clipped * 32767).astype("<i2").tobytes()


def wav_bytes(samples: np.ndarray, rate: int = TARGET_RATE) -> bytes:
    """Mono 16-bit WAV file contents."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(float_to_pcm16(samples))
    return buf.getvalue()
