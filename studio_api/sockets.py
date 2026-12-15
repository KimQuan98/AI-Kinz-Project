"""
Studio Socket.IO events. Only signed-in browsers may connect; each joins
its own private room  user:<owner_id>.

New v2 event:  studio:job  → {id, project_id, type, status, progress,
                              current_step, output_media_id, error_summary, …}
Sent only to the room  user:<owner_id>.

Jobs that start-up recovery changed (interrupted, or completed from a
verified output) are sent again, as their current row, to each connection
their owner makes after the restart, since no browser was connected to
receive the change (S8-F1).
"""
from __future__ import annotations

import threading

from .db import connect
from .jobs import repository as repo

_socketio = None
_recovered: set = set()
_recovered_lock = threading.Lock()


def room(owner_id: int) -> str:
    return f"user:{int(owner_id)}"


def init(socketio) -> None:
    global _socketio
    _socketio = socketio

    from flask_login import current_user
    from flask_socketio import join_room

    @socketio.on("connect")
    def _on_connect(auth=None):
        """Only logged-in browsers may connect; each joins its own private room."""
        if not current_user.is_authenticated:
            return False
        owner_id = int(current_user.get_id())
        join_room(room(owner_id))
        _send_recovered(owner_id)


def remember_recovered(job_ids) -> None:
    """Called by start-up recovery with the ids of the jobs it changed."""
    with _recovered_lock:
        _recovered.update(job_ids)


def _send_recovered(owner_id: int) -> None:
    """To the connecting client only: the current row of each job recovery changed that this user owns."""
    with _recovered_lock:
        ids = list(_recovered)
    if not ids:
        return
    from flask_socketio import emit
    conn = connect()
    try:
        marks = ",".join("?" * len(ids))
        rows = conn.execute(f"SELECT * FROM jobs WHERE owner_user_id=? AND id IN ({marks})",
                            (owner_id, *ids)).fetchall()
    finally:
        conn.close()
    for row in rows:
        emit("studio:job", repo.job_dict(row))


def emit_job(job_id: str) -> None:
    if _socketio is None:
        return
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    finally:
        conn.close()
    if row:
        _socketio.emit("studio:job", repo.job_dict(row), to=room(row["owner_user_id"]))


def emit_sequence(owner_id: int, payload: dict) -> None:
    """studio:sequence → {sequence_id, revision, tab} after a save, so another
    tab with the same sequence open can offer to reload. Owner room only."""
    if _socketio is None:
        return
    _socketio.emit("studio:sequence", payload, to=room(owner_id))
