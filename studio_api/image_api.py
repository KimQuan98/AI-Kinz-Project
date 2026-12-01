"""
/api/v2 — Image Studio routes (Phase 2). Same rules as api.py: login
required (enforced globally), owner taken from the session only, ids
validated, CSRF + Origin checked on every state-changing request.

  GET  /api/v2/image/operations
  GET  /api/v2/models                    POST /api/v2/models/<name>/download
"""
from __future__ import annotations

from flask import Blueprint, jsonify

from . import models
from .api import err
from .image import operations

bp = Blueprint("studio_image", __name__, url_prefix="/api/v2")


@bp.get("/image/operations")
def list_operations():
    return jsonify({"operations": operations.registry_json()})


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
