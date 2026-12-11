"""
Honest capability and hardware report for the Studio (Home, Generator,
Model Center). Every entry comes from a real check on this machine; nothing
is assumed. Results are cached briefly because some checks import heavy
libraries.
"""
from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import config

_cache = {"t": 0.0, "data": None}
_lock = threading.Lock()
TTL_S = 60


def _has(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def _cap(id_, name, category, status, detail, phase=None):
    return {"id": id_, "name": name, "category": category, "status": status,
            "detail": detail, "phase": phase}


def _ffmpeg_info():
    from processors import FFMPEG, FFPROBE
    ok_ffmpeg = Path(FFMPEG).exists() or shutil.which(FFMPEG) is not None
    has_ass = False
    if ok_ffmpeg:
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True,
                               text=True, timeout=10)
            has_ass = " subtitles " in r.stdout
        except Exception:
            pass
    ok_probe = Path(FFPROBE).exists() or shutil.which(FFPROBE) is not None
    return ok_ffmpeg, ok_probe, has_ass


def _captions_cap() -> dict:
    """Captions work without speech-to-text (M6): grapheme counting with the
    core `regex` package and the bundled, hash-checked fonts."""
    from .video import fonts
    st = fonts.status()
    ok = _has("regex") and st["available"]
    return _cap("captions", "Captions (SRT/VTT import, editing, export)", "video",
                "available" if ok else "missing",
                "Bundled fonts verified; works without speech-to-text." if ok else
                (st["reason"] or "The regex package is missing (requirements.txt)."))


def _transcription_cap() -> dict:
    """Speech-to-text (M6 S4, PHASE3_M6_PLAN.md §2.7): the same report as GET
    /video/transcription, which reads package versions without importing the
    engine. Available only for the tested faster-whisper combination with a
    verified model installed; a different combination is labelled untested."""
    from .video import asr
    r = asr.report()
    fw = r["engines"][0]
    versions = ", ".join(f"{d} {v}" for d, v in fw["versions"].items() if v)
    installed = [m["name"] for m in r["models"] if m["installed"]]
    models_txt = ("Models installed: " + ", ".join(installed) + ".") if installed else ""
    if r["status"] == "available":
        return _cap("transcription", "Speech-to-text (transcription into captions)", "video", "available",
                    f"faster-whisper, tested versions ({versions}). {models_txt} Runs on this computer.")
    if r["status"] == "untested":
        return _cap("transcription", "Speech-to-text (transcription into captions)", "video", "untested",
                    f"{r['reason']}. {models_txt}".strip())
    return _cap("transcription", "Speech-to-text (transcription into captions)", "video", "missing",
                r["reason"] or "Unavailable.")


def _compute() -> dict:
    ok_ffmpeg, ok_probe, has_ass = _ffmpeg_info()
    has_torch = _has("torch")
    cuda = False
    if has_torch:
        try:
            import torch  # noqa
            cuda = bool(torch.cuda.is_available())
        except Exception:
            cuda = False
    esrgan = (Path.home() / ".cache" / "aikinz" / "RealESRGAN_x4plus.pth").exists()
    # generator.check_stable_diffusion() → 'cuda', 'cpu' or '' (not installed)
    try:
        from generator import check_stable_diffusion
        sd_dev = check_stable_diffusion()
    except Exception:  # noqa
        sd_dev = ""
    sd_ok = sd_dev in ("cuda", "cpu")
    sd = (f"Installed (runs on {sd_dev.upper()}); model downloads on first use."
          if sd_ok else "Needs PyTorch and diffusers (requirements-ai.txt).")

    from .image import operations as _ops
    bg_ok, bg_reason = _ops.available("remove_background")
    bg_detail = "U2Net model installed (Apache-2.0)." if bg_ok else bg_reason
    import processors as _proc
    face_ok, _face_engine, face_detail = _proc.face_detector_status()

    caps = [
        _cap("ffmpeg", "FFmpeg (video/audio engine)", "engine",
             "available" if ok_ffmpeg else "missing",
             "Bundled with imageio-ffmpeg." if ok_ffmpeg else "FFmpeg was not found."),
        _cap("ffprobe", "FFprobe (media metadata)", "engine",
             "available" if ok_probe else "missing",
             "Available." if ok_probe else
             "Not installed. Not required: media details are read with FFmpeg instead."),
        # M7 burns caption tracks into rendered previews and exports with FFmpeg's
        # libass `subtitles` filter, so this is the real check (M8 S2).
        _cap("subtitles", "Caption burn-in into an exported video (libass)", "video",
             "available" if has_ass else "missing",
             "FFmpeg's libass subtitles filter is present: Export and the Rendered preview burn caption "
             "tracks into the video." if has_ass else
             "FFmpeg lacks the libass subtitles filter, which burning captions into an exported video needs. "
             "Use an FFmpeg build with libass (the bundled imageio-ffmpeg build has it).", phase=3),
        _captions_cap(),
        _transcription_cap(),
        _cap("bg_removal", "Background removal and replacement (rembg / U2Net)", "image",
             "available" if bg_ok else "missing", bg_detail),
        _cap("face_detection", "Face detection (YuNet DNN)", "image",
             "available" if face_ok else "missing",
             face_detail if face_ok else face_detail + " Used by Face blur and Auto retouch."),
        _cap("torch", "PyTorch (AI sharpen, retouch, upscaling, local generation)", "runtime",
             "available" if has_torch else "missing",
             ("CUDA GPU available." if cuda else "CPU only.") if has_torch
             else "Not installed — AI sharpen, auto-retouch and local models are unavailable. "
                  "See requirements-ai.txt."),
        _cap("upscale", "Real-ESRGAN ×4 upscaling", "image",
             "available" if (has_torch and _has("spandrel") and esrgan) else "missing",
             "Ready." if (has_torch and _has("spandrel") and esrgan) else
             "Needs PyTorch, spandrel and ~/.cache/aikinz/RealESRGAN_x4plus.pth."),
        _cap("sd", "Stable Diffusion text-to-image (local)", "generation",
             "available" if sd_ok else "missing", str(sd), phase=4),
        _cap("cogvideox", "CogVideoX image-to-video (local)", "generation",
             "available" if (has_torch and cuda and _has("diffusers")) else "missing",
             "Requires a CUDA GPU, PyTorch and diffusers.", phase=4),
        _cap("ken_burns", "Ken Burns / slideshow image-to-video", "generation", "not_implemented",
             ("FFmpeg, which it needs, is installed. " if ok_ffmpeg else "Needs FFmpeg. ")
             + "Generating in the Studio arrives in Phase 4.", phase=4),
        _cap("dalle3", "DALL·E 3 text-to-image (cloud)", "generation", "disabled",
             "Disabled until API keys can be stored securely (Phase 4).", phase=4),
        _cap("kling", "Kling image-to-video (cloud)", "generation", "disabled",
             "Disabled until API keys can be stored securely (Phase 4).", phase=4),
        _cap("text_to_video", "Text-to-video", "generation", "not_implemented",
             "No provider is implemented yet. Generating in the Studio arrives in Phase 4.", phase=4),
        _cap("image_to_image", "Image-to-image", "generation", "not_implemented",
             "No provider is implemented yet. Generating in the Studio arrives in Phase 4.", phase=4),
        _cap("image_analysis", "Image analysis (exposure, colour cast, contrast, sharpness, noise)",
             "analysis", "available",
             "Measured with OpenCV/NumPy: CIELAB tone statistics, gray-edge colour-cast estimate, "
             "Laplacian sharpness and Immerkær noise estimate."),
        _cap("video_analysis", "Video analysis (scenes, silence, loudness, noise, shake)", "analysis",
             "available", "Measured with FFmpeg, NumPy and OpenCV in the Video Studio's Analyze tab (M4). Speech "
             "detection uses the optional Silero VAD model when installed, otherwise audio energy."),
        _cap("text_detection", "Text detection (OCR)", "analysis", "not_implemented",
             "Not built. Planned engine: a text-detection ONNX model run with onnxruntime "
             "(see docs/ADVANCED_EDITING.md)."),
        _cap("text_removal", "Text removal", "image", "not_implemented",
             "Not built. Needs text detection plus an inpainting model; it is a separate capability."),
        _cap("object_removal", "Object removal / inpainting", "image", "not_implemented",
             "Not built. Planned engine: LaMa (ONNX) with a brushed mask. No inpainting model is installed."),
        _cap("generative_fill", "Generative fill and prompt-guided editing", "image", "not_implemented",
             "Not built. Needs Stable Diffusion inpainting (PyTorch + GPU) or a cloud provider with secure "
             "key storage (Phase 4)."),
        _cap("bg_generation", "AI background generation", "image", "not_implemented",
             "Not built. Backgrounds can be replaced with a colour, a blur or one of your own images."),
    ]
    return {"capabilities": caps, "hardware": _hardware(cuda), "checked_at": time.time()}


def _hardware(cuda: bool) -> dict:
    hw = {"os": f"{platform.system()} {platform.release()}",
          "cpu": platform.processor() or platform.machine(),
          "cpu_threads": os.cpu_count(), "ram_gb": None, "gpu": None,
          "disk_free_gb": None, "data_dir": str(config.data_dir())}
    try:
        if os.name == "nt":
            import ctypes

            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            hw["ram_gb"] = round(m.ullTotalPhys / 1024 ** 3, 1)
    except Exception:
        pass
    try:
        hw["disk_free_gb"] = round(shutil.disk_usage(config.data_dir()).free / 1024 ** 3, 1)
    except Exception:
        pass
    if cuda:
        try:
            import torch
            hw["gpu"] = torch.cuda.get_device_name(0)
        except Exception:
            pass
    return hw


def report(force: bool = False) -> dict:
    with _lock:
        if force or _cache["data"] is None or time.time() - _cache["t"] > TTL_S:
            _cache["data"] = _compute()
            _cache["t"] = time.time()
        return _cache["data"]
