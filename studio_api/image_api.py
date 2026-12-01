"""
/api/v2 — Image Studio routes (Phase 2). Same rules as api.py: login
required (enforced globally), owner taken from the session only, ids
validated, CSRF + Origin checked on every state-changing request.

  GET  /api/v2/image/operations
  POST /api/v2/media/<id>/analyze        GET  /api/v2/media/<id>/analysis
  POST /api/v2/media/<id>/plan           (recommended EditPlan from the analysis)
  GET  /api/v2/models                    POST /api/v2/models/<name>/download
"""
from __future__ import annotations

import json
import threading
import uuid

from flask import Blueprint, jsonify, request

from . import models, storage
from .api import _media_row, db, err
from .db import transaction, utcnow
from .image import analysis, operations, planner
from .image.plan import PlanError, validate_plan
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
    force = bool((request.get_json(silent=True) or {}).get("refresh"))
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
    cached = _cached_analysis(found[0]["id"], current_owner_id())
    if not cached:
        return err("This image has not been analysed yet.", 404)
    return jsonify({"analysis": cached})


def media_checker(owner: int):
    """media_ok() for plan validation: a live image owned by this user."""
    def ok(mid: str) -> bool:
        r = _media_row(mid, owner)
        return bool(r and r["media_type"] == "image")
    return ok


def parse_plan(body, owner: int) -> dict:
    """Validate a plan from a request body; raises PlanError."""
    if not isinstance(body, dict) or "plan" not in body:
        raise PlanError("Missing 'plan'.")
    return validate_plan(body["plan"], media_ok=media_checker(owner))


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
        plan = validate_plan(plan, media_ok=media_checker(owner), require_enabled=False)
    return jsonify({"plan": plan, "summary": result["summary"]})


# ── allow-listed model downloads ───────────────────────────────────────────

@bp.get("/models")
def list_models():
    return jsonify({"models": models.all_status()})


@bp.post("/models/<name>/download")
def download_model(name):
    if name not in models.MODELS:
        return err("Unknown model.", 404)
    result = models.start_download(name)
    return jsonify({"ok": True, **result, "model": models.status(name)}), 202
