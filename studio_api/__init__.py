"""
AI Kinz Studio 2.0 backend package.

`init_studio(app, socketio)` is the single integration point used by
web_server.py: it migrates studio.db, registers the /api/v2 blueprint and the
/studio front-end route, wires Socket.IO events and starts the job worker.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from flask import Flask, abort, redirect, request, send_file, send_from_directory, url_for
from flask_login import current_user

from . import api, sockets
from .db import connect, migrate
from .jobs.runner import Worker

STUDIO_DIST = Path(__file__).resolve().parent.parent / "static" / "studio"

_worker = None
log = logging.getLogger("aikinz.studio")


def init_studio(app: Flask, socketio, start_worker: bool = True) -> None:
    global _worker
    conn = connect()
    try:
        migrate(conn)
        from .media_delete import sweep_purged
        sweep_purged(conn)
        from .video.prepare import sweep_orphan_derivatives
        sweep_orphan_derivatives(conn)
        from .models import cleanup_leftovers
        cleanup_leftovers()                      # model .staging / .trash leftovers (M6 §2.2)
    finally:
        conn.close()

    app.register_blueprint(api.bp)
    from . import image_api
    from .image import jobs as image_jobs
    app.register_blueprint(image_api.bp)
    image_jobs.register()
    from . import video_api
    from .video import jobs as video_jobs
    app.register_blueprint(video_api.bp)
    video_jobs.register()
    sockets.init(socketio)

    from .jobs.repository import InputUnavailable, QueueFull

    @app.errorhandler(InputUnavailable)
    def _input_unavailable(exc):
        from flask import jsonify
        return jsonify({"ok": False, "error": str(exc)}), 409

    @app.errorhandler(QueueFull)
    def _queue_full(exc):
        from flask import jsonify
        return jsonify({"error": str(exc)}), 429

    @app.route("/studio", defaults={"subpath": ""})
    @app.route("/studio/<path:subpath>")
    def studio(subpath):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        index = STUDIO_DIST / "index.html"
        if not index.exists():
            return ("<h2>AI Kinz Studio is not built yet</h2>"
                    "<p>Run <code>npm install</code> and <code>npm run build</code> in "
                    "<code>frontend/</code>, then reload.</p>"), 503
        target = (STUDIO_DIST / subpath).resolve() if subpath else None
        if target and target.is_file() and STUDIO_DIST in target.parents:
            return send_from_directory(STUDIO_DIST, subpath)
        if subpath.startswith("assets/"):
            abort(404)           # a missing build asset is a real 404, not the SPA
        # Deep links (e.g. /studio/projects) all serve the single-page app.
        resp = send_from_directory(STUDIO_DIST, "index.html")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.route("/studio-assets/fonts/<name>")
    def studio_font(name):
        """The bundled OFL caption fonts (M6 §4.3): manifest names only, no
        login (public font files), immutable caching, nosniff."""
        from .video import fonts
        path = fonts.font_file(name)
        if path is None or not path.is_file():
            abort(404)
        resp = send_file(path, mimetype=fonts.MIME[path.suffix], conditional=True, etag=True)
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    from .video import fonts as _fonts
    _fst = _fonts.status()
    if not _fst["available"]:
        log.warning("%s", _fst["reason"])

    if start_worker and os.environ.get("AIKINZ_DISABLE_WORKER") != "1":
        _worker = Worker(notify=sockets.emit_job)
        _worker.start()
        api.set_worker(_worker)


def get_worker():
    return _worker
