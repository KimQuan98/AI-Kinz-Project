"""
video.prepare — the derivatives the editor needs for one video or audio file:

  proxy      540p H.264 MP4 (no upscaling, even sides, 8-bit 4:2:0, a keyframe
             every 0.5 s, faststart) for smooth playback and scrubbing
  filmstrip  one JPEG sprite of 90 px-high frames, one every `interval_s`
  waveform   JSON peaks, 100 per second, 0–255

All three come from ONE decode of the original (FFmpeg with three outputs),
which matters for long, large sources. `vfrdet` runs in the same pass and
measures variable frame rate; the result is stored with the proxy.

Derivatives are caches: they live in <project>/derived/, are never user
media, and are only ever used for editing and preview. Renders use originals.
The runner validates each file, moves them in and writes the rows in one
transaction; a failed or cancelled job leaves nothing (its tmp dir is removed).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from ..jobs import repository as repo
from ..jobs.runner import JobType, register_job_type
from . import probe

TYPE = "video.prepare"
PROXY_MAX = (960, 540)
FILMSTRIP_H = 90
FILMSTRIP_MAX_FRAMES = 200
FILMSTRIP_COLS = 10
WAVEFORM_RATE = 100            # peaks per second
PCM_RATE = 8000                # mono samples per second decoded for the peaks
VFR_THRESHOLD = 0.02           # share of frames with a changed duration


def filmstrip_interval(duration_s: float) -> int:
    """Whole seconds between filmstrip frames: 1 s for short clips, coarser so
    a clip never has more than FILMSTRIP_MAX_FRAMES frames."""
    return max(1, math.ceil(duration_s / FILMSTRIP_MAX_FRAMES))


def _sprite(frames: list, out: Path) -> dict:
    from PIL import Image
    first = Image.open(frames[0])
    tw, th = first.size
    first.close()
    cols = min(FILMSTRIP_COLS, len(frames))
    rows = math.ceil(len(frames) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * th), (0, 0, 0))
    for i, f in enumerate(frames):
        with Image.open(f) as im:
            sheet.paste(im.convert("RGB").resize((tw, th)), ((i % cols) * tw, (i // cols) * th))
    sheet.save(out, "JPEG", quality=80)
    return {"tile_w": tw, "tile_h": th, "cols": cols, "count": len(frames)}


def _waveform(pcm: Path, out: Path, duration_s: float) -> dict:
    import numpy as np
    data = np.fromfile(pcm, dtype="<i2")
    per = PCM_RATE // WAVEFORM_RATE
    n = max(1, math.ceil(len(data) / per))
    if len(data) < n * per:
        data = np.concatenate([data, np.zeros(n * per - len(data), dtype=data.dtype)])
    peaks = np.abs(data.astype(np.int32)).reshape(n, per).max(axis=1)
    q = np.minimum(255, np.round(peaks / 32768.0 * 255)).astype(int).tolist()
    out.write_text(json.dumps({"version": 1, "rate": WAVEFORM_RATE, "duration_s": duration_s, "peaks": q},
                              separators=(",", ":")), encoding="utf-8")
    return {"rate": WAVEFORM_RATE, "count": len(q)}


def _handler(ctx):
    items = ctx.input_items()
    if len(items) != 1:
        raise RuntimeError("Preparing needs exactly one file.")
    _mid, src = items[0]
    facts = probe.describe(src)
    dur = facts["duration_s"] or 0
    if dur <= 0:
        raise RuntimeError("Could not read the file's duration.")
    v, a = facts["video"], facts["audio"]
    if not v and not a:
        raise RuntimeError("The file has no video or audio.")

    tmp = ctx.tmp_dir
    frames_dir = tmp / "frames"
    frames_dir.mkdir(exist_ok=True)
    proxy, pcm = tmp / "proxy.mp4", tmp / "audio.pcm"
    interval = filmstrip_interval(dur)
    n = str(ctx.threads)
    from processors import PROXY_KEYFRAMES, proxy_scale_filter

    args = [*ctx.thread_args(), "-i", str(src)]
    if v:
        graph = (f"[0:v]vfrdet,split=2[pv][fv];[pv]{proxy_scale_filter(*PROXY_MAX)}[p];"
                 f"[fv]fps=1/{interval},scale=-2:{FILMSTRIP_H},format=yuvj420p[f]")
        args += ["-filter_complex", graph,
                 "-map", "[p]", *(["-map", "0:a:0"] if a else []),
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-threads", n,
                 "-force_key_frames", PROXY_KEYFRAMES,
                 *(["-c:a", "aac", "-b:a", "128k", "-ac", "2"] if a else []),
                 "-movflags", "+faststart", str(proxy),
                 "-map", "[f]", "-q:v", "4", str(frames_dir / "f_%05d.jpg")]
    if a:
        args += ["-map", "0:a:0", "-ac", "1", "-ar", str(PCM_RATE), "-f", "s16le", str(pcm)]
    log = ctx.ffmpeg(args, duration_s=dur, step="Making the preview copy") or []

    produced = {}
    if v:
        vfr = probe.parse_vfrdet(log)
        out = probe.describe(proxy)
        pv = out["video"] or {}
        fps = v.get("fps") or 30
        if out["duration_s"] is None or abs(out["duration_s"] - dur) > max(1.0 / fps, 0.05) + 0.03:
            raise RuntimeError(f"The preview copy is {out['duration_s']} s long, but the file is {dur} s.")
        produced["proxy"] = (proxy, {"width": pv.get("width"), "height": pv.get("height"),
                                     "keyframe_s": 0.5, "vfr_ratio": vfr,
                                     "vfr": bool(vfr is not None and vfr > VFR_THRESHOLD),
                                     "duration_s": out["duration_s"]})
        frames = sorted(frames_dir.glob("f_*.jpg"))
        if frames:
            ctx.progress(97, "Making thumbnails")
            sprite = tmp / "filmstrip.jpg"
            produced["filmstrip"] = (sprite, {**_sprite(frames, sprite), "interval_s": interval})
    if a:
        ctx.progress(98, "Making the waveform")
        wave = tmp / "waveform.json"
        produced["waveform"] = (wave, _waveform(pcm, wave, dur))
    return produced


def _max_runtime(ctx) -> int:
    """15 min plus twice the file's length (a 16-minute source gets 47 min)."""
    r = ctx.worker.conn.execute(
        "SELECT MAX(m.duration_s) FROM job_inputs i JOIN media_assets m ON m.id=i.media_id"
        " AND m.owner_user_id=i.owner_user_id WHERE i.job_id=?", (ctx.job_id,)).fetchone()
    return 900 + int(2 * (r[0] or 0))


JOB = JobType(name=TYPE, handler=_handler, output_media_type=None, lane="light",
              derivatives=True, max_runtime_s=_max_runtime)


def register() -> None:
    register_job_type(JOB)


# ── queue / status (used by the API and by uploads) ────────────────────────

def active_job(conn, owner: int, media_id: str):
    return conn.execute(
        f"SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        f" WHERE j.owner_user_id=? AND j.type=? AND i.media_id=?"
        f" AND j.status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)})"
        f" ORDER BY j.created_at DESC LIMIT 1", (owner, TYPE, media_id)).fetchone()


def queue(conn, owner: int, media_row) -> str:
    """Queue a prepare job for a video/audio item unless one is already
    waiting or running. Returns the job id. May raise QueueFull or
    InputUnavailable (both mapped to HTTP errors by the app)."""
    if media_row["media_type"] not in ("video", "audio"):
        raise ValueError("Only video and audio files are prepared.")
    # Check and create in ONE write transaction, so two simultaneous requests
    # (upload + "Prepare", two tabs) can never queue two jobs for one file.
    from ..db import transaction
    with transaction(conn):
        existing = active_job(conn, owner, media_row["id"])
        if existing:
            return existing["id"]
        return repo.create_job_in_tx(conn, owner, TYPE, {"media_id": media_row["id"]}, [media_row["id"]],
                                     media_row["project_id"])


def status(conn, owner: int, media_row) -> dict:
    """What the editor needs to know: derivative files and the prepare job."""
    rows = conn.execute("SELECT id, kind, params_json, size_bytes, created_at FROM media_derivatives"
                        " WHERE media_id=? AND owner_user_id=?", (media_row["id"], owner)).fetchall()
    derivs = {r["kind"]: {"url": f"/api/v2/media/{media_row['id']}/derivatives/{r['kind']}?v={r['id'][:12]}",
                          "size_bytes": r["size_bytes"], "created_at": r["created_at"],
                          **json.loads(r["params_json"] or "{}")} for r in rows}
    job = active_job(conn, owner, media_row["id"]) or conn.execute(
        "SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        " WHERE j.owner_user_id=? AND j.type=? AND i.media_id=? ORDER BY j.created_at DESC LIMIT 1",
        (owner, TYPE, media_row["id"])).fetchone()
    needed = {"video": "proxy", "audio": "waveform"}.get(media_row["media_type"])
    if needed and needed in derivs and not (job and job["status"] in ("queued", *repo.ACTIVE)):
        state = "ready"
    elif job and job["status"] in ("queued", *repo.ACTIVE):
        state = "preparing"
    elif job and job["status"] in ("failed", "interrupted", "cancelled"):
        state = job["status"]
    else:
        state = "ready" if needed in derivs else "none"
    return {"state": state, "derivatives": derivs,
            "job": ({"id": job["id"], "status": job["status"], "progress": job["progress"],
                     "step": job["current_step"],
                     "error": job["error_summary"]} if job else None)}


def sweep_orphan_derivatives(conn) -> int:
    """Start-up (before the worker runs): delete files in any project's
    derived/ folder that no media_derivatives row refers to — left by a crash
    between moving a file in and committing its row, by a purge that met a
    locked file, or by a replaced derivative whose old file was locked.
    Only derived/ folders are touched; originals, versions and exports never."""
    from .. import storage
    known = {r[0] for r in conn.execute("SELECT storage_relpath FROM media_derivatives")}
    root = storage.media_root()
    if not root.exists():
        return 0
    n = 0
    for derived in root.glob("*/*/derived"):
        if not derived.is_dir():
            continue
        for f in derived.iterdir():
            if not f.is_file():
                continue
            try:
                rel = storage.relpath_for(f)
                storage.ensure_within(f, derived)
            except (ValueError, PermissionError):
                continue
            if rel not in known:
                try:
                    f.unlink()
                    n += 1
                except OSError:
                    pass
    return n
