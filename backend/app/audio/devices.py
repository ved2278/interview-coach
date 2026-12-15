"""Input-device discovery via PortAudio (sounddevice). Imported lazily."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MEETING_DEVICE_DEFAULT = "BlackHole 2ch"


class AudioUnavailable(RuntimeError):
    """PortAudio missing or no permission to enumerate devices."""


@dataclass(frozen=True)
class InputDevice:
    index: int
    name: str
    channels: int
    samplerate: int
    is_default: bool


def _sd() -> Any:
    try:
        import sounddevice as sd
    except OSError as exc:  # PortAudio library missing
        raise AudioUnavailable(f"audio system unavailable: {exc}") from exc
    return sd


def list_input_devices(sd: Any | None = None) -> list[InputDevice]:
    sd = sd or _sd()
    try:
        raw = sd.query_devices()
        default_in = sd.default.device[0] if sd.default.device else -1
    except Exception as exc:  # noqa: BLE001 - PortAudio raises many types
        raise AudioUnavailable(f"could not list audio devices: {exc}") from exc
    devices = []
    for idx, dev in enumerate(raw):
        if int(dev.get("max_input_channels", 0)) > 0:
            devices.append(
                InputDevice(
                    index=idx,
                    name=str(dev["name"]),
                    channels=int(dev["max_input_channels"]),
                    samplerate=int(dev.get("default_samplerate", 48000)),
                    is_default=idx == default_in,
                )
            )
    return devices


def pick_device(devices: list[InputDevice], name: str | None) -> InputDevice | None:
    """Exact name, then case-insensitive substring; None name = system default input."""
    if name is None:
        return next((d for d in devices if d.is_default), devices[0] if devices else None)
    for d in devices:
        if d.name == name:
            return d
    lowered = name.lower()
    return next((d for d in devices if lowered in d.name.lower()), None)
