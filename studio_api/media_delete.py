"""
Permanent delete ("Delete permanently") for media items and projects.

"Remove" elsewhere is a soft delete: the row gets deleted_at and the file is
kept so it can be restored. Permanent delete is only ever done on an explicit
user request and:

  * covers the item's whole family in the same project: the item plus every
    version or export made from it (parent_media_id chain), because those
    are shown under the original and would be left orphaned;
  * is refused (Blocked) while any family member is used by a live sequence
    or is an input to a queued or running job;
  * marks the rows (deleted_at + purged_at) in one transaction, so no new job
    or sequence can pick them up, and only then removes the files;
  * keeps the rows: jobs, revisions and versions still refer to them;
  * never touches a file outside the owner's project directory.

A file that cannot be removed right now (Windows keeps a file locked while it
is being streamed to the browser) is retried by `sweep_purged()` at start-up.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from . import storage
from .db import transaction, utcnow
from .jobs import repository as repo

log = logging.getLogger(__name__)


# Jobs that only build caches for a file. Deleting the file cancels them
# instead of being blocked by them (they would otherwise block every delete
# right after an upload, since uploads queue video.prepare).
# video.transcribe (M6 S4): a transcript is data about the file; deleting the
# file cancels the job and its transcripts are removed with it.
CACHE_JOB_TYPES = ("video.prepare", "video.analyze", "video.plan", "video.transcribe")
_ACTIVE_SQL = "('queued'," + ",".join(repr(s) for s in repo.ACTIVE) + ")"
_CACHE_SQL = "(" + ",".join(repr(t) for t in CACHE_JOB_TYPES) + ")"


class Blocked(Exception):
    def __init__(self, message: str, usage: dict):
        super().__init__(message)
        self.usage = usage


def family(conn, owner: int, media_id: str) -> list:
    """The item and everything made from it (same project), not yet purged."""
    return conn.execute(
        "WITH RECURSIVE fam(id) AS ("
        "  SELECT id FROM media_assets WHERE id=? AND owner_user_id=?"
        "  UNION SELECT m.id FROM media_assets m JOIN fam ON m.parent_media_id=fam.id"
        "  WHERE m.owner_user_id=?)"
        " SELECT m.* FROM media_assets m JOIN fam ON m.id=fam.id"
        " WHERE m.owner_user_id=? AND m.purged_at IS NULL"
        "   AND m.project_id IS (SELECT project_id FROM media_assets WHERE id=? AND owner_user_id=?)",
        (media_id, owner, owner, owner, media_id, owner)).fetchall()


def _derivative_rows(conn, owner: int, ids: list) -> list:
    """Derivative rows with the project of the media they belong to, so their
    paths are contained to that project's folder (not just the owner's)."""
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return conn.execute(f"SELECT d.storage_relpath, d.size_bytes, m.project_id FROM media_derivatives d"
                        f" JOIN media_assets m ON m.id=d.media_id AND m.owner_user_id=d.owner_user_id"
                        f" WHERE d.owner_user_id=? AND d.media_id IN ({q})", [owner, *ids]).fetchall()


def usage(conn, owner: int, media_id: str) -> dict:
    """What a permanent delete would remove, and what currently prevents it."""
    rows = family(conn, owner, media_id)
    ids = [r["id"] for r in rows]
    if not ids:
        return {"items": 0, "versions": 0, "size_bytes": 0, "sequences": [], "active_jobs": 0}
    q = ",".join("?" * len(ids))
    seqs = conn.execute(
        f"SELECT DISTINCT s.id, s.name FROM sequence_media sm JOIN sequences s"
        f" ON s.id=sm.sequence_id AND s.owner_user_id=sm.owner_user_id"
        f" WHERE sm.owner_user_id=? AND s.deleted_at IS NULL AND sm.media_id IN ({q})"
        f" ORDER BY s.name", [owner, *ids]).fetchall()
    active = conn.execute(
        f"SELECT COUNT(DISTINCT j.id) FROM jobs j JOIN job_inputs ji"
        f" ON ji.job_id=j.id AND ji.owner_user_id=j.owner_user_id"
        f" WHERE j.owner_user_id=? AND j.status IN {_ACTIVE_SQL} AND j.type NOT IN {_CACHE_SQL}"
        f" AND ji.media_id IN ({q})", [owner, *ids]).fetchone()[0]
    size = sum(r["size_bytes"] for r in rows) + sum(d["size_bytes"] for d in _derivative_rows(conn, owner, ids))
    return {"items": len(ids), "versions": len(ids) - 1, "size_bytes": size,
            "sequences": [{"id": s["id"], "name": s["name"]} for s in seqs], "active_jobs": active}


def _cancel_cache_jobs(conn, owner: int, where: str, args: list) -> list:
    """Cancel (inside the caller's transaction) cache jobs matching `where`.
    Returns the ids that were running, whose processes must be stopped."""
    rows = conn.execute(f"SELECT DISTINCT j.id, j.status FROM jobs j JOIN job_inputs ji"
                        f" ON ji.job_id=j.id AND ji.owner_user_id=j.owner_user_id"
                        f" WHERE j.owner_user_id=? AND j.status IN {_ACTIVE_SQL} AND j.type IN {_CACHE_SQL}"
                        f" AND {where}", [owner, *args]).fetchall()
    for r in rows:
        repo.cancel_in_tx(conn, r["id"], owner, "because the file was deleted")
    return [r["id"] for r in rows if r["status"] != "queued"]


def _stop(job_ids: list) -> None:
    from .jobs import procs
    for jid in job_ids:
        procs.kill_job(jid)


def _blocked_message(u: dict) -> str | None:
    if u["sequences"]:
        names = ", ".join(f"“{s['name']}”" for s in u["sequences"][:3])
        more = f" and {len(u['sequences']) - 3} more" if len(u["sequences"]) > 3 else ""
        return f"This file is used in {names}{more}. Remove it from the sequence first."
    if u["active_jobs"]:
        return "This file is being processed by a job. Cancel or wait for the job first."
    return None


def _unlink(path: Path) -> int | None:
    """Delete a file. Returns the bytes actually freed, or None if it is
    locked right now (retried at start-up)."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return 0
    except OSError:
        size = 0
    try:
        path.unlink()
        return size
    except FileNotFoundError:
        return 0
    except OSError as exc:
        log.warning("could not delete %s now (%s); will retry at start-up", path.name, exc)
        return None


def _paths(owner: int, rows: list) -> list:
    """Stored paths resolved inside the row's own project folder. A row without
    a project, or a path that escapes it, is skipped (never deleted)."""
    out = []
    for r in rows:
        if not r["project_id"]:
            log.warning("skipping a stored file that has no project")
            continue
        try:
            out.append(storage.resolve_media(r["storage_relpath"], owner, r["project_id"]))
        except (PermissionError, ValueError):
            log.warning("skipping a stored path outside its project directory")
    return out


def _delete_files(paths: list) -> tuple[int, int]:
    freed = pending = 0
    for p in paths:
        n = _unlink(p)
        if n is None:
            pending += 1
        else:
            freed += n
    return freed, pending


def purge_media(conn, owner: int, media_id: str) -> dict:
    """Permanently delete an item and its family. Raises Blocked or LookupError."""
    with transaction(conn):
        p = purge_in_tx(conn, owner, media_id)
    return finish_purge(owner, p)


class Purge:
    """What purge_in_tx marked: its files are removed by finish_purge after the commit."""

    def __init__(self, rows: list, derivs: list, running: list):
        self.rows, self.derivs, self.running = rows, derivs, running


def finish_purge(owner: int, p: "Purge") -> dict:
    _stop(p.running)
    freed, pending = _delete_files(_paths(owner, list(p.rows) + list(p.derivs)))
    return {"deleted": len(p.rows), "freed_bytes": freed, "pending_files": pending}


def purge_in_tx(conn, owner: int, media_id: str) -> "Purge":
    """The database part of purge_media, inside the caller's transaction (all checks and
    marks); the caller commits and then calls finish_purge. Raises Blocked or LookupError."""
    rows = family(conn, owner, media_id)
    if not any(r["id"] == media_id for r in rows):
        raise LookupError("Media not found.")
    u = usage(conn, owner, media_id)
    msg = _blocked_message(u)
    if msg:
        raise Blocked(msg, u)
    ids = [r["id"] for r in rows]
    derivs = _derivative_rows(conn, owner, ids)
    now = utcnow()
    q = ",".join("?" * len(ids))
    running = _cancel_cache_jobs(conn, owner, f"ji.media_id IN ({q})", ids)
    conn.execute(f"UPDATE media_assets SET deleted_at=COALESCE(deleted_at, ?), purged_at=?"
                 f" WHERE owner_user_id=? AND id IN ({q})", [now, now, owner, *ids])
    conn.execute(f"UPDATE versions SET deleted_at=COALESCE(deleted_at, ?)"
                 f" WHERE owner_user_id=? AND (output_media_id IN ({q}) OR source_media_id IN ({q}))",
                 [now, owner, *ids, *ids])
    conn.execute(f"UPDATE projects SET cover_media_id=NULL WHERE owner_user_id=? AND cover_media_id IN ({q})",
                 [owner, *ids])
    conn.execute(f"DELETE FROM media_derivatives WHERE owner_user_id=? AND media_id IN ({q})", [owner, *ids])
    conn.execute(f"DELETE FROM video_analyses WHERE owner_user_id=? AND media_id IN ({q})", [owner, *ids])
    conn.execute(f"DELETE FROM image_analyses WHERE owner_user_id=? AND media_id IN ({q})", [owner, *ids])
    conn.execute(f"DELETE FROM transcripts WHERE owner_user_id=? AND media_id IN ({q})", [owner, *ids])
    # Auto Edit plans that refer to a purged file (in their sequence or their evidence)
    for mid in ids:
        conn.execute("DELETE FROM cut_plans WHERE owner_user_id=? AND (plan_json LIKE ? OR sequence_id IN"
                     " (SELECT sequence_id FROM sequence_media WHERE media_id=? AND owner_user_id=?))",
                     (owner, f"%{mid}%", mid, owner))
    return Purge(rows, derivs, running)


def _dir_bytes(d: Path) -> int:
    total = 0
    for f in d.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def purge_project(conn, owner: int, project_id: str) -> dict:
    """Permanently delete a project and every file in its folder.

    The active-job check is made inside the same BEGIN IMMEDIATE transaction
    that marks the project, so a job queued concurrently either commits first
    (and blocks the purge) or sees the project deleted (create_job refuses).
    Raises LookupError or Blocked."""
    pdir = storage.ensure_within(storage.project_dir(owner, project_id), storage.owner_dir(owner))
    with transaction(conn):
        p = conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                         (project_id, owner)).fetchone()
        if not p:
            raise LookupError("Project not found.")
        active = conn.execute(f"SELECT COUNT(*) FROM jobs WHERE project_id=? AND owner_user_id=?"
                              f" AND status IN {_ACTIVE_SQL} AND type NOT IN {_CACHE_SQL}",
                              (project_id, owner)).fetchone()[0]
        if active:
            raise Blocked("This project has jobs waiting or running. Cancel them first.",
                          {"active_jobs": active})
        running = _cancel_cache_jobs(conn, owner, "j.project_id=?", [project_id])
        now = utcnow()
        conn.execute("UPDATE projects SET deleted_at=COALESCE(deleted_at, ?), purged_at=?, cover_media_id=NULL"
                     " WHERE id=? AND owner_user_id=?", (now, now, project_id, owner))
        conn.execute("UPDATE media_assets SET deleted_at=COALESCE(deleted_at, ?), purged_at=?"
                     " WHERE project_id=? AND owner_user_id=? AND purged_at IS NULL", (now, now, project_id, owner))
        conn.execute("UPDATE versions SET deleted_at=COALESCE(deleted_at, ?) WHERE project_id=? AND owner_user_id=?",
                     (now, project_id, owner))
        conn.execute("UPDATE sequences SET deleted_at=COALESCE(deleted_at, ?) WHERE project_id=? AND owner_user_id=?",
                     (now, project_id, owner))
        conn.execute("DELETE FROM sequence_media WHERE owner_user_id=? AND sequence_id IN"
                     " (SELECT id FROM sequences WHERE project_id=? AND owner_user_id=?)", (owner, project_id, owner))
        conn.execute("DELETE FROM media_derivatives WHERE owner_user_id=? AND media_id IN"
                     " (SELECT id FROM media_assets WHERE project_id=? AND owner_user_id=?)",
                     (owner, project_id, owner))
        conn.execute("DELETE FROM video_analyses WHERE owner_user_id=? AND media_id IN"
                     " (SELECT id FROM media_assets WHERE project_id=? AND owner_user_id=?)",
                     (owner, project_id, owner))
        conn.execute("DELETE FROM image_analyses WHERE owner_user_id=? AND media_id IN"
                     " (SELECT id FROM media_assets WHERE project_id=? AND owner_user_id=?)",
                     (owner, project_id, owner))
        conn.execute("DELETE FROM transcripts WHERE owner_user_id=? AND media_id IN"
                     " (SELECT id FROM media_assets WHERE project_id=? AND owner_user_id=?)",
                     (owner, project_id, owner))
        conn.execute("DELETE FROM cut_plans WHERE project_id=? AND owner_user_id=?", (project_id, owner))
    _stop(running)
    # Freed space is measured on disk (originals, versions, exports, derived
    # files and anything else in the folder), not taken from the database.
    if not pdir.exists():
        return {"freed_bytes": 0, "pending_files": 0}
    before = _dir_bytes(pdir)
    shutil.rmtree(pdir, ignore_errors=True)
    left = [f for f in pdir.rglob("*") if f.is_file()] if pdir.exists() else []
    return {"freed_bytes": before - (_dir_bytes(pdir) if left else 0), "pending_files": len(left)}


def sweep_purged(conn) -> int:
    """Start-up: remove files of purged items/projects that were locked before."""
    n = 0
    for r in conn.execute("SELECT owner_user_id, project_id, storage_relpath FROM media_assets"
                          " WHERE purged_at IS NOT NULL").fetchall():
        if not r["project_id"]:
            continue
        try:
            p = storage.resolve_media(r["storage_relpath"], r["owner_user_id"], r["project_id"])
        except (PermissionError, ValueError):
            continue
        if p.exists() and _unlink(p) is not None:
            n += 1
    for r in conn.execute("SELECT id, owner_user_id FROM projects WHERE purged_at IS NOT NULL").fetchall():
        try:
            pdir = storage.project_dir(r["owner_user_id"], r["id"])
        except ValueError:
            continue
        if pdir.exists():
            shutil.rmtree(pdir, ignore_errors=True)
            n += 1
    return n
