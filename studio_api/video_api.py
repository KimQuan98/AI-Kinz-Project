"""
/api/v2 — Video Studio routes (Phase 3). Same rules as api.py and
image_api.py: login required (enforced globally), the owner comes from the
session only, ids are validated, CSRF + Origin are checked on every
state-changing request, and other users' sequences answer 404.

  GET  /api/v2/projects/<pid>/sequences        POST (create)
  GET  /api/v2/sequences/<sid>                 (sequence, timeline, media facts)
  PUT  /api/v2/sequences/<sid>/timeline        (save; 409 on a stale base revision)
  PATCH / DELETE /api/v2/sequences/<sid>       (rename / remove)
  POST /api/v2/sequences/<sid>/duplicate
  GET  /api/v2/sequences/<sid>/revisions       GET .../revisions/<n>
  POST /api/v2/sequences/<sid>/restore         (restored copy becomes a new revision)

Every save re-validates the whole document (video/timeline.py) against a
media lookup limited to the caller's own media in the sequence's project.
"""
from __future__ import annotations

import json
import re

from flask import Blueprint, jsonify, request

from .api import _project_row, _valid_id, db, err
from .security import current_owner_id
from .video import sequences as seqs
from .video.timeline import LIMITS, MediaFacts, TimelineError, new_timeline, validate_timeline

bp = Blueprint("studio_video", __name__, url_prefix="/api/v2")

SEQUENCE_PROJECT_KINDS = ("video", "mixed")


@bp.errorhandler(seqs.MediaUnavailable)
def _media_unavailable(exc):
    # Found inside the save transaction (a concurrent remove / permanent delete).
    return jsonify({"error": str(exc), "path": None}), 422


@bp.errorhandler(seqs.NotFound)
def _sequence_gone(_exc):
    return err("Sequence or project not found.", 404)
CLIENT_REASONS = ("autosave", "manual", "keep_mine")
_TAB = re.compile(r"^[a-z0-9]{6,32}$")


# ── helpers ────────────────────────────────────────────────────────────────

def _facts(row) -> MediaFacts:
    try:
        probe = json.loads(row["probe_json"] or "{}")
    except ValueError:
        probe = {}
    if row["media_type"] == "image":
        return MediaFacts("image", None, False, False)
    dur = row["duration_s"]
    return MediaFacts(row["media_type"], int(round((dur or 0) * 1_000_000)),
                      bool(probe.get("video")) and row["media_type"] == "video",
                      bool(probe.get("audio")))


def media_lookup(owner: int, project_id: str, already_used=()):
    """lookup(media_id) → MediaFacts, or None when the item is not the caller's,
    not in this project, not usable on a timeline, or removed. A removed item
    that the sequence already uses is still accepted so saving never gets
    stuck; previews and renders refuse it (M7)."""
    used = set(already_used)

    def lookup(mid: str):
        r = db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=? AND project_id=?",
                         (mid, owner, project_id)).fetchone()
        if not r or r["media_type"] not in ("video", "audio", "image"):
            return None
        if r["deleted_at"] is not None and mid not in used:
            return None
        return _facts(r)
    return lookup


def _used_media(owner: int, sid: str) -> list:
    return [r["media_id"] for r in db().execute(
        "SELECT media_id FROM sequence_media WHERE sequence_id=? AND owner_user_id=?", (sid, owner))]


def _media_info(owner: int, doc: dict) -> list:
    """Facts the editor needs about every item the timeline uses."""
    from .video.timeline import media_refs
    out = []
    for mid in media_refs(doc):
        r = db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=?", (mid, owner)).fetchone()
        if not r:
            continue
        f = _facts(r)
        out.append({"id": r["id"], "filename": r["original_filename"], "media_type": r["media_type"],
                    "duration_us": f.duration_us, "has_video": f.has_video, "has_audio": f.has_audio,
                    "width": r["width"], "height": r["height"], "removed": r["deleted_at"] is not None,
                    "url": f"/api/v2/media/{r['id']}/file"})
    return out


def _removed_warnings(owner: int, doc: dict) -> list:
    removed = [m["id"] for m in _media_info(owner, doc) if m["removed"]]
    if not removed:
        return []
    return [{"code": "media_removed", "media": removed,
             "message": "Some clips use media that was removed from the project. They must be replaced "
                        "or deleted before this sequence can be rendered."}]


def _sequence_or_404(sid: str):
    if not _valid_id(sid):
        return None
    return seqs.get(db(), current_owner_id(), sid)


def _full(row, warnings=None) -> dict:
    owner = current_owner_id()
    doc = json.loads(row["timeline_json"])
    return {"sequence": seqs.summary(row), "timeline": doc, "media": _media_info(owner, doc),
            "warnings": (warnings or []) + _removed_warnings(owner, doc)}


def _emit(row, tab):
    from . import sockets
    sockets.emit_sequence(row["owner_user_id"], {"sequence_id": row["id"], "revision": row["revision"],
                                                 "tab": tab if isinstance(tab, str) and _TAB.match(tab) else None})


def _name(value, default=None):
    name = str(value if value is not None else (default or "")).strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("Sequence name must be 1–120 characters.")
    return name


def _too_large() -> bool:
    return (request.content_length or 0) > LIMITS["doc_bytes"] + 64 * 1024


# ── sequences ──────────────────────────────────────────────────────────────

@bp.get("/projects/<pid>/sequences")
def list_sequences(pid):
    owner = current_owner_id()
    if not _valid_id(pid) or not _project_row(pid, owner):
        return err("Project not found.", 404)
    return jsonify({"sequences": [seqs.summary(r) for r in seqs.list_for_project(db(), owner, pid)]})


@bp.post("/projects/<pid>/sequences")
def create_sequence(pid):
    owner = current_owner_id()
    p = _project_row(pid, owner) if _valid_id(pid) else None
    if not p:
        return err("Project not found.", 404)
    if p["kind"] not in SEQUENCE_PROJECT_KINDS:
        return err("Sequences belong to video projects.", 400)
    body = request.get_json(silent=True) or {}
    try:
        name = _name(body.get("name"), "Sequence 1")
    except ValueError as exc:
        return err(str(exc), 422)
    raw = new_timeline()
    if body.get("settings") is not None:
        if not isinstance(body["settings"], dict):
            return err("settings must be an object.", 422)
        raw["settings"] = {**raw["settings"], **body["settings"]}
    try:
        doc, duration, warnings = validate_timeline(raw, media_lookup(owner, pid))
    except TimelineError as exc:
        return jsonify({"error": exc.message, "path": exc.path}), 422
    sid = seqs.create(db(), owner, pid, name, doc, duration)
    return jsonify(_full(seqs.get(db(), owner, sid), warnings)), 201


@bp.get("/sequences/<sid>")
def get_sequence(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    return jsonify(_full(row))


@bp.put("/sequences/<sid>/timeline")
def save_timeline(sid):
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    if _too_large():
        return err("The timeline is larger than 2 MB.", 413)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return err("Expected a JSON object.", 400)
    base = body.get("base_revision")
    if isinstance(base, bool) or not isinstance(base, int) or base < 1:
        return err("base_revision must be the revision this edit started from.", 422)
    reason = body.get("reason", "autosave")
    if reason not in CLIENT_REASONS:
        return err(f"reason must be one of {', '.join(CLIENT_REASONS)}.", 422)
    label = body.get("label")
    if label is not None and (not isinstance(label, str) or len(label.strip()) > 120):
        return err("label must be text of at most 120 characters.", 422)
    try:
        doc, duration, warnings = validate_timeline(
            body.get("timeline"), media_lookup(owner, row["project_id"], _used_media(owner, sid)))
    except TimelineError as exc:
        return jsonify({"error": exc.message, "path": exc.path}), 422
    try:
        rev = seqs.save(db(), owner, sid, base, doc, duration, reason,
                        label.strip() if isinstance(label, str) and label.strip() else None)
    except seqs.Conflict as c:
        return jsonify({"error": "This sequence was changed in another tab or window.",
                        "current": _full(c.row)}), 409
    except seqs.NotFound:
        return err("Sequence not found.", 404)
    row = seqs.get(db(), owner, sid)
    _emit(row, body.get("tab"))
    return jsonify({"revision": rev, "duration_us": duration, "timeline": doc,
                    "warnings": warnings + _removed_warnings(owner, doc)})


@bp.patch("/sequences/<sid>")
def rename_sequence(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    try:
        name = _name((request.get_json(silent=True) or {}).get("name"))
    except ValueError as exc:
        return err(str(exc), 422)
    seqs.rename(db(), current_owner_id(), sid, name)
    return jsonify({"sequence": seqs.summary(seqs.get(db(), current_owner_id(), sid))})


@bp.delete("/sequences/<sid>")
def delete_sequence(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    seqs.remove(db(), current_owner_id(), sid)
    return jsonify({"ok": True})


@bp.post("/sequences/<sid>/duplicate")
def duplicate_sequence(sid):
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    try:
        name = _name((request.get_json(silent=True) or {}).get("name"), f"{row['name']} copy"[:120])
        doc, duration, _w = validate_timeline(json.loads(row["timeline_json"]),
                                              media_lookup(owner, row["project_id"]))
    except ValueError as exc:
        msg = exc.message if isinstance(exc, TimelineError) else str(exc)
        return err(msg, 422)
    new_id = seqs.create(db(), owner, row["project_id"], name, doc, duration, reason="duplicate")
    return jsonify(_full(seqs.get(db(), owner, new_id))), 201


@bp.get("/sequences/<sid>/revisions")
def list_revisions(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    return jsonify({"current": row["revision"], "revisions": [
        {"revision": r["revision"], "reason": r["reason"], "label": r["label"],
         "pinned": bool(r["pinned"]), "created_at": r["created_at"]}
        for r in seqs.revisions(db(), current_owner_id(), sid)]})


@bp.get("/sequences/<sid>/revisions/<int:rev>")
def get_revision(sid, rev):
    row = _sequence_or_404(sid)
    doc = seqs.revision_doc(db(), current_owner_id(), sid, rev) if row else None
    if doc is None:
        return err("Revision not found.", 404)
    return jsonify({"revision": rev, "timeline": doc})


@bp.post("/sequences/<sid>/restore")
def restore_revision(sid):
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body = request.get_json(silent=True) or {}
    rev, base = body.get("revision"), body.get("base_revision")
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in (rev, base)):
        return err("revision and base_revision must be revision numbers.", 422)
    old = seqs.revision_doc(db(), owner, sid, rev)
    if old is None:
        return err("Revision not found.", 404)
    try:
        doc, duration, warnings = validate_timeline(
            old, media_lookup(owner, row["project_id"], _used_media(owner, sid)))
    except TimelineError as exc:
        return jsonify({"error": f"This revision can no longer be restored: {exc.message}",
                        "path": exc.path}), 422
    try:
        new_rev = seqs.save(db(), owner, sid, base, doc, duration, "restore", f"Restored revision {rev}")
    except seqs.Conflict as c:
        return jsonify({"error": "This sequence was changed in another tab or window.",
                        "current": _full(c.row)}), 409
    row = seqs.get(db(), owner, sid)
    _emit(row, body.get("tab"))
    return jsonify({"revision": new_rev, "duration_us": duration, "timeline": doc, "warnings": warnings})
