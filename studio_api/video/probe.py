"""
Detailed media facts for the Video Studio metadata panel and video.prepare.

Built on the same `ffmpeg -i` output as media_validation.probe_av (this app
has no ffprobe). Adds what editing needs: frame rate, display size after
rotation, rotation, HDR and bit depth, audio layout.

Variable frame rate cannot be known reliably from the header alone. The
header gives a hint (average fps differs from the stream's base rate); the
real measurement is made by `vfrdet` while video.prepare decodes the whole
file, and is stored with the proxy.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from .. import config
from ..media_validation import MediaValidationError, _run_ffmpeg

_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)(?:,\s*start:\s*(-?[\d.]+))?(?:,\s*bitrate:\s*(\d+)\s*kb/s)?")
_INPUT = re.compile(r"Input #0,\s*([^,]+(?:,[^,]+)*?),\s*from")
_STREAM = re.compile(r"^\s*Stream #0:(\d+)[^:]*:\s*(Video|Audio):\s*(.*)$", re.M)
_RES = re.compile(r"\b(\d{2,5})x(\d{2,5})\b")
_FPS = re.compile(r"([\d.]+)(k?)\s*fps")
_TBR = re.compile(r"([\d.]+)(k?)\s*tbr")
_ROT = re.compile(r"rotation of\s*(-?[\d.]+)\s*degrees")
_PIXFMT = re.compile(r"^\s*([a-z0-9_]+?)(?:\(([^)]*)\))?\s*$")
_HZ = re.compile(r"(\d+)\s*Hz")
_KBS = re.compile(r"(\d+)\s*kb/s")
HDR_TRANSFERS = {"smpte2084": "HDR10 / PQ", "arib-std-b67": "HLG"}


def _num(v: str, k: str) -> float:
    return float(v) * (1000 if k else 1)


def _video(rest: str, block: str) -> dict:
    parts = [p.strip() for p in re.split(r",(?![^()]*\))", rest)]
    codec = parts[0].split()[0] if parts else None
    pix_fmt, color = None, ""
    if len(parts) > 1:
        m = _PIXFMT.match(parts[1])
        if m:
            pix_fmt, color = m.group(1), m.group(2) or ""
    res = _RES.search(rest)
    w, h = (int(res.group(1)), int(res.group(2))) if res else (None, None)
    fps = _FPS.search(rest)
    tbr = _TBR.search(rest)
    rot = _ROT.search(block)
    rotation = int(round(float(rot.group(1)))) % 360 if rot else 0
    swap = rotation in (90, 270)
    transfer = next((t for t in HDR_TRANSFERS if t in color), None)
    bit_depth = 12 if pix_fmt and "12" in pix_fmt else 10 if pix_fmt and "10" in pix_fmt else 8 if pix_fmt else None
    fps_v = _num(*fps.groups()) if fps else None
    tbr_v = _num(*tbr.groups()) if tbr else None
    return {
        "codec": codec, "pix_fmt": pix_fmt, "bit_depth": bit_depth,
        "coded_width": w, "coded_height": h,
        "width": h if swap else w, "height": w if swap else h,       # as displayed
        "rotation": rotation,
        "fps": fps_v, "base_fps": tbr_v,
        # header hint only; video.prepare measures it (vfrdet)
        "vfr_hint": bool(fps_v and tbr_v and abs(fps_v - tbr_v) / tbr_v > 0.01),
        "color": color or None,
        "hdr": HDR_TRANSFERS[transfer] if transfer else None,
        "bitrate_kbps": int(_KBS.search(rest).group(1)) if _KBS.search(rest) else None,
    }


def _audio(rest: str) -> dict:
    parts = [p.strip() for p in rest.split(",")]
    hz = _HZ.search(rest)
    layout = parts[2] if len(parts) > 2 else None
    channels = {"mono": 1, "stereo": 2, "5.1": 6, "5.1(side)": 6, "7.1": 8}.get(layout or "")
    m = re.match(r"(\d+) channels", layout or "")
    if m:
        channels = int(m.group(1))
    return {"codec": parts[0].split()[0] if parts else None,
            "sample_rate": int(hz.group(1)) if hz else None,
            "layout": layout, "channels": channels,
            "bitrate_kbps": int(_KBS.search(rest).group(1)) if _KBS.search(rest) else None}


def describe(path: Path) -> dict:
    """Facts about a video/audio file (raises MediaValidationError)."""
    r = _run_ffmpeg(["-i", str(path)], config.PROBE_TIMEOUT_S)
    text = r.stderr.decode("utf-8", errors="replace")
    if "Invalid data found" in text:
        raise MediaValidationError("File content is not a supported audio/video format.")
    d = _DURATION.search(text)
    duration = (int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))) if d else None
    inp = _INPUT.search(text)
    video: Optional[dict] = None
    audio: Optional[dict] = None
    audio_streams = 0
    matches = list(_STREAM.finditer(text))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[m.start():end]
        kind, rest = m.group(2), m.group(3)
        if kind == "Video" and video is None and "attached pic" not in rest:
            video = _video(rest, block)
        elif kind == "Audio":
            audio_streams += 1
            if audio is None:
                audio = _audio(rest)
    return {
        # FFmpeg names demuxers ("mov,mp4,m4a,3gp,3g2,mj2"); show the file type.
        "container": (Path(path).suffix.lstrip(".").upper() or None) if inp else None,
        "demuxer": inp.group(1).strip() if inp else None,
        "duration_s": round(duration, 3) if duration is not None else None,
        "bitrate_kbps": int(d.group(5)) if d and d.group(5) else None,
        "size_bytes": Path(path).stat().st_size,
        "video": video, "audio": audio, "audio_streams": audio_streams,
    }


def parse_vfrdet(log_lines: list) -> Optional[float]:
    """Share of frames with a changed duration, from vfrdet's final report
    ("VFR:0.012345 (12/987)"). None if the filter did not report."""
    for line in reversed(log_lines):
        m = re.search(r"VFR:([\d.]+|nan)\s*\((\d+)/(\d+)\)", line)
        if m and m.group(1) != "nan" and int(m.group(3)) > 0:
            return float(m.group(1))
    return None
