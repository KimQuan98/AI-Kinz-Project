"""
video.preview — Rendered preview of a saved sequence revision (PHASE3_PLAN.md
§4.6). Light lane, data output: the file lives in the preview cache
(<data>/cache/previews/<owner>/<key>.mp4), never in the project and never as
a media row; the job's result names it.

It shows the real timeline result — every visible video track, transitions,
effects, transforms and crop, the audio mix with ducking, denoise and
loudness, and burned-in captions — rendered by the same compiler and runner
as the final render, from the preview copies (proxies) where they exist and
the originals otherwise, at 540 lines (H.264, 10-second segments). Only
segments whose inputs changed are rendered again; the rest come from the
cache. The sound is always mixed from the originals.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from ..db import transaction
from ..jobs import procs, repository as repo
from ..jobs.runner import JobContext, JobType, register_job_type
from . import compiler, render, render_job as rj, sequences as seqs
from .timebase import frame_of

TYPE = "video.preview"


def _handler(ctx: JobContext) -> dict:
    conn = ctx.worker.conn
    cfg = ctx.config
    try:
        row, doc = rj.load_revision(conn, ctx.owner_id, cfg["sequence_id"], int(cfg["revision"]))
        if row["project_id"] != ctx.project_id:
            raise rj.RenderRefused("The sequence moved to another project.")
        envelope = rj.ducking(conn, ctx.owner_id, doc)
        floors = rj.noise_floors(conn, ctx.owner_id, doc)
        settings = {"format": "mp4_h264", "captions": "burn", "loudness": "sequence",
                    "range": cfg.get("range")}
        if settings["range"] is not None:
            f0, f1 = settings["range"]
            if not 0 <= f0 < f1 <= compiler.total_frames(doc):
                raise rj.RenderRefused("The preview range is outside the sequence.")
    except rj.RenderRefused as exc:
        raise RuntimeError(str(exc)) from None
    ctx.progress(1, "Reading the files")
    files = rj.files_for(conn, ctx.owner_id, doc, use_proxies=True)
    cache = render.cache_dir("previews", ctx.owner_id)
    env = rj.job_env(ctx, cache)
    try:
        out, stats = rj.produce(env, doc, settings, files, envelope, floors, preview=True)
    except render.RenderError as exc:
        if exc.code == "cancelled" or ctx.cancelled():
            raise procs.JobCancelled() from None
        raise RuntimeError(str(exc)) from None
    key = render.canonical_key({"preview": [render.RENDER_VERSION, compiler.COMPILER_VERSION],
                                "segments": stats.get("segment_keys"), "audio": (stats.get("audio") or {}).get("key"),
                                "range": stats["range"]})
    final = cache / f"{key}.mp4"
    if final.is_file():
        # Same key, same content: it only ever appears by an atomic rename, so it is whole. Keep it — a
        # player may be reading it, and on Windows an open file cannot be replaced.
        out.unlink(missing_ok=True)
        render._touch(final)
    else:
        os.replace(out, final)
    keep = {final.name, *(f"{k}.mp4" for k in stats.get("segment_keys", []))}
    try:
        render.evict(cache, render.cache_limit_bytes("previews"), keep)
    except OSError:
        pass
    ctx.log(f"preview done key={key[:16]} reused={stats.get('reused')} rendered={stats.get('rendered')}")
    return {"key": key, "url": f"/api/v2/previews/{key}", "sequence_id": cfg["sequence_id"],
            "revision": int(cfg["revision"]), "range": stats["range"], "frames": stats["frames"],
            "duration_us": stats["duration_us"], "width": stats.get("width"), "height": stats.get("height"),
            "segments": stats.get("segments"), "reused": stats.get("reused"), "rendered": stats.get("rendered"),
            "proxies_used": files.proxies_used, "audio_reused": (stats.get("audio") or {}).get("reused")}


def _on_commit(conn, job_row, result: dict) -> dict:
    """The preview is a cache file; nothing else is stored. A sequence deleted meanwhile fails the job."""
    cfg = json.loads(job_row["config_json"])
    if not seqs.get(conn, job_row["owner_user_id"], cfg["sequence_id"]):
        raise RuntimeError("The sequence was deleted while its preview was rendered.")
    return result


JOB = JobType(name=TYPE, handler=_handler, output_media_type=None, lane="light", on_commit=_on_commit)


def register() -> None:
    register_job_type(JOB)


def queue(conn, owner: int, sid: str, revision, rng_us) -> str:
    """Validate and queue a preview (one waiting or running per sequence and revision and range)."""
    if isinstance(revision, bool) or not isinstance(revision, int) or revision <= 0:
        raise rj.RenderRefused("revision must be a saved revision number.")
    row, doc = rj.load_revision(conn, owner, sid, revision)
    rj.ducking(conn, owner, doc)
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    rng = None
    if rng_us is not None:
        if not isinstance(rng_us, dict) or set(rng_us) != {"in_us", "out_us"} or \
                any(isinstance(v, bool) or not isinstance(v, int) for v in rng_us.values()):
            raise rj.RenderRefused("The range is {in_us, out_us} in whole microseconds.")
        f0, f1 = frame_of(rng_us["in_us"], N, D), frame_of(rng_us["out_us"], N, D)
        total = compiler.total_frames(doc)
        f0, f1 = max(0, f0), min(total, f1)
        if f1 <= f0:
            raise rj.RenderRefused("The range must lie inside the sequence and last at least one frame.")
        rng = [f0, f1]
    cfg = {"sequence_id": sid, "revision": revision, "range": rng}
    with transaction(conn):
        for j in conn.execute(f"SELECT id, config_json FROM jobs WHERE owner_user_id=? AND type=? AND status IN"
                              f" ('queued',{','.join(repr(s) for s in repo.ACTIVE)})", (owner, TYPE)):
            if json.loads(j["config_json"]) == cfg:
                return j["id"]
        if not seqs.pin(conn, owner, sid, revision):
            raise rj.RenderRefused("That revision of the sequence does not exist.", code="no_revision", status=404)
        from .timeline import media_refs
        return repo.create_job_in_tx(conn, owner, TYPE, cfg, media_refs(doc), row["project_id"])


def preview_path(owner: int, key: str) -> Optional[Path]:
    if not isinstance(key, str) or len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
        return None
    p = render.cache_dir("previews", owner) / f"{key}.mp4"
    return p if p.is_file() else None
