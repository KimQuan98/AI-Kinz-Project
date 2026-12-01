"""
AI Kinz Video & Image Editor — Flask web server
Install:  pip install flask flask-socketio
Run:      python web_server.py
Open:     http://localhost:5000
"""
import os
import sys
import uuid
import threading
import importlib.util
import shutil
import tempfile
import ctypes
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict

from flask import Flask, render_template, request, jsonify, send_from_directory, abort, redirect
from flask_socketio import SocketIO, join_room
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from auth import auth_bp, login_mgr, init_db
from studio_api import config as studio_config
from studio_api import storage as studio_storage
from studio_api.config import get_secret_key
from studio_api.security import (
    init_security, current_owner_id, asset_tokens, download_music_preview,
)
from studio_api.media_validation import validate_file, MediaValidationError

from processors import VideoProcessor, ImageProcessor, AudioProcessor, get_media_info, _whisper_lock
import processors as _proc_mod
from preset_manager import PresetManager
from generator import (
    FFMPEG,
    generate_dalle3, generate_stable_diffusion,
    create_slideshow, ken_burns, check_stable_diffusion,
    check_cogvideox, generate_cogvideox, generate_kling,
    compose_images, analyze_image_mood, search_deezer_music,
    XFADE_TRANSITIONS,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = get_secret_key()   # per-installation, stored outside the repo
app.config["MAX_CONTENT_LENGTH"] = studio_config.MAX_UPLOAD_MB * 1024 * 1024
# Same-origin only (plus the Vite dev server when AIKINZ_DEV=1) — never "*".
socketio = SocketIO(app, cors_allowed_origins=studio_config.allowed_origins(),
                    async_mode="threading")

# Auth + request security (CSRF, Host/Origin checks, login guard)
app.register_blueprint(auth_bp)
login_mgr.init_app(app)
init_db()
init_security(app)

# AI Kinz Studio 2.0: /api/v2, /studio, studio.db migrations, job worker.
from studio_api import init_studio
init_studio(app, socketio)

# Root folders (unchanged default locations). Every user works in their own
# `user_<id>` subfolder; files from before this change sit directly in the
# roots, have no known owner and are never served over HTTP.
UPLOAD_DIR = studio_config.legacy_upload_root()
OUTPUT_DIR = studio_config.legacy_output_root()
GEN_DIR    = studio_config.legacy_gen_root()
for d in (UPLOAD_DIR, OUTPUT_DIR, GEN_DIR):
    d.mkdir(parents=True, exist_ok=True)


def _room(owner_id: int) -> str:
    return f"user:{int(owner_id)}"


def _upload_dir(owner_id: int) -> Path:
    return studio_storage.legacy_user_dir(UPLOAD_DIR, owner_id)


def _output_dir(owner_id: int) -> Path:
    return studio_storage.legacy_user_dir(OUTPUT_DIR, owner_id)


def _gen_dir(owner_id: int) -> Path:
    return studio_storage.legacy_user_dir(GEN_DIR, owner_id)


def _gen_file(owner_id: int, name: str) -> Path:
    """A file in the owner's generation folder; rejects traversal/foreign names."""
    return studio_storage.legacy_child(_gen_dir(owner_id), name)


@socketio.on("connect")
def on_client_connect(auth=None):
    """Only logged-in browsers may connect; each joins its own private room."""
    if not current_user.is_authenticated:
        return False
    join_room(_room(int(current_user.get_id())))

preset_mgr = PresetManager()

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".gif"}
AUDIO_EXTS = {".mp3", ".wav", ".aac", ".ogg", ".flac", ".m4a"}


def detect_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in VIDEO_EXTS: return "video"
    if ext in IMAGE_EXTS: return "image"
    if ext in AUDIO_EXTS: return "audio"
    return "unknown"


# ── Job state ────────────────────────────────────────────────────

@dataclass
class Job:
    id: str
    filename: str
    upload_path: str
    media_type: str
    settings: dict = field(default_factory=dict)
    status: str = "pending"
    progress: int = 0
    message: str = "Pending"
    output_filename: str = ""
    checkpoint_path: str = ""   # last successfully completed step's output file
    checkpoint_step: int = 0    # next step index to run on resume
    checkpoint_prog: int = 0    # progress % at the last checkpoint
    owner_id: int = 0           # user who uploaded it; only they can see/act on it


_jobs: Dict[str, Job] = {}
_jobs_lock    = threading.Lock()
_stop_flag    = threading.Event()
_queue_active = threading.Event()
_queue_active.set()   # set = idle, clear = queue thread is running
_queue_owner  = 0                   # user whose queue is running (only they may stop it)
_gen_cancel   = threading.Event()   # set = cancel current generation
_gen_pause    = threading.Event()   # set = pause current generation
_gen_token    = 0                   # incremented on each new generation; stale threads drop their events
_gen_owner    = 0                   # user whose generation is running
_gen_running  = threading.Event()   # set while a generation thread is active


def _legacy_op(jid: str) -> str:
    """Process-ownership key for one old-UI batch job."""
    return f"legacy-job:{jid}"


def _legacy_export_op(owner: int) -> str:
    """Process-ownership key for one owner's old-UI timeline export / merge."""
    return f"legacy-export:{int(owner)}"


def _stop_jobs_of(owner: int) -> None:
    """Kill the FFmpeg processes of this owner's running jobs — only theirs."""
    with _jobs_lock:
        running = [j.id for j in _jobs.values()
                   if j.owner_id == owner and j.status == "running"]
    for jid in running:
        _proc_mod.kill_operation(_legacy_op(jid))


def _own_job(jid: str):
    """The caller's job, or None (other users' jobs are invisible)."""
    job = _jobs.get(jid)
    return job if job and job.owner_id == current_owner_id() else None


# ── Processing pipeline ──────────────────────────────────────────

def _emit_progress(job: Job, pct: int, msg: str):
    job.progress = pct
    job.message  = msg
    socketio.emit("job_progress", {"id": job.id, "pct": pct, "msg": msg},
                  to=_room(job.owner_id))


def _process_job(job: Job):
    s     = job.settings
    mtype = job.media_type
    steps = []

    if mtype == "video":
        if s.get("remove_silence"):
            steps.append(("Removing silence",  VideoProcessor.remove_silence))
        if s.get("auto_white_balance"):
            steps.append(("White balance",     VideoProcessor.auto_white_balance))
        if s.get("stabilize"):
            steps.append(("Stabilizing",       VideoProcessor.stabilize))
        if s.get("normalize_audio"):
            steps.append(("Normalizing audio", VideoProcessor.normalize_audio))
        if s.get("reduce_noise"):
            steps.append(("Reducing noise",    VideoProcessor.reduce_noise_video))
        if s.get("face_blur"):
            steps.append(("Blurring faces",    VideoProcessor.face_blur))
        if s.get("add_subtitles"):
            steps.append(("Auto subtitles",    VideoProcessor.add_subtitles))
        if s.get("auto_crop"):
            ratio = s.get("aspect_ratio", "16:9")
            steps.append(("Cropping", lambda i, o, r=ratio: VideoProcessor.auto_crop(i, o, r)))
        if s.get("trim"):
            ss = float(s.get("trim_start", 0))
            ee = float(s.get("trim_end", 0))
            if ee > ss:
                steps.append(("Trimming", lambda i, o, a=ss, b=ee: VideoProcessor.trim(i, o, a, b)))
        if s.get("speed"):
            fac = float(s.get("speed_factor", 1.0))
            steps.append(("Speed", lambda i, o, f=fac: VideoProcessor.speed(i, o, f)))
        if s.get("rotate"):
            d = s.get("rotate_direction", "cw90")
            steps.append(("Rotating", lambda i, o, d=d: VideoProcessor.rotate(i, o, d)))
        if s.get("resize"):
            res = s.get("resize_resolution", "1080p")
            steps.append(("Resizing", lambda i, o, r=res: VideoProcessor.resize(i, o, r)))
        if s.get("mute_audio"):
            steps.append(("Muting audio", VideoProcessor.mute_audio))
        if s.get("adjust_volume"):
            db = float(s.get("volume_db", 0.0))
            steps.append(("Volume adjust", lambda i, o, d=db: VideoProcessor.adjust_volume(i, o, d)))
        if s.get("audio_fade"):
            fi = float(s.get("fade_in_sec", 0.0))
            fo = float(s.get("fade_out_sec", 0.0))
            steps.append(("Audio fade", lambda i, o, a=fi, b=fo: VideoProcessor.audio_fade(i, o, a, b)))
        if s.get("extract_audio"):
            steps.append(("Extracting audio", VideoProcessor.extract_audio))
        if s.get("color_filter"):
            cp  = s.get("color_preset", "none")
            br  = float(s.get("color_brightness", 0.0))
            ct  = float(s.get("color_contrast", 1.0))
            sat = float(s.get("color_saturation", 1.0))
            steps.append(("Color filter", lambda i, o, p=cp, b=br, c=ct, sa=sat:
                VideoProcessor.color_filter(i, o, p, b, c, sa)))
        if s.get("add_watermark"):
            wmp  = s.get("watermark_path", "")
            wpos = s.get("watermark_position", "bottom-right")
            wop  = float(s.get("watermark_opacity", 0.8))
            wsc  = float(s.get("watermark_scale", 0.15))
            steps.append(("Watermark", lambda i, o, p=wmp, pos=wpos, op=wop, sc=wsc:
                VideoProcessor.add_watermark(i, o, p, pos, op, sc)))
        if s.get("burn_subtitles"):
            srt = s.get("srt_path", "")
            steps.append(("Burn subtitles", lambda i, o, sr=srt:
                VideoProcessor.burn_subtitles_file(i, o, sr)))
        if s.get("export_gif"):
            gfps = int(s.get("gif_fps", 10))
            gw   = int(s.get("gif_width", 480))
            steps.append(("Exporting GIF", lambda i, o, f=gfps, w=gw:
                VideoProcessor.export_gif(i, o, f, w)))

    elif mtype == "image":
        if s.get("remove_background"):
            steps.append(("Removing background", ImageProcessor.remove_background))
        if s.get("auto_white_balance"):
            steps.append(("White balance",        ImageProcessor.auto_white_balance))
        if s.get("auto_retouch"):
            steps.append(("Retouching",           ImageProcessor.auto_retouch))
        if s.get("face_blur"):
            steps.append(("Blurring faces",       ImageProcessor.face_blur))
        if s.get("auto_crop"):
            ratio = s.get("img_aspect_ratio", "1:1")
            steps.append(("Cropping", lambda i, o, r=ratio: ImageProcessor.auto_crop(i, o, r)))
        if s.get("upscale"):
            size_str = s.get("upscale_size", "2")
            if "x" in size_str:
                tw, th = map(int, size_str.split("x"))
                steps.append(("Upscaling", lambda i, o, w=tw, h=th: ImageProcessor.upscale(i, o, target_w=w, target_h=h)))
            else:
                sc = int(size_str) if size_str.isdigit() else 2
                steps.append(("Upscaling", lambda i, o, sc=sc: ImageProcessor.upscale(i, o, scale=sc)))
        if s.get("sharpen"):
            steps.append(("Sharpening",           ImageProcessor.sharpen))
        if s.get("add_text_overlay"):
            txt = s.get("overlay_text", "")
            pos = s.get("overlay_position", "bottom-center")
            sz  = s.get("overlay_size", "medium")
            steps.append(("Adding text overlay",
                lambda i, o, t=txt, p=pos, s=sz: ImageProcessor.add_text_overlay(i, o, text=t, position=p, size=s)))

    elif mtype == "audio":
        if s.get("normalize_audio"):
            steps.append(("Normalizing",    AudioProcessor.normalize))
        if s.get("reduce_noise"):
            steps.append(("Reducing noise", AudioProcessor.reduce_noise))

    # Resume from checkpoint if one exists, otherwise start fresh
    ckpt = job.checkpoint_path
    if ckpt and os.path.exists(ckpt) and job.checkpoint_step > 0:
        current    = ckpt
        start_step = job.checkpoint_step
    else:
        current    = job.upload_path
        start_step = 0
        job.checkpoint_path = ""
        job.checkpoint_step = 0
        job.checkpoint_prog = 0

    room = _room(job.owner_id)
    user_upload_dir = _upload_dir(job.owner_id)
    user_output_dir = _output_dir(job.owner_id)

    def next_tmp(ext: str) -> str:
        t = tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=user_upload_dir)
        t.close()
        return t.name

    def run_step_with_pulse(name: str, fn, src: str, dst: str, pct_start: int, pct_end: int):
        exc_box  = [None]
        done_evt = threading.Event()

        def worker():
            try:
                # Tag this job's FFmpeg processes so Stop/Remove kill only them.
                with _proc_mod.operation(_legacy_op(job.id)):
                    ok = fn(src, dst)
                # Processors return False on failure (e.g. a missing optional
                # dependency). Previously that was ignored and an empty file
                # was reported as "complete" — now the job fails honestly.
                if ok is False or not os.path.exists(dst) or os.path.getsize(dst) == 0:
                    raise RuntimeError(f"{name} failed — this step could not produce output "
                                       f"(an optional component may not be installed).")
            except Exception as e:
                exc_box[0] = e
            finally:
                done_evt.set()

        threading.Thread(target=worker, daemon=True).start()

        pct = pct_start
        ceiling = pct_end - 3
        stopping_notified = False
        while not done_evt.wait(timeout=0.9):
            if _stop_flag.is_set():
                if not stopping_notified:
                    socketio.emit("job_stopping", {"id": job.id}, to=room)
                    stopping_notified = True
                continue
            if pct < ceiling:
                gap  = ceiling - pct
                step = max(1, gap // 8)
                pct  = min(pct + step, ceiling)
                _emit_progress(job, pct, name + "…")

        if _stop_flag.is_set():
            raise RuntimeError("Stopped by user")
        if exc_box[0]:
            raise exc_box[0]

    current_step_out = None   # output file of the step currently in progress

    try:
        if not steps:
            _emit_progress(job, 50, "Copying…")
            ext = Path(job.filename).suffix
            out = next_tmp(ext)
            current_step_out = out
            shutil.copy2(current, out)
            current = out
            current_step_out = None
        else:
            n = len(steps)
            for i in range(start_step, n):
                name, fn = steps[i]
                if _stop_flag.is_set():
                    raise RuntimeError("Stopped by user")

                pct_start = int(5 + i / n * 88)
                pct_end   = int(5 + (i + 1) / n * 88)
                # On the first step of a resume, continue from the last visual
                # progress rather than jumping back to pct_start.
                if i == start_step and start_step > 0:
                    eff_start = max(pct_start, min(job.progress, pct_end - 4))
                else:
                    eff_start = pct_start
                _emit_progress(job, eff_start, name + "…")

                ext = Path(current).suffix
                if "background" in name.lower() and ext.lower() not in (".png", ".webp"):
                    ext = ".png"
                elif name == "Extracting audio":
                    ext = "." + s.get("audio_format", "MP3").lower()
                elif name == "Exporting GIF":
                    ext = ".gif"
                out = next_tmp(ext)
                current_step_out = out

                run_step_with_pulse(name, fn, current, out, eff_start, pct_end)

                # Step succeeded — advance checkpoint and clean up the previous file
                old = current
                current = out
                current_step_out = None
                if old != job.upload_path:
                    try: os.unlink(old)
                    except: pass
                job.checkpoint_path = current
                job.checkpoint_step = i + 1
                job.checkpoint_prog = pct_end

        # All steps done — apply user-chosen output format if set
        stem = Path(job.filename).stem
        fmt_map = {
            "video": s.get("video_format", ""),
            "image": s.get("image_format", ""),
            "audio": s.get("audio_format", ""),
        }
        chosen_fmt = fmt_map.get(mtype, "")
        if chosen_fmt:
            ext = "." + chosen_fmt.lower()
            cur_ext = Path(current).suffix.lower()
            # .jpg and .jpeg are the same format — skip conversion
            if cur_ext in (".jpg", ".jpeg") and ext in (".jpg", ".jpeg"):
                cur_ext = ext
            if cur_ext != ext:
                if mtype == "image":
                    # Use Pillow — no FFmpeg needed for image format conversion
                    from PIL import Image as _PILImg
                    converted = str(Path(current).with_suffix(ext))
                    _img = _PILImg.open(current)
                    if ext in (".jpg", ".jpeg", ".webp"):
                        _img = _img.convert("RGB")
                    _img.save(converted)
                else:
                    import subprocess as _sp
                    converted = current + ext
                    _sp.run(
                        [FFMPEG, "-y", "-i", current, converted],
                        stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, check=True
                    )
                if current != job.upload_path:
                    try: os.unlink(current)
                    except: pass
                current = converted
        else:
            ext = Path(current).suffix
        fname = f"{stem}_aikinz{ext}"
        dest  = user_output_dir / fname
        n_dup = 1
        while dest.exists():
            dest = user_output_dir / f"{stem}_aikinz_{n_dup}{ext}"
            n_dup += 1
        shutil.move(current, str(dest))

        job.checkpoint_path = ""
        job.checkpoint_step = 0
        job.checkpoint_prog = 0
        job.output_filename = dest.name
        job.status   = "complete"
        job.progress = 100
        job.message  = "Done"
        socketio.emit("job_status", {
            "id": job.id, "status": "complete", "output": dest.name,
        }, to=room)

    except Exception as e:
        # Clean up only the partial output of the step that failed/was stopped
        if current_step_out:
            try: os.unlink(current_step_out)
            except: pass

        if "Stopped by user" in str(e):
            # Keep checkpoint intact so Process All can resume from here.
            # Do NOT reset job.progress — keep the last visual value so the
            # bar stays where it stopped and resumes smoothly from there.
            job.status  = "pending"
            job.message = "Stopped"
            socketio.emit("job_status", {
                "id": job.id, "status": "stopped", "progress": job.progress,
            }, to=room)
        else:
            # Real error — clear checkpoint so next run starts fresh
            ckpt = job.checkpoint_path
            if ckpt and ckpt != job.upload_path:
                try: os.unlink(ckpt)
                except: pass
            job.checkpoint_path = ""
            job.checkpoint_step = 0
            job.checkpoint_prog = 0
            job.status  = "error"
            job.message = str(e)
            socketio.emit("job_status", {"id": job.id, "status": "error", "msg": str(e)}, to=room)


def _run_queue(settings: dict, owner_id: int):
    """Process only this owner's pending jobs, with this owner's settings."""
    global _queue_owner
    _stop_flag.clear()
    with _jobs_lock:
        pending = [j for j in _jobs.values()
                   if j.status == "pending" and j.owner_id == owner_id]
        for j in pending:
            j.settings = settings

    try:
        for job in pending:
            if _stop_flag.is_set():
                break
            job.status = "running"
            socketio.emit("job_status", {"id": job.id, "status": "running"}, to=_room(owner_id))
            _process_job(job)
    finally:
        _queue_owner = 0
        _queue_active.set()
        # Only signal "all done" when we ran to completion — not when stopped
        if not _stop_flag.is_set():
            socketio.emit("all_complete", {}, to=_room(owner_id))


# ── Routes ────────────────────────────────────────────────────────

@app.route("/")
@login_required
def index():
    return render_template("index.html")


@app.route("/favicon.ico")
def favicon():
    # Browsers request /favicon.ico when a page declares no icon.
    return redirect("/static/favicon.svg", code=301)


def _save_validated_upload(f, dest_dir: Path, prefix: str, allowed=("image", "video", "audio")):
    """Save an uploaded file, then check its real content. Returns (path, kind)
    or raises MediaValidationError (the partial file is removed)."""
    fname = secure_filename(f.filename or "")
    if not fname:
        raise MediaValidationError("Missing file name.")
    dest = dest_dir / f"{prefix}_{fname}"
    f.save(str(dest))
    try:
        info = validate_file(dest, allowed)
    except MediaValidationError:
        try: os.unlink(dest)
        except OSError: pass
        raise
    return dest, fname, info.media_type


@app.route("/api/upload", methods=["POST"])
def upload():
    owner = current_owner_id()
    files = request.files.getlist("files")
    added, rejected = [], []
    for f in files:
        if not f.filename:
            continue
        jid = uuid.uuid4().hex[:8]
        try:
            dest, fname, mtype = _save_validated_upload(f, _upload_dir(owner), jid)
        except MediaValidationError as exc:
            rejected.append({"filename": secure_filename(f.filename), "error": str(exc)})
            continue
        job = Job(id=jid, filename=fname, upload_path=str(dest), media_type=mtype, owner_id=owner)
        with _jobs_lock:
            _jobs[jid] = job
        added.append({"id": jid, "filename": fname, "type": mtype})
    return jsonify({"jobs": added, "rejected": rejected})


@app.route("/api/jobs")
def get_jobs():
    owner = current_owner_id()
    with _jobs_lock:
        return jsonify([{
            "id": j.id, "filename": j.filename, "type": j.media_type,
            "status": j.status, "progress": j.progress, "message": j.message,
            "output": j.output_filename,
        } for j in _jobs.values() if j.owner_id == owner])


def _resolve_asset_settings(settings: dict, owner: int) -> dict:
    """Replace asset tokens with server paths; browser paths are refused."""
    s = dict(settings)
    for key, kind in (("watermark_path", "image"), ("srt_path", "subtitle")):
        val = s.get(key) or ""
        if val:
            s[key] = asset_tokens.resolve(owner, val, kind)
    return s


@app.route("/api/process", methods=["POST"])
def start_process():
    global _queue_owner
    owner = current_owner_id()
    try:
        settings = _resolve_asset_settings(request.json or {}, owner)
    except PermissionError as exc:
        return jsonify({"status": "error", "error": str(exc)}), 400
    with _jobs_lock:
        if not _queue_active.is_set():
            return jsonify({"status": "busy"})
        _queue_active.clear()
        _queue_owner = owner
    threading.Thread(target=_run_queue, args=(settings, owner), daemon=True).start()
    return jsonify({"status": "started"})


@app.route("/api/stop", methods=["POST"])
def stop_process():
    # Only the user whose queue is running may stop it.
    owner = current_owner_id()
    if not _queue_active.is_set() and _queue_owner == owner:
        _stop_flag.set()
        _stop_jobs_of(owner)   # kill this owner's FFmpeg now — nobody else's
    # The old editor's export/merge (not part of the batch queue) stops too —
    # again only this owner's processes.
    _proc_mod.kill_operation(_legacy_export_op(owner))
    return jsonify({"status": "stopped"})


@app.route("/api/remove-job/<jid>", methods=["DELETE"])
def remove_job(jid):
    with _jobs_lock:
        job = _own_job(jid)
        if job:
            _jobs.pop(jid, None)
    if job:
        if job.status == "running":
            # Stop the queue (it is this owner's — the job is running) and kill
            # only this job's FFmpeg processes.
            if _queue_owner == job.owner_id:
                _stop_flag.set()
            _proc_mod.kill_operation(_legacy_op(job.id))
        try: os.unlink(job.upload_path)
        except: pass
        if job.checkpoint_path and job.checkpoint_path != job.upload_path:
            try: os.unlink(job.checkpoint_path)
            except: pass
    return jsonify({"status": "ok", "was_running": job.status == "running" if job else False})


@app.route("/api/clear-done", methods=["POST"])
def clear_done():
    owner = current_owner_id()
    with _jobs_lock:
        done = [jid for jid, j in _jobs.items()
                if j.status in ("complete", "error") and j.owner_id == owner]
        for jid in done:
            try: os.unlink(_jobs[jid].upload_path)
            except: pass
            del _jobs[jid]
    return jsonify({"cleared": len(done)})


@app.route("/api/presets")
def get_presets():
    names = preset_mgr.names()
    return jsonify({"presets": names, "data": {n: preset_mgr.get(n) for n in names}})


@app.route("/api/presets", methods=["POST"])
def save_preset():
    data = request.json or {}
    preset_mgr.save(data["name"], data["settings"])
    return jsonify({"status": "ok"})


@app.route("/api/presets/<name>", methods=["DELETE"])
def delete_preset(name):
    if preset_mgr.is_builtin(name):
        return jsonify({"error": "Cannot delete built-in preset"}), 400
    preset_mgr.delete(name)
    return jsonify({"status": "ok"})


def _open_folder_foreground(path: str):
    """Open a folder in Explorer and force it to the foreground.

    Windows Focus Stealing Prevention blocks background processes from taking
    focus. Strategy: open via cmd 'start' (which has shell focus rights), then
    use SetForegroundWindow + BringWindowToTop to raise the Explorer window.
    """
    path = str(path)

    # 'start' via cmd.exe has foreground creation rights unlike Popen/startfile
    subprocess.Popen(
        f'start "" "{path}"',
        shell=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

    # Give Explorer time to create its window, then force raise it
    def _raise():
        time.sleep(0.9)
        user32 = ctypes.windll.user32
        # CabinetWClass is the class name for Explorer folder windows
        hwnd = user32.FindWindowW("CabinetWClass", None)
        if hwnd:
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE  (un-minimise if needed)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)

    threading.Thread(target=_raise, daemon=True).start()


@app.route("/api/open-output", methods=["POST"])
def open_output():
    _open_folder_foreground(str(_output_dir(current_owner_id())))
    return jsonify({"status": "ok"})


@app.route("/api/gen-delete", methods=["POST"])
def gen_delete():
    owner = current_owner_id()
    files = (request.json or {}).get("files", [])
    deleted = []
    for fname in files if isinstance(files, list) else []:
        try:
            path = _gen_file(owner, str(fname))
        except PermissionError:
            continue
        if path.is_file():
            path.unlink()
            deleted.append(fname)
    return jsonify({"deleted": deleted})


@app.route("/api/open-gen", methods=["POST"])
def open_gen():
    _open_folder_foreground(str(_gen_dir(current_owner_id())))
    return jsonify({"status": "ok"})


# File routes serve only from the logged-in user's own folder.
@app.route("/files/output/<filename>")
def serve_output(filename):
    return send_from_directory(str(_output_dir(current_owner_id())), filename, as_attachment=True)


@app.route("/preview/output/<filename>")
def preview_output(filename):
    return send_from_directory(str(_output_dir(current_owner_id())), filename)


@app.route("/files/gen/<filename>")
def serve_gen(filename):
    return send_from_directory(str(_gen_dir(current_owner_id())), filename, as_attachment=True)


@app.route("/preview/gen/<filename>")
def preview_gen(filename):
    return send_from_directory(str(_gen_dir(current_owner_id())), filename)


# ── Generation ────────────────────────────────────────────────────

@app.route("/api/gen-upload", methods=["POST"])
def gen_upload():
    owner = current_owner_id()
    gdir  = _gen_dir(owner)
    files = request.files.getlist("images")
    saved, rejected = [], []
    for f in files:
        if not f.filename:
            continue
        # Never overwrite an earlier upload or result with the same name.
        fname = studio_storage.unique_legacy_name(gdir, f.filename)
        dest  = gdir / fname
        f.save(str(dest))
        try:
            validate_file(dest, ("image",))
        except MediaValidationError as exc:
            try: os.unlink(dest)
            except OSError: pass
            rejected.append({"filename": secure_filename(f.filename), "error": str(exc)})
            continue
        saved.append(fname)
    return jsonify({"files": saved, "rejected": rejected})


@app.route("/api/music-search", methods=["POST"])
def music_search():
    query = (request.json or {}).get("query", "").strip()
    if not query:
        return jsonify({"tracks": []})
    tracks = search_deezer_music(query, limit=6)
    return jsonify({"tracks": tracks})


@app.route("/api/music-analyze", methods=["POST"])
def music_analyze():
    owner = current_owner_id()
    img_names = (request.json or {}).get("images", [])
    image_paths = []
    for n in img_names if isinstance(img_names, list) else []:
        try:
            p = _gen_file(owner, str(n))
        except PermissionError:
            continue
        if p.is_file():
            image_paths.append(str(p))
    if not image_paths:
        return jsonify({"mood": "upbeat positive", "query": "upbeat", "tracks": []})
    result = analyze_image_mood(image_paths)
    tracks = search_deezer_music(result["query"], limit=6)
    return jsonify({**result, "tracks": tracks})


@app.route("/api/xfade-transitions")
def xfade_transitions():
    return jsonify({"transitions": XFADE_TRANSITIONS})


@app.route("/api/sd-status")
def sd_status():
    return jsonify({"status": check_stable_diffusion()})


@app.route("/api/cogvideox-status")
def cogvideox_status():
    return jsonify({"available": check_cogvideox()})


# Generation is cancelled ONLY by an explicit request from the user who started
# it. (Previously any socket disconnect — e.g. another tab closing — cancelled it.)

def _owns_generation() -> bool:
    return _gen_running.is_set() and _gen_owner == current_owner_id()


@app.route("/api/gen-cancel", methods=["POST"])
def gen_cancel():
    if _owns_generation():
        _gen_pause.clear()   # unblock pause loop so cancel is seen immediately
        _gen_cancel.set()
    return jsonify({"status": "cancelled"})


@app.route("/api/gen-pause", methods=["POST"])
def gen_pause():
    if _owns_generation():
        _gen_pause.set()
    return jsonify({"status": "paused"})


@app.route("/api/gen-resume", methods=["POST"])
def gen_resume():
    if _owns_generation():
        _gen_pause.clear()
    return jsonify({"status": "resumed"})


@app.route("/api/generate", methods=["POST"])
def start_generate():
    global _gen_token, _gen_owner
    data  = request.json or {}
    owner = current_owner_id()
    if _gen_running.is_set() and _gen_owner != owner:
        return jsonify({"status": "busy",
                        "error": "Another user's generation is running. Try again when it finishes."}), 409
    gen_dir = _gen_dir(owner)

    _gen_token += 1          # invalidate any previous generation thread
    my_token = _gen_token    # this thread owns this token
    _gen_owner = owner
    _gen_running.set()
    room = _room(owner)

    def in_gen_dir(name) -> str:
        return str(_gen_file(owner, str(name)))

    def unique_out(stem: str, ext: str = ".mp4"):
        p = studio_storage.unique_path(gen_dir, stem, ext)
        return str(p), p.name

    def run():
        try:
            mode = data.get("mode", "dalle3")

            def cb(pct, msg):
                if _gen_token != my_token:
                    return   # stale thread — drop the event
                socketio.emit("gen_progress", {"pct": pct, "msg": msg}, to=room)

            def done(payload):
                if _gen_token != my_token:
                    return   # stale thread — ignore
                socketio.emit("gen_done", payload, to=room)

            if mode == "dalle3":
                paths = generate_dalle3(
                    prompt=data.get("prompt", ""),
                    api_key=data.get("api_key", ""),
                    size=data.get("size", "1024x1024"),
                    quality=data.get("quality", "standard"),
                    count=int(data.get("count", 1)),
                    output_dir=str(gen_dir),
                    progress_cb=cb,
                )
                done({"ok": True, "files": [Path(p).name for p in paths]})

            elif mode == "stable_diffusion":
                _gen_cancel.clear()
                _gen_pause.clear()
                size = data.get("size", "512x512")
                w, h = (int(x) for x in size.split("x"))
                paths = generate_stable_diffusion(
                    prompt=data.get("prompt", ""),
                    negative_prompt=data.get("negative_prompt", ""),
                    steps=int(data.get("steps", 25)),
                    guidance=float(data.get("guidance", 7.5)),
                    count=int(data.get("count", 1)),
                    width=w, height=h,
                    output_dir=str(gen_dir),
                    progress_cb=cb,
                )
                done({"ok": True, "files": [Path(p).name for p in paths]})

            elif mode == "slideshow":
                img_names = data.get("images", [])
                image_paths = []
                for n in img_names:
                    try:
                        p = in_gen_dir(n)
                    except PermissionError:
                        continue
                    if os.path.exists(p):
                        image_paths.append(p)
                if not image_paths:
                    done({"ok": False, "error": "No images uploaded"})
                    return

                _gen_cancel.clear()
                _gen_pause.clear()

                ar = data.get("aspect_ratio", "16:9")
                ar_map = {
                    "16:9": (1920, 1080), "9:16": (1080, 1920),
                    "1:1":  (1080, 1080), "4:3":  (1440, 1080),
                }
                slide_w, slide_h = ar_map.get(ar, (1920, 1080))

                out, out_name = unique_out("slideshow")

                # Music: downloaded here (HTTPS Deezer CDN only, redirects
                # re-checked, size-capped) and passed as a local file.
                music_path = None
                music_url  = (data.get("music_url") or "").strip()
                if music_url:
                    tmp_music = studio_storage.unique_path(_upload_dir(owner), "music", ".mp3")
                    try:
                        cb(2, "Downloading music…")
                        music_path = str(download_music_preview(music_url, tmp_music))
                    except Exception as exc:
                        try: os.unlink(tmp_music)
                        except OSError: pass
                        cb(3, f"Music skipped: {exc}")
                try:
                    ok = create_slideshow(
                        image_paths=image_paths,
                        output_path=out,
                        duration_per_image=float(data.get("duration", 3.0)),
                        transition_duration=float(data.get("transition", 0.5)),
                        transition_type=data.get("transition_type", "fade"),
                        ken_burns_each=bool(data.get("ken_burns_each", False)),
                        width=slide_w, height=slide_h,
                        music_path=music_path,
                        progress_cb=cb,
                        cancel_check=_gen_cancel.is_set,
                        pause_check=_gen_pause.is_set,
                    )
                finally:
                    if music_path:
                        try: os.unlink(music_path)
                        except OSError: pass
                if _gen_cancel.is_set():
                    return
                done({"ok": ok, "files": [out_name] if ok else [],
                      "error": "" if ok else "Slideshow render failed"})

            elif mode == "ken_burns":
                img_names = data.get("images", [])
                if not img_names:
                    done({"ok": False, "error": "No image uploaded"})
                    return

                _gen_cancel.clear()
                _gen_pause.clear()
                motion_prompt = data.get("motion_prompt", "").strip()
                engine        = data.get("engine", "cogvideox")

                try:
                    img_paths = [in_gen_dir(n) for n in img_names]
                except PermissionError:
                    done({"ok": False, "error": "Invalid image reference. Please re-upload the image."})
                    return

                missing = [p for p in img_paths if not os.path.exists(p)]
                if missing:
                    name = Path(missing[0]).name
                    done({"ok": False, "error": f"Image not found: {name}. Please re-upload the image."})
                    return

                if len(img_paths) > 1:
                    cb(3, f"Composing {len(img_paths)} images into one scene…")
                    scene_img = compose_images(img_paths)
                else:
                    scene_img = img_paths[0]

                if engine == "kling":
                    if len(img_paths) > 1:
                        tmp_scene = str(studio_storage.unique_path(_upload_dir(owner), "scene", ".png"))
                        scene_img.save(tmp_scene)
                        scene_img = tmp_scene
                    out, fname = unique_out("kling_video")
                    # Keys come from the request (old-UI behaviour, Phase 4 moves
                    # them to Windows Credential Manager). Never logged or stored.
                    ok = generate_kling(
                        image_path=scene_img,
                        output_path=out,
                        motion_prompt=motion_prompt,
                        access_key_id=data.get("kling_key_id", ""),
                        access_key_secret=data.get("kling_key_secret", ""),
                        progress_cb=cb,
                    )
                elif engine == "cogvideox" and check_cogvideox():
                    out, fname = unique_out("cogvx_video")
                    ok = generate_cogvideox(
                        image_path=scene_img,
                        output_path=out,
                        motion_prompt=motion_prompt,
                        cancel_check=_gen_cancel.is_set,
                        pause_check=_gen_pause.is_set,
                        progress_cb=cb,
                    )
                else:
                    out, fname = unique_out("ken_burns")
                    if len(img_paths) > 1:
                        cb(10, f"Rendering crossfade for {len(img_paths)} images…")
                        ok = create_slideshow(
                            image_paths=img_paths,
                            output_path=out,
                            duration_per_image=3.0,
                            transition_duration=1.0,
                            fps=30,
                            progress_cb=cb,
                            cancel_check=_gen_cancel.is_set,
                            pause_check=_gen_pause.is_set,
                        )
                    else:
                        cb(10, "Rendering Ken Burns…")
                        ok = ken_burns(
                            image_path=img_paths[0],
                            output_path=out,
                            motion_prompt=motion_prompt,
                            cancel_check=_gen_cancel.is_set,
                        )

                if _gen_cancel.is_set():
                    return
                cb(100, "Done")
                done({"ok": ok, "files": [fname] if ok else [],
                      "error": "" if ok else "Video generation failed"})

            else:
                done({"ok": False, "error": f"Unknown mode: {mode}"})

        except Exception as e:
            done({"ok": False, "error": str(e)})
        finally:
            if _gen_token == my_token:
                _gen_running.clear()

    threading.Thread(target=run, daemon=True).start()
    return jsonify({"status": "started"})


# ── Video Editor ─────────────────────────────────────────────────

_ved_clips: Dict[str, dict] = {}   # id → {filename, path, duration, owner_id}


def _own_clip(clip_id: str):
    """The caller's timeline clip, or None (other users' clips are invisible)."""
    c = _ved_clips.get(clip_id)
    return c if c and c.get("owner_id") == current_owner_id() else None


@app.route("/api/veditor-upload", methods=["POST"])
@login_required
def veditor_upload():
    owner  = current_owner_id()
    udir   = _upload_dir(owner)
    room   = _room(owner)
    files  = request.files.getlist("files")
    result, rejected = [], []
    for f in files:
        if not f.filename:
            continue
        jid = uuid.uuid4().hex[:8]
        try:
            dest_p, fname, _kind = _save_validated_upload(f, udir, jid)
        except MediaValidationError as exc:
            rejected.append({"filename": secure_filename(f.filename), "error": str(exc)})
            continue
        dest  = str(dest_p)
        info  = get_media_info(dest)
        dur   = round(info.get("duration", 0), 3)
        _ved_clips[jid] = {"filename": fname, "path": dest, "duration": dur, "owner_id": owner}
        result.append({
            "id":       jid,
            "filename": fname,
            "duration": dur,
            "url":      f"/preview/veditor/{jid}_{fname}",
        })

        # ── Background tasks: start the moment the file is saved ──────
        # 1. Proxy (480p preview)
        proxy_name = f"proxy_{jid}.mp4"
        proxy_path = str(udir / proxy_name)
        proxy_url  = f"/preview/veditor/{proxy_name}"

        def _build_proxy(_dest=dest, _jid=jid, _proxy_path=proxy_path, _proxy_url=proxy_url):
            if VideoProcessor.make_proxy(_dest, _proxy_path):
                socketio.emit("ved_proxy_ready", {"clip_id": _jid, "url": _proxy_url}, to=room)

        threading.Thread(target=_build_proxy, daemon=True).start()
        # CC transcription is now user-triggered per card (no auto-start on upload)

    return jsonify({"clips": result, "rejected": rejected})


@app.route("/preview/veditor/<path:filename>")
@login_required
def preview_veditor(filename):
    return send_from_directory(str(_upload_dir(current_owner_id())), filename)


@app.route("/api/veditor-proxy", methods=["POST"])
@login_required
def veditor_proxy():
    """
    Kick off background proxy generation for a clip.
    Emits 'ved_proxy_ready' via SocketIO when the 480p proxy is done.
    """
    data    = request.get_json() or {}
    clip_id = data.get("clip_id", "")
    stored  = _own_clip(clip_id)
    if not stored:
        return jsonify({"ok": False, "error": "Clip not found"})
    room = _room(stored["owner_id"])

    proxy_name = f"proxy_{secure_filename(clip_id)}.mp4"
    proxy_path = str(_upload_dir(stored["owner_id"]) / proxy_name)
    proxy_url  = f"/preview/veditor/{proxy_name}"

    # If proxy already exists (e.g. second import), return immediately
    if os.path.exists(proxy_path):
        return jsonify({"ok": True, "url": proxy_url, "ready": True})

    def _build():
        ok = VideoProcessor.make_proxy(stored["path"], proxy_path)
        if ok:
            socketio.emit("ved_proxy_ready", {"clip_id": clip_id, "url": proxy_url}, to=room)

    threading.Thread(target=_build, daemon=True).start()
    return jsonify({"ok": True, "url": proxy_url, "ready": False})


@app.route("/api/veditor-cc", methods=["POST"])
@login_required
def veditor_cc():
    """
    Transcribe a clip's audio using OpenAI Whisper (runs locally).
    Emits 'ved_cc_ready'  → {clip_id, segments:[{start,end,text}]}  on success.
    Emits 'ved_cc_error'  → {clip_id, error}                         on failure.
    Emits 'ved_cc_progress' → {clip_id, msg}                         during loading.

    Install Whisper once:  pip install openai-whisper
    """
    data       = request.get_json() or {}
    clip_id    = data.get("clip_id", "")
    model_name = data.get("model", "small")   # tiny|base|small|medium
    language   = data.get("language") or None

    stored = _own_clip(clip_id)
    if not stored:
        return jsonify({"ok": False, "error": "Clip not found on server. Re-import and try again."})
    room = _room(stored["owner_id"])

    def _cc_emit(event, payload):
        socketio.emit(event, payload, to=room)

    if importlib.util.find_spec("whisper") is None:
        return jsonify({
            "ok":    False,
            "error": "OpenAI Whisper is not installed.\n"
                     "Run:  pip install openai-whisper\n"
                     "Then restart the server.",
        })

    def _run_transcription():
        try:
            # If another clip is already being transcribed, show "queued" status
            if _whisper_lock.locked():
                _cc_emit("ved_cc_progress",
                              {"clip_id": clip_id, "pct": 0,
                               "msg": "Queued — waiting for another transcription…"})
            else:
                _cc_emit("ved_cc_progress",
                              {"clip_id": clip_id, "pct": 0,
                               "msg": f"Loading Whisper '{model_name}' model…"})

            # Time-estimated progress loop (runs while waiting AND while transcribing)
            audio_dur = stored.get("duration", 60.0)
            speed = {"tiny": 35, "base": 22, "small": 13, "medium": 6}.get(model_name, 13)
            expected_sec = max(audio_dur / speed, 5)
            progress_done = threading.Event()

            def _progress_loop():
                import time
                start = time.time()
                while not progress_done.is_set():
                    time.sleep(2)
                    if progress_done.is_set():
                        break
                    elapsed = time.time() - start
                    if _whisper_lock.locked():
                        pct = min(92, int(elapsed / expected_sec * 100))
                        _cc_emit("ved_cc_progress",
                                      {"clip_id": clip_id, "pct": pct,
                                       "msg": f"Transcribing… {pct}%"})
                    else:
                        _cc_emit("ved_cc_progress",
                                      {"clip_id": clip_id, "pct": 0,
                                       "msg": "Queued — waiting for another transcription…"})

            threading.Thread(target=_progress_loop, daemon=True).start()

            try:
                segs = VideoProcessor.generate_captions(
                    stored["path"], language=language, model_name=model_name
                )
            finally:
                progress_done.set()

            _cc_emit("ved_cc_progress",
                          {"clip_id": clip_id, "pct": 100, "msg": "Done"})
            _cc_emit("ved_cc_ready", {"clip_id": clip_id, "segments": segs})
        except Exception as exc:
            _cc_emit("ved_cc_error", {"clip_id": clip_id, "error": str(exc)})

    threading.Thread(target=_run_transcription, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/auto-cut", methods=["POST"])
@login_required
def auto_cut():
    data        = request.get_json() or {}
    clip_id     = data.get("clip_id", "")
    noise_db    = float(data.get("noise_db",    -30.0))
    min_silence = float(data.get("min_silence",   0.5))
    padding     = float(data.get("padding",       0.1))

    stored = _own_clip(clip_id)
    if not stored:
        return jsonify({"ok": False,
                        "error": f"Clip not found on server (id={clip_id}). "
                                 "Re-import the video and try again."})

    try:
        segments = VideoProcessor.detect_silence(
            stored["path"],
            noise_db=noise_db,
            min_silence_dur=min_silence,
            padding=padding,
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Detection failed: {exc}"})

    if not segments:
        return jsonify({
            "ok": False,
            "error": (
                f"Every moment of the clip is below the {noise_db} dB threshold "
                f"(the whole video appears silent at that level). "
                "Try lowering the threshold to −40 dB or −50 dB."
            ),
        })

    return jsonify({"ok": True, "segments": segments, "count": len(segments)})


@app.route("/api/video-edit-export", methods=["POST"])
@login_required
def video_edit_export():
    data       = request.json or {}
    owner      = current_owner_id()
    udir       = _upload_dir(owner)
    odir       = _output_dir(owner)
    clips      = data.get("clips", [])
    exp_fmt    = data.get("format",     "mp4")
    exp_res    = data.get("resolution", "original")   # "original" | "1920x1080" etc.
    exp_crf    = int(data.get("crf", 23))
    if not clips:
        return jsonify({"ok": False, "error": "No clips in timeline"})

    # ── Codec + container selection ────────────────────────────────────
    ext = exp_fmt.lower() if exp_fmt in ("mp4","mov","webm","mkv") else "mp4"
    if ext == "webm":
        v_enc = ["libvpx-vp9", "-b:v", "0", "-crf", str(exp_crf * 2)]
        a_enc = ["libopus", "-b:a", "128k"]
    else:
        v_enc = ["libx264", "-preset", "fast", "-crf", str(exp_crf)]
        a_enc = ["aac", "-b:a", "192k"]

    _PRESET_VF = {
        "cinematic": "eq=brightness=-0.03:contrast=1.1:saturation=0.85",
        "vintage":   "eq=brightness=-0.06:contrast=1.05:saturation=0.7,colorbalance=rs=0.05:bs=-0.03",
        "bw":        "hue=s=0,eq=contrast=1.1",
        "warm":      "colorbalance=rs=0.1:gs=0.05:bs=-0.1",
        "cool":      "colorbalance=rs=-0.1:gs=0:bs=0.1",
        "vivid":     "eq=contrast=1.1:saturation=1.4",
        "fade":      "eq=brightness=0.08:contrast=0.85:saturation=0.75",
    }

    temp_files   = []
    clip_effdurs = []   # effective duration of each processed segment (seconds)
    transitions  = []   # transition INTO clip i (index 0 unused)
    # Scratch files go to a private temp folder (not the user's upload folder),
    # and every FFmpeg process is registered under this owner's export
    # operation, so /api/stop can end it without touching anyone else's.
    work = Path(tempfile.mkdtemp(prefix="aikinz_export_"))
    op = _proc_mod.operation(_legacy_export_op(owner))
    op.__enter__()

    def _ff(cmd):
        return _proc_mod._run(cmd, timeout=6 * 3600)

    try:
        for clip in clips:
            cid    = clip.get("id", "")
            stored = _own_clip(cid)
            if not stored or not os.path.exists(stored["path"]):
                return jsonify({"ok": False, "error": f"Clip '{cid}' not found — re-import it"})

            s          = clip.get("settings", {})
            trim_start = float(clip.get("trimStart", 0))
            trim_end   = float(clip.get("trimEnd",   stored["duration"]))
            speed      = float(s.get("speed",       1.0))
            preset     = s.get("colorPreset",        "none")
            brightness = float(s.get("brightness",   0.0))
            contrast   = float(s.get("contrast",     1.0))
            saturation = float(s.get("saturation",   1.0))
            volume     = float(s.get("volume",       1.0))
            muted      = bool(s.get("muted",         False))
            fade_in    = float(s.get("fadeIn",       0.0))
            fade_out   = float(s.get("fadeOut",      0.0))
            reverse    = bool(s.get("reverse",       False))
            freeze_at  = s.get("freezeAt")            # local file time (float) or None
            crop       = s.get("crop", {})             # {x,y,w,h} in percent
            trans      = s.get("transition", {"type":"none","duration":0.5})
            transitions.append(trans)

            seg_dur = trim_end - trim_start

            cmd = [FFMPEG, "-y"]
            # Reverse requires the whole segment to be decoded first
            if not reverse and trim_start > 0:
                cmd += ["-ss", f"{trim_start:.3f}"]
            elif reverse:
                cmd += ["-ss", f"{trim_start:.3f}"]
            cmd += ["-i", stored["path"]]
            if seg_dur > 0 and trim_end < stored["duration"] - 0.05:
                cmd += ["-t", f"{seg_dur:.3f}"]

            vf, af = [], []

            # Reverse playback
            if reverse:
                vf.append("reverse")
                af.append("areverse")

            # Speed change
            if speed != 1.0:
                vf.append(f"setpts={1/speed:.4f}*PTS")
                if speed <= 0.5:
                    af.append(f"atempo=0.5,atempo={speed/0.5:.4f}")
                elif speed >= 4.0:
                    af.append(f"atempo=2.0,atempo={speed/2.0:.4f}")
                else:
                    af.append(f"atempo={speed:.4f}")

            # Color preset / manual EQ
            if preset != "none" and preset in _PRESET_VF:
                vf.append(_PRESET_VF[preset])
            elif any([brightness != 0, abs(contrast-1) > 0.01, abs(saturation-1) > 0.01]):
                vf.append(f"eq=brightness={brightness:.2f}:contrast={contrast:.2f}:saturation={saturation:.2f}")

            # Crop (percentage-based, applied before scale)
            cx = float(crop.get("x", 0)); cy = float(crop.get("y", 0))
            cw = float(crop.get("w", 100)); ch = float(crop.get("h", 100))
            if cx or cy or cw != 100 or ch != 100:
                vf.append(
                    f"crop=iw*{cw/100:.4f}:ih*{ch/100:.4f}:"
                    f"iw*{cx/100:.4f}:ih*{cy/100:.4f}"
                )

            # Resolution scaling
            if exp_res != "original" and "x" in exp_res:
                rw, rh = exp_res.split("x")
                vf.append(
                    f"scale={rw}:{rh}:force_original_aspect_ratio=decrease,"
                    f"pad={rw}:{rh}:(ow-iw)/2:(oh-ih)/2"
                )

            # Volume / mute
            if muted:
                af.append("volume=0")
            elif abs(volume - 1.0) > 0.01:
                af.append(f"volume={volume:.2f}")

            eff_dur = seg_dur / max(speed, 0.01)

            # Audio fades
            if fade_in > 0:
                af.append(f"afade=t=in:st=0:d={fade_in:.1f}")
            if fade_out > 0 and eff_dur > fade_out:
                af.append(f"afade=t=out:st={max(0, eff_dur-fade_out):.2f}:d={fade_out:.1f}")

            # Freeze frame: hold last frame from freeze_at to trim_end
            if freeze_at is not None:
                local_f = float(freeze_at) - trim_start   # relative to segment start
                if 0 < local_f < seg_dur:
                    play_dur  = local_f / max(speed, 0.01)
                    hold_dur  = eff_dur - play_dur
                    vf.append(
                        f"trim=duration={play_dur:.3f},"
                        f"tpad=stop_mode=clone:stop_duration={hold_dur:.3f}"
                    )
                    af.append(f"atrim=duration={play_dur:.3f},apad=whole_dur={eff_dur:.3f}")

            if vf:
                cmd += ["-vf", ",".join(vf)]
            if af:
                cmd += ["-af", ",".join(af)]

            with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False, dir=work) as tf:
                tmp_out = tf.name
            cmd += ["-c:v"] + v_enc + ["-c:a"] + a_enc + [tmp_out]

            r = _ff(cmd)
            if r.returncode != 0:
                return jsonify({"ok": False,
                                "error": f"Failed to process '{stored['filename']}': "
                                         + (r.stderr or "")[-300:]})
            temp_files.append(tmp_out)
            clip_effdurs.append(eff_dur)

        # ── Assemble final output ────────────────────────────────────────
        out_name = f"edited_aikinz.{ext}"
        out_path = odir / out_name
        n = 1
        while out_path.exists():
            out_name = f"edited_aikinz_{n}.{ext}"
            out_path = odir / out_name
            n += 1

        if len(temp_files) == 1:
            shutil.move(temp_files.pop(), str(out_path))
        else:
            has_trans = any(
                t.get("type", "none") not in ("none", "", None)
                for t in transitions[1:]
            )
            if not has_trans:
                # Fast path: lossless concat
                list_file = str(work / "_ved_concat.txt")
                with open(list_file, "w", encoding="utf-8") as fh:
                    for p in temp_files:
                        fh.write(f"file '{p.replace(chr(92), '/')}'\n")
                r2 = _ff(
                    [FFMPEG, "-y", "-f", "concat", "-safe", "0",
                     "-i", list_file, "-c", "copy", str(out_path)]
                )
                try: os.unlink(list_file)
                except: pass
                if r2.returncode != 0:
                    return jsonify({"ok": False, "error": "Concatenation failed"})
            else:
                # Iterative xfade merge
                current_file = temp_files[0]
                current_dur  = clip_effdurs[0]
                extra_temps  = []

                for i in range(1, len(temp_files)):
                    t_type = transitions[i].get("type",     "none")
                    t_dur  = float(transitions[i].get("duration", 0.5))
                    nxt    = temp_files[i]
                    with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False, dir=work) as _tf:
                        merged = _tf.name
                    extra_temps.append(merged)

                    if t_type and t_type not in ("none", ""):
                        offset = max(0.0, current_dur - t_dur)
                        filt   = (
                            f"[0:v][1:v]xfade=transition={t_type}:"
                            f"duration={t_dur:.2f}:offset={offset:.2f}[v];"
                            f"[0:a][1:a]acrossfade=duration={t_dur:.2f}[a]"
                        )
                        rx = _ff(
                            [FFMPEG, "-y", "-i", current_file, "-i", nxt,
                             "-filter_complex", filt,
                             "-map", "[v]", "-map", "[a]",
                             "-c:v"] + v_enc + ["-c:a"] + a_enc + [merged]
                        )
                        current_dur = current_dur + clip_effdurs[i] - t_dur
                        if rx.returncode != 0:
                            # Fallback: plain concat for this pair
                            with tempfile.NamedTemporaryFile(suffix=".txt", delete=False,
                                                             dir=work, mode="w") as _lf:
                                _lf.write(f"file '{current_file.replace(chr(92), '/')}'\n")
                                _lf.write(f"file '{nxt.replace(chr(92), '/')}'\n")
                                lf = _lf.name
                            _ff(
                                [FFMPEG, "-y", "-f", "concat", "-safe", "0",
                                 "-i", lf, "-c", "copy", merged]
                            )
                            try: os.unlink(lf)
                            except: pass
                    else:
                        # No transition — plain concat pair
                        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False,
                                                         dir=work, mode="w") as _lf:
                            _lf.write(f"file '{current_file.replace(chr(92), '/')}'\n")
                            _lf.write(f"file '{nxt.replace(chr(92), '/')}'\n")
                            lf = _lf.name
                        _ff(
                            [FFMPEG, "-y", "-f", "concat", "-safe", "0",
                             "-i", lf, "-c", "copy", merged]
                        )
                        try: os.unlink(lf)
                        except: pass
                        current_dur += clip_effdurs[i]

                    current_file = merged

                shutil.move(current_file, str(out_path))
                temp_files.extend(extra_temps)

        return jsonify({"ok": True, "output": out_name,
                        "download": f"/files/output/{out_name}"})

    finally:
        op.__exit__(None, None, None)
        for f in temp_files:
            try: os.unlink(f)
            except: pass
        shutil.rmtree(work, ignore_errors=True)


@app.route("/api/upload-asset", methods=["POST"])
def upload_asset():
    """Watermark image or subtitle file. Returns an owner-scoped random token
    in the existing `path` field — the server never accepts a raw path back."""
    owner = current_owner_id()
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"error": "No file"}), 400
    try:
        dest, _fname, kind = _save_validated_upload(
            f, _upload_dir(owner), f"asset_{uuid.uuid4().hex[:8]}", ("image", "subtitle"))
    except MediaValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"path": asset_tokens.issue(owner, str(dest), kind)})


@app.route("/api/merge-videos", methods=["POST"])
def merge_videos():
    owner   = current_owner_id()
    odir    = _output_dir(owner)
    job_ids = (request.json or {}).get("job_ids", [])
    with _jobs_lock:
        jobs = [_jobs[jid] for jid in job_ids
                if jid in _jobs and _jobs[jid].owner_id == owner]
    paths = []
    for j in jobs:
        p = str(odir / j.output_filename) if (j.status == "complete" and j.output_filename) else j.upload_path
        if os.path.exists(p):
            paths.append(p)
    if len(paths) < 2:
        return jsonify({"ok": False, "error": "Need at least 2 valid video files"})
    list_file = str(studio_storage.unique_path(_upload_dir(owner), "merge_list", ".txt"))
    with open(list_file, "w", encoding="utf-8") as fh:
        for p in paths:
            fh.write(f"file '{p.replace(chr(92), '/')}'\n")
    out_name = "merged_aikinz.mp4"
    out_path = odir / out_name
    n = 1
    while out_path.exists():
        out_name = f"merged_aikinz_{n}.mp4"
        out_path = odir / out_name
        n += 1
    with _proc_mod.operation(_legacy_export_op(owner)):      # stoppable by this owner only
        r = _proc_mod._run(
            [FFMPEG, "-y", "-f", "concat", "-safe", "0",
             "-i", list_file, "-c", "copy", str(out_path)], timeout=6 * 3600)
    try:
        os.unlink(list_file)
    except Exception:
        pass
    if r.returncode == 0:
        return jsonify({"ok": True, "output": out_name})
    return jsonify({"ok": False, "error": "FFmpeg merge failed"})


if __name__ == "__main__":
    print(f"\n  AI Kinz Editor  ->  http://{studio_config.HOST}:{studio_config.PORT}/"
          f"   (Studio: /studio)\n")
    socketio.run(app, host=studio_config.HOST, port=studio_config.PORT,
                 debug=False, allow_unsafe_werkzeug=True)
