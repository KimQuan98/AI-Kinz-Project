"""
AI Generation engine:
  - DALL-E 3 image generation (OpenAI API key required)
  - Stable Diffusion local generation (GPU recommended, optional)
  - Slideshow-to-video: takes a list of images and renders an MP4 with transitions
  - Ken Burns effect: pan/zoom still images into cinematic video clips
"""

import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, List, Optional

try:
    from PyQt6.QtCore import QObject, QThread, pyqtSignal
    _QT_AVAILABLE = True
except ImportError:
    _QT_AVAILABLE = False
    # Stubs so GenerationWorker can be defined without NameError when PyQt6 is absent.
    # The web server imports this module but never uses GenerationWorker.
    class QThread:      # type: ignore
        def start(self): pass
    class QObject: pass # type: ignore
    def pyqtSignal(*_): return None  # type: ignore


def _get_ffmpeg() -> str:
    import sys, glob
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


FFMPEG = _get_ffmpeg()


def _suspend_proc(pid: int) -> None:
    """Suspend all threads in a Windows process (no-op on non-Windows)."""
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x0800, False, pid)
        if h:
            ctypes.windll.ntdll.NtSuspendProcess(h)
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        pass


def _resume_proc(pid: int) -> None:
    """Resume a previously suspended Windows process."""
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x0800, False, pid)
        if h:
            ctypes.windll.ntdll.NtResumeProcess(h)
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        pass


def _run_ffmpeg(
    cmd: list,
    cancel_check=None,
    pause_check=None,
    progress_cb=None,
    pct_start: int = 0,
    pct_end: int = 100,
    msg: str = "Rendering…",
) -> subprocess.CompletedProcess:
    """
    Run FFmpeg in a subprocess, polling every 0.5 s.
    - Suspends/resumes the FFmpeg OS process when pause_check() toggles.
    - Kills the process immediately if cancel_check() returns True.
    - Sends asymptotic progress ticks toward pct_end so the bar never looks frozen.
    - stderr/stdout are discarded (DEVNULL) to avoid pipe-buffer deadlocks.
    """
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tick = 0
    suspended = False
    while proc.poll() is None:
        if cancel_check and cancel_check():
            if suspended:
                _resume_proc(proc.pid)   # must resume before kill on Windows
            proc.kill()
            proc.wait()
            raise InterruptedError("Cancelled")

        if pause_check and pause_check():
            if not suspended:
                _suspend_proc(proc.pid)
                suspended = True
            time.sleep(0.5)
            continue

        if suspended:
            _resume_proc(proc.pid)
            suspended = False

        time.sleep(0.5)
        tick += 1
        if progress_cb and tick % 4 == 0:  # every ~2 s
            pct = int(pct_start + (pct_end - pct_start) * (1 - 0.6 ** (tick / 16)))
            progress_cb(min(pct, pct_end - 1), msg)

    return subprocess.CompletedProcess(cmd, proc.returncode, b"", b"")


# ─────────────────────────────────────────────────────────────
# DALL-E 3  (OpenAI)
# ─────────────────────────────────────────────────────────────

def generate_dalle3(
    prompt: str,
    api_key: str,
    size: str = "1024x1024",
    quality: str = "standard",
    count: int = 1,
    output_dir: str = "",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> List[str]:
    """Generate images with DALL-E 3 and save them to output_dir. Returns saved paths."""
    try:
        from openai import OpenAI
    except ImportError:
        raise RuntimeError("openai package not installed. Run: pip install openai")

    client = OpenAI(api_key=api_key)
    out_dir = Path(output_dir or tempfile.mkdtemp(prefix="dalle_"))
    out_dir.mkdir(parents=True, exist_ok=True)

    paths: List[str] = []
    # DALL-E 3 only supports n=1 per call, so loop
    for i in range(count):
        if progress_cb:
            progress_cb(int(i / count * 90), f"Generating image {i+1}/{count}…")
        resp = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size=size,
            quality=quality,
            n=1,
        )
        url  = resp.data[0].url
        dest = str(out_dir / f"dalle3_{int(time.time())}_{i+1:02d}.png")
        urllib.request.urlretrieve(url, dest)
        paths.append(dest)

    if progress_cb:
        progress_cb(100, "Done")
    return paths


# ─────────────────────────────────────────────────────────────
# Stable Diffusion  (local, via diffusers)
# ─────────────────────────────────────────────────────────────

# Cached pipeline — avoids reloading the model on every generation call
_sd_pipe_cache: dict = {}

_DEFAULT_NEG = (
    "blurry, low quality, worst quality, deformed, extra limbs, extra fingers, "
    "mutated hands, ugly, disfigured, watermark, text, signature, noise, "
    "jpeg artifacts, overexposed, underexposed, out of frame, bad anatomy"
)


def check_stable_diffusion() -> str:
    """Return 'cuda', 'cpu', or '' if diffusers/torch not installed."""
    try:
        import torch
        import diffusers  # noqa: F401
        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return ""


def _load_sd_pipe(model_id: str, dtype, device: str):
    """Load (or return cached) SD/SDXL pipeline using AutoPipelineForText2Image."""
    from diffusers import AutoPipelineForText2Image
    key = (model_id, str(dtype), device)
    if key not in _sd_pipe_cache:
        pipe = AutoPipelineForText2Image.from_pretrained(
            model_id,
            torch_dtype=dtype,
            use_safetensors=True,
            variant="fp16" if dtype != __import__("torch").float32 else None,
        )
        pipe = pipe.to(device)
        pipe.enable_attention_slicing()
        if hasattr(pipe, "safety_checker"):
            pipe.safety_checker = None
        _sd_pipe_cache.clear()   # keep only the most-recently-used model in RAM
        _sd_pipe_cache[key] = pipe
    return _sd_pipe_cache[key]


def generate_stable_diffusion(
    prompt: str,
    negative_prompt: str = "",
    model_id: str = "stabilityai/stable-diffusion-xl-base-1.0",
    steps: int = 30,
    guidance: float = 7.5,
    width: int = 1024,
    height: int = 1024,
    count: int = 1,
    seed: Optional[int] = None,
    output_dir: str = "",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> List[str]:
    """Generate images locally using Stable Diffusion XL. GPU strongly recommended."""
    try:
        import torch
    except ImportError:
        raise RuntimeError("diffusers / torch not installed. Run: pip install diffusers torch")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype  = torch.float16 if device == "cuda" else torch.float32

    # SDXL native resolution is 1024×1024 — enforce minimum to avoid artifacts
    width  = max(width,  1024)
    height = max(height, 1024)

    neg = negative_prompt.strip() or _DEFAULT_NEG

    if progress_cb:
        progress_cb(5, "Loading model…")

    pipe = _load_sd_pipe(model_id, dtype, device)

    out_dir = Path(output_dir or tempfile.mkdtemp(prefix="sd_"))
    out_dir.mkdir(parents=True, exist_ok=True)

    paths: List[str] = []
    for i in range(count):
        if progress_cb:
            progress_cb(10 + int(i / count * 80), f"Generating image {i+1}/{count}…")
        # Use a different seed per image so multiple outputs are unique
        gen = torch.Generator(device).manual_seed(seed + i) if seed is not None else None
        result = pipe(
            prompt,
            negative_prompt=neg,
            num_inference_steps=steps,
            guidance_scale=guidance,
            width=width,
            height=height,
            generator=gen,
        )
        img  = result.images[0]
        dest = str(out_dir / f"sd_{int(time.time())}_{i+1:02d}.png")
        img.save(dest)
        paths.append(dest)

    if progress_cb:
        progress_cb(100, "Done")
    return paths


# ─────────────────────────────────────────────────────────────
# Slideshow → Video  (FFmpeg, no GPU required)
# ─────────────────────────────────────────────────────────────

import random as _random

XFADE_TRANSITIONS = [
    "fade", "wipeleft", "wiperight", "wipeup", "wipedown",
    "slideleft", "slideright", "slideup", "slidedown",
    "circleopen", "circleclose", "radial",
    "smoothleft", "smoothright", "smoothup", "smoothdown",
    "fadeblack", "fadewhite", "pixelize", "dissolve",
    "diagtl", "diagtr", "diagbl", "diagbr",
    "horzopen", "horzclose", "vertopen", "vertclose",
]

# Ken Burns zoom/pan styles that cycle across images
_KB_STYLES = [
    # (zoom_expr, x_expr, y_expr)
    ("'1+0.4*on/{f}'",    "(iw-iw/zoom)*0.5", "(ih-ih/zoom)*0.5"),  # zoom-in center
    ("'1.4-0.4*on/{f}'",  "(iw-iw/zoom)*0.5", "(ih-ih/zoom)*0.5"),  # zoom-out center
    ("'1+0.4*on/{f}'",    "(iw-iw/zoom)*0.2", "(ih-ih/zoom)*0.3"),  # zoom-in top-left
    ("'1+0.4*on/{f}'",    "(iw-iw/zoom)*0.8", "(ih-ih/zoom)*0.3"),  # zoom-in top-right
    ("'1.2'",             "(iw-iw/zoom)*on/{f}", "(ih-ih/zoom)*0.5"), # pan left→right
    ("'1.2'",             "(iw-iw/zoom)*(1-on/{f})", "(ih-ih/zoom)*0.5"), # pan right→left
]


def _make_kb_clip(img_path: str, out_path: str, duration: float,
                  fps: int, width: int, height: int, style_idx: int,
                  cancel_check=None, pause_check=None,
                  progress_cb=None, pct_start: int = 0, pct_end: int = 100) -> bool:
    """Render a Ken Burns zoompan clip from a static image."""
    total_frames = max(1, int(duration * fps))
    z, x, y = _KB_STYLES[style_idx % len(_KB_STYLES)]
    z = z.replace("{f}", str(total_frames))
    x = x.replace("{f}", str(total_frames))
    y = y.replace("{f}", str(total_frames))
    vf = (
        f"scale={width*2}:{height*2}:force_original_aspect_ratio=increase,"
        f"crop={width*2}:{height*2},"
        f"zoompan=z={z}:x={x}:y={y}:d={total_frames}:s={width}x{height}:fps={fps},"
        f"scale={width}:{height}"
    )
    cmd = [
        FFMPEG, "-y", "-loop", "1", "-i", img_path,
        "-vf", vf, "-t", str(duration),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
        out_path,
    ]
    try:
        r = _run_ffmpeg(cmd, cancel_check=cancel_check, pause_check=pause_check,
                        progress_cb=progress_cb, pct_start=pct_start, pct_end=pct_end,
                        msg="Animating…")
    except InterruptedError:
        return False
    return r.returncode == 0 and os.path.exists(out_path)


def create_slideshow(
    image_paths: List[str],
    output_path: str,
    duration_per_image: float = 3.0,
    fps: int = 30,
    width: int = 1920,
    height: int = 1080,
    transition_duration: float = 0.5,
    transition_type: str = "fade",
    ken_burns_each: bool = False,
    music_path: Optional[str] = None,
    music_url: str = "",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    pause_check: Optional[Callable[[], bool]] = None,
) -> bool:
    """
    Render a slideshow MP4 with xfade transitions, optional Ken Burns motion,
    and optional background music.
    transition_type: any XFADE_TRANSITIONS value, or "random" to vary per cut.
    ken_burns_each: apply pan/zoom motion to every image before transitioning.
    music_url: HTTP URL to a preview MP3 (downloaded and looped automatically).
    """
    if not image_paths:
        return False

    tmp_clips: List[str] = []  # temp Ken Burns clips to clean up

    try:
        if progress_cb:
            progress_cb(5, "Building slideshow…")

        n = len(image_paths)
        slide_dur  = duration_per_image
        xfade_dur  = min(transition_duration, slide_dur * 0.4)
        clip_dur   = slide_dur + xfade_dur

        # ── Ken Burns: pre-render one clip per image ──────────────
        if ken_burns_each:
            tmp_dir = tempfile.mkdtemp(prefix="kb_slide_")
            for i, img in enumerate(image_paths):
                if cancel_check and cancel_check():
                    return False
                while pause_check and pause_check():
                    time.sleep(0.5)
                # Spread 5→70% across all clips so each one visibly moves the bar
                clip_pct_start = 5 + int(i / n * 65)
                clip_pct_end   = 5 + int((i + 1) / n * 65)
                if progress_cb:
                    progress_cb(clip_pct_start, f"Animating image {i+1}/{n}…")
                clip_out = os.path.join(tmp_dir, f"clip_{i:03d}.mp4")
                if not _make_kb_clip(img, clip_out, clip_dur, fps, width, height, i,
                                     cancel_check=cancel_check, pause_check=pause_check,
                                     progress_cb=progress_cb,
                                     pct_start=clip_pct_start, pct_end=clip_pct_end):
                    return False
                tmp_clips.append(clip_out)
            input_sources = tmp_clips
        else:
            input_sources = image_paths

        pct_after_clips = 70 if ken_burns_each else 5

        # ── Build FFmpeg inputs ────────────────────────────────────
        if ken_burns_each:
            inputs = []
            for src in input_sources:
                inputs += ["-i", src]
        else:
            inputs = []
            for src in input_sources:
                inputs += ["-loop", "1", "-t", str(clip_dur), "-i", src]

        scale_pad = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black"
        )

        # ── Choose transitions ─────────────────────────────────────
        if transition_type == "random":
            transitions = [_random.choice(XFADE_TRANSITIONS) for _ in range(max(n - 1, 1))]
        else:
            t = transition_type if transition_type in XFADE_TRANSITIONS else "fade"
            transitions = [t] * max(n - 1, 1)

        if progress_cb:
            progress_cb(pct_after_clips, "Rendering video…")

        if n == 1:
            cmd = [
                FFMPEG, "-y",
                "-loop", "1", "-t", str(slide_dur), "-i", image_paths[0],
                "-vf", scale_pad,
                "-c:v", "libx264", "-r", str(fps), "-pix_fmt", "yuv420p",
                output_path,
            ]
        else:
            filter_parts = []
            for i in range(n):
                filter_parts.append(f"[{i}:v]{scale_pad}[s{i}]")

            prev = "s0"
            for i in range(1, n):
                offset = slide_dur * i - xfade_dur * i
                out_label = f"x{i}" if i < n - 1 else "vout"
                trans = transitions[i - 1]
                filter_parts.append(
                    f"[{prev}][s{i}]xfade=transition={trans}"
                    f":duration={xfade_dur}:offset={offset:.3f}[{out_label}]"
                )
                prev = f"x{i}"

            filter_complex = ";".join(filter_parts)
            cmd = [FFMPEG, "-y"] + inputs + [
                "-filter_complex", filter_complex,
                "-map", "[vout]",
                "-c:v", "libx264", "-r", str(fps), "-pix_fmt", "yuv420p",
                output_path,
            ]

        try:
            r = _run_ffmpeg(
                cmd,
                cancel_check=cancel_check,
                pause_check=pause_check,
                progress_cb=progress_cb,
                pct_start=pct_after_clips,
                pct_end=80,
                msg="Rendering video…",
            )
        except InterruptedError:
            return False
        if r.returncode != 0:
            print(f"[Slideshow] FFmpeg error (returncode={r.returncode})")
            return False

        # ── Music: download URL if provided ───────────────────────
        tmp_music = None
        if not music_path and music_url and music_url.startswith("http"):
            try:
                if progress_cb:
                    progress_cb(82, "Downloading music…")
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as _f:
                    tmp_music = _f.name
                urllib.request.urlretrieve(music_url, tmp_music)
                music_path = tmp_music
            except Exception as e:
                print(f"[Slideshow] Music download failed: {e}")

        # ── Mix music (loop to fill slideshow duration) ───────────
        if music_path and os.path.exists(music_path):
            if progress_cb:
                progress_cb(85, "Adding music…")
            total_video_dur = slide_dur * n
            tmp_vid = output_path + ".tmp.mp4"
            shutil.move(output_path, tmp_vid)
            cmd_music = [
                FFMPEG, "-y",
                "-i", tmp_vid,
                "-stream_loop", "-1", "-i", music_path,
                "-filter_complex",
                f"[1:a]volume=-8dB,atrim=duration={total_video_dur:.3f},afade=t=out:st={max(0, total_video_dur-2):.3f}:d=2[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-shortest",
                output_path,
            ]
            try:
                _run_ffmpeg(cmd_music, cancel_check=cancel_check,
                            pause_check=pause_check,
                            progress_cb=progress_cb, pct_start=85, pct_end=98,
                            msg="Mixing music…")
            except InterruptedError:
                pass
            if os.path.exists(tmp_vid):
                os.unlink(tmp_vid)

        if progress_cb:
            progress_cb(100, "Done")

        return os.path.exists(output_path)

    finally:
        # Clean up temp Ken Burns clips
        for p in tmp_clips:
            try: os.unlink(p)
            except: pass
        if tmp_clips:
            try: os.rmdir(os.path.dirname(tmp_clips[0]))
            except: pass
        if 'tmp_music' in dir() and tmp_music and os.path.exists(tmp_music):
            try: os.unlink(tmp_music)
            except: pass


# ─────────────────────────────────────────────────────────────
# Image mood analyser  (PIL colour analysis → music keywords)
# ─────────────────────────────────────────────────────────────

def analyze_image_mood(image_paths: List[str]) -> dict:
    """
    Analyse dominant colours and brightness of each image to derive a
    music mood/keyword for auto music search.
    Returns {"mood": "...", "query": "..."}.
    """
    try:
        from PIL import Image as _PILImg
        import numpy as _np
    except ImportError:
        return {"mood": "upbeat positive", "query": "upbeat"}

    tags: List[str] = []
    for path in image_paths:
        try:
            img = _PILImg.open(path).convert("RGB").resize((64, 64))
            arr = _np.array(img, dtype=float)
            r   = arr[:, :, 0].mean()
            g   = arr[:, :, 1].mean()
            b   = arr[:, :, 2].mean()
            brightness = (r + g + b) / 3
            warmth     = r - b          # positive = warm/golden
            greenness  = g - (r + b) / 2

            if brightness > 185 and warmth > 20:
                tags.append("summer happy upbeat")
            elif brightness > 160 and greenness > 12:
                tags.append("nature peaceful relaxing")
            elif brightness > 155 and warmth > 30:
                tags.append("romantic warm cozy")
            elif brightness > 150 and warmth < -15:
                tags.append("cool calm ambient")
            elif brightness < 75:
                tags.append("cinematic dramatic epic")
            elif brightness < 110:
                tags.append("melancholic emotional piano")
            else:
                tags.append("upbeat positive energy")
        except Exception:
            tags.append("upbeat positive")

    from collections import Counter
    mood  = Counter(tags).most_common(1)[0][0]
    query = mood.split()[0]             # first word used as Deezer query
    return {"mood": mood, "query": query}


# ─────────────────────────────────────────────────────────────
# Music search  (Deezer public API — no key required)
# ─────────────────────────────────────────────────────────────

def search_deezer_music(query: str, limit: int = 6) -> List[dict]:
    """
    Search Deezer for tracks matching *query*.
    Returns a list of dicts with title, artist, preview (30-sec MP3 URL),
    cover (small image URL), and duration.
    No API key required.
    """
    import json
    try:
        encoded = urllib.parse.quote(query)
        url  = f"https://api.deezer.com/search?q={encoded}&limit={limit}"
        req  = urllib.request.Request(url, headers={"User-Agent": "AIKinzEditor/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        return [
            {
                "title":    t["title"],
                "artist":   t["artist"]["name"],
                "preview":  t.get("preview", ""),
                "cover":    t["album"].get("cover_small", ""),
                "duration": t.get("duration", 30),
            }
            for t in data.get("data", [])
            if t.get("preview")
        ]
    except Exception as e:
        print(f"[MusicSearch] {e}")
        return []


# ─────────────────────────────────────────────────────────────
# Motion prompt parser
# ─────────────────────────────────────────────────────────────

def _parse_motion_prompt(prompt: str) -> dict:
    """
    Parse natural-language motion description into generation parameters.
    Returns dict with keys: motion_bucket_id, zoom, pan_x, pan_y
    """
    p = prompt.lower()

    # motion_bucket_id: 1-255, higher = more motion (used by CogVideoX guidance_scale mapping)
    if any(w in p for w in ["fast", "quick", "running", "jumping", "flying",
                              "racing", "rush", "sprint", "burst", "dash"]):
        motion_bucket = 200
    elif any(w in p for w in ["slow", "gentle", "calm", "still", "peaceful",
                               "drift", "glide", "float", "quiet", "subtle"]):
        motion_bucket = 40
    else:
        motion_bucket = 127

    # Zoom hint for Ken Burns fallback
    if any(phrase in p for phrase in ["zoom out", "pull back", "step back",
                                       "retreat", "wide shot", "back away"]):
        zoom = "out"
    else:
        zoom = "in"

    # Pan direction hints (used in Ken Burns for x/y offset start position)
    pan_x = 0.5   # 0=left, 0.5=centre, 1=right
    pan_y = 0.5   # 0=top, 0.5=centre, 1=bottom
    if any(w in p for w in ["left", "west"]):
        pan_x = 0.2
    elif any(w in p for w in ["right", "east"]):
        pan_x = 0.8
    if any(w in p for w in ["up", "top", "north", "sky", "above"]):
        pan_y = 0.2
    elif any(w in p for w in ["down", "bottom", "south", "floor", "below", "ground"]):
        pan_y = 0.8

    # Auto duration for Ken Burns fallback
    if any(w in p for w in ["quick", "fast", "brief", "short", "moment", "instant", "burst"]):
        duration = 3.0
    elif any(w in p for w in ["slow", "long", "extended", "gradually", "leisurely", "wander", "explore"]):
        duration = 8.0
    else:
        duration = 5.0

    return {"motion_bucket_id": motion_bucket, "zoom": zoom, "pan_x": pan_x, "pan_y": pan_y, "duration": duration}


# ─────────────────────────────────────────────────────────────
# Multi-image composer
# ─────────────────────────────────────────────────────────────

def compose_images(image_paths: List[str], target_w: int = 720, target_h: int = 480):
    """
    Stitch multiple images side-by-side into one composite scene.
    Each image gets an equal share of the width, centered vertically.
    Returns a PIL Image ready to feed into CogVideoX.
    """
    from PIL import Image as PILImage
    images = [PILImage.open(p).convert("RGB") for p in image_paths]
    n = len(images)
    cell_w = target_w // n
    composite = PILImage.new("RGB", (target_w, target_h), (20, 20, 20))
    for i, img in enumerate(images):
        ratio = min(cell_w / img.width, target_h / img.height)
        nw = int(img.width  * ratio)
        nh = int(img.height * ratio)
        img = img.resize((nw, nh), PILImage.LANCZOS)
        x = i * cell_w + (cell_w - nw) // 2
        y = (target_h - nh) // 2
        composite.paste(img, (x, y))
    return composite


# ─────────────────────────────────────────────────────────────
# CogVideoX  (image + text → video, local GPU)
# ─────────────────────────────────────────────────────────────

_cogvx_pipe_cache: dict = {}


def check_cogvideox() -> bool:
    """Return True if CogVideoX is importable AND a CUDA GPU is available."""
    try:
        import torch
        from diffusers import CogVideoXImageToVideoPipeline  # noqa: F401
        return torch.cuda.is_available()
    except ImportError:
        return False


def _load_cogvx_pipe():
    import torch
    from diffusers import CogVideoXImageToVideoPipeline

    if not torch.cuda.is_available():
        raise RuntimeError(
            "CogVideoX requires a CUDA GPU. "
            "Switch to the Ken Burns (FFmpeg) engine or use Kling AI for cloud generation."
        )

    if "pipe" not in _cogvx_pipe_cache:
        pipe = CogVideoXImageToVideoPipeline.from_pretrained(
            "THUDM/CogVideoX-5b-I2V",
            torch_dtype=torch.bfloat16,
        )
        pipe.vae.enable_slicing()
        pipe.vae.enable_tiling()
        # Offloads idle layers to CPU RAM, keeping peak VRAM ~6-8 GB instead of ~12 GB.
        # Prevents silent CPU fallback when VRAM runs out.
        pipe.enable_model_cpu_offload()
        _cogvx_pipe_cache["pipe"] = pipe
    return _cogvx_pipe_cache["pipe"]


def generate_cogvideox(
    image_path,           # str path OR PIL Image (pre-composed)
    output_path: str,
    motion_prompt: str,
    num_frames: int = 25,
    fps: int = 8,
    guidance_scale: float = 6.0,
    num_inference_steps: int = 20,
    cancel_check: Optional[Callable[[], bool]] = None,
    pause_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> bool:
    """
    Generate video from image + text using CogVideoX-5B-I2V.
    image_path can be a file path string or an already-composed PIL Image.
    First run downloads ~10 GB of model weights. Requires a CUDA GPU.
    """
    import torch
    from PIL import Image

    if not torch.cuda.is_available():
        raise RuntimeError(
            "CogVideoX requires a CUDA GPU — running on CPU would take several hours. "
            "Switch the engine to Ken Burns (FFmpeg) for a fast result, or use Kling AI."
        )

    if progress_cb:
        progress_cb(5, "Loading CogVideoX model (first run: ~10 GB download)…")

    pipe = _load_cogvx_pipe()

    if isinstance(image_path, str):
        img = Image.open(image_path).convert("RGB")
    else:
        img = image_path.convert("RGB")   # already a PIL Image

    w, h = img.size
    if w >= h:
        target_w, target_h = 720, 480
    else:
        target_w, target_h = 480, 720
    img = img.resize((target_w, target_h), Image.LANCZOS)

    if progress_cb:
        progress_cb(10, f"Generating {num_frames} frames (~{num_inference_steps} steps)…")

    def _step_cb(pipe, step_index, timestep, callback_kwargs):
        import time
        # Pause: hold here until resumed or cancelled
        while pause_check and pause_check():
            if cancel_check and cancel_check():
                break
            time.sleep(0.05)
        if cancel_check and cancel_check():
            raise InterruptedError("Generation cancelled by user")
        if progress_cb:
            pct = 10 + int((step_index + 1) / num_inference_steps * 72)
            progress_cb(pct, f"Step {step_index + 1}/{num_inference_steps}…")
        return callback_kwargs

    result = pipe(
        prompt=motion_prompt,
        image=img,
        num_videos_per_prompt=1,
        num_inference_steps=num_inference_steps,
        num_frames=num_frames,
        guidance_scale=guidance_scale,
        generator=torch.Generator().manual_seed(42),
        callback_on_step_end=_step_cb,
        callback_on_step_end_tensor_inputs=["latents"],
    )
    frames = result.frames[0]

    if progress_cb:
        progress_cb(85, "Encoding video…")

    tmp_dir = Path(tempfile.mkdtemp(prefix="cogvx_"))
    try:
        for i, frame in enumerate(frames):
            frame.save(str(tmp_dir / f"frame_{i:04d}.png"))
        cmd = [
            FFMPEG, "-y",
            "-r", str(fps),
            "-i", str(tmp_dir / "frame_%04d.png"),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-pix_fmt", "yuv420p",
            output_path,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    finally:
        shutil.rmtree(str(tmp_dir), ignore_errors=True)

    if progress_cb:
        progress_cb(100, "Done")

    return r.returncode == 0 and os.path.exists(output_path)


def concat_clips(clip_paths: List[str], output_path: str) -> bool:
    """Concatenate multiple video clips into one using FFmpeg concat demuxer."""
    if len(clip_paths) == 1:
        shutil.copy(clip_paths[0], output_path)
        return True
    list_file = output_path + ".txt"
    try:
        with open(list_file, "w") as f:
            for p in clip_paths:
                f.write(f"file '{p}'\n")
        cmd = [
            FFMPEG, "-y",
            "-f", "concat", "-safe", "0", "-i", list_file,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-pix_fmt", "yuv420p",
            output_path,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        return r.returncode == 0 and os.path.exists(output_path)
    finally:
        if os.path.exists(list_file):
            os.unlink(list_file)


# ─────────────────────────────────────────────────────────────
# Kling AI  (image + text → video, cloud API)
# ─────────────────────────────────────────────────────────────

def _kling_token(access_key_id: str, access_key_secret: str) -> str:
    """Generate a short-lived JWT for Kling AI API auth."""
    import jwt, time
    payload = {
        "iss": access_key_id,
        "exp": int(time.time()) + 1800,
        "nbf": int(time.time()) - 5,
    }
    return jwt.encode(payload, access_key_secret, algorithm="HS256")


def generate_kling(
    image_path: str,
    output_path: str,
    motion_prompt: str,
    access_key_id: str,
    access_key_secret: str,
    duration: int = 5,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> bool:
    """
    Generate video via Kling AI cloud API (image + text → video).
    Requires a free account at platform.klingai.com.
    """
    import base64, time, requests as req

    token = _kling_token(access_key_id, access_key_secret)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    ext = Path(image_path).suffix.lower().lstrip(".")
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    with open(image_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode()

    if progress_cb:
        progress_cb(5, "Submitting to Kling AI…")

    resp = req.post(
        "https://api.klingai.com/v1/videos/image2video",
        headers=headers,
        json={
            "model_name": "kling-v1",
            "prompt": motion_prompt,
            "image": f"data:{mime};base64,{img_b64}",
            "duration": str(duration),
            "cfg_scale": 0.5,
        },
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Kling API error {resp.status_code}: {resp.text}")

    task_id = resp.json()["data"]["task_id"]

    if progress_cb:
        progress_cb(10, "Kling AI is generating your video…")

    for attempt in range(180):
        time.sleep(2)
        # Refresh token every 25 minutes
        if attempt % 750 == 749:
            token = _kling_token(access_key_id, access_key_secret)
            headers["Authorization"] = f"Bearer {token}"
        poll = req.get(
            f"https://api.klingai.com/v1/videos/image2video/{task_id}",
            headers=headers,
            timeout=15,
        )
        data = poll.json().get("data", {})
        status = data.get("task_status")
        if status == "succeed":
            video_url = data["task_result"]["videos"][0]["url"]
            if progress_cb:
                progress_cb(92, "Downloading video from Kling…")
            urllib.request.urlretrieve(video_url, output_path)
            if progress_cb:
                progress_cb(100, "Done")
            return os.path.exists(output_path)
        if status == "failed":
            raise RuntimeError(f"Kling task failed: {data.get('task_status_msg', '')}")
        if progress_cb and attempt % 5 == 0:
            progress_cb(10 + min(75, attempt // 2), f"Generating… ({attempt * 2}s elapsed)")

    raise RuntimeError("Kling task timed out after 6 minutes")


# ─────────────────────────────────────────────────────────────
# Ken Burns effect  (pan/zoom a still image into a video clip)
# ─────────────────────────────────────────────────────────────

def ken_burns(
    image_path: str,
    output_path: str,
    fps: int = 30,
    width: int = 1920,
    height: int = 1080,
    motion_prompt: str = "",
    cancel_check: Optional[Callable[[], bool]] = None,
) -> bool:
    """
    Animate a still image with a Ken Burns pan+zoom effect.
    Duration, zoom direction and pan are derived from motion_prompt.
    """
    parsed        = _parse_motion_prompt(motion_prompt) if motion_prompt else {}
    zoom_direction = parsed.get("zoom", "in")
    start_x_frac  = parsed.get("pan_x", 0.5)
    start_y_frac  = parsed.get("pan_y", 0.5)
    duration      = parsed.get("duration", 5.0)

    total_frames = int(duration * fps)

    if zoom_direction == "in":
        zoom_expr = f"'1+0.5*on/{total_frames}'"
    else:
        zoom_expr = f"'1.5-0.5*on/{total_frames}'"

    # Pan towards/from the area of interest described in the prompt
    x_expr = f"(iw-iw/zoom)*{start_x_frac:.3f}"
    y_expr = f"(ih-ih/zoom)*{start_y_frac:.3f}"

    vf = (
        f"scale={width*2}:{height*2},"
        f"zoompan=z={zoom_expr}:x={x_expr}:y={y_expr}:d={total_frames}:s={width}x{height}:fps={fps},"
        f"scale={width}:{height}"
    )

    cmd = [
        FFMPEG, "-y",
        "-loop", "1", "-i", image_path,
        "-vf", vf,
        "-t", str(duration),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
        output_path,
    ]
    try:
        r = _run_ffmpeg(cmd, cancel_check=cancel_check)
    except InterruptedError:
        return False
    return r.returncode == 0 and os.path.exists(output_path)


# ─────────────────────────────────────────────────────────────
# Qt worker thread for generation tasks
# ─────────────────────────────────────────────────────────────

if _QT_AVAILABLE:
 class GenerationWorker(QThread):
    progress_updated = pyqtSignal(int, str)        # %, message
    generation_done  = pyqtSignal(bool, list, str) # success, paths, error_msg

    def __init__(self, task: dict, parent=None):
        super().__init__(parent)
        self.task = task

    def run(self):
        t = self.task
        mode = t.get("mode", "dalle3")

        def cb(pct, msg):
            self.progress_updated.emit(pct, msg)

        try:
            if mode == "dalle3":
                paths = generate_dalle3(
                    prompt=t["prompt"],
                    api_key=t["api_key"],
                    size=t.get("size", "1024x1024"),
                    quality=t.get("quality", "standard"),
                    count=t.get("count", 1),
                    output_dir=t.get("output_dir", ""),
                    progress_cb=cb,
                )
                self.generation_done.emit(True, paths, "")

            elif mode == "stable_diffusion":
                paths = generate_stable_diffusion(
                    prompt=t["prompt"],
                    negative_prompt=t.get("negative_prompt", ""),
                    model_id=t.get("model_id", "runwayml/stable-diffusion-v1-5"),
                    steps=t.get("steps", 25),
                    guidance=t.get("guidance", 7.5),
                    width=t.get("width", 512),
                    height=t.get("height", 512),
                    count=t.get("count", 1),
                    seed=t.get("seed"),
                    output_dir=t.get("output_dir", ""),
                    progress_cb=cb,
                )
                self.generation_done.emit(True, paths, "")

            elif mode == "slideshow":
                dest = t.get("output_path", "slideshow.mp4")
                ok = create_slideshow(
                    image_paths=t["image_paths"],
                    output_path=dest,
                    duration_per_image=t.get("duration_per_image", 3.0),
                    fps=t.get("fps", 30),
                    width=t.get("width", 1920),
                    height=t.get("height", 1080),
                    transition_duration=t.get("transition_duration", 0.5),
                    music_path=t.get("music_path"),
                    progress_cb=cb,
                )
                self.generation_done.emit(ok, [dest] if ok else [], "" if ok else "Slideshow failed")

            elif mode == "ken_burns":
                dest = t.get("output_path", "ken_burns.mp4")
                ok = ken_burns(
                    image_path=t["image_path"],
                    output_path=dest,
                    duration=t.get("duration", 5.0),
                    fps=t.get("fps", 30),
                    width=t.get("width", 1920),
                    height=t.get("height", 1080),
                    zoom_direction=t.get("zoom_direction", "in"),
                )
                self.generation_done.emit(ok, [dest] if ok else [], "")
            else:
                self.generation_done.emit(False, [], f"Unknown mode: {mode}")

        except Exception as e:
            self.generation_done.emit(False, [], str(e))
