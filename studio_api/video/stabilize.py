"""
video.stabilize — a stabilised copy of a video as a new *version* of it
(PHASE3_PLAN.md §2.5, §5.1; M6 decision Q5: M7). Heavy lane, media output.

  * vidstab's two passes (vidstabdetect → vidstabtransform), the same
    settings as processors.VideoProcessor.stabilize, run through the job's
    own FFmpeg runner (real progress, cancel stops only this job);
  * its transform file is written in the job's tmp folder, never the system
    temp folder;
  * vidstab's availability is checked first: when it is missing the job
    fails with that reason (the legacy function copies the input and reports
    success; the Studio never does);
  * the original is only read; the output keeps the original's sound
    (copied when MP4 can hold it, AAC otherwise) and its length;
  * on_commit writes the `versions` row (source = the original) in the same
    transaction as the new media row, and queues its preparation.
The user then swaps a clip's file for the version (both linked clips).
"""
from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path
from typing import Optional

from .. import config, storage
from ..db import transaction, utcnow
from ..jobs import repository as repo
from ..jobs.runner import JobContext, JobType, register_job_type
from . import probe

TYPE = "video.stabilize"
SHAKINESS, ACCURACY, SMOOTHING = 6, 15, 20          # processors.VideoProcessor.stabilize
MP4_AUDIO = ("aac", "mp3", "alac", "opus", "flac", "ac3", "eac3")

_available: Optional[bool] = None


class Unavailable(RuntimeError):
    pass


def vidstab_available() -> bool:
    global _available
    if _available is None:
        from processors import FFMPEG
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30)
            _available = " vidstabdetect " in r.stdout and " vidstabtransform " in r.stdout
        except (OSError, subprocess.TimeoutExpired):
            _available = False
    return _available


def _handler(ctx: JobContext) -> Path:
    items = ctx.input_items()
    if len(items) != 1:
        raise RuntimeError("Stabilising needs exactly one video.")
    if not vidstab_available():
        raise RuntimeError("Stabilisation is unavailable: this FFmpeg build has no vidstab filters.")
    _mid, src = items[0]
    facts = probe.describe(src)
    if not facts.get("video"):
        raise RuntimeError("This file has no picture to stabilise.")
    dur = facts.get("duration_s")
    trf = ctx.tmp_dir / "motion.trf"
    from processors import _ffmpeg_filter_path
    ctx.ffmpeg([*ctx.thread_args(), "-i", str(src), "-map", "0:v:0",
                "-vf", f"vidstabdetect=shakiness={SHAKINESS}:accuracy={ACCURACY}:result={_ffmpeg_filter_path(str(trf))}",
                "-f", "null", "-"], duration_s=dur, step="Measuring the shake", progress_span=(1, 45))
    if ctx.cancelled():
        return trf
    out = ctx.tmp_dir / "stabilised.mp4"
    a = facts.get("audio")
    audio = []
    if a:
        audio = ["-map", "0:a:0", "-c:a", "copy" if (a.get("codec") or "") in MP4_AUDIO else "aac"]
        if audio[-1] == "aac":
            audio += ["-b:a", "192k"]
    ctx.ffmpeg([*ctx.thread_args(), "-i", str(src), "-map", "0:v:0", *audio,
                "-vf", f"vidstabtransform=input={_ffmpeg_filter_path(str(trf))}:smoothing={SMOOTHING}:crop=black",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-map_metadata", "-1", "-movflags", "+faststart", str(out)],
               duration_s=dur, step="Stabilising", progress_span=(45, 97))
    return out


def _stem(ctx: JobContext) -> str:
    r = ctx.worker.conn.execute(
        "SELECT m.original_filename FROM job_inputs i JOIN media_assets m ON m.id=i.media_id"
        " AND m.owner_user_id=i.owner_user_id WHERE i.job_id=? ORDER BY i.position LIMIT 1", (ctx.job_id,)).fetchone()
    return f"{Path((r and r['original_filename']) or 'video').stem}_stabilised"


def _on_commit(conn, job_row, media_id: str) -> None:
    owner, pid = job_row["owner_user_id"], job_row["project_id"]
    src = conn.execute("SELECT m.id, m.original_filename, m.project_id, m.purged_at FROM job_inputs i JOIN media_assets m"
                       " ON m.id=i.media_id AND m.owner_user_id=i.owner_user_id WHERE i.job_id=?"
                       " ORDER BY i.position LIMIT 1", (job_row["id"],)).fetchone()
    project = conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                           (pid, owner)).fetchone()
    if not src or src["purged_at"] is not None or not project or src["project_id"] != pid:
        new = conn.execute("SELECT storage_relpath FROM media_assets WHERE id=?", (media_id,)).fetchone()
        if new:
            try:
                storage.resolve_media(new["storage_relpath"], owner, pid).unlink(missing_ok=True)
            except (PermissionError, ValueError, OSError):
                pass
        raise RuntimeError("The file or its project was deleted while it was stabilised.")
    conn.execute("UPDATE media_assets SET original_filename=? WHERE id=? AND owner_user_id=?",
                 (f"{Path(src['original_filename'] or 'video').stem} (stabilised).mp4", media_id, owner))
    conn.execute("INSERT INTO versions(id, owner_user_id, project_id, source_media_id, parent_version_id,"
                 " output_media_id, label, plan_json, created_by_job_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (uuid.uuid4().hex, owner, pid, src["id"], None, media_id, "Stabilised",
                  json.dumps({"op": "stabilize", "shakiness": SHAKINESS, "accuracy": ACCURACY,
                              "smoothing": SMOOTHING, "crop": "black"}), job_row["id"], utcnow()))
    if config.auto_prepare():
        from . import prepare
        try:
            repo.create_job_in_tx(conn, owner, prepare.TYPE, {"media_id": media_id}, [media_id], pid)
        except (repo.QueueFull, repo.InputUnavailable):
            pass


def _max_runtime(ctx) -> int:
    r = ctx.worker.conn.execute(
        "SELECT MAX(m.duration_s) FROM job_inputs i JOIN media_assets m ON m.id=i.media_id"
        " AND m.owner_user_id=i.owner_user_id WHERE i.job_id=?", (ctx.job_id,)).fetchone()
    return 1800 + 6 * int(r[0] or 0)


JOB = JobType(name=TYPE, handler=_handler, output_media_type="video", output_role="version",
              storage_kind="versions", on_commit=_on_commit, link_parent=True, name_stem=_stem,
              lane="heavy", max_runtime_s=_max_runtime)


def register() -> None:
    register_job_type(JOB)


def active_job(conn, owner: int, media_id: str):
    return conn.execute(
        f"SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        f" WHERE j.owner_user_id=? AND j.type=? AND i.media_id=?"
        f" AND j.status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)})"
        f" ORDER BY j.created_at DESC LIMIT 1", (owner, TYPE, media_id)).fetchone()


def queue(conn, owner: int, media_row) -> str:
    """One active stabilisation per source. Raises Unavailable, QueueFull or InputUnavailable."""
    if media_row["media_type"] != "video":
        raise Unavailable("Only a video can be stabilised.")
    if not vidstab_available():
        raise Unavailable("Stabilisation is unavailable: this FFmpeg build has no vidstab filters.")
    with transaction(conn):
        existing = active_job(conn, owner, media_row["id"])
        if existing:
            return existing["id"]
        return repo.create_job_in_tx(conn, owner, TYPE, {"media_id": media_row["id"]}, [media_row["id"]],
                                     media_row["project_id"])


def versions_of(conn, owner: int, media_id: str) -> list:
    """Stabilised versions of a file (newest first) that are still in the project."""
    rows = conn.execute(
        "SELECT v.id, v.output_media_id, v.created_at, m.original_filename FROM versions v JOIN media_assets m"
        " ON m.id=v.output_media_id AND m.owner_user_id=v.owner_user_id WHERE v.owner_user_id=?"
        " AND v.source_media_id=? AND v.label='Stabilised' AND m.deleted_at IS NULL ORDER BY v.created_at DESC",
        (owner, media_id)).fetchall()
    return [{"version_id": r["id"], "media_id": r["output_media_id"], "filename": r["original_filename"],
             "created_at": r["created_at"]} for r in rows]
