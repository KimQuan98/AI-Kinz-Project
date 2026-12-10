"""
Generated fixtures and measurements for the M7 render tests (no real footage).

Frame-numbered pattern: every frame of a pattern source shows its own frame
index as 16 black/white blocks across the top (bit b in block b) and a 4-bit
source id in 4 wide blocks below, so a rendered frame can be read back as
(source id, source frame). Blocks are large, so the code survives scaling and
lossy encoding.

Flash-and-beep: a white frame and a 1 kHz beep at the start of every second
(the PHASE3_PLAN §4.4 audio-sync fixture).
"""
from __future__ import annotations

import subprocess
from fractions import Fraction
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from processors import FFMPEG

PW, PH = 320, 180            # pattern source size (16:9)


def pattern_frame(i: int, sid: int, w: int = PW, h: int = PH, colour: Tuple[int, int, int] = (40, 40, 40)):
    a = np.zeros((h, w, 3), np.uint8)
    a[:, :] = colour
    bw = w // 16
    top = h * 2 // 9
    for b in range(16):
        a[0:top, b * bw:(b + 1) * bw] = 255 if (i >> b) & 1 else 0
    y0, y1 = h * 5 // 18, h // 2
    sw = w // 4
    for b in range(4):
        a[y0:y1, b * sw:(b + 1) * sw] = 255 if (sid >> b) & 1 else 0
    return a


def encode_frames(path: Path, frames, w: int, h: int, rate: str, extra_in: List[str] = (),
                  codec: List[str] = ("-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p"),
                  audio: Optional[Path] = None) -> Path:
    args = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{w}x{h}", "-framerate", rate, "-i", "-"]
    if audio is not None:
        args += ["-i", str(audio), "-c:a", "aac", "-b:a", "192k", "-shortest"]
    args += [*extra_in, *codec, str(path)]
    p = subprocess.Popen(args, stdin=subprocess.PIPE)
    for fr in frames:
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("encoding the fixture failed")
    return path


def pattern_video(path: Path, n: int, sid: int, rate: str = "30/1", w: int = PW, h: int = PH,
                  colour=(40, 40, 40)) -> Path:
    return encode_frames(path, (pattern_frame(i, sid, w, h, colour) for i in range(n)), w, h, rate)


def read_gray(path: Path, w: int = PW, h: int = PH, vf: Optional[str] = None) -> np.ndarray:
    """Every decoded frame, scaled to w × h grey."""
    flt = f"scale={w}:{h}:flags=area" + (f",{vf}" if vf else "")
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-vf", flt, "-f", "rawvideo", "-pix_fmt", "gray",
                        "-"], capture_output=True, check=True)
    n = len(r.stdout) // (w * h)
    return np.frombuffer(r.stdout, np.uint8)[:n * w * h].reshape(n, h, w)


def read_rgb(path: Path, w: int, h: int) -> np.ndarray:
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}:flags=area", "-f",
                        "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    n = len(r.stdout) // (w * h * 3)
    return np.frombuffer(r.stdout, np.uint8)[:n * w * h * 3].reshape(n, h, w, 3)


def decode(frame: np.ndarray) -> Tuple[int, int]:
    """(source id, source frame index) of a pattern frame (grey, PW × PH layout at any size)."""
    h, w = frame.shape[:2]
    bw = w / 16
    top = h * 2 / 9
    y = int(top / 2)
    idx = sum(1 << b for b in range(16) if frame[y, int(b * bw + bw / 2)] > 128)
    y2 = int((h * 5 / 18 + h / 2) / 2)
    sw = w / 4
    sid = sum(1 << b for b in range(4) if frame[y2, int(b * sw + sw / 2)] > 128)
    return sid, idx


def decode_all(path: Path) -> List[Tuple[int, int]]:
    return [decode(f) for f in read_gray(path)]


def flash_beep(path: Path, seconds: int, rate: Fraction, w: int = PW, h: int = PH, beep_ms: int = 20,
               tmp: Optional[Path] = None) -> Path:
    """White frame at each whole second, black otherwise; a 1 kHz beep of `beep_ms` at each second."""
    n = int(seconds * rate)
    flashes = {int(np.ceil(s * rate)) for s in range(seconds)}
    frames = ((np.full((h, w, 3), 255 if i in flashes else 0, np.uint8)) for i in range(n))
    sr = 48000
    x = np.zeros(seconds * sr, np.float32)
    t = np.arange(int(sr * beep_ms / 1000)) / sr
    for s in range(seconds):                       # at the start time of that second's flash frame
        k = int(np.ceil(s * rate))
        a = int(round(k / rate * sr))
        x[a:a + len(t)] = 0.5 * np.sin(2 * np.pi * 1000 * t)
    wav = (tmp or path.parent) / (path.stem + "_beep.wav")
    write_wav(wav, np.stack([x, x], 1), sr)
    return encode_frames(path, frames, w, h, f"{rate.numerator}/{rate.denominator}", audio=wav)


def write_wav(path: Path, x: np.ndarray, sr: int = 48000) -> Path:
    import wave
    y = np.clip(x, -1, 1)
    if y.ndim == 1:
        y = y[:, None]
    pcm = (y * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return path


def read_audio(path: Path, sr: int = 48000) -> np.ndarray:
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(sr), "-f",
                        "f32le", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


def onsets(x: np.ndarray, sr: int = 48000, thresh: float = 0.05, min_gap_s: float = 0.5) -> List[float]:
    """Times (s) where |x| first rises above thresh, at least min_gap_s apart."""
    hits = np.flatnonzero(np.abs(x) > thresh)
    out, last = [], -1e9
    for k in hits:
        t = k / sr
        if t - last >= min_gap_s:
            out.append(t)
        last = t if t - last >= min_gap_s else last
    return out


def ebur128(path: Path) -> dict:
    """Integrated loudness (LUFS) and true peak (dBTP) of a file's audio."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0", "-af",
                        "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    import re
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    i = float(re.search(r"I:\s*(-?[\d.]+) LUFS", tail).group(1))
    tp = re.search(r"Peak:\s*(-?[\d.]+|-inf) dBFS", tail)
    return {"integrated_lufs": i, "true_peak_dbtp": float(tp.group(1)) if tp and "inf" not in tp.group(1) else None}
