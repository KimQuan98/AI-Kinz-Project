"""
Runs render plans (PHASE3_PLAN.md §4.3–§4.7): video segments with a cache,
the whole-range audio pass, the join and mux, and the output checks.
Used by video.render (final, originals) and video.preview (proxies).

Everything that runs FFmpeg goes through a `Run` callable, which for a job
is the job context's FFmpeg runner (the per-job process registry, so a
cancel stops only that job's processes; real progress; a real deadline).

Segments (§4.4):
  * each segment is encoded video-only with identical settings into its own
    MP4 (H.264 / H.265; MOV for ProRes, WebM for VP9). The plan named raw
    Annex-B streams for H.264/H.265; measured on this FFmpeg build, joining
    Annex-B segments that contain B-frames gives misordered timestamps after
    the mux (frames 2, 3, 3, 4 … at the start), while per-segment MP4 joined
    with the concat demuxer and stream copy gave every frame once with a
    constant timestamp step. So segments are MP4 and are never re-encoded
    when joined.
  * a segment's file name is its cache key: the SHA-256 of canonical JSON of
    the compiler version, the effective FFmpeg build, the segment's filter
    script (frame numbers relative to the segment), every input's source
    SHA-256 and the source range it reads, the encoder settings, the size and
    rate, the frame count, each burned-in ASS file's SHA-256 and the font
    files' SHA-256. A cached file is reused only if its frame count is right.
Audio (§4.3): the M6 audio graph (audiograph.build) for the whole range,
once, to a float WAV, cached by its own key; loudness is two-pass.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .. import config
from . import audiograph, captions, compiler, fonts, loops
from .timebase import frame_of, time_of

RENDER_VERSION = 1


class RenderError(RuntimeError):
    def __init__(self, message: str, code: str = "render"):
        super().__init__(message)
        self.code = code


# ── encoders ───────────────────────────────────────────────────────────────

COLOR_TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]

H264_QUALITY = {"high": ("medium", 18), "standard": ("veryfast", 21), "small": ("medium", 26)}

FORMATS = {
    # name: container, segment extension, video kind, audio codec args, subtitle codec, output media type
    "mp4_h264":   {"ext": ".mp4", "seg": ".mp4", "video": "h264", "audio": ["-c:a", "aac", "-b:a", "192k"],
                   "subs": "mov_text", "media": "video", "label": "MP4 (H.264 + AAC)"},
    "mp4_h265":   {"ext": ".mp4", "seg": ".mp4", "video": "h265", "audio": ["-c:a", "aac", "-b:a", "192k"],
                   "subs": "mov_text", "media": "video", "label": "MP4 (H.265 + AAC)"},
    "webm_vp9":   {"ext": ".webm", "seg": ".webm", "video": "vp9", "audio": ["-c:a", "libopus", "-b:a", "160k"],
                   "subs": "webvtt", "media": "video", "label": "WebM (VP9 + Opus)"},
    "mov_prores": {"ext": ".mov", "seg": ".mov", "video": "prores", "audio": ["-c:a", "pcm_s16le"],
                   "subs": "mov_text", "media": "video", "label": "MOV (ProRes 422)"},
    "m4a":        {"ext": ".m4a", "video": None, "audio": ["-c:a", "aac", "-b:a", "192k"], "subs": None,
                   "media": "audio", "label": "M4A (AAC audio)"},
    "wav":        {"ext": ".wav", "video": None, "audio": ["-c:a", "pcm_s16le"], "subs": None,
                   "media": "audio", "label": "WAV (audio)"},
    "mp3":        {"ext": ".mp3", "video": None, "audio": ["-c:a", "libmp3lame", "-b:a", "192k"], "subs": None,
                   "media": "audio", "label": "MP3 (audio)"},
    "gif":        {"ext": ".gif", "seg": ".mp4", "video": "h264", "audio": None, "subs": None,
                   "media": "image", "label": "GIF (from the rendered result)"},
}
GIF_MAX_S = 60
GIF_MAX_PX = 720
GIF_FPS = 15
MAX_OUTPUT_PIXELS = 3840 * 2160


def gop(fps: Tuple[int, int]) -> int:
    """A keyframe every 2 seconds."""
    return max(1, round(2 * fps[0] / fps[1]))


def video_args(kind: str, fps: Tuple[int, int], quality: str = "standard", preview: bool = False) -> List[str]:
    """Encoder settings for one segment. Identical for every segment of one render."""
    g = str(gop(fps))
    if kind == "h264":
        preset, crf = ("veryfast", 28) if preview else H264_QUALITY[quality]
        return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high", "-pix_fmt", "yuv420p",
                "-g", g, "-bf", "3", "-x264-params", "open-gop=0", *COLOR_TAGS]
    if kind == "h265":
        return ["-c:v", "libx265", "-preset", "medium", "-crf", "24", "-pix_fmt", "yuv420p", "-tag:v", "hvc1",
                "-g", g, "-x265-params", "log-level=error:open-gop=0", *COLOR_TAGS]
    if kind == "vp9":
        return ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1", "-deadline", "good",
                "-cpu-used", "4", "-pix_fmt", "yuv420p", "-g", g, *COLOR_TAGS]
    if kind == "prores":
        return ["-c:v", "prores_ks", "-profile:v", "2", "-vendor", "apl0", "-pix_fmt", "yuv422p10le", *COLOR_TAGS]
    raise RenderError(f"unknown video encoder {kind}")


def pix_fmt_of(kind: str) -> str:
    return "yuv422p10le" if kind == "prores" else "yuv420p"


# ── runner ─────────────────────────────────────────────────────────────────

# run(args, duration_s=None, step=None, span=(lo, hi), cwd=None, stderr_file=None) -> stderr tail
Run = Callable[..., List[str]]


def subprocess_run(args: List[str], duration_s=None, step=None, span=(0, 100), cwd=None, stderr_file=None):
    """A plain runner (tests, tools). Jobs use JobContext.ffmpeg instead."""
    from processors import FFMPEG
    p = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-y", *args], cwd=cwd, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if stderr_file:
        Path(stderr_file).write_text(p.stderr, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError(f"FFmpeg failed (exit {p.returncode}): " + "\n".join(p.stderr.splitlines()[-8:]))
    return p.stderr.splitlines()[-40:]


# ── identities and hashes ──────────────────────────────────────────────────

_id_lock = threading.Lock()
_ffmpeg_id: Optional[str] = None
_hash_cache: Dict[Tuple[str, int, int], str] = {}


def ffmpeg_identity() -> str:
    """SHA-256 of the FFmpeg binary plus its -version text, once per process (§4.4 item 4)."""
    global _ffmpeg_id
    with _id_lock:
        if _ffmpeg_id is None:
            from processors import FFMPEG
            h = hashlib.sha256()
            with open(FFMPEG, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            v = subprocess.run([FFMPEG, "-hide_banner", "-version"], capture_output=True, text=True)
            h.update(v.stdout.encode("utf-8"))
            _ffmpeg_id = h.hexdigest()
        return _ffmpeg_id


def file_sha256(path: Path) -> str:
    st = Path(path).stat()
    k = (str(path), st.st_size, int(st.st_mtime_ns))
    with _id_lock:
        if k in _hash_cache:
            return _hash_cache[k]
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    with _id_lock:
        _hash_cache[k] = h.hexdigest()
    return _hash_cache[k]


def font_hashes(tracks: List[dict]) -> List[str]:
    """SHA-256 of every font file (regular and bold) of the families the caption styles use, plus the
    Simplified Chinese fallback the writer may switch to (§4.4 item 5)."""
    st = fonts.state()
    if not st["available"]:
        raise RenderError(st["reason"] or "Caption fonts are unavailable.", code="fonts")
    fams = {t["style"]["font"] for t in tracks} | {fonts.FALLBACK}
    return sorted(f["sha256"] for f in st["manifest"]["files"] if f["family"] in fams)


def canonical_key(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _floor_ts(us: int) -> str:
    """ASS time, rounded down to the centisecond: a cue never starts or ends after its frame."""
    cs = max(0, us) // 10_000
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def segment_ass(doc: dict, track: dict, f0: int, f1: int) -> str:
    """The M6 ASS file of one caption track for timeline frames [f0, f1), times relative to f0, at the
    sequence size (libass scales it to the frame it draws on)."""
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    a, b = time_of(f0, N, D), time_of(f1, N, D)
    part = compiler.segment_cues(track, a, b)
    return captions.write_ass(part, doc["settings"]["width"], doc["settings"]["height"], ts=_floor_ts)


# ── cache directories ──────────────────────────────────────────────────────

def cache_dir(kind: str, owner: int) -> Path:
    """<data>/cache/<kind>/<owner>/ : kind is 'render' (final segments and audio) or 'previews'."""
    if kind not in ("render", "previews"):
        raise ValueError(kind)
    if not isinstance(owner, int) or owner <= 0:
        raise ValueError("owner")
    d = config.data_dir() / "cache" / kind / str(owner)
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_limit_bytes(kind: str) -> int:
    mb = config._env_int("AIKINZ_PREVIEW_CACHE_MB", 2048) if kind == "previews" else \
        config._env_int("AIKINZ_RENDER_CACHE_MB", 10240)
    return mb * 1024 * 1024


def evict(d: Path, limit: int, keep: set) -> int:
    """Remove the least recently used files until the folder is under `limit` bytes (never `keep`)."""
    files = []
    for p in d.iterdir():
        if p.is_file() and not p.name.startswith("."):
            st = p.stat()
            files.append((st.st_mtime, st.st_size, p))
    total = sum(s for _, s, _ in files)
    removed = 0
    for _mt, size, p in sorted(files):
        if total <= limit:
            break
        if p.name in keep:
            continue
        try:
            p.unlink()
            total -= size
            removed += 1
        except OSError:
            pass
    return removed


def _touch(p: Path) -> None:
    try:
        os.utime(p, None)
    except OSError:
        pass


# ── counting and probing ───────────────────────────────────────────────────

def count_frames(run: Run, path: Path, work: Path) -> int:
    """Video packets of the first video stream (one per frame), without decoding."""
    out = work / f".frames-{os.getpid()}-{threading.get_ident()}.txt"
    run(["-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "framecrc", str(out)])
    try:
        return sum(1 for line in out.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#"))
    finally:
        out.unlink(missing_ok=True)


def frame_times(run: Run, path: Path, work: Path) -> List[int]:
    """Presentation timestamps (in the stream's time base) of every video packet, in order."""
    out = work / f".pts-{os.getpid()}-{threading.get_ident()}.txt"
    run(["-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "framecrc", str(out)])
    try:
        pts = []
        for line in out.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                pts.append(int(line.split(",")[2]))
        return sorted(pts)
    finally:
        out.unlink(missing_ok=True)


_DS64_MIN = 28          # RF64 ds64: RIFF size, data size, sample count (8 bytes each), table length (4)
_FMT_MIN = 16           # WAVEFORMAT: tag, channels, rate, byte rate, block align, bits per sample
_FMT_EXT_MIN = 40       # WAVEFORMATEXTENSIBLE: the 18 bytes above + cbSize, then 22 bytes of extension
_WAVE_PCM, _WAVE_FLOAT, _WAVE_EXTENSIBLE = 0x0001, 0x0003, 0xFFFE
_BITS = {_WAVE_PCM: (8, 16, 24, 32), _WAVE_FLOAT: (32, 64)}           # supported container sizes
_GUID_TAIL = bytes.fromhex("00001000800000aa00389b71")                # KSDATAFORMAT_SUBTYPE_* after the tag


def _fmt_block(body: bytes) -> int:
    """The block alignment of a complete fmt chunk body, or -1 when the format is not one this module
    reads: PCM (1) or IEEE float (3), directly or as WAVE_FORMAT_EXTENSIBLE with the PCM or float subtype
    GUID. The sample rate must be above 0, the byte rate must equal rate × block alignment, and the block
    alignment must equal channels × bits per sample ÷ 8 for a supported container size. An extensible
    fmt must hold the whole extension it declares (cbSize at least 22, and 18 + cbSize bytes present)."""
    tag, channels, rate, brate, align, bits = struct.unpack("<HHIIHH", body[:16])
    if tag == _WAVE_EXTENSIBLE:
        # FFmpeg writes this for more than 2 channels, PCM wider than 16 bits or rates above 48 kHz
        # (the render cache itself always writes float stereo with tag 3)
        if len(body) < _FMT_EXT_MIN:
            return -1
        cb, valid, mask = struct.unpack("<HHI", body[16:24])
        sub = body[24:40]
        if cb < 22 or len(body) < 18 + cb or sub[4:] != _GUID_TAIL:
            return -1
        tag = struct.unpack("<I", sub[:4])[0]
        if not 1 <= valid <= bits or bin(mask).count("1") > channels:
            return -1
    if tag not in _BITS or bits not in _BITS[tag]:
        return -1                                            # unknown format tag, or an unsupported size
    if channels < 1 or rate < 1 or align != channels * bits // 8 or brate != rate * align:
        return -1
    return align


def wav_samples(path: Path) -> int:
    """Sample frames in a WAV or RF64 file (any chunk layout), or -1 when the file is not a usable WAV.

    Only whole frames actually present count: a file cut short in its data reports what it holds, not
    what its header claims. A malformed, truncated or unsupported header (a chunk shorter than it says,
    a ds64 or fmt chunk too short to read, a format other than PCM or IEEE float (_fmt_block), an
    inconsistent rate, byte rate or block alignment, an RF64 file without its ds64 size) gives -1, so a damaged cache entry is rendered again instead of failing the render."""
    try:
        return _wav_samples(path)
    except (OSError, ValueError, struct.error):
        return -1


def _wav_samples(path: Path) -> int:
    file_size = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(12)
        if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
            return -1
        rf64 = head[:4] == b"RF64"
        block, size64 = 0, None
        while True:
            hdr = fh.read(8)
            if len(hdr) < 8:
                return -1                                   # no data chunk, or cut inside a chunk header
            cid, size = hdr[:4], struct.unpack("<I", hdr[4:])[0]
            if cid == b"data":
                if size == 0xFFFFFFFF and rf64:
                    if size64 is None:
                        return -1                           # RF64 data size lives in ds64, which is missing
                    n = size64
                else:
                    n = size
                if block <= 0:
                    return -1                               # no fmt chunk before the data
                n = min(n, max(0, file_size - fh.tell()))   # only bytes actually present
                return n // block
            if cid in (b"ds64", b"fmt "):
                body = fh.read(size)
                if len(body) < size:
                    return -1                               # cut inside the chunk
                if cid == b"ds64":
                    if size < _DS64_MIN:
                        return -1
                    size64 = struct.unpack("<Q", body[8:16])[0]
                else:
                    if size < _FMT_MIN:
                        return -1
                    block = _fmt_block(body)
                    if block < 1:
                        return -1                           # unsupported or inconsistent format
                if size & 1:
                    fh.seek(1, 1)
                continue
            if fh.tell() + size > file_size:
                return -1                                   # cut inside a chunk before the data
            fh.seek(size + (size & 1), 1)


# ── segments ───────────────────────────────────────────────────────────────

@dataclass
class SegmentResult:
    index: int
    path: Path
    frames: int
    reused: bool
    key: str


@dataclass
class VideoJob:
    """Everything needed to render a plan's video."""
    doc: dict
    plan: compiler.Plan
    paths: Dict[str, Path]             # media id → file read
    shas: Dict[str, str]               # media id → SHA-256 of that file
    encoder: List[str]
    seg_ext: str
    cache: Path
    work: Path
    threads: List[str] = field(default_factory=list)


def segment_key(job: VideoJob, seg: compiler.Segment, ass_texts: List[str], font_shas: List[str]) -> str:
    return canonical_key({
        "v": [compiler.COMPILER_VERSION, RENDER_VERSION], "ffmpeg": ffmpeg_identity(),
        "script": seg.script, "frames": seg.frames, "size": [job.plan.width, job.plan.height],
        "fps": list(job.plan.fps), "inputs": [[job.shas[i.media_id], i.seek_us, i.dur_us, i.still]
                                              for i in seg.inputs],
        "encoder": job.encoder, "ext": job.seg_ext,
        "ass": [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in ass_texts],
        "fonts": font_shas if ass_texts else [],
    })


def _escape_concat(p: Path) -> str:
    return "file '" + str(Path(p).resolve()).replace("\\", "/").replace("'", "'\\''") + "'"


def render_segments(run: Run, job: VideoJob, on_progress: Callable[[float, str], None],
                    cancelled: Callable[[], bool], span=(0.0, 90.0), log=lambda m: None) -> List[SegmentResult]:
    """Reuse or encode every segment of the plan; progress is weighted by frames."""
    from processors import _ffmpeg_filter_path
    N, D = job.plan.fps
    total = max(1, job.plan.frames)
    done = 0
    out: List[SegmentResult] = []
    font_dir = _ffmpeg_filter_path(str(fonts.FONT_DIR))
    for seg in job.plan.segments:
        if cancelled():
            raise RenderError("cancelled", code="cancelled")
        tracks = [t for t in job.doc["tracks"] if t["kind"] == "caption" and t["id"] in seg.ass]
        tracks.sort(key=lambda t: seg.ass.index(t["id"]))
        ass_texts = [segment_ass(job.doc, t, seg.f0, seg.f1) for t in tracks]
        font_shas = font_hashes(tracks) if tracks else []
        key = segment_key(job, seg, ass_texts, font_shas)
        final = job.cache / f"{key}{job.seg_ext}"
        lo = span[0] + (span[1] - span[0]) * done / total
        hi = span[0] + (span[1] - span[0]) * (done + seg.frames) / total
        if final.exists():
            try:
                n = count_frames(run, final, job.work)
            except Exception:  # noqa: BLE001 — unreadable: render it again
                n = -1
            if n == seg.frames:
                _touch(final)
                out.append(SegmentResult(seg.index, final, n, True, key))
                done += seg.frames
                on_progress(hi, f"Segment {seg.index + 1} of {len(job.plan.segments)}: reused")
                log(f"segment {seg.index} frames [{seg.f0},{seg.f1}) reused {key[:16]}")
                continue
            final.unlink(missing_ok=True)
        script = seg.script.replace("{FONTS}", font_dir)
        for i, text in enumerate(ass_texts):
            ap = job.work / f"seg{seg.index:05d}_{i}.ass"
            ap.write_text(text, encoding="utf-8")
            script = script.replace("{ASS" + str(i) + "}", _ffmpeg_filter_path(str(ap)))
        sp = job.work / f"seg{seg.index:05d}.filter"
        sp.write_text(script, encoding="utf-8")
        args = [*job.threads]
        for inp in seg.inputs:
            src = str(job.paths[inp.media_id])
            if inp.still:
                args += ["-loop", "1", "-framerate", f"{N}/{D}", "-t", compiler._f(inp.dur_us / 1e6), "-i", src]
            else:
                args += ["-ss", compiler._f(inp.seek_us / 1e6), "-t", compiler._f(inp.dur_us / 1e6), "-i", src]
        tmp = job.cache / f".{key}.{os.getpid()}.{threading.get_ident()}{job.seg_ext}"
        args += ["-/filter_complex", str(sp), "-map", "[out]", "-an", "-sn", "-dn", "-map_metadata", "-1",
                 *job.encoder, "-r", f"{N}/{D}", "-frames:v", str(seg.frames),
                 str(tmp)]
        on_progress(lo, f"Rendering segment {seg.index + 1} of {len(job.plan.segments)}")
        try:
            run(args, duration_s=seg.frames * D / N, span=(lo, hi))
            n = count_frames(run, tmp, job.work)
            if n != seg.frames:
                raise RenderError(f"segment {seg.index} has {n} frames, expected {seg.frames}", code="frames")
            try:
                os.replace(tmp, final)
            except PermissionError:
                # Another job made the same segment meanwhile and has it open (Windows): theirs is identical.
                if not final.is_file():
                    raise
        finally:
            tmp.unlink(missing_ok=True)
        out.append(SegmentResult(seg.index, final, seg.frames, False, key))
        log(f"segment {seg.index} frames [{seg.f0},{seg.f1}) rendered {key[:16]} inputs={len(seg.inputs)}")
        done += seg.frames
        on_progress(hi, None)
    return out


def join_segments(run: Run, segs: List[SegmentResult], work: Path, out: Path) -> Path:
    """Stream-copy join (concat demuxer); no re-encoding."""
    lst = work / "segments.txt"
    lst.write_text("ffconcat version 1.0\n" + "".join(_escape_concat(s.path) + "\n" for s in segs),
                   encoding="utf-8")
    run(["-f", "concat", "-safe", "0", "-i", str(lst), "-map", "0:v:0", "-c", "copy", str(out)])
    return out


# ── audio ──────────────────────────────────────────────────────────────────

_LOUD_KEYS = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
# loudnorm's accepted range for measured_I and measured_thresh (FFmpeg: -99..0). S4-F3: a mix measuring above
# it gets a headroom gain to the target and is measured again; the second pass uses that measurement.
_LOUD_MAX = 0.0


def needs_headroom(measured: dict) -> bool:
    return measured["input_i"] > _LOUD_MAX or measured["input_thresh"] > _LOUD_MAX


def headroom_gain_db(measured: dict, target: str) -> float:
    """The gain that brings the measured integrated loudness to the target (a negative number)."""
    return round(float(target) - measured["input_i"], 2)


def parse_loudnorm(text: str) -> Optional[dict]:
    """The JSON block loudnorm prints at the end (print_format=json)."""
    m = list(re.finditer(r"\{[^{}]*\"input_i\"[^{}]*\}", text, re.S))
    if not m:
        return None
    try:
        d = json.loads(m[-1].group(0))
        return {k: float(d[k]) for k in _LOUD_KEYS}
    except (ValueError, KeyError):
        return None


@dataclass
class AudioJob:
    doc: dict
    facts: Dict[str, audiograph.Facts]
    rng_us: Tuple[int, int]
    paths: Dict[str, Path]
    shas: Dict[str, str]
    envelope: Optional[dict]
    noise_floors: Dict[str, Optional[float]]
    cache: Path
    work: Path
    threads: List[str] = field(default_factory=list)


def _audio_inputs(g: dict, paths: Dict[str, Path], group_files: Optional[Dict[int, Path]] = None) -> List[str]:
    args = []
    for inp in g["inputs"]:
        src = group_files[inp["group"]] if "group" in inp else paths[inp["media_id"]]
        args += ["-ss", inp["seek_s"], "-i", str(Path(src).resolve())]
    return args


def _input_ids(job: AudioJob, g: dict, group_keys: List[str]) -> list:
    """What each input is, for a cache key: a file's SHA-256 and seek, or a group's own key."""
    return [["group", group_keys[i["group"]]] if "group" in i else [job.shas[i["media_id"]], i["seek_s"]]
            for i in g["inputs"]]


def _group_keys(job: AudioJob, g: dict) -> List[str]:
    """§4.3 item 5: the cache key of each group WAV (groups come in dependency order)."""
    keys: List[str] = []
    for grp in g.get("groups") or []:
        keys.append(canonical_key({"v": [RENDER_VERSION, "group"], "ffmpeg": ffmpeg_identity(),
                                   "script": grp["filter_script"], "rate": job.doc["settings"]["sample_rate"],
                                   "samples": grp["samples"], "inputs": _input_ids(job, grp, keys)}))
    return keys


def _audio_key(job: AudioJob, g: dict, stage: str, group_keys: Optional[List[str]] = None) -> str:
    return canonical_key({"v": [RENDER_VERSION, stage], "ffmpeg": ffmpeg_identity(), "script": g["filter_script"],
                          "cmd": g["sendcmd_scripts"], "samples": g["out_samples"],
                          "inputs": _input_ids(job, g, group_keys or [])})


def _render_groups(run: Run, job: AudioJob, g: dict, keys: List[str], log=lambda m: None,
                   stats: Optional[dict] = None) -> Dict[int, Path]:
    """Each group's float WAV in the per-owner cache, in dependency order. A cached WAV is reused only
    when it has exactly the group's sample count (the render range); otherwise it is rendered again."""
    files: Dict[int, Path] = {}
    stats = stats if stats is not None else {}
    for k, grp in enumerate(g.get("groups") or []):
        final = job.cache / f"{keys[k]}.grp.wav"
        n_have = wav_samples(final) if final.exists() else None
        if n_have == grp["samples"]:
            _touch(final)
            stats["groups_reused"] = stats.get("groups_reused", 0) + 1
        else:
            if n_have is not None:
                log(f"audio group {k} cache entry invalid ({n_have} samples, expected {grp['samples']}): rendered again")
                stats["groups_invalid"] = stats.get("groups_invalid", 0) + 1
            fs = job.work / f"audio_group{k}.filter"
            fs.write_text(grp["filter_script"], encoding="utf-8")
            tmp = job.cache / f".{keys[k]}.{os.getpid()}.{threading.get_ident()}.wav"
            try:
                run([*job.threads, *_audio_inputs(grp, job.paths, files), "-/filter_complex", str(fs),
                     "-map", "[out]", "-c:a", "pcm_f32le", "-f", "wav", "-rf64", "auto", "-map_metadata", "-1",
                     str(tmp)], cwd=str(job.work))
                n = wav_samples(tmp)
                if n != grp["samples"]:
                    raise RenderError(f"an audio group has {n} samples, expected {grp['samples']}", code="samples")
                try:
                    os.replace(tmp, final)
                except PermissionError:           # another job wrote the same group (same key, same content)
                    if not final.exists() or wav_samples(final) != grp["samples"]:
                        raise
            finally:
                tmp.unlink(missing_ok=True)
            stats["groups_rendered"] = stats.get("groups_rendered", 0) + 1
            log(f"audio group {k} rendered {keys[k][:16]} ({len(grp['inputs'])} inputs)")
        files[k] = final
    return files


def render_audio(run: Run, job: AudioJob, on_progress: Callable[[float, str], None], span=(0.0, 100.0),
                 log=lambda m: None) -> Tuple[Path, dict]:
    """The mix of the range as a 48 kHz (or 44.1 kHz) stereo float WAV, from the M6 audio graph.
    Returns (path, info). Loudness: pass 1 measures, pass 2 applies (linear)."""
    rate = job.doc["settings"]["sample_rate"]
    job.work, job.cache = Path(job.work).resolve(), Path(job.cache).resolve()   # FFmpeg runs in job.work
    dur_s = (job.rng_us[1] - job.rng_us[0]) / 1e6
    target = job.doc["master"].get("loudness_target", "off")
    info = {"loudness_target": target, "notes": []}
    measured = None
    pre_gain = 0.0
    lo, hi = span
    mid = lo + (hi - lo) * 0.5 if target != "off" else lo

    def measure(gain: float, span_m: Tuple[float, float]) -> dict:
        """loudnorm's first pass on the mix with this headroom gain, cached by the graph's key."""
        g1 = audiograph.build(job.doc, job.facts, job.rng_us, job.envelope, None, job.noise_floors, gain)
        gk1 = _group_keys(job, g1)
        k1 = _audio_key(job, g1, "measure", gk1)
        mpath = job.cache / f"{k1}.loud.json"
        if mpath.exists():
            _touch(mpath)
            return json.loads(mpath.read_text(encoding="utf-8"))
        if g1["groups"]:
            on_progress(span_m[0], "Mixing the audio in groups")
        gf1 = _render_groups(run, job, g1, gk1, log, info)
        for name, body in g1["sendcmd_scripts"].items():
            (job.work / name).write_text(body, encoding="utf-8")
        fs = job.work / "audio_measure.filter"
        fs.write_text(g1["filter_script"], encoding="utf-8")
        log_path = job.work / "loudnorm.log"
        on_progress(span_m[0], "Measuring loudness")
        run([*job.threads, *_audio_inputs(g1, job.paths, gf1), "-/filter_complex", str(fs), "-map", "[out]",
             "-f", "null", "-"], duration_s=dur_s, span=span_m, cwd=str(job.work), stderr_file=log_path)
        got = parse_loudnorm(log_path.read_text(encoding="utf-8", errors="replace"))
        if got is None:
            raise RenderError("The loudness measurement gave no result.", code="loudness")
        mpath.write_text(json.dumps(got), encoding="utf-8")
        return got

    if target != "off":
        measured = measure(0.0, (lo, mid))
        info["first_measured"] = measured
        if needs_headroom(measured):
            pre_gain = headroom_gain_db(measured, target)
            measured = measure(pre_gain, (mid, mid))
            if needs_headroom(measured):
                raise RenderError("The loudness measurement is out of range after the headroom gain.",
                                  code="loudness")
            log(f"audio loudness headroom gain {pre_gain} dB (first pass {info['first_measured']['input_i']} LUFS)")
        info["measured"] = measured
    info["pre_gain_db"] = pre_gain
    g = audiograph.build(job.doc, job.facts, job.rng_us, job.envelope, measured, job.noise_floors, pre_gain)
    info["notes"] = g["notes"]
    gk = _group_keys(job, g)
    info["groups"] = len(gk)
    key = _audio_key(job, g, "mix", gk)
    final = job.cache / f"{key}.wav"
    if final.exists() and wav_samples(final) == g["out_samples"]:
        _touch(final)
        info.update(reused=True, key=key, samples=g["out_samples"])
        on_progress(hi, "Audio mix: reused")
        log(f"audio reused {key[:16]}")
        return final, info
    for name, body in g["sendcmd_scripts"].items():
        (job.work / name).write_text(body, encoding="utf-8")
    fs = job.work / "audio.filter"
    fs.write_text(g["filter_script"], encoding="utf-8")
    if g["groups"]:
        on_progress(mid, "Mixing the audio in groups")
    gf = _render_groups(run, job, g, gk, log, info)
    tmp = job.cache / f".{key}.{os.getpid()}.{threading.get_ident()}.wav"
    on_progress(mid, "Mixing the audio")
    try:
        run([*job.threads, *_audio_inputs(g, job.paths, gf), "-/filter_complex", str(fs), "-map", "[out]",
             "-c:a", "pcm_f32le", "-f", "wav", "-rf64", "auto", "-map_metadata", "-1", str(tmp)],
            duration_s=dur_s, span=(mid, hi), cwd=str(job.work))
        n = wav_samples(tmp)
        if n != g["out_samples"]:
            raise RenderError(f"the audio mix has {n} samples, expected {g['out_samples']}", code="samples")
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)
    info.update(reused=False, key=key, samples=g["out_samples"])
    log(f"audio rendered {key[:16]} samples={g['out_samples']} rate={rate}")
    return final, info


# ── mux and output checks ──────────────────────────────────────────────────

# S4-F1: the soft-subtitle language as each container stores it. The keys are the primary subtags of the
# editor's Language menu (frontend captionLanguages.ts); render_job._soft_subs passes the primary subtag.
# MP4 (ISO/IEC 14496-12 mdhd) takes an ISO 639-2/T code. MOV takes a QuickTime language code: the bundled
# FFmpeg 9.0.2 keeps only the codes of its QuickTime table (fra, ger, may, chi) and drops the rest, so
# Cantonese is written as Chinese ("chi") there. Neither container stores a script or region:
# zh-Hans and zh-Hant give the same tag, and "chi" in MOV is QuickTime code 19 (Chinese, Traditional).
# Any other 3-letter code is passed through (MP4 keeps it; MOV keeps it only if FFmpeg's table has it).
# WebM keeps the subtag as given.
SUB_LANG_MP4 = {"en": "eng", "ms": "msa", "zh": "zho", "yue": "yue", "ta": "tam", "id": "ind", "th": "tha",
                "vi": "vie", "ja": "jpn", "ko": "kor", "hi": "hin", "ar": "ara", "es": "spa", "fr": "fra",
                "de": "deu", "pt": "por"}
SUB_LANG_MOV = dict(SUB_LANG_MP4, ms="may", zh="chi", yue="chi", de="ger")


def container_language(lang: str, ext: str) -> str:
    """The language tag to write for a soft-subtitle track in a container with this extension."""
    primary = (lang or "").split("-")[0].lower()
    table = {".mp4": SUB_LANG_MP4, ".mov": SUB_LANG_MOV}.get(ext)
    if table is None:
        return lang
    return table.get(primary, primary)


def mux(run: Run, fmt: str, video: Optional[Path], audio: Optional[Path], subs: List[Tuple[Path, str]],
        out: Path, duration_s: float) -> Path:
    """Video (stream copy) + audio (encoded once) + soft subtitles → the output file."""
    spec = FORMATS[fmt]
    args: List[str] = []
    maps: List[str] = []
    n = 0
    if video is not None:
        args += ["-i", str(video)]
        maps += ["-map", f"{n}:v:0"]
        n += 1
    if audio is not None:
        args += ["-i", str(audio)]
        maps += ["-map", f"{n}:a:0"]
        n += 1
    sub_meta: List[str] = []
    for j, (sp, lang) in enumerate(subs):
        args += ["-i", str(sp)]
        maps += ["-map", f"{n}:s:0"]
        sub_meta += [f"-metadata:s:s:{j}", f"language={container_language(lang, spec['ext'])}"]
        n += 1
    codecs: List[str] = []
    if video is not None:
        codecs += ["-c:v", "copy"]
    if audio is not None:
        codecs += spec["audio"]
    if subs:
        codecs += ["-c:s", spec["subs"]]
    extra = ["-movflags", "+faststart"] if spec["ext"] in (".mp4", ".m4a", ".mov") else []
    run([*args, *maps, *codecs, *sub_meta, "-map_metadata", "-1", *extra, str(out)], duration_s=duration_s)
    return out


@dataclass
class Expect:
    kind: str                         # video | audio | image
    frames: Optional[int] = None
    fps: Optional[Tuple[int, int]] = None
    width: Optional[int] = None
    height: Optional[int] = None
    duration_us: int = 0
    audio: bool = False
    sound: bool = False               # the timeline is heard in this range (not all silence)
    subtitles: int = 0


def _max_volume(run: Run, path: Path, work: Path) -> float:
    log = work / ".volume.log"
    run(["-i", str(path), "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"], stderr_file=log)
    text = log.read_text(encoding="utf-8", errors="replace")
    log.unlink(missing_ok=True)
    m = re.findall(r"max_volume:\s*(-?inf|-?[\d.]+)\s*dB", text)
    if not m:
        return float("-inf")
    return float(m[-1]) if "inf" not in m[-1] else float("-inf")


def check_output(run: Run, path: Path, exp: Expect, work: Path) -> dict:
    """§4.7 checks before commit. Raises RenderError with what failed."""
    from . import probe
    if not path.is_file() or path.stat().st_size == 0:
        raise RenderError("The output file was not written.", code="output")
    facts = probe.describe(path)
    found = {"size_bytes": facts["size_bytes"], "duration_s": facts["duration_s"]}
    dur = facts.get("duration_s")
    tol_s = 0.1
    if exp.fps:
        tol_s = max(tol_s, exp.fps[1] / exp.fps[0])
    if dur is None or abs(dur - exp.duration_us / 1e6) > tol_s + 0.011:
        raise RenderError(f"The output lasts {dur} s, expected {exp.duration_us / 1e6:.3f} s.", code="duration")
    if exp.kind in ("video", "image"):
        v = facts.get("video")
        if not v:
            raise RenderError("The output has no video stream.", code="streams")
        found.update(width=v["width"], height=v["height"], fps=v["fps"])
        if v["width"] != exp.width or (exp.height is not None and v["height"] != exp.height):
            raise RenderError(f"The output is {v['width']}×{v['height']}, expected {exp.width}×{exp.height}.",
                              code="size")
        if exp.kind == "video" and exp.fps and v["fps"] and abs(v["fps"] - exp.fps[0] / exp.fps[1]) > 0.011:
            raise RenderError(f"The output runs at {v['fps']} fps, expected {exp.fps[0] / exp.fps[1]:.3f}.",
                              code="fps")
        if exp.frames is not None:
            n = count_frames(run, path, work)
            found["frames"] = n
            if n != exp.frames:
                raise RenderError(f"The output has {n} frames, expected {exp.frames}.", code="frames")
    a = facts.get("audio")
    if exp.audio and not a:
        raise RenderError("The output has no audio stream.", code="streams")
    if exp.subtitles:
        from ..media_validation import _run_ffmpeg
        text = _run_ffmpeg(["-i", str(path)], config.PROBE_TIMEOUT_S).stderr.decode("utf-8", errors="replace")
        n_subs = len(re.findall(r"Stream #0:\d+[^:]*: Subtitle:", text))
        found["subtitle_streams"] = n_subs
        if n_subs != exp.subtitles:
            raise RenderError(f"The output has {n_subs} subtitle streams, expected {exp.subtitles}.", code="streams")
    # decode the first and the last second without errors
    for head in (["-t", "1", "-i", str(path)], ["-sseof", "-1", "-i", str(path)]):
        log = work / ".decode.log"
        run(["-v", "error", *head, "-f", "null", "-"], stderr_file=log)
        errs = [line for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
        log.unlink(missing_ok=True)
        if errs:
            raise RenderError(f"The output does not decode cleanly: {errs[0][:200]}", code="decode")
    if exp.audio:
        mv = _max_volume(run, path, work)
        found["max_volume_db"] = mv
        if exp.sound and mv < -80.0:
            raise RenderError("The output's sound is silent, but the timeline has sound here.", code="silent")
    return found
