"""
Sequence persistence (PHASE3_PLAN.md §3.4 and amendment A5).

  * Every save is one BEGIN IMMEDIATE transaction: check the revision, write
    the new document to `sequences`, insert an immutable `sequence_revisions`
    row, and rebuild `sequence_media`.
  * A save whose base revision is not the stored one writes nothing and
    raises Conflict carrying the current document (HTTP 409).
  * Autosave history is coalesced: an unpinned autosave revision younger than
    2 minutes is replaced by the next one, and at most 50 unpinned autosaves
    are kept. Pinned revisions (create, manual, plan, restore, duplicate,
    keep-mine, and any revision a job refers to) are never removed — the
    database triggers in migration 0003 enforce it.

Callers validate the document first (timeline.validate_timeline) with a
media lookup restricted to the owner and the sequence's project. That check
can go stale, so create() and save() repeat the media and project checks
inside their own transaction (`_check_media_in_tx`): a removed or permanently
deleted item can never be (re)introduced into a sequence through a race.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Optional

from ..db import transaction, utcnow
from .timeline import SCHEMA_VERSION, canonical_json, media_refs

PINNED_REASONS = ("create", "manual", "plan", "restore", "duplicate", "keep_mine")
REASONS = PINNED_REASONS + ("autosave",)
AUTOSAVE_KEEP = 50
AUTOSAVE_COALESCE = timedelta(minutes=2)


class Conflict(Exception):
    def __init__(self, row):
        super().__init__("The sequence was changed elsewhere.")
        self.row = row


class NotFound(Exception):
    pass


class MediaUnavailable(Exception):
    """A referenced item was removed or deleted after validation (HTTP 422)."""


def _check_media_in_tx(conn, owner: int, project_id: str, doc: dict, already_used=()) -> None:
    """Same rule as video_api.media_lookup, re-read under the write lock:
    every item exists, is the owner's, is in the sequence's project, is not
    permanently deleted, and is live unless this sequence already uses it."""
    used = set(already_used)
    for mid in media_refs(doc):
        m = conn.execute("SELECT project_id, deleted_at, purged_at FROM media_assets WHERE id=? AND owner_user_id=?",
                         (mid, owner)).fetchone()
        if not m or m["project_id"] != project_id or m["purged_at"] is not None:
            raise MediaUnavailable("A clip refers to a file that was deleted.")
        if m["deleted_at"] is not None and mid not in used:
            raise MediaUnavailable("A clip refers to a file that was removed from the project.")


def get(conn, owner: int, sid: str):
    return conn.execute("SELECT * FROM sequences WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (sid, owner)).fetchone()


def list_for_project(conn, owner: int, project_id: str):
    return conn.execute("SELECT * FROM sequences WHERE project_id=? AND owner_user_id=? AND deleted_at IS NULL"
                        " ORDER BY updated_at DESC", (project_id, owner)).fetchall()


def _sync_media(conn, owner: int, sid: str, doc: dict) -> None:
    conn.execute("DELETE FROM sequence_media WHERE sequence_id=? AND owner_user_id=?", (sid, owner))
    conn.executemany("INSERT INTO sequence_media(sequence_id, owner_user_id, media_id) VALUES (?,?,?)",
                     [(sid, owner, mid) for mid in media_refs(doc)])


def _insert_revision(conn, owner, sid, revision, text, reason, label, now) -> None:
    conn.execute("INSERT INTO sequence_revisions(sequence_id, owner_user_id, revision, timeline_json,"
                 " reason, label, pinned, created_at) VALUES (?,?,?,?,?,?,?,?)",
                 (sid, owner, revision, text, reason, label, int(reason in PINNED_REASONS), now))


def _prune_autosaves(conn, owner: int, sid: str, keep_revision: int, now: str) -> None:
    cutoff = datetime.strptime(now, "%Y-%m-%dT%H:%M:%S.%fZ") - AUTOSAVE_COALESCE
    cutoff_s = cutoff.strftime("%Y-%m-%dT%H:%M:%S.%fZ")          # same format as db.utcnow()
    # Coalesce: recent unpinned autosaves (other than the new one) give way to it.
    conn.execute("DELETE FROM sequence_revisions WHERE sequence_id=? AND owner_user_id=? AND pinned=0"
                 " AND revision<>? AND created_at>=?", (sid, owner, keep_revision, cutoff_s))
    # Cap: keep only the newest AUTOSAVE_KEEP unpinned ones.
    conn.execute("DELETE FROM sequence_revisions WHERE sequence_id=? AND owner_user_id=? AND pinned=0"
                 " AND revision NOT IN (SELECT revision FROM sequence_revisions WHERE sequence_id=?"
                 " AND owner_user_id=? AND pinned=0 ORDER BY revision DESC LIMIT ?)",
                 (sid, owner, sid, owner, AUTOSAVE_KEEP))


def create(conn, owner: int, project_id: str, name: str, doc: dict, duration_us: int,
           reason: str = "create") -> str:
    with transaction(conn):
        return create_in_tx(conn, owner, project_id, name, doc, duration_us, reason)


def create_in_tx(conn, owner: int, project_id: str, name: str, doc: dict, duration_us: int,
                 reason: str = "create") -> str:
    """create() for a caller that already holds a BEGIN IMMEDIATE transaction."""
    sid, now, text = uuid.uuid4().hex, utcnow(), canonical_json(doc)
    if not conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (project_id, owner)).fetchone():
        raise NotFound(project_id)
    _check_media_in_tx(conn, owner, project_id, doc)
    conn.execute("INSERT INTO sequences(id, owner_user_id, project_id, name, timeline_json, revision,"
                 " schema_version, duration_us, created_at, updated_at) VALUES (?,?,?,?,?,1,?,?,?,?)",
                 (sid, owner, project_id, name, text, SCHEMA_VERSION, duration_us, now, now))
    _insert_revision(conn, owner, sid, 1, text, reason, None, now)
    _sync_media(conn, owner, sid, doc)
    conn.execute("UPDATE projects SET updated_at=? WHERE id=? AND owner_user_id=?", (now, project_id, owner))
    return sid


def save(conn, owner: int, sid: str, base_revision: int, doc: dict, duration_us: int,
         reason: str = "autosave", label: Optional[str] = None) -> int:
    """Store a validated document as the next revision. Raises Conflict/NotFound."""
    with transaction(conn):
        return save_in_tx(conn, owner, sid, base_revision, doc, duration_us, reason, label)


def save_in_tx(conn, owner: int, sid: str, base_revision: int, doc: dict, duration_us: int,
               reason: str = "autosave", label: Optional[str] = None) -> int:
    """save() for a caller that already holds a BEGIN IMMEDIATE transaction
    (Auto Edit apply: the revision and the plan's status change together)."""
    if reason not in REASONS:
        raise ValueError(reason)
    text, now = canonical_json(doc), utcnow()
    row = get(conn, owner, sid)
    if row is None:
        raise NotFound(sid)
    if row["revision"] != base_revision:
        raise Conflict(row)
    if not conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (row["project_id"], owner)).fetchone():
        raise NotFound(sid)
    used = [r["media_id"] for r in conn.execute(
        "SELECT media_id FROM sequence_media WHERE sequence_id=? AND owner_user_id=?", (sid, owner))]
    _check_media_in_tx(conn, owner, row["project_id"], doc, used)
    new_rev = row["revision"] + 1
    conn.execute("UPDATE sequences SET timeline_json=?, revision=?, duration_us=?, schema_version=?,"
                 " updated_at=? WHERE id=? AND owner_user_id=? AND revision=?",
                 (text, new_rev, duration_us, SCHEMA_VERSION, now, sid, owner, base_revision))
    _insert_revision(conn, owner, sid, new_rev, text, reason, label, now)
    _sync_media(conn, owner, sid, doc)
    if reason == "autosave":
        _prune_autosaves(conn, owner, sid, new_rev, now)
    conn.execute("UPDATE projects SET updated_at=? WHERE id=? AND owner_user_id=?",
                 (now, row["project_id"], owner))
    return new_rev


def revisions(conn, owner: int, sid: str):
    return conn.execute("SELECT revision, reason, label, pinned, created_at FROM sequence_revisions"
                        " WHERE sequence_id=? AND owner_user_id=? ORDER BY revision DESC", (sid, owner)).fetchall()


_SQLITE_INT_MAX = 2 ** 63 - 1


def _storable(revision) -> bool:
    """True if SQLite can hold this number; larger ones cannot name a revision
    (M8 S1 F1: they raised OverflowError and answered 500)."""
    return isinstance(revision, int) and -_SQLITE_INT_MAX - 1 <= revision <= _SQLITE_INT_MAX


def revision_doc(conn, owner: int, sid: str, revision: int) -> Optional[dict]:
    if not _storable(revision):
        return None
    r = conn.execute("SELECT timeline_json FROM sequence_revisions WHERE sequence_id=? AND owner_user_id=?"
                     " AND revision=?", (sid, owner, revision)).fetchone()
    return json.loads(r["timeline_json"]) if r else None


def pin(conn, owner: int, sid: str, revision: int) -> bool:
    """Keep a revision forever (a job refers to it). Returns False if it does not exist."""
    if not _storable(revision):
        return False
    cur = conn.execute("UPDATE sequence_revisions SET pinned=1 WHERE sequence_id=? AND owner_user_id=?"
                       " AND revision=?", (sid, owner, revision))
    return cur.rowcount == 1


def rename(conn, owner: int, sid: str, name: str) -> bool:
    cur = conn.execute("UPDATE sequences SET name=?, updated_at=? WHERE id=? AND owner_user_id=?"
                       " AND deleted_at IS NULL", (name, utcnow(), sid, owner))
    return cur.rowcount == 1


def remove(conn, owner: int, sid: str) -> bool:
    """Soft delete: the sequence leaves the list; its history stays on disk."""
    with transaction(conn):
        cur = conn.execute("UPDATE sequences SET deleted_at=? WHERE id=? AND owner_user_id=?"
                           " AND deleted_at IS NULL", (utcnow(), sid, owner))
        if cur.rowcount:
            conn.execute("DELETE FROM sequence_media WHERE sequence_id=? AND owner_user_id=?", (sid, owner))
            conn.execute("DELETE FROM cut_plans WHERE sequence_id=? AND owner_user_id=?", (sid, owner))
        return cur.rowcount == 1


def sequences_using(conn, owner: int, media_id: str):
    return conn.execute("SELECT s.id, s.name FROM sequence_media sm JOIN sequences s"
                        " ON s.id=sm.sequence_id AND s.owner_user_id=sm.owner_user_id"
                        " WHERE sm.media_id=? AND sm.owner_user_id=? AND s.deleted_at IS NULL",
                        (media_id, owner)).fetchall()


def summary(row) -> dict:
    return {"id": row["id"], "project_id": row["project_id"], "name": row["name"],
            "revision": row["revision"], "duration_us": row["duration_us"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}
