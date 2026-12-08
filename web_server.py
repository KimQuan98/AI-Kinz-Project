"""
AI Kinz Studio — Flask web server.

Run:   python web_server.py
Open:  http://localhost:5000/  (redirects to the Studio at /studio)

The server provides sign-in (auth.py), request security, and AI Kinz Studio 2.0
(`studio_api`: /api/v2, /studio, Socket.IO events and the job worker).
"""
import os
import sys

from flask import Flask, redirect
from flask_socketio import SocketIO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from auth import auth_bp, login_mgr, init_db
from studio_api import config as studio_config
from studio_api.config import get_secret_key
from studio_api.security import init_security

app = Flask(__name__)
app.config["SECRET_KEY"] = get_secret_key()   # per-installation, stored outside the repo
app.config["MAX_CONTENT_LENGTH"] = studio_config.MAX_UPLOAD_MB * 1024 * 1024
# Same-origin only (plus the Vite dev server when AIKINZ_DEV=1) — never "*".
socketio = SocketIO(app, cors_allowed_origins=studio_config.allowed_origins(),
                    async_mode="threading")

# Auth + request security (CSRF, Host/Origin checks, login guard)
app.register_blueprint(auth_bp)
login_mgr.init_app(app)
init_db()
init_security(app)

# AI Kinz Studio 2.0: /api/v2, /studio, studio.db migrations, Socket.IO, job worker.
from studio_api import init_studio
init_studio(app, socketio)


@app.route("/")
def index():
    # The Studio is the app; /studio sends signed-out visitors to the login page.
    return redirect("/studio")


@app.route("/favicon.ico")
def favicon():
    # Browsers request /favicon.ico when a page declares no icon.
    return redirect("/static/favicon.svg", code=301)


if __name__ == "__main__":
    from pathlib import Path

    from studio_api import serving
    # One server per port: on Windows a second server could otherwise share the port with an older one,
    # and the browser would reach either (studio_api/serving.py).
    try:
        taken = serving.port_in_use(studio_config.HOST, studio_config.PORT)
    except serving.HostError as e:
        print(f"\n  The server cannot start: AIKINZ_HOST={studio_config.HOST!r}, AIKINZ_PORT={studio_config.PORT}.\n"
              f"  {e}.\n  Use an address of this computer, for example 127.0.0.1 (the default) or ::1.\n", file=sys.stderr)
        sys.exit(2)
    if taken:
        print(f"\n  Port {studio_config.PORT} is already in use, probably by an AI Kinz Studio that is still running"
              " (an older window or terminal).\n  Stop that server first (close its window or press Ctrl+C in it),"
              " then start this one again.\n", file=sys.stderr)
        sys.exit(1)
    serving.use_exclusive_port()
    print("\n" + serving.startup_line(Path(__file__).resolve().parent, studio_config.HOST, studio_config.PORT) + "\n")
    socketio.run(app, host=studio_config.HOST, port=studio_config.PORT,
                 debug=False, allow_unsafe_werkzeug=True)
