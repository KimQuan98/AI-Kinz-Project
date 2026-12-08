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


def _ipv6_loopback() -> bool:
    if not socket.has_ipv6:
        return False
    try:
        with socket.socket(socket.AF_INET6) as s:
            s.bind(("::1", 0))
        return True
    except OSError:
        return False


ipv6_only = pytest.mark.skipif(not _ipv6_loopback(), reason="no IPv6 loopback on this machine")


def test_default_host_is_checked_over_ipv4_as_before():
    assert serving.address_for("127.0.0.1", 5000) == (socket.AF_INET, ("127.0.0.1", 5000))


@ipv6_only
def test_port_in_use_over_ipv6():
    """AIKINZ_HOST=::1: the check binds over IPv6 (it used to bind IPv4, fail, and report "in use")."""
    assert serving.address_for("::1", 5000)[0] == socket.AF_INET6
    s = socket.socket(socket.AF_INET6)
    s.bind(("::1", 0))
    s.listen()
    port = s.getsockname()[1]
    try:
        assert serving.port_in_use("::1", port) is True
    finally:
        s.close()
    assert serving.port_in_use("::1", port) is False


@pytest.mark.parametrize("host", ["no-such-host.invalid", "192.0.2.1", "::ffff:zz"])
def test_an_address_that_cannot_be_listened_on_is_an_error_not_port_in_use(host):
    """An unknown name, an address of another computer (192.0.2.1 is reserved for documentation), a malformed
    IPv6 address: HostError, never "port in use"."""
    with pytest.raises(serving.HostError):
        serving.port_in_use(host, 5000)


@win_only
@ipv6_only
def test_an_exclusive_ipv6_server_cannot_be_joined():
    class V6(BaseWSGIServer):
        pass
    assert serving.use_exclusive_port(V6) is True
    first = V6("::1", 0, _app)
    try:
        assert serving.port_in_use("::1", first.server_port) is True
        with pytest.raises(SystemExit):
            BaseWSGIServer("::1", first.server_port, _app)
    finally:
        first.server_close()


def _run_web_server(tmp_path, host, port):
    import os
    env = {"AIKINZ_HOST": host, "AIKINZ_PORT": str(port), "AIKINZ_DATA_DIR": str(tmp_path / "data"),
           "AIKINZ_USERS_DB": str(tmp_path / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp_path / "up"),
           "AIKINZ_OUTPUT_DIR": str(tmp_path / "out"), "AIKINZ_GEN_DIR": str(tmp_path / "gen"), "AIKINZ_DISABLE_WORKER": "1"}
    return subprocess.run([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env={**os.environ, **env},
                          capture_output=True, text=True, timeout=120)


def test_web_server_refuses_to_start_on_a_taken_port(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    try:
        r = _run_web_server(tmp_path, "127.0.0.1", port)
    finally:
        s.close()
    assert r.returncode == 1
    assert f"Port {port} is already in use" in r.stderr


@pytest.mark.parametrize("host", ["192.0.2.1", "::ffff:zz", "no-such-host.invalid"])
def test_web_server_explains_a_host_it_cannot_listen_on(tmp_path, host):
    """A non-local or malformed AIKINZ_HOST: a clear start-up error (exit 2), never "already in use"."""
    r = _run_web_server(tmp_path, host, 5099)
    assert r.returncode == 2
    assert f"The server cannot start: AIKINZ_HOST={host!r}" in r.stderr
    assert "already in use" not in r.stderr


def _free_port(family=socket.AF_INET, host="127.0.0.1"):
    with socket.socket(family) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


@ipv6_only
def test_a_server_on_ipv6_loopback_accepts_its_own_host_and_origin(tmp_path):
    """AIKINZ_HOST=::1, a real web_server.py: the browser's Host "[::1]:port" and Origin "http://[::1]:port"
    are accepted (they were refused with 400 "Host not allowed"); other hosts and origins are still refused."""
    import http.client
    import os
    import re
    import time
    port = _free_port(socket.AF_INET6, "::1")
    env = {"AIKINZ_HOST": "::1", "AIKINZ_PORT": str(port), "AIKINZ_DATA_DIR": str(tmp_path / "data"),
           "AIKINZ_USERS_DB": str(tmp_path / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp_path / "up"),
           "AIKINZ_OUTPUT_DIR": str(tmp_path / "out"), "AIKINZ_GEN_DIR": str(tmp_path / "gen"),
           "AIKINZ_DISABLE_WORKER": "1"}
    env = {k: v for k, v in {**os.environ, **env}.items() if k != "AIKINZ_ALLOWED_HOSTS"}
    proc = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def req(method, path, host=f"[::1]:{port}", headers=None, body=None):
        c = http.client.HTTPConnection("::1", port, timeout=10)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            c.putheader("Host", host)
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            data = body.encode() if body else b""
            if body is not None:
                c.putheader("Content-Type", "application/x-www-form-urlencoded")
                c.putheader("Content-Length", str(len(data)))
            c.endheaders(data or None)
            r = c.getresponse()
            return r.status, r.getheader("Set-Cookie") or "", r.read().decode("utf-8", "replace")
        finally:
            c.close()

    try:
        for _ in range(240):
            try:
                req("GET", "/favicon.ico")
                break
            except OSError:
                assert proc.poll() is None, proc.stdout.read()
                time.sleep(0.25)
        status, cookie, page = req("GET", "/login")
        assert status == 200, page[:200]
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        session = cookie.split(";", 1)[0]
        form = f"csrf_token={token}&identifier=nobody&password=wrong"
        origin = f"http://[::1]:{port}"
        status, _, page = req("POST", "/login", headers={"Origin": origin, "Cookie": session}, body=form)
        assert status == 200 and "Cross-origin" not in page                # the login form answered
        for bad in ("https://evil.example", f"http://[::1]:{port + 1}", f"http://127.0.0.2:{port}"):
            status, _, _ = req("POST", "/login", headers={"Origin": bad, "Cookie": session}, body=form)
            assert status == 403, bad
        for bad in ("evil.example", f"[::2]:{port}", f"[::1]:{port + 1}"):
            assert req("GET", "/login", host=bad)[0] == 400, bad
    finally:
        proc.terminate()
        proc.wait(timeout=30)


def test_startup_line_names_the_process_and_the_code():
    line = serving.startup_line(ROOT, "127.0.0.1", 5000)
    assert "http://127.0.0.1:5000/studio" in line and f"process {__import__('os').getpid()}" in line
    assert "code " in line and str(ROOT) in line
    assert "http://[::1]:5000/studio" in serving.startup_line(ROOT, "::1", 5000)
