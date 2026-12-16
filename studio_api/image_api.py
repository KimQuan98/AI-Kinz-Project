"""
/api/v2 — Image Studio routes (Phase 2). Same rules as api.py: login
required (enforced globally), owner taken from the session only, ids
validated, CSRF + Origin checked on every state-changing request.

  GET  /api/v2/image/operations
  POST /api/v2/media/<id>/analyze        GET  /api/v2/media/<id>/analysis
  POST /api/v2/media/<id>/plan           (recommended EditPlan from the analysis)
  POST /api/v2/media/<id>/preview        (validated plan → JPEG ≤1280 px, never stored)
  POST /api/v2/media/<id>/edits          (validated plan → image.edit job, 202)
  GET  /api/v2/media/<id>/versions       (the original + its versions, exports and jobs)
  PATCH  /api/v2/versions/<vid>          (rename)
  DELETE /api/v2/versions/<vid>          (remove from project; file kept on disk)
  POST /api/v2/versions/<vid>/restore    (bring one removed version back; M8 S7-F3)
  POST /api/v2/media/<id>/export         (image.export job, 202)
  GET  /api/v2/models                    POST /api/v2/models/<name>/download
  POST /api/v2/models/<name>/remove-superseded   (Whisper bundles, M6)
"""
from __future__ import annotations

import json
import threading
import uuid

import secrets
import shutil

from flask import Blueprint, Response, jsonify, request

from . import models, storage
from . import api as core_api
from .api import NOT_A_JSON_OBJECT, _media_dict, _media_row, _valid_id, db, err, json_object
from .db import transaction, utcnow
from .image import analysis, operations, pipeline, planner
from .image.jobs import validate_export
from .image.engine import EditError, OpContext
from .image.plan import PlanError, describe, media_refs, validate_plan
from .jobs import repository as repo
from .security import current_owner_id

bp = Blueprint("studio_image", __name__, url_prefix="/api/v2")


@bp.get("/image/operations")
def list_operations():
    return jsonify({"operations": operations.registry_json()})


# ── helpers ────────────────────────────────────────────────────────────────

# CPU-heavy synchronous work (analysis, previews) is bounded so a burst of
# requests cannot starve the server.
_heavy = threading.BoundedSemaphore(2)


def _owned_image(mid: str):
    """(row, path) for the caller's live image media, or (None, error response)."""
    owner = current_owner_id()
    m = _media_row(mid, owner)
    if not m:
        return None, err("Image not found.", 404)
    if m["media_type"] != "image":
        return None, err("This item is not an image.", 400)
    try:
        path = storage.resolve_media(m["storage_relpath"], owner, m["project_id"])
    except (PermissionError, ValueError):
        return None, err("Image not found.", 404)
    if not path.is_file():
        return None, err("The image file is missing from disk.", 410)
    return (m, path), None


def _cached_analysis(mid: str, owner: int):
    row = db().execute("SELECT result_json FROM image_analyses WHERE media_id=? AND owner_user_id=?"
                       " AND analyzer_version=?", (mid, owner, analysis.ANALYZER_VERSION)).fetchone()
    return json.loads(row["result_json"]) if row else None


def get_or_run_analysis(mid: str, owner: int, path, force: bool = False) -> dict:
    if not force:
        cached = _cached_analysis(mid, owner)
        import processors
        # Re-run if faces were "not checked" but a detector is installed now.
        stale = cached is not None and cached.get("faces") is None and processors.face_detector_status()[0]
        if cached and not stale:
            return cached
    if not _heavy.acquire(timeout=30):
        raise TimeoutError("The analyser is busy. Try again in a moment.")
    try:
        result = analysis.analyze_path(path)
    finally:
        _heavy.release()
    with transaction(db()):
        db().execute("DELETE FROM image_analyses WHERE media_id=? AND owner_user_id=? AND analyzer_version=?",
                     (mid, owner, analysis.ANALYZER_VERSION))
        db().execute("INSERT INTO image_analyses(id, owner_user_id, media_id, analyzer_version, result_json,"
                     " created_at) VALUES (?,?,?,?,?,?)",
                     (uuid.uuid4().hex, owner, mid, analysis.ANALYZER_VERSION, json.dumps(result), utcnow()))
    return result


# ── analysis ───────────────────────────────────────────────────────────────

@bp.post("/media/<mid>/analyze")
def analyze_media(mid):
    found, error = _owned_image(mid)
    if error:
        return error
    m, path = found
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    force = body.get("refresh", False)
    if force is None:
        force = False
    if not isinstance(force, bool):
        return err("refresh must be true or false.", 400)
    try:
        result = get_or_run_analysis(m["id"], current_owner_id(), path, force=force)
    except TimeoutError as exc:
        return err(str(exc), 503)
    except Exception as exc:  # noqa: BLE001 — unreadable/corrupt image
        return err(f"The image could not be analysed ({type(exc).__name__}).", 422)
    return jsonify({"analysis": result})


@bp.get("/media/<mid>/analysis")
def get_analysis(mid):
    found, error = _owned_image(mid)
    if error:
        return error
    # Not analysed yet is a normal state, not an error: {"analysis": null}.
    return jsonify({"analysis": _cached_analysis(found[0]["id"], current_owner_id())})


def media_checker(owner: int, project_id):
    """media_ok() for plan validation: a live image owned by this user and in
    the same project as the image being edited (e.g. a background picture).
    Policy: a plan may only reference media from its own project, so a
    project is self-contained and never depends on another project's files."""
    def ok(mid: str) -> bool:
        r = _media_row(mid, owner)
        return bool(r and r["media_type"] == "image" and project_id
                    and r["project_id"] == project_id)
    return ok


def parse_plan(body, owner: int, project_id) -> dict:
    """Validate a plan from a request body; raises PlanError."""
    if not isinstance(body, dict) or "plan" not in body:
        raise PlanError("Missing 'plan'.")
    return validate_plan(body["plan"], media_ok=media_checker(owner, project_id))


# ── recommendations ────────────────────────────────────────────────────────

@bp.post("/media/<mid>/plan")
def recommend_plan(mid):
    found, error = _owned_image(mid)
    if error:
        return error
    m, path = found
    owner = current_owner_id()
    try:
        result = get_or_run_analysis(m["id"], owner, path)
    except TimeoutError as exc:
        return err(str(exc), 503)
    except Exception as exc:  # noqa: BLE001
        return err(f"The image could not be analysed ({type(exc).__name__}).", 422)
    plan = planner.build_plan(result)
    if plan["steps"]:
        # Same validator as user plans — the planner gets no special trust.
        plan = validate_plan(plan, media_ok=media_checker(owner, m["project_id"]), require_enabled=False)
    return jsonify({"plan": plan, "summary": result["summary"]})


# ── preview ────────────────────────────────────────────────────────────────

@bp.post("/media/<mid>/preview")
def preview(mid):
    found, error = _owned_image(mid)
    if error:
        return error
    m, path = found
    owner = current_owner_id()
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    try:
        plan = validate_plan(body.get("plan"), media_ok=media_checker(owner, m["project_id"]),
                             require_enabled=False)
    except PlanError as exc:
        return err(str(exc), 422)

    def resolve(ref: str):
        r = _media_row(ref, owner)
        if not r or r["media_type"] != "image" or r["project_id"] != m["project_id"]:
            raise EditError("A referenced image is not available.")
        return storage.resolve_media(r["storage_relpath"], owner, r["project_id"])

    if not _heavy.acquire(timeout=20):
        return err("Previews are busy. Try again in a moment.", 503)
    work = storage.tmp_root() / f"preview_{secrets.token_hex(8)}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        data = pipeline.render_preview(path, plan, OpContext(tmp_dir=work, resolve_media=resolve))
    except EditError as exc:
        return err(str(exc), 422)
    except Exception as exc:  # noqa: BLE001
        return err(f"The preview could not be rendered ({type(exc).__name__}).", 422)
    finally:
        _heavy.release()
        shutil.rmtree(work, ignore_errors=True)
    resp = Response(data, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ── apply edits (job) and versions ─────────────────────────────────────────

def _source_of(m, owner: int):
    """(source original id, parent version id) for an editable image, or None."""
    if m["role"] == "original":
        return m["id"], None
    if m["role"] == "version":
        v = db().execute("SELECT id, source_media_id FROM versions WHERE output_media_id=? AND"
                         " owner_user_id=? AND deleted_at IS NULL", (m["id"], owner)).fetchone()
        if v:
            return v["source_media_id"], v["id"]
    return None


@bp.post("/media/<mid>/edits")
def apply_edits(mid):
    found, error = _owned_image(mid)
    if error:
        return error
    m, _path = found
    owner = current_owner_id()
    if not m["project_id"]:
        return err("Only images inside a project can be edited.", 400)
    src = _source_of(m, owner)
    if not src:
        return err("Only originals and edited versions can be edited.", 400)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    try:
        plan = parse_plan(body, owner, m["project_id"])
    except PlanError as exc:
        return err(str(exc), 422)
    label = body.get("label")
    if label is not None and (not isinstance(label, str) or len(label) > 120):
        return err("Label must be text of at most 120 characters.", 422)
    refs = [r for r in dict.fromkeys(media_refs(plan)) if r != m["id"]]
    cfg = {"plan": plan, "label": (label or describe(plan)).strip()[:120],
           "source_media_id": src[0], "parent_version_id": src[1]}
    job_id = repo.create_job(db(), owner, "image.edit", cfg, [m["id"], *refs], m["project_id"],
                             retry_safe=True)
    if core_api._worker:
        core_api._worker.wake()
    from . import sockets
    sockets.emit_job(job_id)
    row = db().execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return jsonify({"job": repo.job_dict(row)}), 202


def _version_dict(v, media_row) -> dict:
    return {"id": v["id"], "label": v["label"], "created_at": v["created_at"],
            "parent_version_id": v["parent_version_id"], "job_id": v["created_by_job_id"],
            "plan": json.loads(v["plan_json"]), "media": _media_dict(media_row)}


@bp.get("/media/<mid>/versions")
def list_versions(mid):
    found, error = _owned_image(mid)
    if error:
        return error
    m, _ = found
    owner = current_owner_id()
    src = _source_of(m, owner)
    if not src:
        return err("This image has no version history.", 400)
    original = _media_row(src[0], owner)
    if not original:
        return err("The original image was removed from the project.", 404)
    rows = db().execute(
        "SELECT v.*, m.id AS mid FROM versions v JOIN media_assets m"
        " ON m.id=v.output_media_id AND m.owner_user_id=v.owner_user_id"
        " WHERE v.source_media_id=? AND v.owner_user_id=? AND v.deleted_at IS NULL"
        " AND m.deleted_at IS NULL ORDER BY v.created_at", (src[0], owner)).fetchall()
    versions = [_version_dict(v, _media_row(v["mid"], owner)) for v in rows]
    jobs = db().execute(
        "SELECT * FROM jobs WHERE owner_user_id=? AND type IN ('image.edit','image.export')"
        " AND json_extract(config_json, '$.source_media_id')=?"
        " AND (status IN ('queued','validating','scheduled','processing')"
        "      OR (status IN ('failed','interrupted') AND finished_at >= datetime('now','-1 day')))"
        " ORDER BY created_at DESC LIMIT 10", (owner, src[0])).fetchall()
    family = [src[0]] + [v["media"]["id"] for v in versions]
    marks = ",".join("?" * len(family))
    exports = db().execute(
        f"SELECT * FROM media_assets WHERE owner_user_id=? AND role='export' AND deleted_at IS NULL"
        f" AND parent_media_id IN ({marks}) ORDER BY created_at DESC LIMIT 50", (owner, *family)).fetchall()
    return jsonify({"original": _media_dict(original), "versions": versions,
                    "removed_versions": _removed_versions(src[0], owner),
                    "exports": [dict(_media_dict(e), parent_media_id=e["parent_media_id"]) for e in exports],
                    "jobs": [repo.job_dict(j) for j in jobs]})


def _version_file(media_row, owner: int):
    """The version's file on disk, or None (unsafe path or file gone)."""
    try:
        path = storage.resolve_media(media_row["storage_relpath"], owner, media_row["project_id"])
    except (PermissionError, ValueError):
        return None
    return path if path.is_file() else None


def _removed_versions(source_id: str, owner: int) -> list:
    """M8 S7-F3: the removed (not purged) versions of an original whose files are still on disk,
    newest removal first. Purged media (a permanent delete) is never listed, nor a version whose media is
    not in the original's project, nor anything while the original or the project is removed (the same
    rules as the restore, so the list never offers what the restore refuses)."""
    rows = db().execute(
        "SELECT v.*, m.id AS mid FROM versions v JOIN media_assets m"
        " ON m.id=v.output_media_id AND m.owner_user_id=v.owner_user_id AND m.role='version'"
        " JOIN media_assets o ON o.id=v.source_media_id AND o.owner_user_id=v.owner_user_id"
        " AND o.role='original' AND o.project_id=m.project_id AND o.deleted_at IS NULL AND o.purged_at IS NULL"
        " JOIN projects p ON p.id=m.project_id AND p.owner_user_id=v.owner_user_id AND p.deleted_at IS NULL"
        " WHERE v.source_media_id=? AND v.owner_user_id=? AND v.deleted_at IS NOT NULL"
        " AND m.purged_at IS NULL ORDER BY v.deleted_at DESC, v.created_at DESC", (source_id, owner)).fetchall()
    out = []
    for v in rows:
        m = db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=?", (v["mid"], owner)).fetchone()
        if _version_file(m, owner) is not None:
            out.append(dict(_version_dict(v, m), removed_at=v["deleted_at"]))
    return out


def _version_row(vid: str, owner: int):
    if not _valid_id(vid):
        return None
    return db().execute("SELECT * FROM versions WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (vid, owner)).fetchone()


@bp.patch("/versions/<vid>")
def rename_version(vid):
    owner = current_owner_id()
    v = _version_row(vid, owner)
    if not v:
        return err("Version not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    label = body.get("label")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 120:
        return err("Label must be 1-120 characters.", 422)
    with transaction(db()):
        db().execute("UPDATE versions SET label=? WHERE id=? AND owner_user_id=?", (label.strip(), vid, owner))
    return jsonify({"ok": True, "label": label.strip()})


@bp.delete("/versions/<vid>")
def delete_version(vid):
    """Removes the version from the project. The file stays on disk and the
    original is never touched; later versions made from it keep working."""
    owner = current_owner_id()
    v = _version_row(vid, owner)
    if not v:
        return err("Version not found.", 404)
    now = utcnow()
    with transaction(db()):
        db().execute("UPDATE versions SET deleted_at=? WHERE id=? AND owner_user_id=?", (now, vid, owner))
        db().execute("UPDATE media_assets SET deleted_at=? WHERE id=? AND owner_user_id=? AND role='version'",
                     (now, v["output_media_id"], owner))
    return jsonify({"ok": True})


@bp.post("/versions/<vid>/restore")
def restore_version(vid):
    """M8 S7-F3: brings one removed version back, with the same id, label, parent and file. Refused
    (404) for another account, a live or unknown version, an original, a purged version, a version whose
    source is not an original of the same owner and project, and while the original or the project is
    removed; 410 when the file is no longer on disk."""
    owner = current_owner_id()
    if not _valid_id(vid):
        return err("Version not found.", 404)
    v = db().execute("SELECT * FROM versions WHERE id=? AND owner_user_id=? AND deleted_at IS NOT NULL",
                     (vid, owner)).fetchone()
    m = v and db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=? AND role='version'"
                           " AND purged_at IS NULL", (v["output_media_id"], owner)).fetchone()
    if not v or not m:
        return err("Version not found.", 404)
    # The original and the version's media must belong to the same owner and project, checked here rather
    # than left to how versions are made (S7-F3 review, correction 4). Owner: every query is by owner.
    src = db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=?",
                       (v["source_media_id"], owner)).fetchone()
    if not src or src["role"] != "original" or src["project_id"] != m["project_id"] or src["purged_at"]:
        return err("Version not found.", 404)
    if src["deleted_at"] or not db().execute(
            "SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
            (m["project_id"], owner)).fetchone():
        return err("The original image was removed from the project. Restore it first.", 404)
    if _version_file(m, owner) is None:
        return err("The file is no longer on disk, so it cannot be restored.", 410)
    with transaction(db()):
        done = db().execute("UPDATE versions SET deleted_at=NULL WHERE id=? AND owner_user_id=?"
                            " AND deleted_at IS NOT NULL", (vid, owner)).rowcount
        if done == 1:
            db().execute("UPDATE media_assets SET deleted_at=NULL WHERE id=? AND owner_user_id=? AND role='version'"
                         " AND purged_at IS NULL", (m["id"], owner))
    if done != 1:                       # restored (or purged) by another request in the meantime
        return err("Version not found.", 404)
    v = db().execute("SELECT * FROM versions WHERE id=? AND owner_user_id=?", (vid, owner)).fetchone()
    return jsonify({"version": _version_dict(v, _media_row(m["id"], owner))})


@bp.post("/media/<mid>/export")
def export_image(mid):
    found, error = _owned_image(mid)
    if error:
        return error
    m, _ = found
    owner = current_owner_id()
    src = _source_of(m, owner)
    if not src or not m["project_id"]:
        return err("Only originals and versions in a project can be exported.", 400)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    try:
        opts = validate_export(body)
    except ValueError as exc:
        return err(str(exc), 422)
    job_id = repo.create_job(db(), owner, "image.export", {"export": opts, "source_media_id": src[0]},
                             [m["id"]], m["project_id"], retry_safe=True)
    if core_api._worker:
        core_api._worker.wake()
    from . import sockets
    sockets.emit_job(job_id)
    row = db().execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return jsonify({"job": repo.job_dict(row)}), 202


# ── allow-listed model downloads ───────────────────────────────────────────

@bp.get("/models")
def list_models():
    return jsonify({"models": models.all_status()})


@bp.post("/models/<name>/download")
def download_model(name):
    """Start a user-requested download of one allow-listed model or bundle
    (by name only: no URL, path or file name ever comes from the request)."""
    if name in models.BUNDLES:
        result = models.start_bundle_download(name)
        return jsonify({"ok": True, **result, "model": models.bundle_status(name)}), 202
    if name not in models.MODELS:
        return err("Unknown model.", 404)
    result = models.start_download(name)
    return jsonify({"ok": True, **result, "model": models.status(name)}), 202


@bp.post("/models/<name>/remove-superseded")
def remove_superseded_model(name):
    """Delete folders of a bundle whose digest is not the current one (M6 §2.2)."""
    if name not in models.BUNDLES:
        return err("Unknown model.", 404)
    n = models.remove_superseded(name)
    return jsonify({"ok": True, "removed": n, "model": models.bundle_status(name)})
