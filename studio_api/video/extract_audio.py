"""
video.extract_audio — a file's sound as a new audio file in the same project
(PHASE3_M6_PLAN.md §5.1; C10). Heavy lane, media output.

  * codec copy (no re-encoding) of the first audio stream for AAC (→ .m4a),
    MP3 (→ .mp3), Opus (→ .opus) and FLAC (→ .flac); anything else is encoded
    to FLAC;
  * the original is only read: its SHA-256 is computed before and after, and
    the job fails (nothing is stored) if it ever differs;
  * the runner validates the output, moves it into the project's generated/
    folder and inserts the media row; on_commit (same transaction) re-checks
    the source and project, names the file after its source, records the
    hashes, and queues the new file's preparation like any upload;
  * one active extraction per source file (queue()).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional

from .. import config, storage
from ..db import transaction
from ..jobs import repository as repo
from ..jobs.runner import JobContext, JobType, register_job_type
from . import probe

TYPE = "video.extract_audio"
COPY = {"aac": ".m4a", "mp3": ".mp3", "opus": ".opus", "flac": ".flac"}


class NoAudio(ValueError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:                       # read-only
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def plan_for(codec: Optional[str]):
    """(ffmpeg codec args, extension, mode) for a source audio codec."""
    c = (codec or "").lower()
    if c in COPY:
        return ["-c:a", "copy"], COPY[c], "copy"
    return ["-c:a", "flac", "-compression_level", "5"], ".flac", "flac"


def _handler(ctx: JobContext) -> Path:
    items = ctx.input_items()
    if len(items) != 1:
        raise RuntimeError("Extracting audio needs exactly one file.")
    _mid, src = items[0]
    ctx.progress(1, "Checking the original")
    before = sha256_file(src)
    facts = probe.describe(src)
    if not facts.get("audio"):
        raise RuntimeError("This file has no sound to extract.")
    codec_args, ext, mode = plan_for(facts["audio"].get("codec"))
    out = ctx.tmp_dir / f"extract{ext}"
    ctx.ffmpeg(["-y", "-nostdin", "-i", str(src), "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1",
                *codec_args, *(["-movflags", "+faststart"] if ext == ".m4a" else []), str(out)],
               duration_s=facts.get("duration_s"), step="Copying the sound" if mode == "copy" else "Encoding FLAC")
    if ctx.cancelled():
        return out
    after = sha256_file(src)
    if after != before:
        raise RuntimeError("The original file changed while its sound was extracted; nothing was stored.")
    ctx.log(f"extract mode={mode} codec={facts['audio'].get('codec')} original sha256 before={before} after={after}")
    ctx.progress(95, "Checking the new file")
    return out


def _stem(ctx: JobContext) -> str:
    r = ctx.worker.conn.execute(
        "SELECT m.original_filename FROM job_inputs i JOIN media_assets m ON m.id=i.media_id"
        " AND m.owner_user_id=i.owner_user_id WHERE i.job_id=? ORDER BY i.position LIMIT 1", (ctx.job_id,)).fetchone()
    name = Path((r and r["original_filename"]) or "audio").stem
    return f"{name}_audio"


def _on_commit(conn, job_row, media_id: str) -> None:
    """Same transaction as the new media row (also used by restart recovery)."""
    owner, pid = job_row["owner_user_id"], job_row["project_id"]
    src = conn.execute("SELECT m.id, m.original_filename, m.project_id, m.deleted_at, m.purged_at"
                       " FROM job_inputs i JOIN media_assets m ON m.id=i.media_id AND m.owner_user_id=i.owner_user_id"
                       " WHERE i.job_id=? ORDER BY i.position LIMIT 1", (job_row["id"],)).fetchone()
    project = conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                           (pid, owner)).fetchone()
    if not src or src["purged_at"] is not None or not project or src["project_id"] != pid:
        new = conn.execute("SELECT storage_relpath FROM media_assets WHERE id=?", (media_id,)).fetchone()
        if new:
            try:
                storage.resolve_media(new["storage_relpath"], owner, pid).unlink(missing_ok=True)
            except (PermissionError, ValueError, OSError):
                pass
        raise RuntimeError("The file or its project was deleted while its sound was extracted.")
    ext = Path(conn.execute("SELECT storage_relpath FROM media_assets WHERE id=?", (media_id,)).fetchone()[0]).suffix
    display = f"{Path(src['original_filename'] or 'audio').stem} (audio){ext}"
    conn.execute("UPDATE media_assets SET original_filename=? WHERE id=? AND owner_user_id=?", (display, media_id, owner))
    if config.auto_prepare():
        from . import prepare
        try:
            repo.create_job_in_tx(conn, owner, prepare.TYPE, {"media_id": media_id}, [media_id], pid)
        except (repo.QueueFull, repo.InputUnavailable):
            pass                                          # "Prepare for editing" is offered instead


def _max_runtime(ctx) -> int:
    r = ctx.worker.conn.execute(
        "SELECT MAX(m.duration_s) FROM job_inputs i JOIN media_assets m ON m.id=i.media_id"
        " AND m.owner_user_id=i.owner_user_id WHERE i.job_id=?", (ctx.job_id,)).fetchone()
    return 600 + int(r[0] or 0)


JOB = JobType(name=TYPE, handler=_handler, output_media_type="audio", output_role="generated",
              storage_kind="generated", on_commit=_on_commit, link_parent=True, name_stem=_stem,
              lane="heavy", max_runtime_s=_max_runtime)


def register() -> None:
    register_job_type(JOB)


def active_job(conn, owner: int, media_id: str):
    return conn.execute(
        f"SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        f" WHERE j.owner_user_id=? AND j.type=? AND i.media_id=?"
        f" AND j.status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)})"
        f" ORDER BY j.created_at DESC LIMIT 1", (owner, TYPE, media_id)).fetchone()


def has_audio(media_row) -> bool:
    try:
        d = json.loads(media_row["probe_json"] or "{}")
    except ValueError:
        return False
    return bool(d.get("audio"))


def queue(conn, owner: int, media_row) -> str:
    """One active extraction per source (checked and created in one write
    transaction). Raises NoAudio, QueueFull or InputUnavailable."""
    if media_row["media_type"] not in ("video", "audio") or not has_audio(media_row):
        raise NoAudio("This file has no sound to extract.")
    with transaction(conn):
        existing = active_job(conn, owner, media_row["id"])
        if existing:
            return existing["id"]
        return repo.create_job_in_tx(conn, owner, TYPE, {"media_id": media_row["id"]}, [media_row["id"]],
                                     media_row["project_id"])


def job_status(conn, owner: int, job_id: str) -> Optional[dict]:
    j = conn.execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?", (job_id, owner)).fetchone()
    if not j:
        return None
    return {"id": j["id"], "status": j["status"], "progress": j["progress"], "step": j["current_step"],
            "error": j["error_summary"], "output_media_id": j["output_media_id"]}
