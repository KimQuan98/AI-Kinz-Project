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
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return conn.execute(f"SELECT * FROM media_derivatives WHERE owner_user_id=? AND media_id IN ({q})",
                        [owner, *ids]).fetchall()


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
        f" WHERE j.owner_user_id=? AND j.status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)})"
        f" AND ji.media_id IN ({q})", [owner, *ids]).fetchone()[0]
    size = sum(r["size_bytes"] for r in rows) + sum(d["size_bytes"] for d in _derivative_rows(conn, owner, ids))
    return {"items": len(ids), "versions": len(ids) - 1, "size_bytes": size,
            "sequences": [{"id": s["id"], "name": s["name"]} for s in seqs], "active_jobs": active}


def _blocked_message(u: dict) -> str | None:
    if u["sequences"]:
        names = ", ".join(f"“{s['name']}”" for s in u["sequences"][:3])
        more = f" and {len(u['sequences']) - 3} more" if len(u["sequences"]) > 3 else ""
        return f"This file is used in {names}{more}. Remove it from the sequence first."
    if u["active_jobs"]:
        return "This file is being processed by a job. Cancel or wait for the job first."
    return None


def _unlink(path: Path) -> bool:
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError as exc:
        log.warning("could not delete %s now (%s); will retry at start-up", path.name, exc)
        return False


def _paths(owner: int, rows: list, derivs: list) -> list:
    out = []
    for r in list(rows) + list(derivs):
        try:
            project = r["project_id"] if "project_id" in r.keys() else None
            out.append(storage.resolve_media(r["storage_relpath"], owner, project))
        except (PermissionError, ValueError):
            log.warning("skipping a stored path outside the owner's directory")
    return out


def purge_media(conn, owner: int, media_id: str) -> dict:
    """Permanently delete an item and its family. Raises Blocked or LookupError."""
    with transaction(conn):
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
        conn.execute(f"UPDATE media_assets SET deleted_at=COALESCE(deleted_at, ?), purged_at=?"
                     f" WHERE owner_user_id=? AND id IN ({q})", [now, now, owner, *ids])
        conn.execute(f"UPDATE versions SET deleted_at=COALESCE(deleted_at, ?)"
                     f" WHERE owner_user_id=? AND (output_media_id IN ({q}) OR source_media_id IN ({q}))",
                     [now, owner, *ids, *ids])
        conn.execute(f"UPDATE projects SET cover_media_id=NULL WHERE owner_user_id=? AND cover_media_id IN ({q})",
                     [owner, *ids])
        conn.execute(f"DELETE FROM media_derivatives WHERE owner_user_id=? AND media_id IN ({q})", [owner, *ids])
    pending = sum(0 if _unlink(p) else 1 for p in _paths(owner, rows, derivs))
    return {"deleted": len(ids), "freed_bytes": u["size_bytes"], "pending_files": pending}


def purge_project(conn, owner: int, project_id: str) -> dict:
    """Permanently delete a project and every file in it. The caller has
    already checked ownership and that no job is queued or running."""
    pdir = storage.project_dir(owner, project_id)
    with transaction(conn):
        size = conn.execute("SELECT COALESCE(SUM(size_bytes),0) FROM media_assets WHERE project_id=?"
                            " AND owner_user_id=? AND purged_at IS NULL", (project_id, owner)).fetchone()[0]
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
    storage.ensure_within(pdir, storage.owner_dir(owner))
    shutil.rmtree(pdir, ignore_errors=True)
    return {"freed_bytes": size, "pending_files": sum(1 for p in pdir.rglob("*") if p.is_file()) if pdir.exists() else 0}


def sweep_purged(conn) -> int:
    """Start-up: remove files of purged items/projects that were locked before."""
    n = 0
    for r in conn.execute("SELECT owner_user_id, project_id, storage_relpath FROM media_assets"
                          " WHERE purged_at IS NOT NULL").fetchall():
        try:
            p = storage.resolve_media(r["storage_relpath"], r["owner_user_id"], r["project_id"])
        except (PermissionError, ValueError):
            continue
        if p.exists() and _unlink(p):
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
