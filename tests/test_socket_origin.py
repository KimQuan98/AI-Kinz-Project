"""M8 S1: Socket.IO against a running server (PHASE3_M8_PLAN §6.5).

The real web_server.py is started in a subprocess on a free port, with
throwaway data folders and the job worker off (queued jobs still emit
studio:job). Real HTTP and engine.io polling, no test client:

  * an engine.io handshake with a foreign Origin is refused;
  * a Socket.IO connection without a signed-in session is refused;
  * two signed-in users each receive only their own studio:job events;
  * a room join sent by the client does nothing (there is no join handler;
    the server alone puts a connection in user:<id>).
"""
from __future__ import annotations

import io
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest
import requests
import socketio
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
EVIL = "https://evil.example"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    port = _free_port()
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_sock_"))
    env = {**os.environ,
           "AIKINZ_PORT": str(port), "AIKINZ_HOST": "127.0.0.1",
           "AIKINZ_DATA_DIR": str(tmp / "data"), "AIKINZ_USERS_DB": str(tmp / "users.db"),
           "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"), "AIKINZ_OUTPUT_DIR": str(tmp / "output"),
           "AIKINZ_GEN_DIR": str(tmp / "gen"), "AIKINZ_SECRET_KEY": "sock-secret-" + "y" * 40,
           "AIKINZ_DISABLE_WORKER": "1", "AIKINZ_AUTO_PREPARE": "0", "PYTHONUNBUFFERED": "1"}
    env.pop("AIKINZ_ALLOWED_HOSTS", None)          # the defaults: 127.0.0.1:<port>, localhost:<port>
    log = open(tmp / "server.log", "wb")
    proc = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=ROOT, env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 60
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            if requests.get(base + "/login", timeout=2).status_code == 200:
                break
        except requests.RequestException:
            time.sleep(0.3)
    else:
        proc.kill()
    if proc.poll() is not None:
        log.close()
        pytest.fail("server did not start:\n" + (tmp / "server.log").read_text(errors="replace")[-3000:])
    yield base
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


def _token(html: str) -> str:
    return re.search(r'name="csrf[-_]token"\s+(?:content|value)="([^"]+)"', html).group(1)


class Browser:
    """A signed-in user over real HTTP."""

    def __init__(self, base: str):
        self.base = base
        self.s = requests.Session()
        self.name = "s" + uuid.uuid4().hex[:10]
        o = {"Origin": base}
        t = _token(self.s.get(base + "/register").text)
        r = self.s.post(base + "/register", headers=o, data={
            "csrf_token": t, "username": self.name, "email": f"{self.name}@example.test",
            "password": "secret123", "confirm": "secret123"})
        assert r.status_code == 200
        t = _token(self.s.get(base + "/login").text)
        r = self.s.post(base + "/login", headers=o, allow_redirects=False,
                        data={"csrf_token": t, "identifier": self.name, "password": "secret123"})
        assert r.status_code == 302, r.text[:300]
        self.token = self.s.get(base + "/api/v2/csrf").json()["token"]
        self.h = {"Origin": base, "X-CSRFToken": self.token}

    def cookie(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.s.cookies.items())

    def queue_job(self) -> str:
        """An image project, one upload and one queued edit job: one studio:job event to the owner."""
        pid = self.s.post(self.base + "/api/v2/projects", headers=self.h,
                          json={"name": "Sock", "kind": "image"}).json()["project"]["id"]
        buf = io.BytesIO()
        Image.new("RGB", (32, 24), (10, 120, 200)).save(buf, "PNG")
        r = self.s.post(f"{self.base}/api/v2/projects/{pid}/media", headers=self.h,
                        files={"file": ("p.png", buf.getvalue(), "image/png")})
        assert r.status_code == 201, r.text[:300]
        mid = r.json()["media"]["id"]
        r = self.s.post(f"{self.base}/api/v2/media/{mid}/edits", headers=self.h,
                        json={"plan": {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.3}}]}})
        assert r.status_code == 202, r.text[:300]
        return r.json()["job"]["id"]


class Listener:
    def __init__(self, base: str, browser: Browser | None, origin: str | None = None):
        self.events: list[dict] = []
        self.got = threading.Event()
        self.sio = socketio.Client(reconnection=False)
        self.sio.on("studio:job", self._on_job)
        headers = {"Origin": origin or base}
        if browser:
            headers["Cookie"] = browser.cookie()
        self.sio.connect(base, headers=headers, transports=["polling"], wait_timeout=10)

    def _on_job(self, data):
        self.events.append(data)
        self.got.set()

    def close(self):
        if self.sio.connected:
            self.sio.disconnect()


def test_engineio_handshake_with_a_foreign_origin_is_refused(server):
    a = Browser(server)
    r = a.s.get(server + "/socket.io/", params={"EIO": "4", "transport": "polling"},
                headers={"Origin": EVIL})
    assert r.status_code in (400, 403), (r.status_code, r.text[:200])
    assert not r.text.startswith("0{")                        # no engine.io open packet
    same = a.s.get(server + "/socket.io/", params={"EIO": "4", "transport": "polling"},
                   headers={"Origin": server})
    assert same.status_code == 200 and same.text.startswith("0{")   # the control: same origin opens


def test_socketio_client_with_a_foreign_origin_cannot_connect(server):
    a = Browser(server)
    with pytest.raises(socketio.exceptions.ConnectionError):
        Listener(server, a, origin=EVIL)


def test_connection_without_a_session_is_refused(server):
    with pytest.raises(socketio.exceptions.ConnectionError):
        Listener(server, None)


def test_each_user_receives_only_their_own_job_events(server):
    a, b = Browser(server), Browser(server)
    la, lb = Listener(server, a), Listener(server, b)
    try:
        ja = a.queue_job()
        assert la.got.wait(10), "the owner did not receive its studio:job event"
        jb = b.queue_job()
        assert lb.got.wait(10)
        time.sleep(1.0)                                        # let any stray event arrive
        assert {e["id"] for e in la.events} == {ja}
        assert {e["id"] for e in lb.events} == {jb}
    finally:
        la.close()
        lb.close()


def test_a_client_sent_room_join_does_nothing(server):
    a, b = Browser(server), Browser(server)
    la, lb = Listener(server, a), Listener(server, b)
    try:
        me = a.s.get(server + "/api/v2/me").json()
        uid = me.get("id") or me.get("user", {}).get("id")
        for event in ("join", "join_room", "subscribe", "enter_room"):
            for payload in (f"user:{uid}", {"room": f"user:{uid}"}):
                lb.sio.emit(event, payload)
        time.sleep(0.5)
        ja = a.queue_job()
        assert la.got.wait(10)
        time.sleep(1.0)
        assert {e["id"] for e in la.events} == {ja}
        assert lb.events == [], "a client-sent join put B in A's room"
    finally:
        la.close()
        lb.close()
