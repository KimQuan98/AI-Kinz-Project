"""
Image Studio job types, registered with the Phase 1 job runner (no second
queue):

  image.edit    input: the image to edit (+ any background images the plan
                references) → output: a new version (role=version) plus a
                versions row, written in the same transaction.
  image.export  input: an original or version → output: an export file
                (role=export) in the chosen format/quality/size.

Job config (set by the API after validation):
  {"plan": EditPlan, "label": str, "source_media_id": original id,
   "parent_version_id": id | None}
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from .. import config
from ..db import utcnow
from ..jobs.runner import JobContext, JobType, register_job_type
from . import pipeline
from .engine import EditError, OpContext
from .plan import validate_plan


def _resolver(ctx: JobContext):
    """media id → path, limited to this job's own (owner-checked) inputs,
    which must all belong to the job's project (checked again at run time)."""
    items = dict(ctx.input_items())
    outside = ctx.worker.conn.execute(
        "SELECT COUNT(*) FROM job_inputs i JOIN media_assets m"
        " ON m.id=i.media_id AND m.owner_user_id=i.owner_user_id"
        " WHERE i.job_id=? AND (m.project_id IS NULL OR m.project_id IS NOT ?)",
        (ctx.job_id, ctx.project_id)).fetchone()[0]
    if outside:
        raise EditError("A referenced image belongs to another project.")

    def resolve(mid: str) -> Path:
        if mid not in items:
            raise EditError("A referenced image is not part of this job.")
        return items[mid]
    return resolve, items


def _edit_handler(ctx: JobContext) -> Path:
    cfg = ctx.config
    resolve, items = _resolver(ctx)
    if not items:
        raise EditError("The image to edit is missing.")
    first_id = next(iter(items))
    # Re-validate at run time: availability can change between submit and run,
    # and only this job's own inputs may be referenced.
    plan = validate_plan(cfg["plan"], media_ok=lambda mid: mid in items and mid != first_id)
    st = pipeline.load_state(items[first_id], max_pixels=config.MAX_EDIT_PIXELS)
    ctx.progress(2, "Loading image")
    n_hint = max(1, len([s for s in plan["steps"] if s["enabled"]]))

    def progress(i, n, label):
        ctx.progress(5 + 90 * i / max(n, n_hint), label)

    st = pipeline.run_plan(st, plan, OpContext(tmp_dir=ctx.tmp_dir, resolve_media=resolve),
                           progress=progress, cancelled=ctx.cancelled)
    return pipeline.save_state(st, ctx.tmp_dir / "result")


def _edit_commit(conn, row, media_id: str) -> None:
    cfg = json.loads(row["config_json"])
    conn.execute(
        "INSERT INTO versions(id, owner_user_id, project_id, source_media_id, parent_version_id,"
        " output_media_id, label, plan_json, created_by_job_id, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (uuid.uuid4().hex, row["owner_user_id"], row["project_id"], cfg["source_media_id"],
         cfg.get("parent_version_id"), media_id, (cfg.get("label") or "")[:120],
         json.dumps(cfg["plan"]), row["id"], utcnow()))
    conn.execute("UPDATE projects SET updated_at=? WHERE id=? AND owner_user_id=?",
                 (utcnow(), row["project_id"], row["owner_user_id"]))


def _stem(ctx: JobContext) -> str:
    row = ctx.worker.conn.execute(
        "SELECT original_filename FROM media_assets WHERE id=? AND owner_user_id=?",
        (ctx.config.get("source_media_id"), ctx.owner_id)).fetchone()
    base = Path((row["original_filename"] if row else None) or "image").stem
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", base).strip("_")[:60] or "image"
    return f"{base}_edit"


# ── export ─────────────────────────────────────────────────────────────────

EXPORT_FORMATS = ("jpg", "png", "webp", "tiff")


def validate_export(body: dict) -> dict:
    """Export options from a request body; raises ValueError with a user message."""
    if not isinstance(body, dict):
        raise ValueError("Expected a JSON object.")
    extra = set(body) - {"format", "quality", "max_long_side", "strip_metadata"}
    if extra:
        raise ValueError(f"Unknown export option(s): {', '.join(sorted(extra))}.")
    fmt = body.get("format", "jpg")
    if fmt not in EXPORT_FORMATS:
        raise ValueError(f"Format must be one of {', '.join(EXPORT_FORMATS)}.")
    q = body.get("quality", 92)
    if isinstance(q, bool) or not isinstance(q, int) or not 60 <= q <= 100:
        raise ValueError("Quality must be a whole number from 60 to 100.")
    mls = body.get("max_long_side")
    if mls is not None and (isinstance(mls, bool) or not isinstance(mls, int) or not 64 <= mls <= 20000):
        raise ValueError("Maximum size must be between 64 and 20000 pixels.")
    strip = body.get("strip_metadata", False)
    if not isinstance(strip, bool):
        raise ValueError("strip_metadata must be true or false.")
    return {"format": fmt, "quality": q, "max_long_side": mls, "strip_metadata": strip}


def _export_handler(ctx: JobContext) -> Path:
    import numpy as np
    from dataclasses import replace
    opts = ctx.config["export"]
    items = ctx.input_items()
    if not items:
        raise EditError("The image to export is missing.")
    ctx.progress(10, "Loading image")
    st = pipeline.load_state(items[0][1])
    fmt = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "tiff": "TIFF"}[opts["format"]]
    if st.alpha is not None and fmt == "JPEG":
        # JPEG has no transparency: flatten onto white, as most editors do.
        a = st.alpha[..., None].astype(np.float32) / 255.0
        rgb = np.clip(st.rgb.astype(np.float32) * a + 255.0 * (1 - a), 0, 255).round().astype(np.uint8)
        st = replace(st, rgb=rgb, alpha=None)
    ctx.progress(50, f"Writing {opts['format'].upper()}")
    return pipeline.save_state(st, ctx.tmp_dir / "export", fmt=fmt, quality=opts["quality"],
                               strip_metadata=opts["strip_metadata"], max_long_side=opts["max_long_side"])


def _export_stem(ctx: JobContext) -> str:
    return _stem(ctx)[: -len("_edit")] + "_export"


def register() -> None:
    register_job_type(JobType(
        name="image.edit", handler=_edit_handler, output_media_type="image",
        output_role="version", storage_kind="versions", retry_safe=True,
        on_commit=_edit_commit, link_parent=True, name_stem=_stem))
    register_job_type(JobType(
        name="image.export", handler=_export_handler, output_media_type="image",
        output_role="export", storage_kind="exports", retry_safe=True,
        link_parent=True, name_stem=_export_stem))
