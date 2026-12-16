"""On-device text recognition with Apple Vision (nothing leaves the Mac at this step)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from statistics import median

from .capture import ScreenError


@dataclass(frozen=True)
class Fragment:
    """One recognised piece of text; box in Vision's normalised coordinates (origin bottom-left)."""

    text: str
    x: float
    y: float
    w: float
    h: float


def assemble(fragments: list[Fragment]) -> str:
    """Order fragments into lines top-to-bottom and restore indentation (for code)."""
    frags = [f for f in fragments if f.text.strip()]
    if not frags:
        return ""
    # Group fragments whose vertical centres are close into one line.
    frags.sort(key=lambda f: -(f.y + f.h / 2))
    lines: list[list[Fragment]] = []
    for f in frags:
        centre = f.y + f.h / 2
        if lines:
            last = lines[-1]
            ref = last[0]
            if abs((ref.y + ref.h / 2) - centre) < min(ref.h, f.h) / 2:
                last.append(f)
                continue
        lines.append([f])
    for line_ in lines:
        line_.sort(key=lambda f: f.x)
    char_w = median(f.w / max(len(f.text), 1) for f in frags) or 0.01
    left = min(line_[0].x for line_ in lines)
    out = []
    for line_ in lines:
        indent = max(0, round((line_[0].x - left) / char_w))
        out.append(" " * min(indent, 40) + " ".join(f.text.strip() for f in line_))
    return "\n".join(out)


def recognize_text(path: Path) -> str:
    """Read the text in an image. Requires macOS (pyobjc-framework-Vision)."""
    try:
        import Vision  # type: ignore[import-not-found]
        from Foundation import NSURL  # type: ignore[import-not-found]
    except ImportError as exc:  # not macOS, or setup not re-run
        raise ScreenError(
            "Text recognition needs Apple Vision: run scripts/setup-dev.sh on the Mac."
        ) from exc

    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(
        NSURL.fileURLWithPath_(str(path)), None
    )
    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setUsesLanguageCorrection_(False)  # keep code identifiers as written
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise ScreenError(f"Text recognition failed: {error}")
    fragments = []
    for obs in request.results() or []:
        candidates = obs.topCandidates_(1)
        if not candidates:
            continue
        box = obs.boundingBox()
        fragments.append(
            Fragment(
                str(candidates[0].string()),
                box.origin.x,
                box.origin.y,
                box.size.width,
                box.size.height,
            )
        )
    return assemble(fragments)
