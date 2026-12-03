"""
Test-only libass rendering (PHASE3_M6_PLAN.md §3.6, §4.3). M6 never renders
for the user; the tests and tools/build_font_manifest.py use this to prove the
ASS writer is inert and to measure libass glyph sizes. FFmpeg gets an argument
list (no shell), the bundled fonts folder as `fontsdir`, and a temporary file.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = ROOT / "assets" / "fonts"


def ffmpeg() -> str:
    from processors import FFMPEG
    return FFMPEG


def render(ass_text: str, width: int = 1920, height: int = 1080, at_s: float = 0.5,
           fontsdir: Path = FONT_DIR) -> tuple[np.ndarray, str]:
    """One grey frame (uint8, height×width) of `ass_text` over black at `at_s`,
    and FFmpeg's debug log (libass's fontselect lines are in it)."""
    from processors import _ffmpeg_filter_path
    with tempfile.TemporaryDirectory(prefix="aikinz_ass_") as tmp:
        p = Path(tmp) / "captions.ass"
        p.write_text(ass_text, encoding="utf-8")
        vf = f"ass=filename={_ffmpeg_filter_path(str(p))}:fontsdir={_ffmpeg_filter_path(str(fontsdir))}"
        args = [ffmpeg(), "-hide_banner", "-loglevel", "debug", "-f", "lavfi",
                "-i", f"color=c=black:s={width}x{height}:d={at_s + 0.5}:r=10",
                "-vf", vf, "-ss", str(at_s), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
        r = subprocess.run(args, capture_output=True, timeout=120)
        if r.returncode != 0 or len(r.stdout) != width * height:
            raise RuntimeError("libass render failed: " + r.stderr.decode("utf-8", "replace")[-2000:])
        return np.frombuffer(r.stdout, np.uint8).reshape(height, width), r.stderr.decode("utf-8", "replace")


def ink_box(frame: np.ndarray, threshold: int = 128):
    """(top, bottom, left, right) of the pixels brighter than `threshold`, inclusive; None if none."""
    ys, xs = np.nonzero(frame > threshold)
    if not len(ys):
        return None
    return int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())


def fontselect(log: str) -> list[str]:
    """libass's font-selection lines from the FFmpeg log."""
    return [ln.strip() for ln in log.splitlines() if "fontselect" in ln]
