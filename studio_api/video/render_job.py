"""
video.render — the final render of a saved sequence revision into the
project's exports (PHASE3_PLAN.md §2.5, §4, §4.7). Heavy lane, media output.
Also the preparation shared with video.preview (preview_job.py).

Submission (queue):
  * the revision must exist; it is pinned in the same transaction as the job,
    so history pruning can never remove what a render refers to;
  * the stored document is validated again against a strict media lookup:
    every file the caller's own, live (not removed), in the sequence's project;
  * render settings are a closed schema (validate_settings);
  * configured ducking needs the analysis of the dialogue it follows
    (409 needs_analysis, M6 plan §6.3), as the audio graph refuses otherwise;
  * job_inputs list every file, so the runner's own checks (and a permanent
    delete, which cancels jobs using a file) apply.
Execution re-reads the immutable revision and repeats every check.
Output: video (MP4 H.264/H.265, WebM VP9, MOV ProRes), audio (M4A, WAV, MP3)
or a GIF; checked (render.check_output) in the job's tmp folder, then the
runner moves it atomically into exports/ and inserts the media row; on_commit
writes the `renders` row in the same transaction.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .. import storage
from ..db import transaction, utcnow
from ..jobs import procs, repository as repo
from ..jobs.runner import JobContext, JobType, register_job_type
from . import audiograph, compiler, render, sequences as seqs
from .timebase import frame_of, time_of
from .timeline import LOUDNESS, MediaFacts, TimelineError, media_refs, validate_timeline

TYPE = "video.render"
RESOLUTIONS = ("sequence", 2160, 1080, 720, 480)
CAPTIONS = ("burn", "soft", "none")
QUALITIES = ("high", "standard", "small")
SETTING_KEYS = ("format", "quality", "resolution", "range", "captions", "loudness")
PREVIEW_SHORT_SIDE = 540


class RenderRefused(ValueError):
    """A render (or preview) that cannot be made; `code` for the API, `extra` for the client."""

    def __init__(self, message: str, code: str = "invalid", status: int = 422, **extra):
        super().__init__(message)
        self.code, self.status, self.extra = code, status, extra


# ── settings ───────────────────────────────────────────────────────────────

def validate_settings(raw, doc: dict) -> dict:
    """The closed render-settings schema → a normalised copy (range in timeline frames)."""
    if not isinstance(raw, dict):
        raise RenderRefused("Render settings must be an object.")
    extra = set(raw) - set(SETTING_KEYS)
    if extra:
        raise RenderRefused(f"Unknown render setting '{sorted(extra)[0]}'.")
    fmt = raw.get("format", "mp4_h264")
    if not isinstance(fmt, str) or fmt not in render.FORMATS:
        raise RenderRefused("Unknown output format.")
    spec = render.FORMATS[fmt]
    quality = raw.get("quality", "standard")
    if quality not in QUALITIES:
        raise RenderRefused("Quality must be high, standard or small.")
    if fmt != "mp4_h264":
        quality = None                                  # only H.264 has presets (§4.7)
    res = raw.get("resolution", "sequence")
    if res not in RESOLUTIONS:
        raise RenderRefused("Resolution must be the sequence size, 2160, 1080, 720 or 480.")
    caps = raw.get("captions", "none")
    if caps not in CAPTIONS:
        raise RenderRefused("Captions must be burn, soft or none.")
    if spec["video"] is None and caps != "none":
        raise RenderRefused("An audio file has no captions: choose 'none'.")
    if fmt == "gif" and caps == "soft":
        raise RenderRefused("A GIF cannot carry subtitles: burn them in or choose 'none'.")
    loud = raw.get("loudness", "sequence")
    if loud not in ("sequence",) + LOUDNESS:
        raise RenderRefused("Loudness must be 'sequence', 'off', -14, -16 or -23 LUFS.")
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    total = compiler.total_frames(doc)
    rng = raw.get("range")
    if rng is None:
        f0, f1 = 0, total
    else:
        if not isinstance(rng, dict) or set(rng) != {"in_us", "out_us"} or \
                any(isinstance(rng[k], bool) or not isinstance(rng[k], int) for k in rng):
            raise RenderRefused("The range is {in_us, out_us} in whole microseconds.")
        f0, f1 = frame_of(rng["in_us"], N, D), frame_of(rng["out_us"], N, D)
        if not 0 <= f0 < f1 <= total:
            raise RenderRefused("The range must lie inside the sequence and last at least one frame.")
    if spec["video"] is not None:
        w, h = output_dims(doc, fmt, res)
        if w * h > render.MAX_OUTPUT_PIXELS:
            raise RenderRefused("The output would be larger than 4K.")
    if fmt == "gif" and (f1 - f0) * D / N > render.GIF_MAX_S + 1e-9:
        raise RenderRefused(f"A GIF lasts at most {render.GIF_MAX_S} seconds: set an in/out range.")
    return {"format": fmt, "quality": quality, "resolution": res, "range": [f0, f1] if rng is not None else None,
            "captions": caps, "loudness": loud}


def output_dims(doc: dict, fmt: str, resolution) -> Tuple[int, int]:
    if fmt == "gif":
        W, H = doc["settings"]["width"], doc["settings"]["height"]
        k = min(1.0, render.GIF_MAX_PX / max(W, H))
        return compiler._even(W * k), compiler._even(H * k)
    return compiler.output_size(doc, resolution)


def range_of(doc: dict, settings: dict) -> Tuple[int, int]:
    return tuple(settings["range"]) if settings.get("range") else (0, compiler.total_frames(doc))


# ── loading a frozen revision ──────────────────────────────────────────────

def _facts(row) -> MediaFacts:
    try:
        probe = json.loads(row["probe_json"] or "{}")
    except ValueError:
        probe = {}
    if row["media_type"] == "image":
        return MediaFacts("image", None, False, False)
    return MediaFacts(row["media_type"], int(round((row["duration_s"] or 0) * 1_000_000)),
                      bool(probe.get("video")) and row["media_type"] == "video", bool(probe.get("audio")),
                      (probe.get("audio") or {}).get("channels"))


def strict_lookup(conn, owner: int, project_id: str):
    """Media the caller owns, in this project, live (not removed, not deleted permanently)."""
    def lookup(mid: str):
        r = conn.execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=? AND project_id=?"
                         " AND deleted_at IS NULL AND purged_at IS NULL", (mid, owner, project_id)).fetchone()
        if not r or r["media_type"] not in ("video", "audio", "image"):
            return None
        return _facts(r)
    return lookup


def load_revision(conn, owner: int, sid: str, revision: int):
    """(sequence row, validated document) of a stored revision, every reference re-checked."""
    row = seqs.get(conn, owner, sid)
    if not row:
        raise RenderRefused("Sequence not found.", code="not_found", status=404)
    if not conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (row["project_id"], owner)).fetchone():
        raise RenderRefused("Sequence not found.", code="not_found", status=404)
    raw = seqs.revision_doc(conn, owner, sid, revision)
    if raw is None:
        raise RenderRefused("That revision of the sequence does not exist.", code="no_revision", status=404)
    try:
        doc, _dur, _warn = validate_timeline(raw, strict_lookup(conn, owner, row["project_id"]))
    except TimelineError as exc:
        if "not available" in exc.message:
            raise RenderRefused("A clip uses a file that was removed from the project or deleted. Replace or "
                                "delete that clip, save, and render again.", code="media_removed",
                                status=409, path=exc.path) from None
        raise RenderRefused(f"The saved sequence is not valid: {exc}", code="invalid") from None
    return row, doc


def analyses_for(conn, owner: int, doc: dict) -> Dict[str, Optional[dict]]:
    from . import analyze
    out: Dict[str, Optional[dict]] = {}
    for t in doc["tracks"]:
        if t["kind"] != "audio":
            continue
        for it in t["items"]:
            if it["media_id"] not in out:
                hit = analyze.cached(conn, owner, it["media_id"])
                out[it["media_id"]] = hit.get("planning") if hit else None
    return out


def ducking(conn, owner: int, doc: dict) -> Optional[dict]:
    """The M6 envelope when a track ducks; RenderRefused(needs_analysis) when it cannot be built."""
    from . import duck
    if not any(t["kind"] == "audio" and t.get("duck") for t in doc["tracks"]):
        return None
    env = duck.duck_envelope(doc, analyses_for(conn, owner, doc))
    if env["status"] != "ready":
        raise RenderRefused("Ducking follows the dialogue's analysis. Analyse the files listed, or switch "
                            "ducking off, then render again.", code="needs_analysis", status=409,
                            missing=env.get("missing", []))
    return env


def noise_floors(conn, owner: int, doc: dict) -> Dict[str, Optional[float]]:
    used = {it["media_id"] for t in doc["tracks"] if t["kind"] == "audio" for it in t["items"]
            if any(e["op"] == "denoise" for e in it.get("effects", []))}
    if not used:
        return {}
    an = analyses_for(conn, owner, doc)
    return {mid: ((an.get(mid) or {}).get("sound") or {}).get("noise_floor_db") for mid in used}


def with_loudness(doc: dict, setting: str) -> dict:
    if setting == "sequence":
        return doc
    return {**doc, "master": {**doc["master"], "loudness_target": setting}}


@dataclass
class Files:
    vpaths: Dict[str, Path] = field(default_factory=dict)     # read for the picture (originals, or proxies)
    vshas: Dict[str, str] = field(default_factory=dict)
    sources: Dict[str, compiler.Source] = field(default_factory=dict)
    apaths: Dict[str, Path] = field(default_factory=dict)     # read for the sound (always originals)
    ashas: Dict[str, str] = field(default_factory=dict)
    afacts: Dict[str, audiograph.Facts] = field(default_factory=dict)
    proxies_used: int = 0


def _proxy(conn, owner: int, mid: str) -> Optional[Path]:
    r = conn.execute("SELECT d.storage_relpath, m.project_id FROM media_derivatives d JOIN media_assets m"
                     " ON m.id=d.media_id AND m.owner_user_id=d.owner_user_id"
                     " WHERE d.media_id=? AND d.owner_user_id=? AND d.kind='proxy'", (mid, owner)).fetchone()
    if not r:
        return None
    try:
        p = storage.resolve_media(r["storage_relpath"], owner, r["project_id"])
    except (PermissionError, ValueError):
        return None
    return p if p.is_file() else None


def files_for(conn, owner: int, doc: dict, use_proxies: bool = False) -> Files:
    """Paths, hashes and probed facts of every file the document reads."""
    from . import probe
    out = Files()
    video_ids = {it["media_id"] for t in compiler.video_tracks(doc) for it in t["items"]}
    audio_ids = {it["media_id"] for t in doc["tracks"] if t["kind"] == "audio" for it in t["items"]}
    for mid in media_refs(doc):
        r = conn.execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=?", (mid, owner)).fetchone()
        if not r:
            raise RenderRefused("A clip's file is not available.", code="media_removed", status=409)
        orig = storage.resolve_media(r["storage_relpath"], owner, r["project_id"])
        if not orig.is_file():
            raise RenderRefused("A clip's file is missing from disk.", code="media_missing", status=409)
        if mid in audio_ids:
            out.apaths[mid], out.ashas[mid] = orig, r["sha256"] or render.file_sha256(orig)
            f = _facts(r)
            out.afacts[mid] = audiograph.Facts(f.channels, f.duration_us)
        if mid in video_ids:
            path, sha = orig, r["sha256"] or render.file_sha256(orig)
            if use_proxies and r["media_type"] == "video":
                px = _proxy(conn, owner, mid)
                if px is not None:
                    path, sha = px, render.file_sha256(px)
                    out.proxies_used += 1
            out.vpaths[mid], out.vshas[mid] = path, sha
            if r["media_type"] == "image":
                out.sources[mid] = compiler.Source("image", int(r["width"] or 0), int(r["height"] or 0))
            else:
                d = probe.describe(path)
                v = d.get("video") or {}
                if not v.get("width") or not v.get("height"):
                    raise RenderRefused("A clip's picture size could not be read.", code="probe")
                out.sources[mid] = compiler.Source("video", int(v["width"]), int(v["height"]),
                                                   int(round((d.get("duration_s") or 0) * 1e6)),
                                                   bool(v.get("hdr")), v.get("fps") or v.get("base_fps"))
    return out


# ── producing a file ───────────────────────────────────────────────────────

@dataclass
class Env:
    """How a render runs: FFmpeg runner, progress, cancel, logging, folders."""
    run: render.Run
    progress: callable
    cancelled: callable
    log: callable
    work: Path
    cache: Path
    threads: List[str] = field(default_factory=list)


def _soft_subs(doc: dict, f0: int, f1: int, fmt: str, work: Path) -> List[Tuple[Path, str]]:
    from . import subtitles
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    a, b = time_of(f0, N, D), time_of(f1, N, D)
    out = []
    for i, t in enumerate(compiler.caption_tracks_in(doc, f0, f1)):
        cues = compiler.segment_cues(t, a, b)["cues"]
        cues = [c for c in cues if c["end_us"] > c["start_us"]]
        if not cues:
            continue
        if fmt == "webm_vp9":
            p = work / f"subs{i}.vtt"
            p.write_text(subtitles.export_vtt(cues), encoding="utf-8")
        else:
            p = work / f"subs{i}.srt"
            p.write_text(subtitles.export_srt(cues)[0], encoding="utf-8")
        lang = re.match(r"[A-Za-z]{2,3}", t.get("language") or "und")
        out.append((p, lang.group(0).lower() if lang else "und"))
    return out


def produce(env: Env, doc: dict, settings: dict, files: Files, envelope: Optional[dict],
            floors: Dict[str, Optional[float]], preview: bool = False) -> Tuple[Path, dict]:
    """Render one output file into env.work. Returns (path, stats)."""
    fmt = "mp4_h264" if preview else settings["format"]
    spec = render.FORMATS[fmt]
    doc = with_loudness(doc, settings.get("loudness", "sequence"))
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    f0, f1 = range_of(doc, settings)
    frames = f1 - f0
    dur_us = time_of(f1, N, D) - time_of(f0, N, D)
    stats: dict = {"frames": frames, "range": [f0, f1], "duration_us": dur_us, "format": fmt}
    has_video = spec["video"] is not None
    has_audio = spec["audio"] is not None
    video_path = None
    if has_video:
        if preview:
            short = min(doc["settings"]["width"], doc["settings"]["height"])
            W, H = compiler.output_size(doc, min(PREVIEW_SHORT_SIDE, short))
            enc = render.video_args("h264", (N, D), preview=True)
            seg_s = compiler.PREVIEW_SEGMENT_S
        else:
            W, H = output_dims(doc, fmt, settings["resolution"])
            enc = render.video_args("h264" if fmt == "gif" else spec["video"], (N, D), settings.get("quality") or
                                    "standard")
            if fmt == "gif":
                enc = render.video_args("h264", (N, D), "high")
            seg_s = compiler.FINAL_SEGMENT_S
        pix = render.pix_fmt_of(spec["video"])
        plan = compiler.plan(doc, files.sources, compiler.Output(W, H, seg_s, pix), (f0, f1),
                             burn_captions=settings.get("captions") == "burn")
        stats.update(width=W, height=H, segments=len(plan.segments))
        vj = render.VideoJob(doc, plan, files.vpaths, files.vshas, enc, spec["seg"], env.cache, env.work,
                             env.threads)
        segs = render.render_segments(env.run, vj, env.progress, env.cancelled,
                                      span=(2.0, 70.0 if has_audio else 88.0), log=env.log)
        stats["reused"] = sum(1 for s in segs if s.reused)
        stats["rendered"] = sum(1 for s in segs if not s.reused)
        stats["segment_keys"] = [s.key for s in segs]
        video_path = render.join_segments(env.run, segs, env.work, env.work / f"video{spec['seg']}")
    wav, sound = None, False
    if has_audio:
        aj = render.AudioJob(doc, files.afacts, (time_of(f0, N, D), time_of(f1, N, D)), files.apaths, files.ashas,
                             envelope, floors, env.cache, env.work, env.threads)
        wav, info = render.render_audio(env.run, aj, env.progress, span=(70.0 if has_video else 5.0, 90.0),
                                        log=env.log)
        sound = "nothing is heard in this range" not in info["notes"]
        stats["audio"] = {k: info.get(k) for k in ("reused", "key", "samples", "measured", "loudness_target",
                                                   "groups", "groups_reused", "groups_rendered", "groups_invalid",
                                                   "first_measured", "pre_gain_db")}
    if env.cancelled():
        raise procs.JobCancelled()
    env.progress(91.0, "Writing the file")
    out = env.work / f"output{spec['ext']}"
    subs: List[Tuple[Path, str]] = []
    if fmt == "gif":
        import processors
        if not processors.VideoProcessor.export_gif(str(video_path), str(out), fps=render.GIF_FPS,
                                                    width=W, palette_dir=str(env.work)):
            raise render.RenderError("Making the GIF failed.", code="gif")
        exp = render.Expect("image", None, (render.GIF_FPS, 1), W, None, dur_us)
    else:
        if settings.get("captions") == "soft" and has_video:
            subs = _soft_subs(doc, f0, f1, fmt, env.work)
        render.mux(env.run, fmt, video_path, wav, subs, out, dur_us / 1e6)
        exp = render.Expect("video" if has_video else "audio", frames if has_video else None,
                            (N, D) if has_video else None, stats.get("width"), stats.get("height"), dur_us,
                            audio=has_audio, sound=sound, subtitles=len(subs))
    env.progress(95.0, "Checking the output")
    stats["output"] = render.check_output(env.run, out, exp, env.work)
    stats["subtitles"] = len(subs)
    return out, stats


def job_env(ctx: JobContext, cache: Path) -> Env:
    def run(args, duration_s=None, step=None, span=(0, 100), cwd=None, stderr_file=None):
        return ctx.ffmpeg(args, duration_s=duration_s, step=step, progress_span=span, cwd=cwd,
                          stderr_file=stderr_file)

    def progress(pct, step=None):
        ctx.progress(pct, step)

    return Env(run, progress, ctx.cancelled, ctx.log, ctx.tmp_dir, cache, ctx.thread_args())


# ── the job ────────────────────────────────────────────────────────────────

def _handler(ctx: JobContext) -> Path:
    conn = ctx.worker.conn
    cfg = ctx.config
    try:
        row, doc = load_revision(conn, ctx.owner_id, cfg["sequence_id"], int(cfg["revision"]))
        if row["project_id"] != ctx.project_id:
            raise RenderRefused("The sequence moved to another project.")
        settings = validate_settings(_raw_settings(cfg["settings"]), doc)
        env_ = ducking(conn, ctx.owner_id, doc) if render.FORMATS[settings["format"]]["audio"] else None
        floors = noise_floors(conn, ctx.owner_id, doc)
    except RenderRefused as exc:
        raise RuntimeError(str(exc)) from None
    ctx.progress(1, "Reading the files")
    files = files_for(conn, ctx.owner_id, doc)
    cache = render.cache_dir("render", ctx.owner_id)
    env = job_env(ctx, cache)
    try:
        out, stats = produce(env, doc, settings, files, env_, floors)
    except render.RenderError as exc:
        if exc.code == "cancelled" or ctx.cancelled():
            raise procs.JobCancelled() from None
        raise RuntimeError(str(exc)) from None
    finally:
        try:
            render.evict(cache, render.cache_limit_bytes("render"), keep=set())
        except OSError:
            pass
    stats["sequence_name"] = row["name"]
    (ctx.tmp_dir / "render_stats.json").write_text(json.dumps(stats), encoding="utf-8")
    ctx.log(f"render done: {json.dumps({k: v for k, v in stats.items() if k != 'segment_keys'})}")
    return out


def _raw_settings(normalised: dict) -> dict:
    """The stored (normalised) settings back in the request form, for re-validation at run time."""
    raw = {k: v for k, v in normalised.items() if k not in ("range", "range_us") and v is not None}
    return raw | ({"range": {"in_us": normalised["range_us"][0], "out_us": normalised["range_us"][1]}}
                  if normalised.get("range_us") else {})


_SAFE = re.compile(r"[^\w\- ]+", re.UNICODE)


def _stem(ctx: JobContext) -> str:
    row = seqs.get(ctx.worker.conn, ctx.owner_id, ctx.config["sequence_id"])
    name = _SAFE.sub("_", row["name"] if row else "render").strip(" ._") or "render"
    return f"{name[:60]}_rev{int(ctx.config['revision'])}"


def _on_commit(conn, job_row, media_id: str) -> None:
    """Same transaction as the export's media row (and used by restart recovery)."""
    cfg = json.loads(job_row["config_json"])
    owner = job_row["owner_user_id"]
    row = conn.execute("SELECT name, project_id, deleted_at FROM sequences WHERE id=? AND owner_user_id=?",
                       (cfg["sequence_id"], owner)).fetchone()
    project = conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                           (job_row["project_id"], owner)).fetchone()
    # A sequence deleted (soft delete: deleted_at set) or a project deleted while the render ran:
    # no export. The moved file is removed here; raising rolls back the export's media row (the
    # runner's transaction), so no media row and no renders row remain.
    if not row or row["deleted_at"] is not None or not project or row["project_id"] != job_row["project_id"]:
        new = conn.execute("SELECT storage_relpath FROM media_assets WHERE id=?", (media_id,)).fetchone()
        if new:
            try:
                storage.resolve_media(new["storage_relpath"], owner, job_row["project_id"]).unlink(missing_ok=True)
            except (PermissionError, ValueError, OSError):
                pass
        raise RuntimeError("The sequence or its project was deleted while it was rendered.")
    ext = Path(conn.execute("SELECT storage_relpath FROM media_assets WHERE id=?", (media_id,)).fetchone()[0]).suffix
    conn.execute("UPDATE media_assets SET original_filename=? WHERE id=? AND owner_user_id=?",
                 (f"{row['name']} (rev {int(cfg['revision'])}){ext}", media_id, owner))
    existing = conn.execute("SELECT id FROM renders WHERE job_id=? AND owner_user_id=?", (job_row["id"], owner)).fetchone()
    if existing:
        conn.execute("UPDATE renders SET output_media_id=? WHERE id=?", (media_id, existing["id"]))
    else:
        conn.execute("INSERT INTO renders(id, owner_user_id, sequence_id, revision, settings_json, job_id,"
                     " output_media_id, created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (uuid.uuid4().hex, owner, cfg["sequence_id"], int(cfg["revision"]),
                      json.dumps(cfg["settings"]), job_row["id"], media_id, utcnow()))
    stats_path = storage.job_tmp_dir(job_row["id"]) / "render_stats.json"
    if stats_path.is_file():
        stats = json.loads(stats_path.read_text(encoding="utf-8"))
        stats.pop("segment_keys", None)
        conn.execute("UPDATE jobs SET result_json=? WHERE id=?", (json.dumps(stats)[:20000], job_row["id"]))


def _max_runtime(ctx: JobContext) -> int:
    """30 minutes plus 3× the rendered length (§2.5)."""
    try:
        r = ctx.config["settings"].get("range_us")
        if r:
            length_s = (r[1] - r[0]) / 1e6
        else:
            row = seqs.get(ctx.worker.conn, ctx.owner_id, ctx.config["sequence_id"])
            length_s = (row["duration_us"] or 0) / 1e6 if row else 0
    except (KeyError, TypeError, ValueError):
        length_s = 4 * 3600
    return 1800 + int(3 * length_s)


def _media_type(cfg: dict) -> str:
    return render.FORMATS[cfg["settings"]["format"]]["media"]


JOB = JobType(name=TYPE, handler=_handler, output_media_type="video", output_role="export", storage_kind="exports",
              on_commit=_on_commit, name_stem=_stem, lane="heavy", max_runtime_s=_max_runtime,
              media_type_for=_media_type, plain_output_write_error=True)


def register() -> None:
    register_job_type(JOB)
    repo.RETRY_IN_PLACE[TYPE] = retry_in_place


def retry_in_place(conn, row, owner: int) -> str:
    """Retry of a failed, cancelled or interrupted render: the same logical render again.

    The job keeps its id, so the render keeps its place and entry in the history, and its
    stored sequence, revision (pinned when it was queued) and settings; only its attempt
    number goes up (each attempt is recorded in job_events). No job row and no `renders`
    row is created: the `renders` row and the export's media row are written once, by
    _on_commit, when an attempt succeeds, and the output is written to the job's tmp folder
    and moved atomically into exports/ as for the first attempt. An output a crash left
    in exports/ without a media row (an interrupted job's expected output that failed the
    recovery check) is deleted, so a retry leaves no second file behind.

    The revision is checked again first, so a retry that cannot work (a file removed, the
    sequence deleted, ducking that now needs analysis) is refused and the entry keeps its
    state. The status is checked and changed in one transaction: of several retry
    requests for the same render, one queues an attempt and the others are refused."""
    jid = row["id"]
    if row["dismissed_at"]:
        raise repo.RetryRefused("This render was deleted, so it cannot run again.", "not_found", 409)
    if conn.execute("SELECT 1 FROM jobs WHERE retry_of_job_id=? AND owner_user_id=?", (jid, owner)).fetchone():
        # An older attempt of a chain made by the earlier retry: the history lists only the
        # newest attempt, so a new run of this one would make an export nobody sees.
        raise repo.RetryRefused("A newer attempt of this render exists: retry that one instead.",
                                "superseded", 409)
    cfg = json.loads(row["config_json"])
    try:
        srow, doc = load_revision(conn, owner, cfg["sequence_id"], int(cfg["revision"]))
        if srow["project_id"] != row["project_id"]:
            raise RenderRefused("The sequence moved to another project.", status=409)
        settings = validate_settings(_raw_settings(cfg["settings"]), doc)
        if render.FORMATS[settings["format"]]["audio"]:
            ducking(conn, owner, doc)
    except RenderRefused as exc:
        # The render itself exists: a sequence or revision that is gone is a conflict, not a 404.
        msg = "The sequence was deleted, so this render cannot run again." if exc.code == "not_found" else str(exc)
        raise repo.RetryRefused(msg, exc.code, 409 if exc.status == 404 else exc.status, **exc.extra) from None
    with transaction(conn):
        stale = conn.execute("SELECT expected_output_relpath FROM jobs WHERE id=? AND owner_user_id=?",
                             (jid, owner)).fetchone()
        repo.requeue_in_tx(conn, jid, owner, "Retry requested by owner")
        rel = stale["expected_output_relpath"] if stale else None
        if rel and not conn.execute("SELECT 1 FROM media_assets WHERE storage_relpath=?", (rel,)).fetchone():
            try:
                storage.resolve_media(rel, owner, row["project_id"]).unlink(missing_ok=True)
            except (PermissionError, ValueError, OSError):
                pass
    return jid


# ── submission and history ─────────────────────────────────────────────────

def stored_settings(settings: dict, doc: dict) -> dict:
    """What the job config keeps: the normalised settings, the range also in µs (re-validated at run time)."""
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    out = dict(settings)
    out["range_us"] = [time_of(settings["range"][0], N, D), time_of(settings["range"][1], N, D)] \
        if settings.get("range") else None
    return out


def queue(conn, owner: int, sid: str, revision, raw_settings) -> Tuple[str, dict]:
    """Validate and queue a render. Raises RenderRefused, QueueFull or InputUnavailable."""
    if isinstance(revision, bool) or not isinstance(revision, int) or revision <= 0:
        raise RenderRefused("revision must be a saved revision number.")
    row, doc = load_revision(conn, owner, sid, revision)
    settings = validate_settings(raw_settings, doc)
    if render.FORMATS[settings["format"]]["audio"]:
        ducking(conn, owner, doc)
    stored = stored_settings(settings, doc)
    with transaction(conn):
        if not seqs.pin(conn, owner, sid, revision):
            raise RenderRefused("That revision of the sequence does not exist.", code="no_revision", status=404)
        job_id = repo.create_job_in_tx(conn, owner, TYPE, {"sequence_id": sid, "revision": revision,
                                                           "settings": stored},
                                       media_refs(doc), row["project_id"])
    return job_id, stored


def history(conn, owner: int, sid: str, limit: int = 50) -> List[dict]:
    """Every render of the sequence (newest first) with its output, if any: one entry per
    logical render. A retry runs the same job again (retry_in_place), so it adds no entry;
    of a chain of attempt rows made by the earlier retry (retry_of_job_id), only the
    newest is listed."""
    rows = conn.execute(
        "SELECT j.*, r.id AS render_id, r.revision AS render_revision, m.original_filename, m.size_bytes,"
        " m.deleted_at AS media_deleted FROM jobs j LEFT JOIN renders r ON r.job_id=j.id AND r.owner_user_id=j.owner_user_id"
        " LEFT JOIN media_assets m ON m.id=j.output_media_id AND m.owner_user_id=j.owner_user_id"
        " WHERE j.owner_user_id=? AND j.type=? AND json_extract(j.config_json, '$.sequence_id')=?"
        " AND j.dismissed_at IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM jobs c WHERE c.retry_of_job_id=j.id AND c.owner_user_id=j.owner_user_id)"
        " ORDER BY j.created_at DESC LIMIT ?", (owner, TYPE, sid, limit)).fetchall()
    out = []
    for j in rows:
        cfg = json.loads(j["config_json"])
        try:
            result = json.loads(j["result_json"]) if j["result_json"] else None
        except ValueError:
            result = None
        out.append({"job": repo.job_dict(j), "revision": cfg["revision"], "settings": cfg["settings"],
                    "render_id": j["render_id"], "output": None if not j["output_media_id"] else {
                        "media_id": j["output_media_id"], "filename": j["original_filename"],
                        "size_bytes": j["size_bytes"], "removed": j["media_deleted"] is not None,
                        "url": f"/api/v2/media/{j['output_media_id']}/file"},
                    "result": result})
    return out


MAX_DELETE = 100
_JOB_ID = re.compile(r"[0-9a-f]{32}")


def delete_renders(conn, owner: int, sid: str, job_ids) -> dict:
    """Deletes renders from the sequence's render history (Export manager), all or none.

    Each render must be the owner's, of this sequence, still listed and finished (done,
    failed, cancelled or interrupted): a render that is waiting or rendering is refused
    (409 still_running), so its runner never loses its row. A done render's export is
    deleted permanently, with the same checks and steps as "Delete permanently" on any
    project item (media_delete.purge_in_tx): refused (409 in_use) while a sequence or a
    running job uses it; the rows are marked in this transaction and the files are removed
    after it commits. The job row stays (Processing Queue, job events) with dismissed_at
    set. The older attempts of a deleted render (a chain of rows made by the earlier retry,
    retry_of_job_id; the history lists only the newest) are deleted with it, in the same way
    and with the same checks, so none of them can be retried into an export nobody sees."""
    from .. import media_delete
    if (not isinstance(job_ids, list) or not job_ids or len(job_ids) > MAX_DELETE
            or not all(isinstance(j, str) and _JOB_ID.fullmatch(j) for j in job_ids)):
        raise RenderRefused(f"Choose between 1 and {MAX_DELETE} renders to delete.", "bad_request", 400)
    ids = list(dict.fromkeys(job_ids))
    now = utcnow()
    purges = []
    with transaction(conn):
        marks = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT j.id, j.status, j.output_media_id, m.purged_at FROM jobs j LEFT JOIN media_assets m"
            f" ON m.id=j.output_media_id AND m.owner_user_id=j.owner_user_id"
            f" WHERE j.id IN ({marks}) AND j.owner_user_id=? AND j.type=?"
            f" AND json_extract(j.config_json, '$.sequence_id')=? AND j.dismissed_at IS NULL",
            (*ids, owner, TYPE, sid)).fetchall()
        if len(rows) != len(ids):
            raise RenderRefused("A render was not found; reload the list and try again.", "not_found", 404)
        # older attempts of these renders (retry_of_job_id chains), not already deleted
        older = conn.execute(
            f"WITH RECURSIVE anc(id) AS ("
            f"  SELECT retry_of_job_id FROM jobs WHERE id IN ({marks}) AND owner_user_id=?"
            f"   AND retry_of_job_id IS NOT NULL"
            f"  UNION SELECT j.retry_of_job_id FROM jobs j JOIN anc ON j.id=anc.id"
            f"   WHERE j.owner_user_id=? AND j.retry_of_job_id IS NOT NULL)"
            f" SELECT j.id, j.status, j.output_media_id, m.purged_at FROM jobs j JOIN anc ON j.id=anc.id"
            f" LEFT JOIN media_assets m ON m.id=j.output_media_id AND m.owner_user_id=j.owner_user_id"
            f" WHERE j.owner_user_id=? AND j.type=? AND j.dismissed_at IS NULL"
            f"   AND j.id NOT IN ({marks}) ORDER BY j.created_at",
            (*ids, owner, owner, owner, TYPE, *ids)).fetchall()
        older_ids = {r["id"] for r in older}
        busy = [r["id"] for r in (*rows, *older) if r["status"] not in repo.TERMINAL]
        if busy:
            raise RenderRefused("A render is still waiting or rendering: cancel it first, then delete it.",
                                "still_running", 409, job_ids=busy)
        for r in (*rows, *older):
            if r["output_media_id"] and r["purged_at"] is None:
                try:
                    purges.append(media_delete.purge_in_tx(conn, owner, r["output_media_id"]))
                except media_delete.Blocked as exc:
                    raise RenderRefused(f"A render's file cannot be deleted: {exc}", "in_use", 409,
                                        job_ids=[r["id"]], usage=exc.usage) from None
                except LookupError:
                    pass                                      # already gone
            conn.execute("UPDATE jobs SET dismissed_at=?, updated_at=? WHERE id=? AND owner_user_id=?",
                         (now, now, r["id"], owner))
            repo.add_event(conn, r["id"], r["status"], None, None, "Deleted from the render history by owner"
                           + (" (an older attempt of a deleted render)" if r["id"] in older_ids else ""))
    freed = pending = 0
    for p in purges:
        out = media_delete.finish_purge(owner, p)
        freed += out["freed_bytes"]
        pending += out["pending_files"]
    return {"deleted": [r["id"] for r in rows], "older_attempts": [r["id"] for r in older],
            "files_deleted": sum(len(p.rows) for p in purges),
            "freed_bytes": freed, "pending_files": pending}


def formats() -> dict:
    """What the Render dialog offers (labels and limits; the server re-checks everything)."""
    return {"formats": [{"id": k, "label": v["label"], "kind": v["media"],
                         "captions": ["burn", "soft", "none"] if v["subs"] else (["burn", "none"] if k == "gif" else ["none"]),
                         "qualities": list(QUALITIES) if k == "mp4_h264" else []}
                        for k, v in render.FORMATS.items()],
            "resolutions": list(RESOLUTIONS), "loudness": ["sequence", *LOUDNESS],
            "gif": {"max_s": render.GIF_MAX_S, "max_px": render.GIF_MAX_PX, "fps": render.GIF_FPS},
            "max_pixels": render.MAX_OUTPUT_PIXELS}
