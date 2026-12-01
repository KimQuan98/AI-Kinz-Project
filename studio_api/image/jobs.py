"""
Image Studio job types, registered with the Phase 1 job runner (no second
queue):

  image.edit    input: the image to edit (+ any background images the plan
                references) → output: a new version (role=version) plus a
                versions row, written in the same transaction.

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
    """media id → path, limited to this job's own (owner-checked) inputs."""
    items = dict(ctx.input_items())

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


def register() -> None:
    register_job_type(JobType(
        name="image.edit", handler=_edit_handler, output_media_type="image",
        output_role="version", storage_kind="versions", retry_safe=True,
        on_commit=_edit_commit, link_parent=True, name_stem=_stem))
