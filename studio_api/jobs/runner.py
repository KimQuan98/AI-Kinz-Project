"""
The Studio job worker: one thread, one process-wide instance.

Flow for each claimed job:
  validating → scheduled → processing → (handler writes into tmp/<job_id>/)
  → output validated (Pillow/FFmpeg) → atomic os.replace to a unique final
  path → media row + job completed in one transaction.

Production job types are registered by their feature packages (Phase 2:
studio_api/image/jobs.py → image.edit, image.export). A type may provide an
on_commit hook that writes related rows (e.g. a version) in the SAME
transaction as the output media row, and restart recovery calls it too.

Phase 3 additions (all backward compatible; existing types behave as before):
  * Two lanes, `heavy` (default) and `light`, run by two threads of the one
    process-wide worker (one instance lock, one jobs table, one state
    machine). Each lane has a CPU-thread budget (ctx.threads) and a maximum
    run time; a watchdog kills a job's processes when the time passes and the
    job fails with a clear message.
  * Output kinds: `media` (one file → media row, as before), `data`
    (output_media_type=None: the handler returns a dict; on_commit stores it
    with the job's completion in one transaction) and `derivatives`
    (the handler returns {kind: path}; each file is validated, moved into the
    project's derived/ folder and recorded in media_derivatives).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional

from .. import config, storage
from ..db import connect, transaction, utcnow
from ..media_validation import is_valid_output, validate_file
from . import procs, repository as repo

log = logging.getLogger("aikinz.jobs")


@dataclass
class JobType:
    name: str
    handler: Callable[["JobContext"], Path]      # returns the output file in ctx.tmp_dir
    output_media_type: str                        # image | video | audio
    output_role: str = "generated"                # stored media role
    storage_kind: str = "generated"               # project sub-folder
    retry_safe: bool = True
    # Optional: extra rows written in the same transaction as the output media
    # (called as on_commit(conn, job_row, media_id)); also used by recovery.
    on_commit: Optional[Callable] = None
    # Record the first input as the output's parent_media_id.
    link_parent: bool = False
    # Output file stem from the job context (default: the type name).
    name_stem: Optional[Callable[["JobContext"], str]] = None
    # Phase 3: worker lane, derivative outputs, and a per-job time limit.
    lane: str = "heavy"                           # heavy | light
    derivatives: bool = False                     # handler returns {kind: path | (path, params)}
    max_runtime_s: Optional[Callable[["JobContext"], int]] = None
    # Phase 3 M7: a media output whose type depends on the job's settings (a render can be a
    # video, an audio file or a GIF image): media_type_for(config) → image | video | audio.
    media_type_for: Optional[Callable[[dict], str]] = None
    # M8 S6 (K10): an operating-system error while the finished output is moved into the project's folder is
    # recorded as its cause and next step (output_write_text), not with its path and code. Opt-in: only the video
    # render sets it. Every other error of every job type is recorded as raised.
    plain_output_write_error: bool = False

    def media_type(self, config: dict) -> str:
        return self.media_type_for(config) if self.media_type_for else self.output_media_type

    @property
    def output_kind(self) -> str:
        if self.derivatives:
            return "derivatives"
        return "data" if self.output_media_type is None else "media"


JOB_TYPES: Dict[str, JobType] = {}


LANES = ("heavy", "light")


def register_job_type(jt: JobType) -> None:
    if jt.lane not in LANES:
        raise ValueError(f"unknown lane {jt.lane!r}")
    JOB_TYPES[jt.name] = jt


def light_types() -> list:
    return sorted(n for n, jt in JOB_TYPES.items() if jt.lane == "light")


# Derivative files: how each kind is checked before it is committed.
def _valid_waveform(path: Path) -> bool:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return isinstance(data, dict) and isinstance(data.get("peaks"), list)
    except (OSError, ValueError):
        return False


DERIVATIVE_CHECKS = {
    "proxy": lambda p: is_valid_output(p, "video"),
    "filmstrip": lambda p: is_valid_output(p, "image"),
    "waveform": _valid_waveform,
}


class JobContext:
    def __init__(self, worker: "Worker", row):
        self.worker, self.row = worker, row
        self.job_id: str = row["id"]
        self.owner_id: int = row["owner_user_id"]
        self.project_id: Optional[str] = row["project_id"]
        self.config: dict = json.loads(row["config_json"])
        self.tmp_dir: Path = storage.job_tmp_dir(self.job_id)
        self._log_path = storage.job_log_path(self.job_id)
        self._last_pct = -1.0
        jt = JOB_TYPES.get(row["type"])
        self.lane: str = jt.lane if jt else "heavy"
        self.threads: int = config.LANE_THREADS[self.lane]   # CPU budget for this job's tools
        self.deadline: Optional[float] = None               # time.monotonic() limit
        self.timed_out = False

    def remaining_s(self) -> int:
        if self.deadline is None:
            return 3600
        return max(1, int(self.deadline - time.monotonic()))

    def thread_args(self) -> list:
        """FFmpeg options that keep this job inside its lane's CPU budget."""
        return ["-threads", str(self.threads), "-filter_threads", str(self.threads)]

    def log(self, msg: str) -> None:
        with open(self._log_path, "a", encoding="utf-8") as fh:
            fh.write(f"{utcnow()} {msg}\n")

    def cancelled(self) -> bool:
        return self.timed_out or repo.is_cancel_requested(self.worker.conn, self.job_id)

    def progress(self, pct: float, step: Optional[str] = None) -> None:
        if abs(pct - self._last_pct) < 1 and step is None:
            return
        self._last_pct = pct
        repo.set_progress(self.worker.conn, self.job_id, pct, step)
        self.worker.notify(self.job_id)

    def input_items(self) -> list:
        """[(media_id, path), ...] for this job's inputs, in order (owner-checked)."""
        rows = self.worker.conn.execute(
            "SELECT m.id, m.storage_relpath, m.project_id FROM job_inputs i JOIN media_assets m"
            " ON m.id=i.media_id AND m.owner_user_id=i.owner_user_id"
            " WHERE i.job_id=? ORDER BY i.position", (self.job_id,)).fetchall()
        return [(r["id"], storage.resolve_media(r["storage_relpath"], self.owner_id, r["project_id"]))
                for r in rows]

    def input_paths(self) -> list:
        return [p for _mid, p in self.input_items()]

    def ffmpeg(self, args, duration_s=None, step=None, stderr_file=None, progress_span=(0.0, 100.0), cwd=None):
        """`progress_span`: where FFmpeg's real progress lands in the job's
        percentage (default: the whole range, as before). `cwd`: FFmpeg's
        working folder (default: unchanged)."""
        from processors import FFMPEG
        if step:
            self.progress(self._last_pct if self._last_pct >= 0 else 0, step)
        lo, hi = progress_span
        return procs.run_ffmpeg(self.job_id, FFMPEG, list(args), duration_s=duration_s,
                         on_progress=lambda p: self.progress(lo + (hi - lo) * p / 100),
                         is_cancelled=self.cancelled, log=self.log, timeout_s=self.remaining_s(),
                         stderr_file=str(stderr_file) if stderr_file else None,
                         cwd=str(cwd) if cwd else None)

    def ffmpeg_stream(self, args, *, chunk_bytes, on_chunk, total_bytes=None, step=None,
                      progress_span=(0.0, 100.0), stderr_file=None):
        """FFmpeg with raw output streamed to `on_chunk` (procs.run_ffmpeg_stream).
        Progress is mapped into `progress_span` of the job's percentage."""
        from processors import FFMPEG
        lo, hi = progress_span
        if step:
            self.progress(lo, step)
        return procs.run_ffmpeg_stream(self.job_id, FFMPEG, list(args), chunk_bytes=chunk_bytes,
                                       on_chunk=on_chunk, total_bytes=total_bytes,
                                       on_progress=lambda p: self.progress(lo + (hi - lo) * p / 100),
                                       is_cancelled=self.cancelled, log=self.log, timeout_s=self.remaining_s(),
                                       stderr_file=str(stderr_file) if stderr_file else None)


# ── Output commit + recovery helpers ────────────────────────────────────────

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def media_facts(path: Path) -> dict:
    """Validate a file and compute what its media row stores. Slow for big
    files (probe + SHA-256), so callers can do it before taking the DB lock."""
    return {"info": validate_file(path, ("image", "video", "audio", "subtitle")),
            "size": Path(path).stat().st_size, "sha256": _sha256(path)}


def insert_media_row(conn, owner_id: int, project_id: Optional[str], role: str,
                     path: Path, original_filename: Optional[str] = None,
                     parent_media_id: Optional[str] = None, facts: Optional[dict] = None) -> str:
    """`facts` (from media_facts) must describe the same bytes now at `path`."""
    facts = facts or media_facts(path)
    info = facts["info"]
    media_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO media_assets(id, owner_user_id, project_id, role, media_type, original_filename,"
        " storage_relpath, mime, size_bytes, sha256, width, height, duration_s, probe_json,"
        " parent_media_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (media_id, owner_id, project_id, role, info.media_type, original_filename,
         storage.relpath_for(path), info.mime, facts["size"], facts["sha256"],
         info.width, info.height, info.duration_s, json.dumps(info.details, default=str),
         parent_media_id, utcnow()))
    return media_id


def _verified_output_media(conn, row) -> Optional[str]:
    """Recovery check: the expected output exists, is inside the owner's
    project folder and passes content validation → register it."""
    jt = JOB_TYPES.get(row["type"])
    try:
        path = storage.resolve_media(row["expected_output_relpath"], row["owner_user_id"],
                                     row["project_id"])
    except (PermissionError, ValueError):
        return None
    try:
        media_type = jt.media_type(json.loads(row["config_json"] or "{}")) if jt else None
    except (ValueError, KeyError, TypeError):
        media_type = None
    if not media_type or not is_valid_output(path, media_type):
        return None
    existing = conn.execute("SELECT id FROM media_assets WHERE storage_relpath=?",
                            (row["expected_output_relpath"],)).fetchone()
    if existing:
        return existing["id"]
    try:
        with transaction(conn):
            media_id = insert_media_row(conn, row["owner_user_id"], row["project_id"],
                                        jt.output_role, path, parent_media_id=_first_input(conn, row, jt))
            if jt.on_commit:
                jt.on_commit(conn, row, media_id)
            return media_id
    except Exception as exc:  # noqa: BLE001
        # Phase 3 M7: an on_commit hook may refuse the output (e.g. its sequence was deleted while
        # the job ran). The rows are rolled back; the job is marked interrupted instead of start-up
        # recovery failing for every other job.
        log.warning("Recovery: job %s output refused: %s", row["id"], exc)
        return None


class OutputWriteFailed(RuntimeError):
    """The finished output could not be moved into the project's folder (see JobType.plain_output_write_error)."""


def output_write_text(exc: OSError) -> str:
    """M8 S6 (K10): the cause and the next step for an operating-system error raised while the finished output is
    moved into the project's folder. Used only at that step and only for a job type that opts in; the job's log
    keeps the error with its path and code."""
    import errno as _errno
    if isinstance(exc, PermissionError) or exc.errno in (_errno.EACCES, _errno.EPERM, _errno.EROFS):
        return ("Could not write the result into the project's folder: access was denied. Check that the folder "
                "is not read-only or locked by another program, then retry.")
    if exc.errno == _errno.ENOSPC:
        return "The disk is full, so the result could not be written into the project's folder. Free some space, then retry."
    return "Could not write the result into the project's folder. Check the disk and the project's folder, then retry."


def _first_input(conn, row, jt) -> Optional[str]:
    if not jt.link_parent:
        return None
    r = conn.execute("SELECT media_id FROM job_inputs WHERE job_id=? ORDER BY position LIMIT 1",
                     (row["id"],)).fetchone()
    return r["media_id"] if r else None


# ── Single-instance lock ────────────────────────────────────────────────────

class _InstanceLock:
    def __init__(self, path: Path):
        self.path, self.fh = path, None

    def acquire(self) -> bool:
        self.fh = open(self.path, "a+")
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            self.fh.close()
            self.fh = None
            return False

    def release(self) -> None:
        if not self.fh:
            return
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self.fh.close()
        self.fh = None


# ── Worker ──────────────────────────────────────────────────────────────────

class Worker:
    POLL_S = 0.5

    def __init__(self, notify: Callable[[str], None] = lambda job_id: None,
                 db_path: Optional[Path] = None):
        self.notify = notify
        self._db_path = db_path
        self.conn = connect(db_path)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._threads: list = []
        self._lanes: list = []
        self._lock = _InstanceLock(config.data_dir() / "worker.lock")
        self.running = False

    # lifecycle
    def recover(self) -> dict:
        summary = repo.recover_after_restart(self.conn, lambda r: _verified_output_media(self.conn, r))
        # No browser is connected at start-up, so no studio:job event can carry these changes now:
        # each owner's next connection receives them instead (S8-F1).
        from .. import sockets
        sockets.remember_recovered(summary["changed"])
        active = [r["id"] for r in self.conn.execute(
            f"SELECT id FROM jobs WHERE status IN {repo.ACTIVE} OR status='queued'")]
        summary["tmp_swept"] = storage.sweep_tmp(active)
        failed = [r["id"] for r in self.conn.execute("SELECT id FROM jobs WHERE status='failed'"
                  " AND finished_at >= datetime('now', ?)", (f"-{config.FAILED_LOG_RETENTION_DAYS} days",))]
        summary["logs_pruned"] = storage.prune_job_logs(failed, config.FAILED_LOG_RETENTION_DAYS)
        return summary

    def start(self) -> bool:
        if not self._lock.acquire():
            log.warning("Another AI Kinz process owns the job worker; this one runs without it.")
            return False
        self.recover()
        self.running = True
        # One thread per lane, each with its own database connection, sharing
        # this worker's stop/wake signals (and the single instance lock above).
        for lane in LANES:
            child = Worker(self.notify, self._db_path)
            child._stop, child._wake = self._stop, self._wake
            self._lanes.append(child)
            t = threading.Thread(target=child._loop, args=(lane,), name=f"studio-worker-{lane}", daemon=True)
            self._threads.append(t)
            t.start()
        return True

    def stop(self, timeout: float = 5) -> None:
        self._stop.set()
        self._wake.set()
        for t in self._threads:
            t.join(timeout)
        for child in self._lanes:
            child.conn.close()
        self._threads, self._lanes = [], []
        self.running = False
        self._lock.release()

    def wake(self) -> None:
        self._wake.set()

    def claim(self, lane: str):
        light = light_types()
        if lane == "light":
            return repo.claim_next(self.conn, include_types=light)
        return repo.claim_next(self.conn, exclude_types=light)

    def _loop(self, lane: str = "heavy") -> None:
        while not self._stop.is_set():
            try:
                row = self.claim(lane)
            except Exception:  # noqa: BLE001 — e.g. database briefly locked; try again
                log.exception("claiming a job failed")
                row = None
            if row is None:
                self._wake.wait(self.POLL_S)
                self._wake.clear()
                continue
            self.run_one(row)

    # one job
    def run_one(self, row) -> None:
        job_id = row["id"]
        ctx = JobContext(self, row)
        self.notify(job_id)
        jt = JOB_TYPES.get(row["type"])
        try:
            if jt is None:
                raise RuntimeError(f"Job type '{row['type']}' is not available in this version.")
            if ctx.cancelled():
                raise procs.JobCancelled()
            repo.transition(self.conn, job_id, "scheduled", message="Validated")
            repo.transition(self.conn, job_id, "processing", progress=0, step="Starting")
            self.notify(job_id)
            ctx.log(f"start type={row['type']} attempt={row['attempt']}")

            limit = (jt.max_runtime_s(ctx) if jt.max_runtime_s else None) or config.LANE_MAX_RUNTIME_S[jt.lane]
            ctx.deadline = time.monotonic() + limit

            def _expire():
                ctx.timed_out = True
                procs.kill_job(job_id)
            watchdog = threading.Timer(limit, _expire)
            watchdog.daemon = True
            watchdog.start()
            import processors
            # Tag any processors.* FFmpeg calls so cancelling stops only this job.
            try:
                with processors.operation(procs.operation_key(job_id)):
                    produced = jt.handler(ctx)
            finally:
                watchdog.cancel()
            if ctx.cancelled():
                raise procs.JobCancelled()
            if jt.output_kind == "data":
                self._commit_data(ctx, jt, row, produced)
                storage.job_log_path(job_id).unlink(missing_ok=True)
                return
            if jt.output_kind == "derivatives":
                self._commit_derivatives(ctx, jt, row, produced)
                storage.job_log_path(job_id).unlink(missing_ok=True)
                return
            out_tmp = Path(produced)
            ctx.progress(99, "Checking output")
            if not is_valid_output(out_tmp, jt.media_type(ctx.config)):
                raise RuntimeError("The output file failed validation (unreadable or wrong type).")

            final_dir = storage.project_subdir(ctx.owner_id, ctx.project_id, jt.storage_kind)
            stem = (jt.name_stem(ctx) if jt.name_stem else None) or row["type"].replace(".", "_")
            final = storage.unique_path(final_dir, stem, out_tmp.suffix)
            repo.set_expected_output(self.conn, job_id, storage.relpath_for(final))
            try:
                os.replace(out_tmp, final)                   # atomic on the same volume
            except OSError as e:
                if not jt.plain_output_write_error:
                    raise
                ctx.log(f"output write failed: {type(e).__name__}: {e}")
                raise OutputWriteFailed(output_write_text(e)) from e
            with transaction(self.conn):
                media_id = insert_media_row(self.conn, ctx.owner_id, ctx.project_id,
                                            jt.output_role, final,
                                            parent_media_id=_first_input(self.conn, row, jt))
                if jt.on_commit:
                    jt.on_commit(self.conn, row, media_id)
            repo.transition(self.conn, job_id, "completed", progress=100, step="Done",
                            output_media_id=media_id, message="Completed")
            storage.job_log_path(job_id).unlink(missing_ok=True)   # keep logs only for failures
        except procs.JobCancelled:
            procs.kill_job(job_id)
            if ctx.timed_out:
                msg = "The job exceeded its time limit and was stopped."
                ctx.log(f"FAILED: {msg}")
                repo.transition(self.conn, job_id, "failed", error=msg)
            else:
                repo.transition(self.conn, job_id, "cancelled", message="Cancelled by owner")
                storage.job_log_path(job_id).unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001 — every failure must be recorded
            procs.kill_job(job_id)
            ctx.log(f"FAILED: {type(exc).__name__}: {exc}")
            status = self.conn.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()["status"]
            if status not in repo.TERMINAL:
                repo.transition(self.conn, job_id, "failed", error=str(exc) or type(exc).__name__)
        finally:
            storage.remove_job_tmp(job_id)
            self.notify(job_id)

    # ── Phase 3 output kinds ────────────────────────────────────────────────

    def _commit_data(self, ctx: JobContext, jt: JobType, row, result) -> None:
        """Data-only job: on_commit stores the result and the job completes in
        the same transaction."""
        if not isinstance(result, dict):
            raise RuntimeError("The job produced no result.")
        with transaction(self.conn):
            # Re-checked under the write lock (as for derivatives): a cancel or
            # a permanent delete that arrived while the job ran wins.
            if repo.is_cancel_requested(self.conn, ctx.job_id):
                raise procs.JobCancelled()
            summary = jt.on_commit(self.conn, row, result) if jt.on_commit else result
            repo.transition_in_tx(self.conn, ctx.job_id, "completed", progress=100, step="Done",
                                  message="Completed", result=summary if isinstance(summary, dict) else None)

    def _commit_derivatives(self, ctx: JobContext, jt: JobType, row, produced) -> None:
        """Derivative job: validate every file, move each into derived/, then
        replace the media item's rows of those kinds in one transaction. Old
        files of the replaced rows are removed only after the commit."""
        if not isinstance(produced, dict) or not produced:
            raise RuntimeError("The job produced no files.")
        items = ctx.input_items()
        if not items:
            raise RuntimeError("The job has no input media.")
        media_id = items[0][0]
        ctx.progress(99, "Checking output")
        staged = []
        for kind, value in produced.items():
            path, params = (value if isinstance(value, tuple) else (value, {}))
            check = DERIVATIVE_CHECKS.get(kind)
            if check is None:
                raise RuntimeError(f"Unknown derivative kind {kind!r}.")
            if not check(Path(path)):
                raise RuntimeError(f"The {kind} file failed validation.")
            staged.append((kind, Path(path), params))
        final_dir = storage.project_subdir(ctx.owner_id, ctx.project_id, "derived")
        moved = []
        try:
            for kind, path, params in staged:
                final = storage.unique_path(final_dir, f"{media_id[:12]}_{kind}", path.suffix)
                os.replace(path, final)
                moved.append((kind, final, params))
            old = []
            with transaction(self.conn):
                # Re-checked under the write lock: a permanent delete of the
                # file cancels this job; never attach derivatives to it.
                if repo.is_cancel_requested(self.conn, ctx.job_id):
                    raise procs.JobCancelled()
                if not self.conn.execute("SELECT 1 FROM media_assets WHERE id=? AND owner_user_id=?"
                                         " AND purged_at IS NULL", (media_id, ctx.owner_id)).fetchone():
                    raise RuntimeError("The file was deleted while it was being prepared.")
                for kind, final, params in moved:
                    old += [r["storage_relpath"] for r in self.conn.execute(
                        "SELECT storage_relpath FROM media_derivatives WHERE media_id=? AND owner_user_id=?"
                        " AND kind=?", (media_id, ctx.owner_id, kind))]
                    self.conn.execute("DELETE FROM media_derivatives WHERE media_id=? AND owner_user_id=?"
                                      " AND kind=?", (media_id, ctx.owner_id, kind))
                    self.conn.execute(
                        "INSERT INTO media_derivatives(id, owner_user_id, media_id, kind, storage_relpath,"
                        " params_json, size_bytes, job_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (uuid.uuid4().hex, ctx.owner_id, media_id, kind, storage.relpath_for(final),
                         json.dumps(params), final.stat().st_size, ctx.job_id, utcnow()))
                summary = jt.on_commit(self.conn, row, {k: str(f) for k, f, _ in moved}) if jt.on_commit else None
                repo.transition_in_tx(self.conn, ctx.job_id, "completed", progress=100, step="Done",
                                      message="Completed",
                                      result=summary if isinstance(summary, dict) else {"kinds": [k for k, _, _ in moved]})
        except BaseException:
            for _kind, final, _p in moved:              # nothing was recorded: remove the moved files
                final.unlink(missing_ok=True)
            raise
        for rel in old:
            try:
                p = storage.resolve_media(rel, ctx.owner_id, ctx.project_id)
                if p.parent.name == "derived":
                    p.unlink(missing_ok=True)
            except (PermissionError, ValueError, OSError):
                pass
