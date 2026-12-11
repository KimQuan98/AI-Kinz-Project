"""
Processing pipeline modules: Video, Image, Audio.
All functions take (input_path, output_path) and return bool (success).
Uses FFmpeg (via imageio-ffmpeg), OpenCV, Pillow, rembg.
"""

import os
import re
import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional

# Whisper / PyTorch is NOT thread-safe — only one transcription at a time
_whisper_lock = threading.Lock()

import numpy as np

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

try:
    from rembg import remove as _rembg_remove
    REMBG_AVAILABLE = True
except ImportError:
    REMBG_AVAILABLE = False


# ── Background-removal model ──────────────────────────────────
# rembg 2.x changed its default model to BRIA RMBG-2.0 (a 1 GB download that
# is licensed for NON-COMMERCIAL use only). AI Kinz always asks for U2Net
# (Apache-2.0, ~176 MB), the model it was built with.
REMBG_MODEL = "u2net"
_rembg_session_cache: dict = {}
_rembg_session_lock = threading.Lock()


def rembg_model_path() -> Optional[Path]:
    """Where an already-downloaded U2Net model is, or None (no download)."""
    if not REMBG_AVAILABLE:
        return None
    try:
        from rembg.sessions.u2net import U2netSession
        found = U2netSession.resolve_existing(f"{REMBG_MODEL}.onnx")
        return Path(found) if found else None
    except Exception:
        return None


def rembg_session():
    """Shared U2Net session (downloads the model on first use if missing)."""
    with _rembg_session_lock:
        if "s" not in _rembg_session_cache:
            from rembg import new_session
            _rembg_session_cache["s"] = new_session(REMBG_MODEL)
        return _rembg_session_cache["s"]


# ── Face detection ────────────────────────────────────────────
# OpenCV 5 removed the Haar CascadeClassifier that face blur / retouch used.
# Primary detector: OpenCV's DNN detector YuNet (MIT licence, ~230 KB model,
# downloaded once from the AI Kinz Model Center). Haar is used only when an
# older OpenCV still provides it.
YUNET_FILENAME = "face_detection_yunet_2023mar.onnx"


class FaceDetectorUnavailable(RuntimeError):
    pass


def yunet_model_path() -> Path:
    base = os.environ.get("AIKINZ_DATA_DIR") or str(Path.home() / ".aikinz")
    return Path(base) / "models" / YUNET_FILENAME


def face_detector_status() -> tuple:
    """(available: bool, engine: str, detail: str)"""
    if not CV2_AVAILABLE:
        return False, "", "OpenCV is not installed."
    if hasattr(cv2, "FaceDetectorYN") and yunet_model_path().is_file():
        return True, "yunet", "YuNet DNN face detector."
    if hasattr(cv2, "CascadeClassifier"):
        return True, "haar", "OpenCV Haar cascade face detector."
    return False, "", ("Needs the YuNet face model (download it in the Model Center). "
                       "OpenCV 5 no longer includes the old Haar detector.")


def make_face_detector(width: int, height: int, min_score: float = 0.8):
    """A reusable detector for many frames of one size (video): returns
    detect(frame_bgr) -> [(x, y, w, h), ...]. Raises FaceDetectorUnavailable."""
    ok, engine, detail = face_detector_status()
    if not ok:
        raise FaceDetectorUnavailable(detail)
    if engine != "yunet":
        cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        return lambda bgr: [tuple(int(v) for v in f) for f in
                            cas.detectMultiScale(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), 1.1, 5)]
    scale = min(1.0, 1024.0 / max(width, height))
    sw, sh = max(1, int(width * scale)), max(1, int(height * scale))
    det = cv2.FaceDetectorYN.create(str(yunet_model_path()), "", (sw, sh), min_score, 0.3, 5000)

    def detect(bgr):
        small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA) if scale < 1 else bgr
        _, faces = det.detect(small)
        out = []
        for f in (faces if faces is not None else []):
            x, y, fw, fh = (float(v) / scale for v in f[:4])
            x0, y0 = max(0, int(x)), max(0, int(y))
            x1, y1 = min(width, int(x + fw)), min(height, int(y + fh))
            if x1 > x0 and y1 > y0:
                out.append((x0, y0, x1 - x0, y1 - y0))
        return out
    return detect


def detect_faces(arr_rgb, min_score: float = 0.8) -> list:
    """Return [(x, y, w, h), ...] for faces in an RGB uint8 array.
    Raises FaceDetectorUnavailable when no detector is installed."""
    ok, engine, detail = face_detector_status()
    if not ok:
        raise FaceDetectorUnavailable(detail)
    h, w = arr_rgb.shape[:2]
    if engine == "yunet":
        bgr = cv2.cvtColor(arr_rgb, cv2.COLOR_RGB2BGR)
        # YuNet works best around 640 px; detect on a scaled copy.
        scale = min(1.0, 1024.0 / max(h, w))
        small = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))),
                           interpolation=cv2.INTER_AREA) if scale < 1 else bgr
        sh, sw = small.shape[:2]
        det = cv2.FaceDetectorYN.create(str(yunet_model_path()), "", (sw, sh),
                                        min_score, 0.3, 5000)
        _, faces = det.detect(small)
        out = []
        for f in (faces if faces is not None else []):
            x, y, fw, fh = (float(v) / scale for v in f[:4])
            x0, y0 = max(0, int(x)), max(0, int(y))
            x1, y1 = min(w, int(x + fw)), min(h, int(y + fh))
            if x1 > x0 and y1 > y0:
                out.append((x0, y0, x1 - x0, y1 - y0))
        return out
    gray = cv2.cvtColor(arr_rgb, cv2.COLOR_RGB2GRAY)
    cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    return [tuple(int(v) for v in f) for f in cas.detectMultiScale(gray, 1.1, 5)]


# ── Real-ESRGAN model cache ───────────────────────────────────
_ESRGAN_CACHE: dict = {}

def _get_esrgan():
    """Load (and cache) the Real-ESRGAN ×4 model onto GPU/CPU."""
    if "model" in _ESRGAN_CACHE:
        return _ESRGAN_CACHE["model"], _ESRGAN_CACHE["device"]
    try:
        import pathlib, torch
        from spandrel import ModelLoader
        model_path = pathlib.Path.home() / ".cache" / "aikinz" / "RealESRGAN_x4plus.pth"
        if not model_path.exists():
            return None, None
        device = "cuda" if torch.cuda.is_available() else "cpu"
        mdl = ModelLoader().load_from_file(str(model_path))
        mdl = mdl.to(device)
        mdl.eval()
        _ESRGAN_CACHE["model"]  = mdl
        _ESRGAN_CACHE["device"] = device
        return mdl, device
    except Exception:
        return None, None


def _esrgan_tile(model, tensor, device, tile: int = 512, overlap: int = 32):
    """Run Real-ESRGAN on large images via tiled inference to avoid VRAM OOM."""
    import torch
    _, c, h, w   = tensor.shape
    scale        = model.scale
    out_h, out_w = h * scale, w * scale
    output       = torch.zeros(1, c, out_h, out_w, device=device)
    weight       = torch.zeros(1, c, out_h, out_w, device=device)

    for y in range(0, h, tile - overlap):
        for x in range(0, w, tile - overlap):
            y2, x2   = min(y + tile, h), min(x + tile, w)
            y1, x1   = max(y2 - tile, 0), max(x2 - tile, 0)
            crop     = tensor[:, :, y1:y2, x1:x2].to(device)
            with torch.no_grad():
                upscaled = model(crop)
            sy1, sx1 = y1 * scale, x1 * scale
            sy2, sx2 = y2 * scale, x2 * scale
            output[:, :, sy1:sy2, sx1:sx2] += upscaled
            weight[:, :, sy1:sy2, sx1:sx2] += 1
    return output / weight.clamp(min=1)


# ── FFmpeg path resolution (works in dev + PyInstaller bundle) ─

def _ffmpeg_exe() -> str:
    import sys, glob
    # PyInstaller bundle: MEIPASS contains the extracted FFmpeg binary
    if hasattr(sys, '_MEIPASS'):
        for pattern in ('ffmpeg*.exe', 'ffmpeg'):
            hits = glob.glob(os.path.join(sys._MEIPASS, pattern))
            if hits:
                return hits[0]
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or "ffmpeg"


def _ffprobe_exe() -> str:
    import sys, glob
    if hasattr(sys, '_MEIPASS'):
        for pattern in ('ffprobe*.exe', 'ffprobe'):
            hits = glob.glob(os.path.join(sys._MEIPASS, pattern))
            if hits:
                return hits[0]
    ffmpeg = _ffmpeg_exe()
    candidate = str(Path(ffmpeg).parent / "ffprobe.exe")
    if os.path.exists(candidate):
        return candidate
    return shutil.which("ffprobe") or "ffprobe"


FFMPEG  = _ffmpeg_exe()
FFPROBE = _ffprobe_exe()

# The colour "looks": one constant, used by VideoProcessor.color_filter and by
# the Video Studio render compiler (studio_api/video/compiler.py, Phase 3 M7).
COLOR_PRESETS = {
    "cinematic": "eq=brightness=-0.03:contrast=1.1:saturation=0.85",
    "vintage":   "eq=brightness=-0.06:contrast=1.05:saturation=0.7,colorbalance=rs=0.05:bs=-0.03",
    "bw":        "hue=s=0,eq=contrast=1.1",
    "warm":      "colorbalance=rs=0.1:gs=0.05:bs=-0.1",
    "cool":      "colorbalance=rs=-0.1:gs=0:bs=0.1",
    "vivid":     "eq=contrast=1.1:saturation=1.4",
    "fade":      "eq=brightness=0.08:contrast=0.85:saturation=0.75",
}


def _ffmpeg_filter_path(path: str) -> str:
    """
    Escape a file path for use as a filter option value inside an FFmpeg
    filtergraph (e.g. ``subtitles=filename=<here>``).

    FFmpeg parses it in two levels, so it is escaped in two levels (see
    "Quoting and escaping" in the FFmpeg docs); commands are passed as an
    argument list (shell=False), so no shell quoting is involved:
      1. option value:  \\ → \\\\,  ' → \\',  : → \\:
      2. filtergraph:   \\ ' [ ] , ;  each get a backslash prefix
    Windows backslashes become forward slashes first (FFmpeg/libass accept
    them), which also keeps drive letters like C: working.
    """
    p = str(path).replace("\\", "/")
    p = p.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
    for ch in ("\\", "'", "[", "]", ",", ";"):
        p = p.replace(ch, "\\" + ch)
    return p


# ── Subprocess ownership ──────────────────────────────────────
# Every FFmpeg process started through _run() is registered under the
# *operation* running on the current thread (see operation()). Stopping an
# operation kills only its own processes — never another user's or another
# feature's. Code that never sets an operation uses the default key None.

_proc_lock = threading.Lock()
_procs_by_op: dict = {}            # operation key -> set[Popen]
_op_local = threading.local()


class operation:
    """Context manager: tag FFmpeg processes started on this thread.

        with processors.operation("legacy-job:ab12cd34"):
            VideoProcessor.trim(...)
    """
    def __init__(self, key):
        self.key = key

    def __enter__(self):
        self._prev = getattr(_op_local, "key", None)
        _op_local.key = self.key
        return self

    def __exit__(self, *exc):
        _op_local.key = self._prev
        return False


def current_operation():
    return getattr(_op_local, "key", None)


def _register_proc(proc) -> object:
    key = current_operation()
    with _proc_lock:
        _procs_by_op.setdefault(key, set()).add(proc)
    return key


def _unregister_proc(key, proc) -> None:
    with _proc_lock:
        procs = _procs_by_op.get(key)
        if procs is not None:
            procs.discard(proc)
            if not procs:
                _procs_by_op.pop(key, None)


def _terminate(p) -> None:
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()


def kill_operation(key) -> int:
    """Terminate the running processes of one operation. Returns how many."""
    with _proc_lock:
        procs = list(_procs_by_op.get(key, ()))
    for p in procs:
        _terminate(p)
    return len(procs)


def running_operations() -> dict:
    """{operation key: number of live processes} — for tests and diagnostics."""
    with _proc_lock:
        return {k: sum(1 for p in v if p.poll() is None) for k, v in _procs_by_op.items()}


def kill_active_proc() -> None:
    """Backward-compatible: stop processes started *without* an operation tag
    (single-user callers such as the desktop app). Tagged operations are only
    stopped through kill_operation()."""
    kill_operation(None)


# Proxy helpers shared by the old editor (make_proxy) and the Studio's
# video.prepare job, so both get the same fixed behaviour.
PROXY_KEYFRAMES = "expr:gte(t,n_forced*0.5)"       # a keyframe every 0.5 s → smooth scrubbing


def proxy_scale_filter(max_w: int, max_h: int) -> str:
    """Fit inside max_w × max_h without upscaling; both sides even (libx264
    requires it for 4:2:0), 8-bit 4:2:0 so every browser can play it."""
    return (f"scale='min({max_w},iw)':'min({max_h},ih)':force_original_aspect_ratio=decrease"
            f":force_divisible_by=2,format=yuv420p")


def _run(cmd: list, timeout: int = 600) -> subprocess.CompletedProcess:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    key = _register_proc(proc)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, stderr = proc.communicate()
    finally:
        _unregister_proc(key, proc)
    return subprocess.CompletedProcess(
        cmd, proc.returncode,
        stdout.decode("utf-8", errors="replace"),
        stderr.decode("utf-8", errors="replace"),
    )


# ── Shared helper ─────────────────────────────────────────────

_HDR_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_HDR_STREAM   = re.compile(r"Stream #\d+:\d+[^:\n]*:\s*(Video|Audio):\s*([^\n]*)")
_HDR_RES      = re.compile(r"(?:^|[\s,])(\d{2,5})x(\d{2,5})(?=[\s,\[]|$)")
_HDR_FPS      = re.compile(r"(\d+(?:\.\d+)?)\s*fps")
_HDR_TBR      = re.compile(r"(\d+(?:\.\d+)?)k?\s*tbr")


def _have_ffprobe() -> bool:
    return os.path.isfile(FFPROBE) or shutil.which(FFPROBE) is not None


def _media_info_from_ffmpeg(filepath: str, info: dict) -> dict:
    """Fill media info from `ffmpeg -i` header output (no ffprobe needed).
    FFmpeg prints the container/stream summary to stderr and exits with an
    error because no output is given — that is expected."""
    r = _run([FFMPEG, "-hide_banner", "-nostdin", "-i", filepath], timeout=60)
    text = r.stderr or ""
    m = _HDR_DURATION.search(text)
    if m:
        h, mi, s = m.groups()
        info["duration"] = round(int(h) * 3600 + int(mi) * 60 + float(s), 3)
    for kind, rest in _HDR_STREAM.findall(text):
        if kind == "Video" and not info["has_video"] and "attached pic" not in rest:
            info["has_video"] = True
            res = _HDR_RES.search(rest)
            if res:
                info["width"], info["height"] = int(res.group(1)), int(res.group(2))
            fps = _HDR_FPS.search(rest) or _HDR_TBR.search(rest)
            if fps:
                try:
                    info["fps"] = round(float(fps.group(1)), 3)
                except ValueError:
                    pass
        elif kind == "Audio":
            info["has_audio"] = True
    return info


def get_media_info(filepath: str) -> dict:
    """Return basic media metadata: ffprobe when installed, otherwise the
    FFmpeg header (imageio-ffmpeg ships ffmpeg.exe without ffprobe.exe)."""
    defaults = {"width": 0, "height": 0, "fps": 30.0,
                "duration": 0.0, "has_audio": False, "has_video": False}
    if _have_ffprobe():
        cmd = [
            FFPROBE, "-v", "quiet",
            "-print_format", "json",
            "-show_streams", "-show_format",
            filepath,
        ]
        try:
            r = _run(cmd)
            data = json.loads(r.stdout)
            for stream in data.get("streams", []):
                ct = stream.get("codec_type", "")
                disp = stream.get("disposition", {}) or {}
                if ct == "video" and not defaults["has_video"] and not disp.get("attached_pic"):
                    defaults["has_video"] = True
                    defaults["width"]  = int(stream.get("width", 0))
                    defaults["height"] = int(stream.get("height", 0))
                    fps_str = stream.get("r_frame_rate", "30/1")
                    try:
                        n, d = fps_str.split("/")
                        defaults["fps"] = round(float(n) / float(d), 3)
                    except Exception:
                        pass
                elif ct == "audio":
                    defaults["has_audio"] = True
            defaults["duration"] = float(data.get("format", {}).get("duration", 0))
        except Exception:
            pass
        if defaults["duration"] > 0 or defaults["has_video"] or defaults["has_audio"]:
            return defaults
    try:
        return _media_info_from_ffmpeg(filepath, defaults)
    except Exception:
        return defaults


def _load_audio_16k(input_path) -> "np.ndarray":
    """Decode a file's audio to mono 16 kHz float32 (Whisper's input) with AI
    Kinz's own FFmpeg, so no `ffmpeg` on PATH is needed. The process is
    registered like every other FFmpeg call (cancellable per operation)."""
    cmd = [
        FFMPEG, "-nostdin", "-y", "-i", str(input_path),
        "-vn",                        # skip video decode
        "-f", "s16le",                # raw signed 16-bit PCM
        "-ac", "1",                   # mono
        "-ar", "16000",               # 16 kHz (Whisper's required sample rate)
        "-acodec", "pcm_s16le", "-",  # output to stdout
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    _key = _register_proc(proc)
    try:
        stdout, stderr = proc.communicate()
    finally:
        _unregister_proc(_key, proc)
    if proc.returncode != 0 and not stdout:
        raise RuntimeError(
            f"FFmpeg audio extraction failed (rc={proc.returncode}):\n"
            + stderr.decode("utf-8", errors="replace")[-600:]
        )
    return np.frombuffer(stdout, dtype=np.int16).astype(np.float32) / 32768.0


# ═════════════════════════════════════════════════════════════
# VIDEO PROCESSOR
# ═════════════════════════════════════════════════════════════

class VideoProcessor:

    @staticmethod
    def remove_silence(
        input_path: str,
        output_path: str,
        threshold_db: float = -35.0,
        min_duration: float = 0.5,
        padding: float = 0.15,
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ) -> bool:
        """
        Detect and remove silent segments using FFmpeg silencedetect filter.
        Non-silent regions are trimmed and concatenated into the output file.
        """
        info = get_media_info(input_path)
        if not info.get("has_audio") or not info.get("duration"):
            shutil.copy2(input_path, output_path)
            return True

        duration = info["duration"]

        # Pass 1: detect silence
        r = _run([
            FFMPEG, "-i", input_path,
            "-af", f"silencedetect=n={threshold_db}dB:d={min_duration}",
            "-f", "null", "-",
        ], timeout=300)

        starts = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", r.stderr)]
        ends   = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", r.stderr)]

        if not starts:
            shutil.copy2(input_path, output_path)
            return True

        # Keep intervals (M8 S2, PHASE3_M8_PLAN.md §2.8, Q3). First the
        # non-silent intervals: the gaps between the detected silences
        # (silences shorter than min_duration are not reported, so they stay
        # inside them). FFmpeg reports a silence_end at the end of the stream;
        # a silence left open runs to the end. A gap of 0.05 s or less is not
        # sound (the same limit as before).
        speech, prev = [], 0.0
        for i, s in enumerate(starts):
            e = ends[i] if i < len(ends) else duration
            if s - prev > 0.05:
                speech.append((prev, min(s, duration)))
            prev = max(prev, e)
        if duration - prev > 0.05:
            speech.append((prev, duration))
        # Each piece is a non-silent interval with the padding on both sides,
        # clamped to the file; overlapping pieces are merged so nothing plays
        # twice. Pieces are made only around sound, so none is padding only, and
        # an all-silent file keeps nothing and is copied below.
        keeps = []
        for a, b in speech:
            seg_start, seg_end = max(0.0, a - padding), min(duration, b + padding)
            if keeps and seg_start <= keeps[-1][1]:
                keeps[-1] = (keeps[-1][0], max(keeps[-1][1], seg_end))
            else:
                keeps.append((seg_start, seg_end))

        if not keeps:
            shutil.copy2(input_path, output_path)
            return True

        # Build complex filter: trim each segment, then concat. concat takes its
        # inputs segment by segment ([v0][a0][v1][a1]...); listing every video
        # piece before every audio piece fails to link for two or more pieces
        # (M8 S2).
        v_parts, a_parts, pairs = [], [], []
        for i, (s, e) in enumerate(keeps):
            v_parts.append(f"[0:v]trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS[v{i}]")
            a_parts.append(f"[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS[a{i}]")
            pairs.append(f"[v{i}][a{i}]")

        n = len(keeps)
        fc = (";".join(v_parts + a_parts) +
              f";{''.join(pairs)}concat=n={n}:v=1:a=1[vout][aout]")

        cmd = [
            FFMPEG, "-y", "-i", input_path,
            "-filter_complex", fc,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            output_path,
        ]
        r2 = _run(cmd, timeout=600)
        if r2.returncode != 0:
            # A failed run (e.g. audio without video: there is no [0:v]) can
            # leave an empty output behind; remove it so a failure leaves no
            # file, as before S2.
            try:
                os.remove(output_path)
            except OSError:
                pass
            return False
        return os.path.exists(output_path)

    @staticmethod
    def auto_white_balance(input_path: str, output_path: str) -> bool:
        """Fast per-frame colour enhancement (eq filter — single pass, no pre-scan)."""
        cmd = [
            FFMPEG, "-y", "-i", input_path,
            "-vf", "eq=brightness=0.02:contrast=1.05:saturation=1.1",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-threads", "0",
            "-c:a", "copy", output_path,
        ]
        r = _run(cmd, timeout=600)
        return r.returncode == 0

    @staticmethod
    def auto_crop(input_path: str, output_path: str, ratio: str = "16:9") -> bool:
        """Center-crop video to the given aspect ratio (e.g. '9:16', '1:1')."""
        info = get_media_info(input_path)
        w, h = info.get("width", 0), info.get("height", 0)
        if not w or not h:
            shutil.copy2(input_path, output_path)
            return True

        rw, rh = map(int, ratio.split(":"))
        target = rw / rh
        current = w / h

        if abs(target - current) < 0.01:
            shutil.copy2(input_path, output_path)
            return True

        if current > target:
            nw = int(h * target) & ~1
            x  = (w - nw) // 2
            crop = f"crop={nw}:{h}:{x}:0"
        else:
            nh = int(w / target) & ~1
            y  = (h - nh) // 2
            crop = f"crop={w}:{nh}:0:{y}"

        r = _run([
            FFMPEG, "-y", "-i", input_path,
            "-vf", crop,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-threads", "0",
            "-c:a", "copy", output_path,
        ], timeout=600)
        return r.returncode == 0

    @staticmethod
    def stabilize(input_path: str, output_path: str) -> bool:
        """Two-pass stabilisation using FFmpeg's vidstab filter pair."""
        with tempfile.NamedTemporaryFile(suffix=".trf", delete=False) as f:
            trf = f.name
        try:
            p1 = _run([
                FFMPEG, "-y", "-i", input_path,
                "-vf", f"vidstabdetect=shakiness=6:accuracy=15:result={trf}",
                "-f", "null", "-",
            ], timeout=600)
            if p1.returncode != 0:
                shutil.copy2(input_path, output_path)
                return True  # vidstab not compiled in — graceful skip

            p2 = _run([
                FFMPEG, "-y", "-i", input_path,
                "-vf", f"vidstabtransform=input={trf}:smoothing=20:crop=black",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                "-threads", "0",
                "-c:a", "copy", output_path,
            ], timeout=600)
            return p2.returncode == 0
        finally:
            if os.path.exists(trf):
                os.unlink(trf)

    @staticmethod
    def normalize_audio(input_path: str, output_path: str,
                        target_lufs: float = -14.0) -> bool:
        """EBU R128 loudness normalisation to target LUFS."""
        r = _run([
            FFMPEG, "-y", "-i", input_path,
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11",
            "-c:v", "copy", output_path,
        ], timeout=300)
        return r.returncode == 0

    @staticmethod
    def reduce_noise_video(input_path: str, output_path: str) -> bool:
        """Non-local-means audio denoising (anlmdn) on a video file."""
        r = _run([
            FFMPEG, "-y", "-i", input_path,
            "-af", "anlmdn=s=7:p=0.002:r=0.002:m=15",
            "-c:v", "copy", output_path,
        ], timeout=300)
        return r.returncode == 0

    @staticmethod
    def face_blur(input_path: str, output_path: str) -> bool:
        """Detect faces frame-by-frame and Gaussian-blur them.
        Uses the YuNet DNN detector (OpenCV 5 removed the Haar cascade this
        used before); returns False when no face detector is installed."""
        if not CV2_AVAILABLE:
            return False

        cap = cv2.VideoCapture(input_path)
        if not cap.isOpened():
            return False

        info = get_media_info(input_path)
        fps  = info.get("fps", 30.0)
        W    = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        H    = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        try:
            detect = make_face_detector(W, H)
        except FaceDetectorUnavailable:
            cap.release()
            return False

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            tmp_vid = f.name

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(tmp_vid, fourcc, fps, (W, H))

        try:
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                for (x, y, fw, fh) in detect(frame):
                    frame[y:y+fh, x:x+fw] = cv2.GaussianBlur(
                        frame[y:y+fh, x:x+fw], (55, 55), 30
                    )
                writer.write(frame)
        finally:
            cap.release()
            writer.release()

        # Re-mux with original audio
        if info.get("has_audio"):
            r = _run([
                FFMPEG, "-y",
                "-i", tmp_vid,
                "-i", input_path,
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-c:a", "aac",
                "-map", "0:v:0", "-map", "1:a:0",
                output_path,
            ], timeout=300)
            os.unlink(tmp_vid)
            return r.returncode == 0
        else:
            shutil.move(tmp_vid, output_path)
            return True

    @staticmethod
    def add_subtitles(input_path: str, output_path: str) -> bool:
        """Auto-transcribe with OpenAI Whisper and burn subtitles (optional dep).

        The temporary .srt goes to a private temp folder (it used to be written
        next to the user's file), the model runs under the shared Whisper lock,
        and the audio is decoded with AI Kinz's own FFmpeg (Whisper's own
        loader needs an `ffmpeg` on PATH, which this app does not have)."""
        try:
            import whisper
        except ImportError:
            return False
        work = tempfile.mkdtemp(prefix="aikinz_subs_")
        try:
            audio = _load_audio_16k(input_path)
            with _whisper_lock:
                model = whisper.load_model("base")
                result = model.transcribe(audio)

            def _fmt(t: float) -> str:
                h = int(t // 3600); m = int((t % 3600) // 60)
                s = int(t % 60);    ms = int((t % 1) * 1000)
                return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

            srt = os.path.join(work, "subtitles.srt")
            with open(srt, "w", encoding="utf-8") as f:
                for i, seg in enumerate(result["segments"], 1):
                    f.write(f"{i}\n{_fmt(seg['start'])} --> {_fmt(seg['end'])}\n"
                            f"{seg['text'].strip()}\n\n")

            r = _run([
                FFMPEG, "-y", "-i", input_path,
                "-vf", f"subtitles=filename={_ffmpeg_filter_path(srt)}",
                "-c:a", "copy", output_path,
            ], timeout=600)
            return r.returncode == 0
        except Exception:
            return False
        finally:
            shutil.rmtree(work, ignore_errors=True)

    @staticmethod
    def trim(input_path: str, output_path: str,
             start_sec: float = 0.0, end_sec: float = 0.0) -> bool:
        cmd = [FFMPEG, "-y"]
        if start_sec > 0:
            cmd += ["-ss", str(start_sec)]
        cmd += ["-i", input_path]
        if end_sec > start_sec:
            cmd += ["-t", str(end_sec - start_sec)]
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-c:a", "aac", "-b:a", "192k", output_path]
        return _run(cmd, timeout=600).returncode == 0

    @staticmethod
    def resize(input_path: str, output_path: str, resolution: str = "1080p") -> bool:
        res_map = {"4k": "3840:-2", "2k": "2560:-2", "1080p": "1920:-2",
                   "720p": "1280:-2", "480p": "854:-2", "360p": "640:-2"}
        scale = res_map.get(resolution, "1920:-2")
        return _run([FFMPEG, "-y", "-i", input_path,
                     "-vf", f"scale={scale}",
                     "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                     "-threads", "0", "-c:a", "copy", output_path],
                    timeout=600).returncode == 0

    @staticmethod
    def speed(input_path: str, output_path: str, factor: float = 1.0) -> bool:
        if abs(factor - 1.0) < 0.001:
            shutil.copy2(input_path, output_path)
            return True
        vf = f"setpts={1/factor:.4f}*PTS"
        if factor <= 0.5:
            af = f"atempo=0.5,atempo={factor / 0.5:.4f}"
        elif factor >= 4.0:
            af = f"atempo=2.0,atempo={factor / 2.0:.4f}"
        else:
            af = f"atempo={factor:.4f}"
        return _run([FFMPEG, "-y", "-i", input_path,
                     "-vf", vf, "-af", af,
                     "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                     "-c:a", "aac", "-b:a", "192k", output_path],
                    timeout=600).returncode == 0

    @staticmethod
    def rotate(input_path: str, output_path: str, direction: str = "cw90") -> bool:
        _F = {"cw90": "transpose=1", "ccw90": "transpose=2",
              "180": "transpose=1,transpose=1", "fliph": "hflip", "flipv": "vflip"}
        vf = _F.get(direction, "transpose=1")
        return _run([FFMPEG, "-y", "-i", input_path, "-vf", vf,
                     "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                     "-threads", "0", "-c:a", "copy", output_path],
                    timeout=600).returncode == 0

    @staticmethod
    def mute_audio(input_path: str, output_path: str) -> bool:
        return _run([FFMPEG, "-y", "-i", input_path,
                     "-an", "-c:v", "copy", output_path],
                    timeout=300).returncode == 0

    @staticmethod
    def adjust_volume(input_path: str, output_path: str, db: float = 0.0) -> bool:
        return _run([FFMPEG, "-y", "-i", input_path,
                     "-af", f"volume={db:+.1f}dB",
                     "-c:v", "copy", output_path],
                    timeout=300).returncode == 0

    @staticmethod
    def extract_audio(input_path: str, output_path: str) -> bool:
        return _run([FFMPEG, "-y", "-i", input_path,
                     "-vn", "-c:a", "aac", "-b:a", "192k", output_path],
                    timeout=300).returncode == 0

    @staticmethod
    def audio_fade(input_path: str, output_path: str,
                   fade_in: float = 0.0, fade_out: float = 0.0) -> bool:
        info = get_media_info(input_path)
        dur  = info.get("duration", 0.0)
        parts = []
        if fade_in > 0:
            parts.append(f"afade=t=in:st=0:d={fade_in:.1f}")
        if fade_out > 0 and dur > fade_out:
            parts.append(f"afade=t=out:st={dur - fade_out:.2f}:d={fade_out:.1f}")
        if not parts:
            shutil.copy2(input_path, output_path)
            return True
        return _run([FFMPEG, "-y", "-i", input_path,
                     "-af", ",".join(parts),
                     "-c:v", "copy", output_path],
                    timeout=300).returncode == 0

    @staticmethod
    def color_filter(input_path: str, output_path: str,
                     preset: str = "none",
                     brightness: float = 0.0,
                     contrast: float = 1.0,
                     saturation: float = 1.0) -> bool:
        vf = COLOR_PRESETS.get(preset) if preset != "none" else None
        if not vf:
            vf = f"eq=brightness={brightness:.2f}:contrast={contrast:.2f}:saturation={saturation:.2f}"
        return _run([FFMPEG, "-y", "-i", input_path, "-vf", vf,
                     "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                     "-threads", "0", "-c:a", "copy", output_path],
                    timeout=600).returncode == 0

    @staticmethod
    def add_watermark(input_path: str, output_path: str,
                      wm_path: str = "", position: str = "bottom-right",
                      opacity: float = 0.8, scale: float = 0.15) -> bool:
        if not wm_path or not os.path.exists(wm_path):
            shutil.copy2(input_path, output_path)
            return True
        info = get_media_info(input_path)
        wm_w = int(info.get("width", 1920) * scale)
        _POS = {
            "top-left":     "10:10",
            "top-center":   "(W-w)/2:10",
            "top-right":    "W-w-10:10",
            "center-left":  "10:(H-h)/2",
            "center":       "(W-w)/2:(H-h)/2",
            "center-right": "W-w-10:(H-h)/2",
            "bottom-left":  "10:H-h-10",
            "bottom-center":"(W-w)/2:H-h-10",
            "bottom-right": "W-w-10:H-h-10",
        }
        pos = _POS.get(position, "W-w-10:H-h-10")
        fc  = (f"[1:v]scale={wm_w}:-1,format=rgba,"
               f"colorchannelmixer=aa={opacity:.2f}[wm];"
               f"[0:v][wm]overlay={pos}")
        return _run([FFMPEG, "-y", "-i", input_path, "-i", wm_path,
                     "-filter_complex", fc,
                     "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                     "-threads", "0", "-c:a", "copy", output_path],
                    timeout=600).returncode == 0

    @staticmethod
    def export_gif(input_path: str, output_path: str,
                   fps: int = 10, width: int = 480, palette_dir: str = None) -> bool:
        """Two-pass palette GIF. `palette_dir` (Phase 3 M7): where the palette
        file goes (a job's tmp folder); default: the system temp folder, as before."""
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False, dir=palette_dir) as f:
            palette = f.name
        try:
            r1 = _run([FFMPEG, "-y", "-i", input_path,
                       "-vf", f"fps={fps},scale={width}:-1:flags=lanczos,palettegen",
                       palette], timeout=120)
            if r1.returncode != 0:
                return False
            r2 = _run([FFMPEG, "-y", "-i", input_path, "-i", palette,
                       "-filter_complex",
                       f"fps={fps},scale={width}:-1:flags=lanczos[x];[x][1:v]paletteuse",
                       output_path], timeout=300)
            return r2.returncode == 0
        finally:
            if os.path.exists(palette):
                os.unlink(palette)

    @staticmethod
    def burn_subtitles_file(input_path: str, output_path: str,
                            srt_path: str = "") -> bool:
        if not srt_path or not os.path.exists(srt_path):
            shutil.copy2(input_path, output_path)
            return True
        return _run([FFMPEG, "-y", "-i", input_path,
                     "-vf", f"subtitles=filename={_ffmpeg_filter_path(srt_path)}",
                     "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                     "-threads", "0", "-c:a", "copy", output_path],
                    timeout=600).returncode == 0

    @staticmethod
    def make_proxy(input_path: str, output_path: str,
                   max_width: int = 854) -> bool:
        """
        Generate a low-resolution proxy for smooth browser preview.
        854×480 max, ultrafast encode, +faststart for progressive streaming.
        Typical speed: ~10-30× faster than real-time (a 16-min video → ~1 min).

        Fixed in Phase 3 M2: the scaled size is forced to even numbers (a
        1920×1080 source used to become 853×480, which libx264 refuses, so
        no proxy was made for most HD videos), the output is 8-bit 4:2:0 so
        browsers can play it, and a keyframe every 0.5 s makes scrubbing smooth.
        """
        vf = proxy_scale_filter(max_width, 480)
        return _run([
            FFMPEG, "-y", "-i", input_path,
            "-vf", vf,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
            "-force_key_frames", PROXY_KEYFRAMES,
            "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart",
            "-threads", "0",
            output_path,
        ], timeout=900).returncode == 0

    @staticmethod
    def detect_silence(input_path: str,
                       noise_db: float = -30.0,
                       min_silence_dur: float = 0.5,
                       padding: float = 0.1) -> list:
        """
        Scan the audio track and return a list of NON-silent segments.
        Each entry: {"start": float, "end": float}
        Audio-only analysis — much faster than real-time (typically 30-60x speed).
        """
        info = get_media_info(input_path)
        total_dur = info.get("duration", 0.0)

        # Run silencedetect on the audio stream only (-vn = skip video decode)
        cmd = [
            FFMPEG, "-y", "-i", input_path,
            "-vn",
            "-af", f"silencedetect=noise={noise_db}dB:d={min_silence_dur}",
            "-f", "null", "-",
        ]
        r = _run(cmd, timeout=600)
        output = r.stderr  # ffmpeg writes filter output to stderr

        # Fallback: parse duration from FFmpeg header if ffprobe returned 0
        if total_dur <= 0:
            m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", output)
            if m:
                h, mn, s = m.groups()
                total_dur = int(h) * 3600 + int(mn) * 60 + float(s)

        if total_dur <= 0:
            return []

        # Parse silence timestamps — use (-?[\d.]+) to handle negative values
        # that FFmpeg sometimes emits when silence starts before the first frame
        raw_starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", output)]
        raw_ends   = [float(x) for x in re.findall(r"silence_end:\s*(-?[\d.]+)",   output)]

        # No silences detected → entire clip is already speech/audio, return as-is
        if not raw_starts:
            return [{"start": 0.0, "end": round(total_dur, 3)}]

        # Build (start, end) pairs; clamp to valid range
        silences = []
        for i, s in enumerate(raw_starts):
            e = raw_ends[i] if i < len(raw_ends) else total_dur
            silences.append((max(0.0, s), min(total_dur, e)))

        # Invert silences → keep segments (the parts between silences)
        segments = []
        prev = 0.0
        for sil_s, sil_e in silences:
            seg_s = max(0.0, prev - padding)
            seg_e = min(total_dur, sil_s + padding)
            # Only real audio between two silences counts (fixed in Phase 3 M2:
            # a file *starting* with silence produced a 0.1 s padding-only piece).
            if sil_s - prev > 0.05 and seg_e - seg_s > 0.05:
                segments.append({"start": round(seg_s, 3),
                                  "end":   round(seg_e, 3)})
            prev = sil_e

        # Final tail after the last silence — only when real audio follows it.
        # (Fixed in Phase 3 M2: when the audio ended in silence, the padding
        # turned the last 0.1 s of that silence into a "speech" segment.)
        if total_dur - prev > 0.05:
            segments.append({"start": round(max(0.0, prev - padding), 3),
                              "end":   round(total_dur, 3)})

        # If every moment was silence (whole video silent), return empty so caller
        # can tell the user to lower the threshold
        return segments

    @staticmethod
    def generate_captions(input_path: str, language: str = None,
                          model_name: str = "base") -> list:
        """
        Transcribe video/audio using OpenAI Whisper (runs locally).
        Returns list of {"start": float, "end": float, "text": str} segments.
        Raises ImportError if whisper is not installed.

        Install:  pip install openai-whisper
        Models:   tiny (~39M), base (~74M), small (~244M), medium (~769M)
        Speed:    base ≈ 15–30× real-time on CPU for typical speech.
        """
        import whisper      # noqa — ImportError propagated to caller

        audio_np  = _load_audio_16k(input_path)
        total_dur = len(audio_np) / 16000.0

        # Acquire lock: PyTorch / Whisper is NOT thread-safe — serialize all inference
        with _whisper_lock:
            model  = whisper.load_model(model_name)
            kwargs = {
                "task":                    "transcribe",
                "verbose":                 False,
                "word_timestamps":         True,
                "condition_on_previous_text": True,
            }
            if language:
                kwargs["language"] = language
            result = model.transcribe(audio_np, **kwargs)

        segments = []
        for seg in result.get("segments", []):
            text = seg.get("text", "").strip()
            if not text:
                continue

            words = seg.get("words", [])
            if words:
                # Use first/last word timestamps — more precise than segment boundaries
                seg_start = round(float(words[0]["start"]), 3)
                seg_end   = round(float(words[-1]["end"]),  3)
            else:
                seg_start = round(float(seg["start"]), 3)
                seg_end   = round(float(seg["end"]),   3)

            # Pad end slightly so text doesn't vanish before the last word finishes
            seg_end = round(min(total_dur, seg_end + 0.25), 3)

            segments.append({
                "start": seg_start,
                "end":   seg_end,
                "text":  text,
            })
        return segments


# ═════════════════════════════════════════════════════════════
# IMAGE PROCESSOR
# ═════════════════════════════════════════════════════════════

class ImageProcessor:

    @staticmethod
    def remove_background(input_path: str, output_path: str) -> bool:
        """AI background removal using rembg (U2Net model — downloads on first use)."""
        if not REMBG_AVAILABLE or not PIL_AVAILABLE:
            return False
        try:
            with open(input_path, "rb") as f:
                data = f.read()
            result = _rembg_remove(data, session=rembg_session())
            out_p  = Path(output_path)
            if out_p.suffix.lower() not in (".png", ".webp"):
                out_p = out_p.with_suffix(".png")
            out_p.write_bytes(result)
            return True
        except Exception as e:
            print(f"[BG Removal] {e}")
            return False

    @staticmethod
    def auto_white_balance(input_path: str, output_path: str) -> bool:
        """Gray-world white balance: scale each channel so means equalise."""
        if not PIL_AVAILABLE:
            return False
        try:
            img = Image.open(input_path).convert("RGB")
            arr = np.array(img, dtype=np.float32)
            means = arr.mean(axis=(0, 1))
            gray  = means.mean()
            for c in range(3):
                if means[c] > 0:
                    arr[:, :, c] *= gray / means[c]
            Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(output_path)
            return True
        except Exception as e:
            print(f"[White Balance] {e}")
            return False

    @staticmethod
    def auto_crop(input_path: str, output_path: str, ratio: str = "1:1") -> bool:
        """Center-crop image to the given aspect ratio string (e.g. '16:9')."""
        if not PIL_AVAILABLE:
            return False
        try:
            img = Image.open(input_path)
            w, h = img.size
            rw, rh = map(int, ratio.split(":"))
            target  = rw / rh
            current = w / h

            if abs(target - current) < 0.01:
                img.save(output_path)
                return True

            if current > target:
                nw  = int(h * target)
                x   = (w - nw) // 2
                box = (x, 0, x + nw, h)
            else:
                nh  = int(w / target)
                y   = (h - nh) // 2
                box = (0, y, w, y + nh)

            img.crop(box).save(output_path)
            return True
        except Exception:
            return False

    @staticmethod
    def upscale(input_path: str, output_path: str,
                scale: int = 2, target_w: int = 0, target_h: int = 0) -> bool:
        """Lanczos upscale — maintains aspect ratio when target dims are given."""
        if not PIL_AVAILABLE:
            return False
        try:
            img = Image.open(input_path)
            if target_w and target_h:
                # Scale to fit inside the target box, keeping original proportions
                ow, oh = img.size
                ratio  = min(target_w / ow, target_h / oh)
                new_w  = max(1, int(ow * ratio))
                new_h  = max(1, int(oh * ratio))
            else:
                new_w = img.width  * scale
                new_h = img.height * scale
            img.resize((new_w, new_h), Image.LANCZOS).save(output_path)
            return True
        except Exception:
            return False

    @staticmethod
    def sharpen(input_path: str, output_path: str) -> bool:
        """AI deblur via Real-ESRGAN ×4 (GPU); bilateral fallback when unavailable."""
        if not PIL_AVAILABLE:
            return False
        try:
            import torch
            img    = Image.open(input_path).convert("RGB")
            model, device = _get_esrgan()

            if model is not None:
                arr    = np.array(img).astype(np.float32) / 255.0
                tensor = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0)
                _, _, h, w = tensor.shape
                # Use tiled inference for images wider/taller than 512 px
                if max(h, w) > 512:
                    upscaled = _esrgan_tile(model, tensor, device)
                else:
                    with torch.no_grad():
                        upscaled = model(tensor.to(device))
                arr_out = upscaled.squeeze(0).permute(1, 2, 0).cpu().clamp(0, 1).numpy()
                img = Image.fromarray((arr_out * 255).astype(np.uint8))
            elif CV2_AVAILABLE:
                # Fallback: bilateral denoise + frequency-separation sharpen
                arr    = np.array(img, dtype=np.uint8)
                smooth = cv2.bilateralFilter(arr, d=9, sigmaColor=75, sigmaSpace=75)
                blur   = cv2.GaussianBlur(smooth, (0, 0), sigmaX=2.0)
                result = cv2.addWeighted(smooth, 1.8, blur, -0.8, 0)
                img    = Image.fromarray(np.clip(result, 0, 255).astype(np.uint8))
            else:
                img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=150, threshold=3))

            img.save(output_path)
            return True
        except Exception as e:
            print(f"[Sharpen] {e}")
            return False

    @staticmethod
    def auto_retouch(input_path: str, output_path: str) -> bool:
        """
        Face-aware skin smoothing: bilateral filter on detected face regions,
        then a global unsharp-mask pass to restore detail edges.
        """
        if not PIL_AVAILABLE:
            return False
        try:
            img = Image.open(input_path).convert("RGB")

            if CV2_AVAILABLE:
                arr  = np.array(img)
                faces = detect_faces(arr)
                for (x, y, fw, fh) in faces:
                    arr[y:y+fh, x:x+fw] = cv2.bilateralFilter(
                        arr[y:y+fh, x:x+fw], 9, 75, 75
                    )
                img = Image.fromarray(arr)

            img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=3))
            img.save(output_path)
            return True
        except Exception:
            return False

    @staticmethod
    def face_blur(input_path: str, output_path: str) -> bool:
        """Detect and Gaussian-blur all faces in an image."""
        if not CV2_AVAILABLE or not PIL_AVAILABLE:
            return False
        try:
            img  = Image.open(input_path).convert("RGB")
            arr  = np.array(img)
            faces = detect_faces(arr)
            for (x, y, fw, fh) in faces:
                # Kernel scales with the face so large faces are anonymised too.
                k = max(15, (max(fw, fh) // 3) | 1)
                arr[y:y+fh, x:x+fw] = cv2.GaussianBlur(
                    arr[y:y+fh, x:x+fw], (k, k), 0
                )
            Image.fromarray(arr).save(output_path)
            return True
        except Exception:
            return False

    @staticmethod
    def add_text_overlay(
        input_path: str,
        output_path: str,
        text: str = "",
        position: str = "bottom-center",
        size: str = "medium",
    ) -> bool:
        """Draw text / emoji onto an image at a named grid position."""
        if not PIL_AVAILABLE:
            return False
        if not text.strip():
            shutil.copy2(input_path, output_path)
            return True
        try:
            img = Image.open(input_path).convert("RGBA")
            w, h = img.size

            size_pct = {"small": 0.04, "medium": 0.06, "large": 0.09}
            font_px  = max(20, int(h * size_pct.get(size, 0.06)))

            font = None
            for fp in [
                "C:/Windows/Fonts/seguiemj.ttf",   # Windows Segoe UI Emoji
                "C:/Windows/Fonts/segoeui.ttf",     # Windows Segoe UI
                "C:/Windows/Fonts/arial.ttf",       # Windows Arial
                "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                "/System/Library/Fonts/Apple Color Emoji.ttc",
            ]:
                if os.path.exists(fp):
                    try:
                        font = ImageFont.truetype(fp, font_px)
                        break
                    except Exception:
                        pass
            if font is None:
                font = ImageFont.load_default()

            draw = ImageDraw.Draw(img)
            try:
                bbox = draw.textbbox((0, 0), text, font=font)
                tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            except AttributeError:
                tw, th = font.getsize(text)  # Pillow < 8.0 fallback

            margin = int(h * 0.04)
            pos_map = {
                "top-left":      (margin, margin),
                "top-center":    ((w - tw) // 2, margin),
                "top-right":     (w - tw - margin, margin),
                "center-left":   (margin, (h - th) // 2),
                "center":        ((w - tw) // 2, (h - th) // 2),
                "center-right":  (w - tw - margin, (h - th) // 2),
                "bottom-left":   (margin, h - th - margin),
                "bottom-center": ((w - tw) // 2, h - th - margin),
                "bottom-right":  (w - tw - margin, h - th - margin),
            }
            x, y = pos_map.get(position, pos_map["bottom-center"])

            shadow = max(2, font_px // 20)
            draw.text((x + shadow, y + shadow), text, font=font, fill=(0, 0, 0, 180))
            draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))

            ext   = Path(output_path).suffix.lower()
            final = img.convert("RGB") if ext in (".jpg", ".jpeg") else img
            final.save(output_path)
            return True
        except Exception as e:
            print(f"[TextOverlay] {e}")
            return False


# ═════════════════════════════════════════════════════════════
# AUDIO PROCESSOR
# ═════════════════════════════════════════════════════════════

class AudioProcessor:

    @staticmethod
    def normalize(input_path: str, output_path: str,
                  target_lufs: float = -14.0) -> bool:
        """EBU R128 loudness normalisation for standalone audio files."""
        r = _run([
            FFMPEG, "-y", "-i", input_path,
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11",
            output_path,
        ], timeout=300)
        return r.returncode == 0

    @staticmethod
    def reduce_noise(input_path: str, output_path: str) -> bool:
        """Non-local-means spectral denoising for standalone audio files."""
        r = _run([
            FFMPEG, "-y", "-i", input_path,
            "-af", "anlmdn=s=7:p=0.002:r=0.002:m=15",
            output_path,
        ], timeout=300)
        return r.returncode == 0

    @staticmethod
    def duck_music(speech_path: str, music_path: str, output_path: str,
                   music_level_db: float = -15.0) -> bool:
        """
        Mix a speech track over a music bed with the music attenuated.
        Output matches the length of the speech track.
        """
        r = _run([
            FFMPEG, "-y",
            "-i", speech_path,
            "-i", music_path,
            "-filter_complex",
            (f"[1:a]volume={music_level_db}dB[music_quiet];"
             "[0:a][music_quiet]amix=inputs=2:duration=first[aout]"),
            "-map", "[aout]",
            output_path,
        ], timeout=300)
        return r.returncode == 0
