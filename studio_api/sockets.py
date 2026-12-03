"""
Studio Socket.IO events. Only signed-in browsers may connect; each joins
its own private room  user:<owner_id>.

New v2 event:  studio:job  → {id, project_id, type, status, progress,
                              current_step, output_media_id, error_summary, …}
Sent only to the room  user:<owner_id>.
"""
from __future__ import annotations

from .db import connect
from .jobs import repository as repo

_socketio = None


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
        join_room(room(int(current_user.get_id())))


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
