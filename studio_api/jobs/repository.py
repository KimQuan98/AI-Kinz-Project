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


class QueueFull(RuntimeError):
    """An owner already has the maximum number of waiting jobs (HTTP 429)."""


class InputUnavailable(RuntimeError):
    """The project or an input was removed, deleted permanently or belongs to
    another project by the time the job is written (HTTP 409)."""


MAX_QUEUED_PER_OWNER = 50


def _check_inputs_in_tx(conn, owner_id: int, project_id: Optional[str], media_ids: list) -> None:
    """Re-checked inside the job's own transaction, so a check made earlier
    by the API cannot go stale (a concurrent remove or permanent delete)."""
    if project_id is not None:
        p = conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                         (project_id, owner_id)).fetchone()
        if not p:
            raise InputUnavailable("This project was deleted.")
    for mid in media_ids:
        m = conn.execute("SELECT project_id, deleted_at, purged_at FROM media_assets WHERE id=? AND owner_user_id=?",
                         (mid, owner_id)).fetchone()
        if not m or m["purged_at"] is not None:
            raise InputUnavailable("A file this job needs was deleted.")
        if m["deleted_at"] is not None:
            raise InputUnavailable("A file this job needs was removed from the project.")
        if project_id is not None and m["project_id"] != project_id:
            raise InputUnavailable("A file this job needs belongs to another project.")


def add_event(conn, job_id: str, status=None, progress=None, step=None, message=None):
    conn.execute(
        "INSERT INTO job_events(job_id, ts, status, progress, step, message) VALUES (?,?,?,?,?,?)",
        (job_id, utcnow(), status, progress, step, message))


def create_job(conn, owner_id: int, job_type: str, config: dict,
               input_media_ids: Iterable[str] = (), project_id: Optional[str] = None,
               retry_safe: bool = True, retry_of: Optional[str] = None, attempt: int = 1) -> str:
    with transaction(conn):
        return create_job_in_tx(conn, owner_id, job_type, config, input_media_ids, project_id,
                                retry_safe, retry_of, attempt)


def create_job_in_tx(conn, owner_id: int, job_type: str, config: dict,
                     input_media_ids: Iterable[str] = (), project_id: Optional[str] = None,
                     retry_safe: bool = True, retry_of: Optional[str] = None, attempt: int = 1) -> str:
    """create_job() for a caller that already holds a BEGIN IMMEDIATE
    transaction (e.g. to check for an existing job and create one atomically)."""
    job_id = uuid.uuid4().hex
    now = utcnow()
    input_media_ids = list(input_media_ids)
    _check_inputs_in_tx(conn, owner_id, project_id, input_media_ids)
    waiting = conn.execute("SELECT COUNT(*) FROM jobs WHERE owner_user_id=? AND status='queued'",
                           (owner_id,)).fetchone()[0]
    if waiting >= MAX_QUEUED_PER_OWNER:
        raise QueueFull(f"You already have {waiting} jobs waiting. Wait for some to finish, "
                        "or cancel them, before adding more.")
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


def claim_next(conn, include_types: Optional[Iterable[str]] = None,
               exclude_types: Optional[Iterable[str]] = None) -> Optional[sqlite3.Row]:
    """Atomically move the next queued job to 'validating' and return it.

    Fair between users: the next job comes from the owner whose most recent
    job started longest ago (owners never served come first), then in
    creation order. `include_types` / `exclude_types` select a worker lane.
    """
    where, args = ["q.status='queued'", "q.cancel_requested=0"], []
    if include_types is not None:
        inc = list(include_types)
        if not inc:
            return None
        where.append(f"q.type IN ({','.join('?' * len(inc))})"); args += inc
    if exclude_types:
        exc = list(exclude_types)
        where.append(f"q.type NOT IN ({','.join('?' * len(exc))})"); args += exc
    pick = ("SELECT q.id FROM jobs q WHERE " + " AND ".join(where) +
            " ORDER BY (SELECT MAX(r.started_at) FROM jobs r WHERE r.owner_user_id=q.owner_user_id),"
            " q.created_at, q.rowid LIMIT 1")
    with transaction(conn):
        row = conn.execute(
            "UPDATE jobs SET status='validating', updated_at=?, started_at=?"
            f" WHERE id = ({pick}) AND status='queued'"
            " RETURNING *", (utcnow(), utcnow(), *args)).fetchone()
        if row:
            add_event(conn, row["id"], "validating", 0, None, "Claimed by worker")
    return row


def transition(conn, job_id: str, new_status: str, **kw) -> None:
    with transaction(conn):
        transition_in_tx(conn, job_id, new_status, **kw)


def transition_in_tx(conn, job_id: str, new_status: str, *, progress=None, step=None,
                     message=None, error=None, output_media_id=None, result=None) -> None:
    """transition() for a caller that already holds a transaction (so related
    rows and the job's completion are written atomically)."""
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
    if result is not None:
        text = json.dumps(result)
        sets.append("result_json=?"); vals.append(text if len(text) <= 20000 else '{"truncated": true}')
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
        return cancel_in_tx(conn, job_id, owner_id)


def cancel_in_tx(conn, job_id: str, owner_id: int, reason: str = "by owner") -> Optional[str]:
    """request_cancel() for a caller that already holds a transaction."""
    row = conn.execute("SELECT status FROM jobs WHERE id=? AND owner_user_id=?",
                       (job_id, owner_id)).fetchone()
    if not row:
        return None
    if row["status"] == "queued":
        conn.execute("UPDATE jobs SET status='cancelled', cancel_requested=1, updated_at=?,"
                     " finished_at=? WHERE id=?", (utcnow(), utcnow(), job_id))
        add_event(conn, job_id, "cancelled", None, None, f"Cancelled {reason} before start")
        return "cancelled"
    if row["status"] in ACTIVE:
        conn.execute("UPDATE jobs SET cancel_requested=1, updated_at=? WHERE id=?",
                     (utcnow(), job_id))
        add_event(conn, job_id, None, None, None, f"Cancellation requested {reason}")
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
    `changed` lists the ids of the jobs this changed (sent to their owners'
    next Socket.IO connection, see sockets.remember_recovered).
    """
    summary = {"interrupted": 0, "completed": 0, "changed": []}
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
                summary["changed"].append(row["id"])
            else:
                conn.execute("UPDATE jobs SET status='interrupted', updated_at=?, finished_at=?,"
                             " error_summary=? WHERE id=?",
                             (utcnow(), utcnow(), "Interrupted by an application restart", row["id"]))
                add_event(conn, row["id"], "interrupted", None, None,
                          "Interrupted by restart; not retried automatically")
                summary["interrupted"] += 1
                summary["changed"].append(row["id"])
    return summary


class RetryRefused(InvalidTransition):
    """A retry refused for a reason the client can act on (`code`, HTTP `status`, `extra`)."""

    def __init__(self, message: str, code: str = "invalid", status: int = 409, **extra):
        super().__init__(message)
        self.code, self.status, self.extra = code, status, extra


# Job types whose Retry runs the same job again (same id, config, inputs and place in
# history) instead of creating a new job row: type → hook(conn, row, owner_id) → job id.
# Registered by the job type (Phase 3: video.render); every other type keeps retry_job's
# new-row behaviour below.
RETRY_IN_PLACE: dict = {}


def requeue_in_tx(conn, job_id: str, owner_id: int, message: str) -> int:
    """Put a failed, cancelled or interrupted job back in the queue as its next attempt,
    keeping its id, config, inputs and created_at. For a caller holding BEGIN IMMEDIATE.
    One retry per request even when requests race: the status is checked and changed
    in the same transaction, so a second request finds the job queued and is refused.
    Returns the new attempt number."""
    row = conn.execute("SELECT status, project_id, output_media_id FROM jobs WHERE id=? AND owner_user_id=?",
                       (job_id, owner_id)).fetchone()
    if not row:
        raise KeyError(job_id)
    if row["status"] not in RETRYABLE:
        raise InvalidTransition("This job is already queued or running again." if row["status"] not in TERMINAL
                                else f"Only failed, cancelled or interrupted jobs can be retried "
                                     f"(this one is {row['status']}).")
    if row["output_media_id"]:
        raise InvalidTransition("This job already has its output.")
    inputs = [r["media_id"] for r in conn.execute(
        "SELECT media_id FROM job_inputs WHERE job_id=? ORDER BY position", (job_id,))]
    _check_inputs_in_tx(conn, owner_id, row["project_id"], inputs)
    waiting = conn.execute("SELECT COUNT(*) FROM jobs WHERE owner_user_id=? AND status='queued'",
                           (owner_id,)).fetchone()[0]
    if waiting >= MAX_QUEUED_PER_OWNER:
        raise QueueFull(f"You already have {waiting} jobs waiting. Wait for some to finish, "
                        "or cancel them, before adding more.")
    cur = conn.execute(
        "UPDATE jobs SET status='queued', progress=0, current_step=NULL, error_summary=NULL,"
        " cancel_requested=0, finished_at=NULL, result_json=NULL, expected_output_relpath=NULL,"
        " attempt=attempt+1, updated_at=? WHERE id=? AND owner_user_id=?"
        " AND status IN ('failed', 'cancelled', 'interrupted') AND output_media_id IS NULL"
        " AND dismissed_at IS NULL AND NOT EXISTS (SELECT 1 FROM jobs c WHERE c.retry_of_job_id=jobs.id)"
        " RETURNING attempt", (utcnow(), job_id, owner_id)).fetchone()
    if not cur:
        raise InvalidTransition("This job is already queued or running again.")
    add_event(conn, job_id, "queued", 0, None, f"{message} (attempt {cur['attempt']})")
    return cur["attempt"]


def retry_job(conn, job_id: str, owner_id: int) -> str:
    """Retry a failed/cancelled/interrupted job (owner only): a new attempt row, or for a
    type in RETRY_IN_PLACE the same job queued again. Returns the job id to follow."""
    row = conn.execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?",
                       (job_id, owner_id)).fetchone()
    if not row:
        raise KeyError(job_id)
    in_place = RETRY_IN_PLACE.get(row["type"])
    if in_place is not None and row["status"] not in TERMINAL:
        raise InvalidTransition("This job is already queued or running again.")
    if row["status"] not in RETRYABLE:
        raise InvalidTransition(f"Only failed, cancelled or interrupted jobs can be retried "
                                f"(this one is {row['status']}).")
    if not row["retry_safe"]:
        raise InvalidTransition("This job type is not safe to retry automatically.")
    if in_place is not None:
        return in_place(conn, row, owner_id)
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
    try:
        d["result"] = json.loads(row["result_json"]) if row["result_json"] else None
    except (IndexError, KeyError, ValueError):
        d["result"] = None
    d["retry_safe"] = bool(row["retry_safe"])
    if inputs is not None:
        d["input_media_ids"] = inputs
    return d
