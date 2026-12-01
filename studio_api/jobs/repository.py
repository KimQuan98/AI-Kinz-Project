"""
Persistent job records: creation, atomic claiming, state transitions,
events, cancellation, retry and restart recovery.

State model:
  queued → validating → scheduled → processing → completed
                                         └──────→ failed / cancelled / interrupted
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Iterable, List, Optional

from ..db import transaction, utcnow

ACTIVE = ("validating", "scheduled", "processing")
TERMINAL = ("completed", "failed", "cancelled", "interrupted")
RETRYABLE = ("failed", "cancelled", "interrupted")

_TRANSITIONS = {
    "queued":      {"validating", "cancelled"},
    "validating":  {"scheduled", "failed", "cancelled", "interrupted"},
    "scheduled":   {"processing", "failed", "cancelled", "interrupted"},
    "processing":  {"completed", "failed", "cancelled", "interrupted"},
    "interrupted": {"completed"},          # only via verified-output recovery
}


class InvalidTransition(RuntimeError):
    pass


def add_event(conn, job_id: str, status=None, progress=None, step=None, message=None):
    conn.execute(
        "INSERT INTO job_events(job_id, ts, status, progress, step, message) VALUES (?,?,?,?,?,?)",
        (job_id, utcnow(), status, progress, step, message))


def create_job(conn, owner_id: int, job_type: str, config: dict,
               input_media_ids: Iterable[str] = (), project_id: Optional[str] = None,
               retry_safe: bool = True, retry_of: Optional[str] = None, attempt: int = 1) -> str:
    job_id = uuid.uuid4().hex
    now = utcnow()
    with transaction(conn):
        conn.execute(
            "INSERT INTO jobs(id, owner_user_id, project_id, type, status, progress, config_json,"
            " retry_safe, attempt, retry_of_job_id, created_at, updated_at)"
            " VALUES (?,?,?,?,'queued',0,?,?,?,?,?,?)",
            (job_id, owner_id, project_id, job_type, json.dumps(config), int(retry_safe),
             attempt, retry_of, now, now))
        for pos, mid in enumerate(input_media_ids):
            conn.execute("INSERT INTO job_inputs(job_id, position, media_id, owner_user_id)"
                         " VALUES (?,?,?,?)", (job_id, pos, mid, owner_id))
        add_event(conn, job_id, "queued", 0, None, "Job created")
    return job_id


def claim_next(conn) -> Optional[sqlite3.Row]:
    """Atomically move the oldest queued job to 'validating' and return it."""
    with transaction(conn):
        row = conn.execute(
            "UPDATE jobs SET status='validating', updated_at=?, started_at=?"
            " WHERE id = (SELECT id FROM jobs WHERE status='queued' AND cancel_requested=0"
            "             ORDER BY created_at, rowid LIMIT 1)"
            "   AND status='queued'"
            " RETURNING *", (utcnow(), utcnow())).fetchone()
        if row:
            add_event(conn, row["id"], "validating", 0, None, "Claimed by worker")
    return row


def transition(conn, job_id: str, new_status: str, *, progress=None, step=None,
               message=None, error=None, output_media_id=None) -> None:
    with transaction(conn):
        cur = conn.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not cur:
            raise KeyError(job_id)
        if new_status not in _TRANSITIONS.get(cur["status"], set()):
            raise InvalidTransition(f"{cur['status']} → {new_status}")
        sets, vals = ["status=?", "updated_at=?"], [new_status, utcnow()]
        if progress is not None:
            sets.append("progress=?"); vals.append(float(progress))
        if step is not None:
            sets.append("current_step=?"); vals.append(step)
        if error is not None:
            sets.append("error_summary=?"); vals.append(error[:2000])
        if output_media_id is not None:
            sets.append("output_media_id=?"); vals.append(output_media_id)
        if new_status in TERMINAL:
            sets.append("finished_at=?"); vals.append(utcnow())
        conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", (*vals, job_id))
        add_event(conn, job_id, new_status, progress, step, message or error)


def set_progress(conn, job_id: str, progress: float, step: Optional[str] = None) -> None:
    conn.execute("UPDATE jobs SET progress=?, current_step=COALESCE(?, current_step), updated_at=?"
                 " WHERE id=? AND status='processing'",
                 (max(0.0, min(100.0, float(progress))), step, utcnow(), job_id))


def set_expected_output(conn, job_id: str, relpath: str) -> None:
    conn.execute("UPDATE jobs SET expected_output_relpath=?, updated_at=? WHERE id=?",
                 (relpath, utcnow(), job_id))


def request_cancel(conn, job_id: str, owner_id: int) -> Optional[str]:
    """Owner-only. Queued jobs are cancelled at once; active ones are flagged.
    Returns the job's status after the request, or None if not found/owned."""
    with transaction(conn):
        row = conn.execute("SELECT status FROM jobs WHERE id=? AND owner_user_id=?",
                           (job_id, owner_id)).fetchone()
        if not row:
            return None
        if row["status"] == "queued":
            conn.execute("UPDATE jobs SET status='cancelled', cancel_requested=1, updated_at=?,"
                         " finished_at=? WHERE id=?", (utcnow(), utcnow(), job_id))
            add_event(conn, job_id, "cancelled", None, None, "Cancelled by owner before start")
            return "cancelled"
        if row["status"] in ACTIVE:
            conn.execute("UPDATE jobs SET cancel_requested=1, updated_at=? WHERE id=?",
                         (utcnow(), job_id))
            add_event(conn, job_id, None, None, None, "Cancellation requested by owner")
        return row["status"]


def is_cancel_requested(conn, job_id: str) -> bool:
    row = conn.execute("SELECT cancel_requested FROM jobs WHERE id=?", (job_id,)).fetchone()
    return bool(row and row["cancel_requested"])


def recover_after_restart(conn, output_is_valid) -> dict:
    """
    Run once at start-up, before the worker starts.
      * queued jobs stay queued
      * active jobs whose expected output exists AND validates → completed
        (the crash happened after the atomic rename)
      * every other active job → interrupted (never auto-retried)
    `output_is_valid(job_row) -> Optional[str]` returns the new output media
    id when the output is verified, else None.
    """
    summary = {"interrupted": 0, "completed": 0}
    rows = conn.execute(f"SELECT * FROM jobs WHERE status IN {ACTIVE}").fetchall()
    for row in rows:
        media_id = output_is_valid(row) if row["expected_output_relpath"] else None
        with transaction(conn):
            if media_id:
                conn.execute("UPDATE jobs SET status='completed', progress=100, output_media_id=?,"
                             " updated_at=?, finished_at=? WHERE id=?",
                             (media_id, utcnow(), utcnow(), row["id"]))
                add_event(conn, row["id"], "completed", 100, None,
                          "Recovered after restart: output verified")
                summary["completed"] += 1
            else:
                conn.execute("UPDATE jobs SET status='interrupted', updated_at=?, finished_at=?,"
                             " error_summary=? WHERE id=?",
                             (utcnow(), utcnow(), "Interrupted by an application restart", row["id"]))
                add_event(conn, row["id"], "interrupted", None, None,
                          "Interrupted by restart; not retried automatically")
                summary["interrupted"] += 1
    return summary


def retry_job(conn, job_id: str, owner_id: int) -> str:
    """Create a new attempt of a failed/cancelled/interrupted job (owner only)."""
    row = conn.execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?",
                       (job_id, owner_id)).fetchone()
    if not row:
        raise KeyError(job_id)
    if row["status"] not in RETRYABLE:
        raise InvalidTransition(f"Only failed, cancelled or interrupted jobs can be retried "
                                f"(this one is {row['status']}).")
    if not row["retry_safe"]:
        raise InvalidTransition("This job type is not safe to retry automatically.")
    inputs = [r["media_id"] for r in conn.execute(
        "SELECT media_id FROM job_inputs WHERE job_id=? ORDER BY position", (job_id,))]
    return create_job(conn, owner_id, row["type"], json.loads(row["config_json"]), inputs,
                      row["project_id"], bool(row["retry_safe"]), retry_of=job_id,
                      attempt=row["attempt"] + 1)


def job_dict(row, inputs: Optional[List[str]] = None) -> dict:
    d = {k: row[k] for k in ("id", "project_id", "type", "status", "progress", "current_step",
                             "output_media_id", "error_summary", "attempt", "retry_of_job_id",
                             "created_at", "updated_at", "started_at", "finished_at")}
    d["cancel_requested"] = bool(row["cancel_requested"])
    d["retry_safe"] = bool(row["retry_safe"])
    if inputs is not None:
        d["input_media_ids"] = inputs
    return d
