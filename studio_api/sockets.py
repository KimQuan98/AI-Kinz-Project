"""
Studio Socket.IO events. Connection authentication and per-user rooms are
handled by the connect handler in web_server.py (shared with the old UI).

New v2 event:  studio:job  → {id, project_id, type, status, progress,
                              current_step, output_media_id, error_summary, …}
Sent only to the room  user:<owner_id>.
"""
from __future__ import annotations

from .db import connect
from .jobs import repository as repo

_socketio = None


def init(socketio) -> None:
    global _socketio
    _socketio = socketio


def emit_job(job_id: str) -> None:
    if _socketio is None:
        return
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    finally:
        conn.close()
    if row:
        _socketio.emit("studio:job", repo.job_dict(row), to=f"user:{int(row['owner_user_id'])}")
