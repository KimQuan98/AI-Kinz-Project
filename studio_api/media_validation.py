"""
AI Kinz Studio — media content validation.

Checks what a file actually *is*, not what its extension claims:
  * images: Pillow opens + verifies + decodes, with a pixel-count ceiling
  * audio/video: FFmpeg reads the container, reports streams/duration, and
    decodes the first seconds (time-limited) — ffprobe is not required
  * subtitles: size limit, valid UTF-8, recognisable SRT/VTT/ASS structure

The same functions validate job outputs before they are committed.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import config

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv", ".m4v"}
AUDIO_EXTS = {".mp3", ".wav", ".aac", ".ogg", ".flac", ".m4a", ".opus"}
SUBTITLE_EXTS = {".srt", ".vtt", ".ass"}

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_STREAM_RE = re.compile(r"Stream #\d+:\d+.*?:\s*(Video|Audio):\s*([^\n]*)")
_RES_RE = re.compile(r"\b(\d{2,5})x(\d{2,5})\b")


class MediaValidationError(ValueError):
    """Raised with a user-facing message when a file is not acceptable."""


@dataclass
class MediaInfo:
    media_type: str                 # image | video | audio | subtitle
    mime: str
    width: Optional[int] = None
    height: Optional[int] = None
    duration_s: Optional[float] = None
    details: dict = field(default_factory=dict)


def kind_for_ext(ext: str) -> Optional[str]:
    ext = ext.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in SUBTITLE_EXTS:
        return "subtitle"
    return None


def _ffmpeg() -> str:
    from processors import FFMPEG     # same binary the processors use
    return FFMPEG


# ── Images ─────────────────────────────────────────────────────────────────

def validate_image(path: Path) -> MediaInfo:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:          # verify() invalidates; reopen to decode
            w, h = im.size
            if w * h > config.MAX_IMAGE_PIXELS:
                raise MediaValidationError("Image is too large to process safely.")
            im.load()
            fmt = (im.format or "").upper()
    except MediaValidationError:
        raise
    except Exception as exc:  # DecompressionBombError, UnidentifiedImageError, truncated…
        raise MediaValidationError(f"Not a readable image ({type(exc).__name__}).") from None
    mime = Image.MIME.get(fmt, "image/" + fmt.lower() if fmt else "application/octet-stream")
    return MediaInfo("image", mime, w, h, None, {"format": fmt})


# ── Audio / video ──────────────────────────────────────────────────────────

def _run_ffmpeg(args: list, timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            [_ffmpeg(), "-hide_banner", "-nostdin", *args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        raise MediaValidationError("Timed out while reading the media file.") from None


_LAYOUT_CH = {"mono": 1, "stereo": 2, "2.1": 3, "quad": 4, "4.0": 4, "5.0": 5, "5.1": 6, "6.1": 7, "7.1": 8}
_CH_RE = re.compile(r"(?:^|,\s*)(mono|stereo|2\.1|quad|4\.0|5\.0|5\.1|6\.1|7\.1)(?:\([a-z]+\))?\s*(?:,|$)|(\d{1,2}) channels")


def audio_channels(stream_desc: str):
    """Channel count from an `ffmpeg -i` audio stream line, or None (M6 S3: loop memory budget)."""
    m = _CH_RE.search(stream_desc)
    if not m:
        return None
    return _LAYOUT_CH[m.group(1)] if m.group(1) else int(m.group(2))


def probe_av(path: Path) -> dict:
    """Stream/duration info parsed from `ffmpeg -i` (no ffprobe needed)."""
    r = _run_ffmpeg(["-i", str(path)], config.PROBE_TIMEOUT_S)
    text = r.stderr.decode("utf-8", errors="replace")
    if "Invalid data found" in text or "could not find codec" in text.lower():
        raise MediaValidationError("File content is not a supported audio/video format.")
    m = _DURATION_RE.search(text)
    duration = None
    if m:
        h, mi, s = m.groups()
        duration = int(h) * 3600 + int(mi) * 60 + float(s)
    video = audio = None
    for kind, rest in _STREAM_RE.findall(text):
        if kind == "Video" and video is None and "attached pic" not in rest:
            res = _RES_RE.search(rest)
            video = {"codec": rest.split(",")[0].split()[0],
                     "width": int(res.group(1)) if res else None,
                     "height": int(res.group(2)) if res else None}
        elif kind == "Audio" and audio is None:
            audio = {"codec": rest.split(",")[0].split()[0], "channels": audio_channels(rest)}
    return {"duration": duration, "video": video, "audio": audio}


def validate_av(path: Path, expected: str) -> MediaInfo:
    info = probe_av(path)
    if expected == "video" and not info["video"]:
        raise MediaValidationError("File has no video stream.")
    if expected == "audio" and not info["audio"]:
        raise MediaValidationError("File has no audio stream.")
    dur = info["duration"]
    if dur is None or dur <= 0:
        raise MediaValidationError("Could not determine the media duration.")
    if dur > config.MAX_MEDIA_DURATION_S:
        raise MediaValidationError(
            f"Media is longer than the {config.MAX_MEDIA_DURATION_S // 60}-minute limit.")
    # Decode the first two seconds to prove the content is really decodable.
    r = _run_ffmpeg(["-v", "error", "-xerror", "-t", "2", "-i", str(path), "-f", "null", "-"],
                    config.PROBE_TIMEOUT_S)
    if r.returncode != 0:
        raise MediaValidationError("Media could not be decoded.")
    v = info["video"] or {}
    mime = {"video": "video/" + path.suffix.lower().lstrip("."),
            "audio": "audio/" + path.suffix.lower().lstrip(".")}[expected]
    return MediaInfo(expected, mime, v.get("width"), v.get("height"), round(dur, 3), info)


# ── Subtitles ──────────────────────────────────────────────────────────────

def validate_subtitle(path: Path) -> MediaInfo:
    size = path.stat().st_size
    if size == 0 or size > config.MAX_SUBTITLE_BYTES:
        raise MediaValidationError("Subtitle file is empty or too large.")
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise MediaValidationError("Subtitle file must be UTF-8 text.") from None
    ext = path.suffix.lower()
    ok = ("-->" in text) if ext in (".srt", ".vtt") else ("[Script Info]" in text)
    if not ok:
        raise MediaValidationError("File does not look like a subtitle file.")
    return MediaInfo("subtitle", "text/plain", details={"format": ext.lstrip(".")})


# ── Entry points ───────────────────────────────────────────────────────────

def validate_file(path, allowed_kinds=("image", "video", "audio")) -> MediaInfo:
    """Validate by content; the extension only selects which check applies."""
    path = Path(path)
    kind = kind_for_ext(path.suffix)
    if kind is None or kind not in allowed_kinds:
        raise MediaValidationError(f"Unsupported file type '{path.suffix or '(none)'}'.")
    if not path.exists() or path.stat().st_size == 0:
        raise MediaValidationError("File is empty.")
    if kind == "image":
        return validate_image(path)
    if kind == "subtitle":
        return validate_subtitle(path)
    return validate_av(path, kind)


def is_valid_output(path, media_type: str) -> bool:
    """Used before committing job outputs and during restart recovery."""
    try:
        p = Path(path)
        if not p.exists() or p.stat().st_size == 0:
            return False
        if media_type == "image":
            validate_image(p)
        elif media_type == "subtitle":
            validate_subtitle(p)
        else:
            validate_av(p, media_type)
        return True
    except (MediaValidationError, OSError):
        return False
