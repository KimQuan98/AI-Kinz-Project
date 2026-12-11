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


# ── M8 S4 helpers (PHASE3_M8_PLAN §10): streams, packets, full decode, container layout, measures ──

def ffmpeg_info(path: Path) -> str:
    """FFmpeg's description of a file (stderr of `ffmpeg -i`); the bundled build has no ffprobe."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True)
    return r.stderr.decode("utf-8", errors="replace")


def streams(path: Path) -> List[dict]:
    """Every stream of a file, in order: kind (video/audio/subtitle/data), codec, language tag, and for
    video width/height/fps, for audio rate/channels, plus that stream's metadata lines."""
    import re
    text = ffmpeg_info(path)
    out = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"\s*Stream #0:(\d+)(?:\[0x[0-9a-f]+\])?(?:\(([^)]*)\))?: (Video|Audio|Subtitle|Data): (\w+)(.*)",
                     line)
        if not m:
            continue
        s = {"index": int(m.group(1)), "lang": m.group(2), "kind": m.group(3).lower(), "codec": m.group(4),
             "line": line.strip(), "metadata": {}}
        rest = m.group(5)
        if s["kind"] == "video":
            wh = re.search(r"(\d{2,5})x(\d{2,5})", rest)
            if wh:
                s["width"], s["height"] = int(wh.group(1)), int(wh.group(2))
            fps = re.search(r"([\d.]+) fps", rest)
            s["fps"] = float(fps.group(1)) if fps else None
        elif s["kind"] == "audio":
            hz = re.search(r"(\d+) Hz", rest)
            s["rate"] = int(hz.group(1)) if hz else None
            s["layout"] = "stereo" if "stereo" in rest else "mono" if "mono" in rest else rest.split(",")[2].strip() \
                if rest.count(",") >= 2 else None
        j = i + 1
        if j < len(lines) and lines[j].strip() == "Metadata:":
            j += 1
            while j < len(lines) and re.match(r"\s{6,}\S", lines[j]) and ":" in lines[j]:
                k, v = lines[j].split(":", 1)
                s["metadata"][k.strip()] = v.strip()
                j += 1
        out.append(s)
    return out


def container_metadata(path: Path) -> dict:
    """The container-level (input #0) metadata of a file."""
    import re
    lines = ffmpeg_info(path).splitlines()
    md: dict = {}
    for i, line in enumerate(lines):
        if line.startswith("Input #0"):
            j = i + 1
            if j < len(lines) and lines[j].strip() == "Metadata:":
                j += 1
                while j < len(lines) and re.match(r"\s{4,}\S", lines[j]) and ":" in lines[j] \
                        and not lines[j].strip().startswith(("Duration", "Stream")):
                    k, v = lines[j].split(":", 1)
                    md[k.strip()] = v.strip()
                    j += 1
            break
    return md


def packets(path: Path) -> dict:
    """Per stream index: its time base and every packet's (dts, pts, duration), read without decoding
    (`-c copy -f framecrc`)."""
    from fractions import Fraction as F
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-map", "0", "-c", "copy", "-f", "framecrc", "-"],
                       capture_output=True, check=True)
    out: dict = {}
    for line in r.stdout.decode("utf-8", errors="replace").splitlines():
        if line.startswith("#tb "):
            idx, tb = line[4:].split(":")
            n, d = tb.strip().split("/")
            out[int(idx)] = {"tb": F(int(n), int(d)), "packets": []}
        elif line and not line.startswith("#"):
            p = [x.strip() for x in line.split(",")]
            out[int(p[0])]["packets"].append((int(p[1]), int(p[2]), int(p[3])))
    return out


def stream_span_s(pk: dict) -> Tuple[float, float]:
    """(first presentation time, end of the last packet) of one stream from packets(), in seconds."""
    ps = pk["packets"]
    t0 = min(p[1] for p in ps)
    t1 = max(p[1] + p[2] for p in ps)
    return float(t0 * pk["tb"]), float(t1 * pk["tb"])


def full_decode(path: Path) -> Tuple[int, str]:
    """`ffmpeg -xerror -v error -i … -f null -`: the exit code and everything it printed (empty when clean)."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-xerror", "-v", "error", "-i", str(path), "-f", "null",
                        "-"], capture_output=True)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", errors="replace").strip()


def decoded_samples(path: Path) -> Tuple[int, int, int]:
    """(samples per channel, sample rate, channels) of the first audio stream, decoded in full at its own rate
    and layout (the decoder drops the priming the container declares)."""
    info = [s for s in streams(path) if s["kind"] == "audio"][0]
    ch = 2 if info.get("layout") == "stereo" else 1 if info.get("layout") == "mono" else 2
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "s16le", "-acodec",
                        "pcm_s16le", "-ac", str(ch), "-"], capture_output=True, check=True)
    return len(r.stdout) // (2 * ch), info["rate"], ch


def top_atoms(path: Path) -> List[str]:
    """The top-level box types of an MP4 / MOV / M4A file, in file order."""
    import struct
    out, size_total = [], Path(path).stat().st_size
    with open(path, "rb") as fh:
        pos = 0
        while pos + 8 <= size_total:
            fh.seek(pos)
            size, typ = struct.unpack(">I4s", fh.read(8))
            if size == 1:
                size = struct.unpack(">Q", fh.read(8))[0]
            elif size == 0:
                size = size_total - pos
            if size < 8:
                raise ValueError(f"bad box size {size} at {pos}")
            out.append(typ.decode("latin-1"))
            pos += size
    return out


def _vint(fh, keep_marker: bool):
    b0 = fh.read(1)
    if not b0:
        return None, 0
    first = b0[0]
    n = 1
    while n <= 8 and not first & (0x80 >> (n - 1)):
        n += 1
    if n > 8:
        raise ValueError("bad EBML vint")
    v = first if keep_marker else first & ((0x80 >> (n - 1)) - 1)
    for b in fh.read(n - 1):
        v = (v << 8) | b
    return v, n


def webm_segment_children(path: Path) -> List[str]:
    """The ids (hex) of the top-level elements inside the WebM Segment, in order (EBML)."""
    size_total = Path(path).stat().st_size
    out = []
    with open(path, "rb") as fh:
        while fh.tell() < size_total:
            eid, _ = _vint(fh, True)
            size, n = _vint(fh, False)
            if eid == 0x18538067:                               # Segment: walk its children
                end = size_total if size == (1 << (7 * n)) - 1 else fh.tell() + size
                while fh.tell() < end:
                    cid, _ = _vint(fh, True)
                    if cid is None:
                        break
                    csize, cn = _vint(fh, False)
                    out.append(f"{cid:X}")
                    if csize == (1 << (7 * cn)) - 1:            # unknown size (a live cluster): stop here
                        break
                    fh.seek(csize, 1)
                break
            fh.seek(size, 1)
    return out


WEBM_CUES = "1C53BB6B"


def wav_header(path: Path) -> dict:
    """RIFF / RF64 sizes of a WAV file against its length: riff_ok (RIFF size = file − 8, or the ds64 value),
    data_ok (the data chunk reaches the end of the file, allowing one pad byte)."""
    import struct
    size_total = Path(path).stat().st_size
    with open(path, "rb") as fh:
        head = fh.read(12)
        tag = head[:4].decode("latin-1")
        riff = struct.unpack("<I", head[4:8])[0]
        ds64_riff = ds64_data = None
        info = {"tag": tag, "file_size": size_total, "riff_size": riff}
        while True:
            hdr = fh.read(8)
            if len(hdr) < 8:
                break
            cid, size = hdr[:4], struct.unpack("<I", hdr[4:])[0]
            if cid == b"ds64":
                body = fh.read(size)
                ds64_riff, ds64_data = struct.unpack("<QQ", body[:16])
                continue
            if cid == b"data":
                data = ds64_data if (size == 0xFFFFFFFF and ds64_data is not None) else size
                info.update(data_size=data, data_offset=fh.tell())
                break
            fh.seek(size + (size & 1), 1)
    want_riff = ds64_riff if (tag == "RF64" and riff == 0xFFFFFFFF) else riff
    info["riff_ok"] = want_riff == size_total - 8
    info["data_ok"] = "data_size" in info and info["data_offset"] + info["data_size"] in (size_total, size_total - 1)
    return info


def block_means(frame: np.ndarray, bs: int = 20) -> np.ndarray:
    """Mean colour of every bs × bs block (rows, cols, channels)."""
    h, w = frame.shape[:2]
    f = frame[:h - h % bs, :w - w % bs].astype(np.float64)
    return f.reshape(h // bs, bs, w // bs, bs, -1).mean(axis=(1, 3))


def differs(frame: np.ndarray, ref: np.ndarray, tol: float = 8.0, bs: int = 20) -> bool:
    """True when some bs × bs block's mean differs from the reference by more than tol in any channel."""
    return bool(np.abs(block_means(frame, bs) - block_means(ref, bs)).max() > tol)


def ink_box(mask: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
    """(x0, y0, x1, y1) of the True pixels, end exclusive, or None."""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def line_bands(mask: np.ndarray, min_gap: int = 2) -> List[Tuple[int, int]]:
    """Horizontal bands of rows that hold ink, separated by at least min_gap empty rows: text lines."""
    rows = mask.any(axis=1)
    bands, start, gap = [], None, 0
    for y, on in enumerate(rows):
        if on:
            if start is None:
                start = y
            gap = 0
            end = y + 1
        elif start is not None:
            gap += 1
            if gap >= min_gap:
                bands.append((start, end))
                start, gap = None, 0
    if start is not None:
        bands.append((start, end))
    return bands


def psnr_per_frame(a: Path, b: Path) -> List[float]:
    """FFmpeg's psnr filter (average over the Y, U and V planes) for every frame of b against a."""
    import os
    import re
    import tempfile
    fd, stats = tempfile.mkstemp(suffix=".log")
    os.close(fd)
    try:
        sp = stats.replace("\\", "/").replace(":", "\\:")
        subprocess.run([FFMPEG, "-v", "error", "-i", str(a), "-i", str(b), "-lavfi",
                        f"[0:v][1:v]psnr=stats_file='{sp}'", "-f", "null", "-"], check=True, capture_output=True)
        vals = []
        for line in Path(stats).read_text(encoding="utf-8").splitlines():
            m = re.search(r"psnr_avg:(inf|[\d.]+)", line)
            if m:
                vals.append(float("inf") if m.group(1) == "inf" else float(m.group(1)))
        return vals
    finally:
        os.unlink(stats)


def true_peak_dbtp(path: Path) -> Optional[float]:
    """The true peak (dBTP) of a file's first audio stream (EBU R128 meter, 4× oversampled)."""
    return ebur128(path)["true_peak_dbtp"]


# Encode a generated RGB fixture as tagged BT.709 limited range (as phone and camera video is), so the
# colours read back are the colours written; an untagged source is BT.601 by FFmpeg's default.
BT709 = ["-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709", "-color_primaries",
         "bt709", "-color_trc", "bt709", "-color_range", "tv"]


RESULTS: dict = {}


def record(section: str, key: str, value) -> None:
    """Keep a measured value for the S4 evidence file (written only when AIKINZ_RENDER_EVIDENCE names a path)."""
    RESULTS.setdefault(section, {})[key] = value
