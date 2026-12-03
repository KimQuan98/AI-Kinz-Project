"""
Shared fixtures. Every test session runs against throwaway folders and a
throwaway user database — the real aikinz_users.db, ~/.aikinz and Desktop
output folders are never touched.
"""
import os
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_SESSION_TMP = Path(tempfile.mkdtemp(prefix="aikinz_tests_"))
os.environ.update({
    "AIKINZ_DATA_DIR":   str(_SESSION_TMP / "data"),
    "AIKINZ_USERS_DB":   str(_SESSION_TMP / "users.db"),
    "AIKINZ_UPLOAD_DIR": str(_SESSION_TMP / "uploads"),
    "AIKINZ_OUTPUT_DIR": str(_SESSION_TMP / "output"),
    "AIKINZ_GEN_DIR":    str(_SESSION_TMP / "gen"),
    "AIKINZ_SECRET_KEY": "test-secret-" + "x" * 40,
    # Flask-SocketIO's test client always uses Host "localhost"; allow it so
    # session cookies are shared between the HTTP and socket test clients.
    "AIKINZ_ALLOWED_HOSTS": "localhost",
    # Tests drive the job worker directly (see test_jobs.py).
    "AIKINZ_DISABLE_WORKER": "1",
    # Uploads do not queue video.prepare here; tests/test_video_prepare.py turns it on.
    "AIKINZ_AUTO_PREPARE": "0",
})

BASE = "http://localhost"
ORIGIN = {"Origin": BASE}


@pytest.fixture(scope="session")
def tmp_root():
    return _SESSION_TMP


@pytest.fixture(scope="session", autouse=True)
def ws():
    """The web_server module (imported once, after the env is prepared).
    Autouse so studio.db is migrated before any test touches it."""
    import web_server
    web_server.app.config["TESTING"] = True
    return web_server


@pytest.fixture(scope="session")
def app(ws):
    return ws.app


def _token(html: str) -> str:
    m = re.search(r'name="csrf[-_]token"\s+(?:content|value)="([^"]+)"', html)
    assert m, "no CSRF token in page"
    return m.group(1)


class User:
    def __init__(self, client, token, uid, name):
        self.client, self.token, self.id, self.name = client, token, uid, name

    @property
    def h(self):
        return {"X-CSRFToken": self.token, **ORIGIN}

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, **kw):
        headers = {**self.h, **kw.pop("headers", {})}
        return self.client.post(url, headers=headers, **kw)

    def delete(self, url, **kw):
        headers = {**self.h, **kw.pop("headers", {})}
        return self.client.delete(url, headers=headers, **kw)

    def put(self, url, **kw):
        headers = {**self.h, **kw.pop("headers", {})}
        return self.client.put(url, headers=headers, **kw)

    def patch(self, url, **kw):
        headers = {**self.h, **kw.pop("headers", {})}
        return self.client.patch(url, headers=headers, **kw)


@pytest.fixture
def make_user(app):
    """Register + log in a fresh user; returns a User with a logged-in client."""
    def _make():
        c = app.test_client()
        c.environ_base["HTTP_HOST"] = "localhost"
        name = "u" + uuid.uuid4().hex[:10]
        t = _token(c.get("/register", base_url=BASE).get_data(as_text=True))
        r = c.post("/register", base_url=BASE, headers=ORIGIN, data={
            "csrf_token": t, "username": name, "email": f"{name}@example.test",
            "password": "secret123", "confirm": "secret123"})
        assert r.status_code == 200
        t = _token(c.get("/login", base_url=BASE).get_data(as_text=True))
        r = c.post("/login", base_url=BASE, headers=ORIGIN, data={
            "csrf_token": t, "identifier": name, "password": "secret123"})
        assert r.status_code == 302, r.get_data(as_text=True)[:300]
        token = c.get("/api/v2/csrf", base_url=BASE).get_json()["token"]   # as the Studio does
        import sqlite3
        with sqlite3.connect(os.environ["AIKINZ_USERS_DB"]) as conn:
            uid = conn.execute("SELECT id FROM users WHERE username=?", (name,)).fetchone()[0]
        return User(c, token, uid, name)
    return _make


@pytest.fixture
def anon(app):
    c = app.test_client()
    c.environ_base["HTTP_HOST"] = "localhost"
    return c


# ── Tiny real media made with the bundled FFmpeg ───────────────────────────

@pytest.fixture(scope="session")
def media(tmp_root):
    from processors import FFMPEG
    d = tmp_root / "media_src"
    d.mkdir(exist_ok=True)
    video = d / "clip.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(video)], check=True)
    from PIL import Image
    img = d / "pic.png"
    Image.new("RGB", (64, 48), (200, 60, 60)).save(img)
    fake = d / "fake.mp4"
    fake.write_bytes(os.urandom(4096))
    srt = d / "subs.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,500\nHello, [AI] Kinz!\n", encoding="utf-8")
    return {"video": video, "image": img, "fake": fake, "srt": srt}


def file_tuple(path: Path, name: str = None):
    return (open(path, "rb"), name or path.name)
