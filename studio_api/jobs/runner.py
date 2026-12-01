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


JOB_TYPES: Dict[str, JobType] = {}


def register_job_type(jt: JobType) -> None:
    JOB_TYPES[jt.name] = jt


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

    def log(self, msg: str) -> None:
        with open(self._log_path, "a", encoding="utf-8") as fh:
            fh.write(f"{utcnow()} {msg}\n")

    def cancelled(self) -> bool:
        return repo.is_cancel_requested(self.worker.conn, self.job_id)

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

    def ffmpeg(self, args, duration_s=None, step=None):
        from processors import FFMPEG
        if step:
            self.progress(self._last_pct if self._last_pct >= 0 else 0, step)
        procs.run_ffmpeg(self.job_id, FFMPEG, list(args), duration_s=duration_s,
                         on_progress=lambda p: self.progress(p),
                         is_cancelled=self.cancelled, log=self.log)


# ── Output commit + recovery helpers ────────────────────────────────────────

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def insert_media_row(conn, owner_id: int, project_id: Optional[str], role: str,
                     path: Path, original_filename: Optional[str] = None,
                     parent_media_id: Optional[str] = None) -> str:
    info = validate_file(path, ("image", "video", "audio", "subtitle"))
    media_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO media_assets(id, owner_user_id, project_id, role, media_type, original_filename,"
        " storage_relpath, mime, size_bytes, sha256, width, height, duration_s, probe_json,"
        " parent_media_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (media_id, owner_id, project_id, role, info.media_type, original_filename,
         storage.relpath_for(path), info.mime, path.stat().st_size, _sha256(path),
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
    media_type = jt.output_media_type if jt else None
    if not media_type or not is_valid_output(path, media_type):
        return None
    existing = conn.execute("SELECT id FROM media_assets WHERE storage_relpath=?",
                            (row["expected_output_relpath"],)).fetchone()
    if existing:
        return existing["id"]
    with transaction(conn):
        media_id = insert_media_row(conn, row["owner_user_id"], row["project_id"],
                                    jt.output_role, path, parent_media_id=_first_input(conn, row, jt))
        if jt.on_commit:
            jt.on_commit(conn, row, media_id)
        return media_id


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
        self.conn = connect(db_path)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = _InstanceLock(config.data_dir() / "worker.lock")
        self.running = False

    # lifecycle
    def recover(self) -> dict:
        summary = repo.recover_after_restart(self.conn, lambda r: _verified_output_media(self.conn, r))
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
        self._thread = threading.Thread(target=self._loop, name="studio-worker", daemon=True)
        self._thread.start()
        return True

    def stop(self, timeout: float = 5) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)
        self.running = False
        self._lock.release()

    def wake(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            row = repo.claim_next(self.conn)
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

            import processors
            # Tag any processors.* FFmpeg calls so cancelling stops only this job.
            with processors.operation(procs.operation_key(job_id)):
                out_tmp = Path(jt.handler(ctx))
            if ctx.cancelled():
                raise procs.JobCancelled()
            ctx.progress(99, "Checking output")
            if not is_valid_output(out_tmp, jt.output_media_type):
                raise RuntimeError("The output file failed validation (unreadable or wrong type).")

            final_dir = storage.project_subdir(ctx.owner_id, ctx.project_id, jt.storage_kind)
            stem = (jt.name_stem(ctx) if jt.name_stem else None) or row["type"].replace(".", "_")
            final = storage.unique_path(final_dir, stem, out_tmp.suffix)
            repo.set_expected_output(self.conn, job_id, storage.relpath_for(final))
            os.replace(out_tmp, final)                       # atomic on the same volume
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
