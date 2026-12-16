"""
/api/v2 — the Studio API. Every route requires login; every query is
scoped by the session's owner id (never a browser-supplied owner).

  GET    /api/v2/me
  GET    /api/v2/capabilities
  GET    /api/v2/projects?q=&kind=            POST /api/v2/projects
  GET    /api/v2/projects/<id>                PATCH / DELETE /api/v2/projects/<id>
  POST   /api/v2/projects/<id>/media          (multipart "file")
  GET    /api/v2/projects/<id>/removed        (removed, restorable originals)
  GET    /api/v2/media/<id>                   GET /api/v2/media/<id>/file
  DELETE /api/v2/media/<id>[?permanent=1]     GET /api/v2/media/<id>/usage
  POST   /api/v2/media/<id>/restore
  GET    /api/v2/jobs?status=&project_id=     GET /api/v2/jobs/<id>
  POST   /api/v2/jobs/<id>/cancel             POST /api/v2/jobs/<id>/retry
  GET    /api/v2/settings                     PUT /api/v2/settings
  GET    /api/v2/activity                     (recent projects + jobs for Home)
"""
from __future__ import annotations

import json
import os
import re
import secrets
import uuid
from pathlib import Path

from flask import Blueprint, g, jsonify, request, send_file
from flask_login import current_user
from werkzeug.utils import secure_filename

from . import capabilities, config, storage
from .db import connect, transaction, utcnow
from .jobs import procs, repository as repo
from .media_validation import MediaValidationError, kind_for_ext
from .security import current_owner_id

bp = Blueprint("studio_api", __name__, url_prefix="/api/v2")

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
PROJECT_KINDS = ("image", "video", "generation", "mixed")
SETTINGS_SCHEMA = {
    "language": (str, ("en", "zh", "es", "ms")),
    "confirm_before_delete": (bool, None),
    "reduce_motion": (bool, None),
    "default_project_kind": (str, PROJECT_KINDS),
}
SETTINGS_DEFAULTS = {"language": "en", "confirm_before_delete": True,
                     "reduce_motion": False, "default_project_kind": "image"}

_worker = None          # set by init_studio


def set_worker(w) -> None:
    global _worker
    _worker = w


# ── helpers ────────────────────────────────────────────────────────────────

def db():
    if "studio_db" not in g:
        g.studio_db = connect()
    return g.studio_db


@bp.teardown_app_request
def _close_db(_exc):
    conn = g.pop("studio_db", None)
    if conn is not None:
        conn.close()


def err(message: str, status: int = 400):
    return jsonify({"ok": False, "error": message}), status


NOT_A_JSON_OBJECT = "Expected a JSON object."


def json_object():
    """The request's JSON body if it is an object; {} when there is no body at all.

    None when a body is present but is not a JSON object: invalid JSON, or an
    array, null, string or number. The caller refuses it with 400 rather than
    acting on defaults (M8 S1 F2: `get_json(silent=True) or {}` turned such
    bodies into {} or crashed on .get() with a 500).
    """
    body = request.get_json(silent=True)
    if body is None and not request.get_data():
        return {}
    return body if isinstance(body, dict) else None


def _valid_id(v) -> bool:
    return isinstance(v, str) and bool(_HEX32.match(v))


def _project_row(pid: str, owner: int):
    if not _valid_id(pid):
        return None
    return db().execute("SELECT * FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (pid, owner)).fetchone()


def _media_row(mid: str, owner: int):
    if not _valid_id(mid):
        return None
    return db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (mid, owner)).fetchone()


def _removed_media_row(mid: str, owner: int):
    """A removed (soft-deleted) item that still has its file, in a live project."""
    if not _valid_id(mid):
        return None
    return db().execute("SELECT m.* FROM media_assets m JOIN projects p ON p.id=m.project_id"
                        " AND p.owner_user_id=m.owner_user_id AND p.deleted_at IS NULL"
                        " WHERE m.id=? AND m.owner_user_id=? AND m.deleted_at IS NOT NULL"
                        " AND m.purged_at IS NULL", (mid, owner)).fetchone()


def _streams(r) -> tuple:
    """(has_video, has_audio) from the probe stored at upload."""
    if r["media_type"] == "image":
        return True, False
    try:
        d = json.loads(r["probe_json"] or "{}")
    except ValueError:
        d = {}
    return bool(d.get("video")), bool(d.get("audio"))


def audio_channels_of(r):
    """Channel count of the first audio stream from the upload probe (None = unknown)."""
    try:
        d = json.loads(r["probe_json"] or "{}")
    except ValueError:
        return None
    return (d.get("audio") or {}).get("channels") if isinstance(d.get("audio"), dict) else None


def _media_dict(r) -> dict:
    has_video, has_audio = _streams(r)
    return {"id": r["id"], "project_id": r["project_id"], "role": r["role"],
            "has_video": has_video, "has_audio": has_audio,
            "media_type": r["media_type"], "filename": r["original_filename"],
            "mime": r["mime"], "size_bytes": r["size_bytes"], "width": r["width"],
            "height": r["height"], "duration_s": r["duration_s"], "created_at": r["created_at"],
            "audio_channels": audio_channels_of(r) if has_audio else None,
            "url": f"/api/v2/media/{r['id']}/file"}


def _project_dict(r, media_count: int = None) -> dict:
    d = {"id": r["id"], "name": r["name"], "kind": r["kind"], "cover_media_id": r["cover_media_id"],
         "cover_url": f"/api/v2/media/{r['cover_media_id']}/file" if r["cover_media_id"] else None,
         "created_at": r["created_at"], "updated_at": r["updated_at"]}
    if media_count is not None:
        d["media_count"] = media_count
    return d


def _emit_job(job_id: str) -> None:
    from . import sockets
    sockets.emit_job(job_id)


# ── identity / capabilities ────────────────────────────────────────────────

@bp.get("/me")
def me():
    return jsonify({"id": current_owner_id(), "username": current_user.username,
                    "data_dir": str(config.data_dir()),
                    "worker_running": bool(_worker and _worker.running)})


@bp.get("/csrf")
def csrf_token():
    """CSRF token for the static React app (sent back in X-CSRFToken)."""
    from flask_wtf.csrf import generate_csrf
    return jsonify({"token": generate_csrf()})


@bp.get("/capabilities")
def get_capabilities():
    return jsonify(capabilities.report(force=request.args.get("refresh") == "1"))


# ── projects ───────────────────────────────────────────────────────────────

@bp.get("/projects")
def list_projects():
    owner = current_owner_id()
    sql = ("SELECT p.*, (SELECT COUNT(*) FROM media_assets m WHERE m.project_id=p.id"
           " AND m.owner_user_id=p.owner_user_id AND m.deleted_at IS NULL) AS media_count"
           " FROM projects p WHERE p.owner_user_id=? AND p.deleted_at IS NULL")
    args = [owner]
    q = (request.args.get("q") or "").strip()
    if q:
        sql += " AND p.name LIKE ? ESCAPE '\\'"
        args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")[:100] + "%")
    kind = request.args.get("kind")
    if kind in PROJECT_KINDS:
        sql += " AND p.kind=?"
        args.append(kind)
    sql += " ORDER BY p.updated_at DESC LIMIT 200"
    rows = db().execute(sql, args).fetchall()
    return jsonify({"projects": [_project_dict(r, r["media_count"]) for r in rows]})


@bp.post("/projects")
def create_project():
    owner = current_owner_id()
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    name, kind = body.get("name"), body.get("kind")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
        return err("Project name must be 1–200 characters.")
    name = name.strip()
    kind = "mixed" if kind is None else kind          # optional; a wrong type is refused, not defaulted
    if not isinstance(kind, str) or kind not in PROJECT_KINDS:
        return err(f"Project kind must be one of {', '.join(PROJECT_KINDS)}.")
    pid, now = uuid.uuid4().hex, utcnow()
    with transaction(db()):
        db().execute("INSERT INTO projects(id, owner_user_id, name, kind, created_at, updated_at)"
                     " VALUES (?,?,?,?,?,?)", (pid, owner, name, kind, now, now))
    return jsonify({"project": _project_dict(_project_row(pid, owner), 0)}), 201


@bp.get("/projects/<pid>")
def get_project(pid):
    owner = current_owner_id()
    p = _project_row(pid, owner)
    if not p:
        return err("Project not found.", 404)
    media = db().execute("SELECT * FROM media_assets WHERE project_id=? AND owner_user_id=?"
                         " AND deleted_at IS NULL ORDER BY created_at", (pid, owner)).fetchall()
    return jsonify({"project": _project_dict(p, len(media)),
                    "media": [_media_dict(m) for m in media]})


@bp.patch("/projects/<pid>")
def rename_project(pid):
    owner = current_owner_id()
    if not _project_row(pid, owner):
        return err("Project not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    name = body.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
        return err("Project name must be 1–200 characters.")
    name = name.strip()
    with transaction(db()):
        db().execute("UPDATE projects SET name=?, updated_at=? WHERE id=? AND owner_user_id=?",
                     (name, utcnow(), pid, owner))
    return jsonify({"project": _project_dict(_project_row(pid, owner))})


@bp.delete("/projects/<pid>")
def delete_project(pid):
    """Soft delete: the record is hidden; original files stay on disk.
    With ?permanent=1 every file in the project is deleted (media_delete)."""
    owner = current_owner_id()
    if not _project_row(pid, owner):
        return err("Project not found.", 404)
    if request.args.get("permanent") == "1":
        from . import media_delete
        try:                       # the active-job check happens inside its transaction
            return jsonify({"ok": True, **media_delete.purge_project(db(), owner, pid)})
        except media_delete.Blocked as exc:
            return err(str(exc), 409)
        except LookupError:
            return err("Project not found.", 404)
    from . import media_delete
    with transaction(db()):
        # Same rule as the permanent delete: cache jobs (previews) are
        # cancelled, any other waiting or running job blocks the delete.
        active = db().execute(f"SELECT COUNT(*) FROM jobs WHERE project_id=? AND owner_user_id=?"
                              f" AND status IN {media_delete._ACTIVE_SQL}"
                              f" AND type NOT IN {media_delete._CACHE_SQL}", (pid, owner)).fetchone()[0]
        if active:
            return err("This project has running jobs. Cancel them first.", 409)
        running = media_delete._cancel_cache_jobs(db(), owner, "j.project_id=?", [pid])
        db().execute("UPDATE projects SET deleted_at=?, updated_at=? WHERE id=? AND owner_user_id=?",
                     (utcnow(), utcnow(), pid, owner))
    media_delete._stop(running)
    return jsonify({"ok": True})


# ── media ──────────────────────────────────────────────────────────────────

@bp.post("/projects/<pid>/media")
def upload_media(pid):
    owner = current_owner_id()
    p = _project_row(pid, owner)
    if not p:
        return err("Project not found.", 404)
    f = request.files.get("file")
    if not f or not f.filename:
        return err("No file was uploaded.")
    display_name = secure_filename(f.filename) or "upload"
    ext = Path(display_name).suffix.lower()
    if kind_for_ext(ext) not in ("image", "video", "audio", "subtitle"):
        return err(f"Unsupported file type '{ext or '(none)'}'.")
    if kind_for_ext(ext) == "subtitle" and p["kind"] not in ("video", "mixed"):
        # Subtitle files (SRT/VTT/ASS, M6) are caption sources for sequences only.
        return err("Subtitle files can be added to video projects only.")

    # Save to scratch inside the data dir and validate it there (slow for big
    # files, so outside the DB lock). Then, in ONE transaction: re-check that
    # the project still exists (a concurrent permanent delete), move the file
    # in and insert its row. If anything fails after the move, the moved file
    # is removed so no orphan is left in the project folder.
    from .jobs.runner import insert_media_row, media_facts
    scratch = storage.tmp_root() / f"upload_{secrets.token_hex(8)}{ext}"
    dest = None
    try:
        f.save(str(scratch))
        try:
            facts = media_facts(scratch)
        except MediaValidationError as exc:
            return err(str(exc), 422)
        try:
            with transaction(db()):
                live = db().execute("SELECT cover_media_id FROM projects WHERE id=? AND owner_user_id=?"
                                    " AND deleted_at IS NULL", (pid, owner)).fetchone()
                if not live:
                    raise LookupError
                dest = storage.unique_path(storage.project_subdir(owner, pid, "originals"),
                                           Path(display_name).stem, ext)
                storage.ensure_within(dest, storage.project_dir(owner, pid))
                os.replace(scratch, dest)
                mid = insert_media_row(db(), owner, pid, "original", dest, display_name, facts=facts)
                if not live["cover_media_id"] and kind_for_ext(ext) == "image":
                    db().execute("UPDATE projects SET cover_media_id=? WHERE id=? AND owner_user_id=?",
                                 (mid, pid, owner))
                db().execute("UPDATE projects SET updated_at=? WHERE id=? AND owner_user_id=?",
                             (utcnow(), pid, owner))
        except LookupError:
            return err("This project was deleted while the file was uploading.", 409)
        except BaseException:
            if dest is not None:
                dest.unlink(missing_ok=True)
            raise
    finally:
        scratch.unlink(missing_ok=True)
    row = _media_row(mid, owner)
    prepare_job = None
    if row["media_type"] in ("video", "audio") and config.auto_prepare():
        # Make the editing derivatives (preview copy, filmstrip, waveform) in
        # the background. A full queue or a concurrent delete only means the
        # file is not prepared yet; the editor offers "Prepare" then.
        from .video import prepare
        try:
            prepare_job = prepare.queue(db(), owner, row)
            _emit_job(prepare_job)
        except (repo.QueueFull, repo.InputUnavailable):
            prepare_job = None
    return jsonify({"media": _media_dict(row), "prepare_job_id": prepare_job}), 201


@bp.get("/media/<mid>")
def get_media(mid):
    m = _media_row(mid, current_owner_id())
    if not m:
        return err("Media not found.", 404)
    return jsonify({"media": _media_dict(m)})


@bp.get("/media/<mid>/file")
def media_file(mid):
    owner = current_owner_id()
    m = _media_row(mid, owner)
    if not m:
        return err("Media not found.", 404)
    try:
        path = storage.resolve_media(m["storage_relpath"], owner, m["project_id"])
    except (PermissionError, ValueError):
        return err("Media not found.", 404)
    if not path.is_file():
        return err("The media file is missing from disk.", 410)
    return send_file(path, mimetype=m["mime"] or None, conditional=True,
                     download_name=m["original_filename"] or path.name,
                     as_attachment=request.args.get("download") == "1")


@bp.get("/projects/<pid>/removed")
def removed_media(pid):
    """Items removed from the project whose files are still on disk."""
    owner = current_owner_id()
    if not _project_row(pid, owner):
        return err("Project not found.", 404)
    rows = db().execute("SELECT * FROM media_assets WHERE project_id=? AND owner_user_id=? AND role='original'"
                        " AND deleted_at IS NOT NULL AND purged_at IS NULL ORDER BY deleted_at DESC",
                        (pid, owner)).fetchall()
    return jsonify({"media": [{**_media_dict(r), "removed_at": r["deleted_at"]} for r in rows]})


@bp.get("/media/<mid>/usage")
def media_usage(mid):
    """What "Delete permanently" would remove and whether anything blocks it."""
    owner = current_owner_id()
    if not (_media_row(mid, owner) or _removed_media_row(mid, owner)):
        return err("Media not found.", 404)
    from . import media_delete
    return jsonify(media_delete.usage(db(), owner, mid))


@bp.delete("/media/<mid>")
def delete_media(mid):
    """Removes the item from the project; the file stays on disk and can be
    restored. With ?permanent=1 the item, its versions and their files are
    deleted for good (refused while a sequence or a running job uses them)."""
    owner = current_owner_id()
    if request.args.get("permanent") == "1":
        if not (_media_row(mid, owner) or _removed_media_row(mid, owner)):
            return err("Media not found.", 404)
        from . import media_delete
        try:
            return jsonify({"ok": True, **media_delete.purge_media(db(), owner, mid)})
        except media_delete.Blocked as exc:
            return jsonify({"ok": False, "error": str(exc), "usage": exc.usage}), 409
        except LookupError:
            return err("Media not found.", 404)
    m = _media_row(mid, owner)
    if not m:
        return err("Media not found.", 404)
    with transaction(db()):
        db().execute("UPDATE media_assets SET deleted_at=? WHERE id=? AND owner_user_id=?",
                     (utcnow(), mid, owner))
        db().execute("UPDATE projects SET cover_media_id=NULL WHERE cover_media_id=? AND owner_user_id=?",
                     (mid, owner))
    return jsonify({"ok": True})


@bp.post("/media/<mid>/restore")
def restore_media(mid):
    owner = current_owner_id()
    m = _removed_media_row(mid, owner)
    # M8 S7-F3: a version is restored with its version row (POST /api/v2/versions/<id>/restore); restoring
    # only its media left it half restored.
    if not m or m["role"] == "version":
        return err("Media not found.", 404)
    try:
        path = storage.resolve_media(m["storage_relpath"], owner, m["project_id"])
    except (PermissionError, ValueError):
        return err("Media not found.", 404)
    if not path.is_file():
        return err("The file is no longer on disk, so it cannot be restored.", 410)
    with transaction(db()):
        db().execute("UPDATE media_assets SET deleted_at=NULL WHERE id=? AND owner_user_id=? AND purged_at IS NULL",
                     (mid, owner))
    return jsonify({"media": _media_dict(_media_row(mid, owner))})


# ── jobs ───────────────────────────────────────────────────────────────────

@bp.get("/jobs")
def list_jobs():
    owner = current_owner_id()
    sql, args = "SELECT * FROM jobs WHERE owner_user_id=?", [owner]
    st = request.args.get("status")
    if st in repo.TERMINAL + repo.ACTIVE + ("queued",):
        sql += " AND status=?"
        args.append(st)
    pid = request.args.get("project_id")
    if _valid_id(pid):
        sql += " AND project_id=?"
        args.append(pid)
    rows = db().execute(sql + " ORDER BY created_at DESC LIMIT 200", args).fetchall()
    return jsonify({"jobs": [repo.job_dict(r) for r in rows]})


@bp.get("/jobs/<jid>")
def get_job(jid):
    owner = current_owner_id()
    if not _valid_id(jid):
        return err("Job not found.", 404)
    r = db().execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?", (jid, owner)).fetchone()
    if not r:
        return err("Job not found.", 404)
    inputs = [x["media_id"] for x in db().execute(
        "SELECT media_id FROM job_inputs WHERE job_id=? ORDER BY position", (jid,))]
    events = [dict(e) for e in db().execute(
        "SELECT ts, status, progress, step, message FROM job_events WHERE job_id=? ORDER BY id", (jid,))]
    return jsonify({"job": repo.job_dict(r, inputs), "events": events})


@bp.post("/jobs/<jid>/cancel")
def cancel_job(jid):
    owner = current_owner_id()
    if not _valid_id(jid):
        return err("Job not found.", 404)
    status = repo.request_cancel(db(), jid, owner)
    if status is None:
        return err("Job not found.", 404)
    if status in repo.ACTIVE:
        procs.kill_job(jid)            # stop this job's FFmpeg immediately
    _emit_job(jid)
    return jsonify({"ok": True, "status": status})


@bp.post("/jobs/<jid>/retry")
def retry(jid):
    owner = current_owner_id()
    if not _valid_id(jid):
        return err("Job not found.", 404)
    try:
        new_id = repo.retry_job(db(), jid, owner)
    except KeyError:
        return err("Job not found.", 404)
    except repo.RetryRefused as exc:
        return jsonify({"error": str(exc), "code": exc.code, **exc.extra}), exc.status
    except repo.InvalidTransition as exc:
        return err(str(exc), 409)
    if _worker:
        _worker.wake()
    _emit_job(new_id)
    j = db().execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?", (new_id, owner)).fetchone()
    # A render (repo.RETRY_IN_PLACE) is retried as the same job: 200 and the same id.
    return jsonify({"ok": True, "job_id": new_id, "same_job": new_id == jid,
                    "job": repo.job_dict(j)}), (200 if new_id == jid else 201)


# ── settings (non-secret preferences only) ─────────────────────────────────

@bp.get("/settings")
def get_settings():
    owner = current_owner_id()
    out = dict(SETTINGS_DEFAULTS)
    for r in db().execute("SELECT key, value_json FROM user_settings WHERE owner_user_id=?", (owner,)):
        if r["key"] in SETTINGS_SCHEMA:
            out[r["key"]] = json.loads(r["value_json"])
    return jsonify({"settings": out})


@bp.put("/settings")
def put_settings():
    owner = current_owner_id()
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return err("Expected a JSON object.")
    for key, val in body.items():
        if key not in SETTINGS_SCHEMA:
            return err(f"Unknown setting '{key}'.")
        typ, allowed = SETTINGS_SCHEMA[key]
        if not isinstance(val, typ) or (allowed and val not in allowed):
            return err(f"Invalid value for '{key}'.")
    with transaction(db()):
        for key, val in body.items():
            db().execute("INSERT INTO user_settings(owner_user_id, key, value_json, updated_at)"
                         " VALUES (?,?,?,?) ON CONFLICT(owner_user_id, key) DO UPDATE SET"
                         " value_json=excluded.value_json, updated_at=excluded.updated_at",
                         (owner, key, json.dumps(val), utcnow()))
    return get_settings()


# ── Home activity ──────────────────────────────────────────────────────────

@bp.get("/activity")
def activity():
    owner = current_owner_id()
    projects = db().execute(
        "SELECT p.*, (SELECT COUNT(*) FROM media_assets m WHERE m.project_id=p.id AND"
        " m.owner_user_id=p.owner_user_id AND m.deleted_at IS NULL) AS media_count"
        " FROM projects p WHERE p.owner_user_id=? AND p.deleted_at IS NULL"
        " ORDER BY p.updated_at DESC LIMIT 8", (owner,)).fetchall()
    jobs = db().execute("SELECT * FROM jobs WHERE owner_user_id=? ORDER BY created_at DESC LIMIT 8",
                        (owner,)).fetchall()
    counts = {r["status"]: r["n"] for r in db().execute(
        "SELECT status, COUNT(*) AS n FROM jobs WHERE owner_user_id=? GROUP BY status", (owner,))}
    return jsonify({"projects": [_project_dict(r, r["media_count"]) for r in projects],
                    "jobs": [repo.job_dict(r) for r in jobs], "job_counts": counts})
