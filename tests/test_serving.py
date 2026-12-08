"""One server per port (owner report after the M6 S4 UI follow-up).

On Windows werkzeug's SO_REUSEADDR let a second web_server.py bind port 5000
while an older one still listened there; the browser reached the old process
and the new per-track transcription request was refused with the old message.
studio_api/serving.py binds exclusively on Windows and web_server.py refuses
to start when the port is taken.
"""
from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path

import pytest
from werkzeug.serving import BaseWSGIServer

from studio_api import serving

ROOT = Path(__file__).resolve().parents[1]
win_only = pytest.mark.skipif(sys.platform != "win32", reason="the duplicate-listener problem is Windows behaviour")


def _app(environ, start_response):
    start_response("200 OK", [("Content-Type", "text/plain")])
    return [b"ok"]


class _Exclusive(BaseWSGIServer):
    pass


@win_only
def test_plain_werkzeug_lets_a_second_server_share_the_port():
    """The cause, kept as a test: without the fix, two servers listen on one port."""
    first = BaseWSGIServer("127.0.0.1", 0, _app)
    try:
        second = BaseWSGIServer("127.0.0.1", first.server_port, _app)
        second.server_close()
    finally:
        first.server_close()


@win_only
def test_an_exclusive_server_cannot_be_joined_and_cannot_join():
    assert serving.use_exclusive_port(_Exclusive) is True
    assert serving.use_exclusive_port(_Exclusive) is True            # idempotent
    first = _Exclusive("127.0.0.1", 0, _app)
    try:
        with pytest.raises(SystemExit):                              # werkzeug: "Port … is in use", exit 1
            _Exclusive("127.0.0.1", first.server_port, _app)
        with pytest.raises(SystemExit):                              # an older, non-exclusive server cannot join
            BaseWSGIServer("127.0.0.1", first.server_port, _app)
    finally:
        first.server_close()
    old = BaseWSGIServer("127.0.0.1", 0, _app)                       # nor can it join an older server
    try:
        with pytest.raises(SystemExit):
            _Exclusive("127.0.0.1", old.server_port, _app)
    finally:
        old.server_close()


def test_port_in_use():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    try:
        assert serving.port_in_use("127.0.0.1", port) is True
    finally:
        s.close()
    assert serving.port_in_use("127.0.0.1", port) is False


def test_web_server_refuses_to_start_on_a_taken_port(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    env = {"AIKINZ_PORT": str(port), "AIKINZ_DATA_DIR": str(tmp_path / "data"), "AIKINZ_USERS_DB": str(tmp_path / "users.db"),
           "AIKINZ_UPLOAD_DIR": str(tmp_path / "up"), "AIKINZ_OUTPUT_DIR": str(tmp_path / "out"),
           "AIKINZ_GEN_DIR": str(tmp_path / "gen"), "AIKINZ_DISABLE_WORKER": "1"}
    import os
    try:
        r = subprocess.run([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env={**os.environ, **env},
                           capture_output=True, text=True, timeout=120)
    finally:
        s.close()
    assert r.returncode == 1
    assert f"Port {port} is already in use" in r.stderr


def test_startup_line_names_the_process_and_the_code():
    line = serving.startup_line(ROOT, "127.0.0.1", 5000)
    assert "http://127.0.0.1:5000/studio" in line and f"process {__import__('os').getpid()}" in line
    assert "code " in line and str(ROOT) in line
