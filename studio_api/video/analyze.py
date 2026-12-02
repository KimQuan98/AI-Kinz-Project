"""
video.analyze — the analysis job (plan §6, §2.5): a light-lane, data-only job.

  * input: one video or audio item of the job's owner (create_job_in_tx checks
    ownership, project and that it is live)
  * picture measurements run on the item's preview copy when it exists (the
    original otherwise); sound measurements on the original
  * the result is stored in `video_analyses` (one row per media item and
    analyser version) in the same transaction that completes the job, after
    re-checking under the write lock that the job was not cancelled and the
    file was not permanently deleted
  * results are a cache: a new ANALYZER_VERSION simply analyses again
  * clear() removes a file's cached results and cancels its analysis (M5 UX)
"""
from __future__ import annotations

import json
import uuid
from typing import Optional

from ..db import transaction, utcnow
from ..jobs import repository as repo
from ..jobs.runner import JobType, register_job_type
from . import analysis, probe

TYPE = "video.analyze"


def _proxy_for(ctx, media_id: str):
    """(path, vfr_ratio) of the item's preview copy, owner- and project-checked."""
    from .. import storage
    r = ctx.worker.conn.execute(
        "SELECT d.storage_relpath, d.params_json, m.project_id FROM media_derivatives d"
        " JOIN media_assets m ON m.id=d.media_id AND m.owner_user_id=d.owner_user_id"
        " WHERE d.media_id=? AND d.owner_user_id=? AND d.kind='proxy'", (media_id, ctx.owner_id)).fetchone()
    if not r:
        return None, None
    try:
        p = storage.resolve_media(r["storage_relpath"], ctx.owner_id, r["project_id"])
    except (PermissionError, ValueError):
        return None, None
    if not p.is_file():
        return None, None
    return p, json.loads(r["params_json"] or "{}").get("vfr_ratio")


def _handler(ctx):
    items = ctx.input_items()
    if len(items) != 1:
        raise RuntimeError("Analysis needs exactly one file.")
    mid, src = items[0]
    facts = probe.describe(src)
    if not facts["duration_s"]:
        raise RuntimeError("Could not read the file's duration.")
    if not facts["video"] and not facts["audio"]:
        raise RuntimeError("The file has no video or audio.")
    proxy, vfr = _proxy_for(ctx, mid) if facts["video"] else (None, None)
    result = analysis.analyze(ctx, src, proxy, facts, vfr)
    result["media_id"] = mid
    return result


def _on_commit(conn, job_row, result: dict) -> dict:
    owner = job_row["owner_user_id"]
    mid = result["media_id"]
    if not conn.execute("SELECT 1 FROM media_assets WHERE id=? AND owner_user_id=? AND purged_at IS NULL",
                        (mid, owner)).fetchone():
        raise RuntimeError("The file was deleted while it was being analysed.")
    conn.execute("DELETE FROM video_analyses WHERE media_id=? AND owner_user_id=? AND analyzer_version=?",
                 (mid, owner, analysis.ANALYZER_VERSION))
    conn.execute("INSERT INTO video_analyses(id, owner_user_id, media_id, analyzer_version, result_json, created_at)"
                 " VALUES (?,?,?,?,?,?)",
                 (uuid.uuid4().hex, owner, mid, analysis.ANALYZER_VERSION, json.dumps(result), utcnow()))
    return {"media_id": mid, "analyzer_version": analysis.ANALYZER_VERSION, **result["summary"]}


def _max_runtime(ctx) -> int:
    """15 min plus twice the file's length, as for preparing."""
    r = ctx.worker.conn.execute(
        "SELECT MAX(m.duration_s) FROM job_inputs i JOIN media_assets m ON m.id=i.media_id"
        " AND m.owner_user_id=i.owner_user_id WHERE i.job_id=?", (ctx.job_id,)).fetchone()
    return 900 + int(2 * (r[0] or 0))


JOB = JobType(name=TYPE, handler=_handler, output_media_type=None, lane="light",
              on_commit=_on_commit, max_runtime_s=_max_runtime)


def register() -> None:
    register_job_type(JOB)


# ── API helpers ────────────────────────────────────────────────────────────

def active_job(conn, owner: int, media_id: str):
    return conn.execute(
        f"SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        f" WHERE j.owner_user_id=? AND j.type=? AND i.media_id=?"
        f" AND j.status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)})"
        f" ORDER BY j.created_at DESC LIMIT 1", (owner, TYPE, media_id)).fetchone()


def cached(conn, owner: int, media_id: str) -> Optional[dict]:
    r = conn.execute("SELECT result_json, created_at FROM video_analyses WHERE media_id=? AND owner_user_id=?"
                     " AND analyzer_version=?", (media_id, owner, analysis.ANALYZER_VERSION)).fetchone()
    if not r:
        return None
    out = json.loads(r["result_json"])
    out["analysed_at"] = r["created_at"]
    return out


def queue(conn, owner: int, media_row) -> str:
    """Queue an analysis unless one is waiting or running for this file
    (checked and created in one write transaction). May raise QueueFull or
    InputUnavailable."""
    if media_row["media_type"] not in ("video", "audio"):
        raise ValueError("Only video and audio files can be analysed here.")
    with transaction(conn):
        existing = active_job(conn, owner, media_row["id"])
        if existing:
            return existing["id"]
        return repo.create_job_in_tx(conn, owner, TYPE, {"media_id": media_row["id"]}, [media_row["id"]],
                                     media_row["project_id"])


def job_status(conn, owner: int, media_id: str) -> Optional[dict]:
    j = active_job(conn, owner, media_id) or conn.execute(
        "SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        " WHERE j.owner_user_id=? AND j.type=? AND i.media_id=? ORDER BY j.created_at DESC LIMIT 1",
        (owner, TYPE, media_id)).fetchone()
    if not j:
        return None
    return {"id": j["id"], "status": j["status"], "progress": j["progress"], "step": j["current_step"],
            "error": j["error_summary"], "cancel_requested": bool(j["cancel_requested"])}


def clear(conn, owner: int, media_id: str) -> dict:
    """Remove the cached analysis of one file (every analyser version) and
    cancel any analysis of it that is waiting or running, in ONE write
    transaction. A running job re-checks its cancel flag under the same write
    lock before it stores a result (runner._commit_data), so whichever comes
    first, a cleared result can never be written back: if the job commits
    first, this deletes its row; if this commits first, the job finds the flag
    and stores nothing. Never touches the file, its derivatives, sequences,
    revisions or Auto Edit plans."""
    with transaction(conn):
        jobs = conn.execute(
            f"SELECT DISTINCT j.id FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
            f" WHERE j.owner_user_id=? AND j.type=? AND i.media_id=?"
            f" AND j.status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)})",
            (owner, TYPE, media_id)).fetchall()
        cancelled = [{"id": j["id"], "status": repo.cancel_in_tx(conn, j["id"], owner, "because the analysis was cleared")}
                     for j in jobs]
        n = conn.execute("DELETE FROM video_analyses WHERE media_id=? AND owner_user_id=?",
                         (media_id, owner)).rowcount
    return {"cleared": n, "cancelled_jobs": cancelled}
