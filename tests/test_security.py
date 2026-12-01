"""Security baseline: login guard, CSRF, Host/Origin checks, ownership, tokens, sockets."""
import time
from pathlib import Path

import pytest

from conftest import BASE, ORIGIN, file_tuple

LEGACY_GET_ROUTES = [
    "/api/jobs", "/api/presets", "/api/xfade-transitions", "/api/sd-status",
    "/api/cogvideox-status", "/files/output/x.mp4", "/preview/output/x.mp4",
    "/files/gen/x.png", "/preview/gen/x.png", "/preview/veditor/x.mp4",
]


# ── Anonymous access ────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", LEGACY_GET_ROUTES)
def test_anonymous_get_rejected(anon, url):
    r = anon.get(url, base_url=BASE)
    assert r.status_code == 401


def test_anonymous_page_redirects_to_login(anon):
    r = anon.get("/", base_url=BASE)
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_anonymous_post_rejected_even_with_valid_csrf(anon):
    import re
    page = anon.get("/login", base_url=BASE).get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    r = anon.post("/api/process", base_url=BASE, json={},
                  headers={"X-CSRFToken": token, **ORIGIN})
    assert r.status_code == 401


# ── CSRF / Host / Origin ────────────────────────────────────────────────────

def test_post_without_csrf_rejected(make_user):
    u = make_user()
    r = u.client.post("/api/clear-done", base_url=BASE, headers=ORIGIN)
    assert r.status_code == 400 and "CSRF" in r.get_json()["error"]


def test_csrf_header_works_with_multipart_formdata(make_user, media):
    u = make_user()
    r = u.post("/api/upload", base_url=BASE, data={"files": file_tuple(media["image"])},
               content_type="multipart/form-data")
    assert r.status_code == 200 and len(r.get_json()["jobs"]) == 1


def test_foreign_host_header_rejected(make_user):
    u = make_user()
    r = u.client.get("/api/jobs", base_url="http://evil.example:5000")
    assert r.status_code == 400


def test_cross_origin_post_rejected(make_user):
    u = make_user()
    r = u.client.post("/api/clear-done", base_url=BASE,
                      headers={"X-CSRFToken": u.token, "Origin": "https://evil.example"})
    assert r.status_code == 403


def test_cross_site_referer_rejected(make_user):
    u = make_user()
    r = u.client.post("/api/clear-done", base_url=BASE,
                      headers={"X-CSRFToken": u.token, "Referer": "https://evil.example/page"})
    assert r.status_code == 403


def test_login_open_redirect_blocked(app):
    import re
    c = app.test_client()
    page = c.get("/register", base_url=BASE).get_data(as_text=True)
    t = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    c.post("/register", base_url=BASE, headers=ORIGIN, data={
        "csrf_token": t, "username": "redir_user", "email": "redir@example.test",
        "password": "secret123", "confirm": "secret123"})
    page = c.get("/login", base_url=BASE).get_data(as_text=True)
    t = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    r = c.post("/login?next=https://evil.example/x", base_url=BASE, headers=ORIGIN, data={
        "csrf_token": t, "identifier": "redir_user", "password": "secret123"})
    assert r.status_code == 302
    assert "evil.example" not in r.headers["Location"]


# ── Content validation ──────────────────────────────────────────────────────

def test_fake_video_rejected_on_upload(make_user, media):
    u = make_user()
    r = u.post("/api/upload", base_url=BASE, data={"files": file_tuple(media["fake"])},
               content_type="multipart/form-data")
    body = r.get_json()
    assert body["jobs"] == [] and body["rejected"]


# ── Ownership isolation (legacy resources) ─────────────────────────────────

def _wait_job(user, jid, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        jobs = {j["id"]: j for j in user.get("/api/jobs", base_url=BASE).get_json()}
        if jobs.get(jid, {}).get("status") in ("complete", "error"):
            return jobs[jid]
        time.sleep(0.5)
    raise AssertionError("job did not finish")


def test_legacy_jobs_and_outputs_are_owner_scoped(make_user, media, ws):
    a, b = make_user(), make_user()
    up = a.post("/api/upload", base_url=BASE, data={"files": file_tuple(media["image"])},
                content_type="multipart/form-data").get_json()
    jid = up["jobs"][0]["id"]

    # B can't see, remove, process or merge A's job
    assert all(j["id"] != jid for j in b.get("/api/jobs", base_url=BASE).get_json())
    b.delete(f"/api/remove-job/{jid}", base_url=BASE)
    assert any(j["id"] == jid for j in a.get("/api/jobs", base_url=BASE).get_json())

    # A processes it; B's queue start must not touch A's pending job
    assert a.post("/api/process", base_url=BASE, json={"auto_white_balance": True}).get_json()["status"] == "started"
    job = _wait_job(a, jid)
    assert job["status"] == "complete", job
    out = job["output"]

    assert a.get(f"/files/output/{out}", base_url=BASE).status_code == 200
    assert b.get(f"/files/output/{out}", base_url=BASE).status_code == 404
    assert b.get(f"/preview/output/{out}", base_url=BASE).status_code == 404
    from studio_api.media_validation import is_valid_output
    assert is_valid_output(ws.OUTPUT_DIR / f"user_{a.id}" / out, "image")


def test_generation_files_are_owner_scoped(make_user, media, ws):
    a, b = make_user(), make_user()
    r = a.post("/api/gen-upload", base_url=BASE, data={"images": file_tuple(media["image"], "same.png")},
               content_type="multipart/form-data").get_json()
    name = r["files"][0]
    # Same name again → a different, non-overwriting name
    r2 = a.post("/api/gen-upload", base_url=BASE, data={"images": file_tuple(media["image"], "same.png")},
                content_type="multipart/form-data").get_json()
    assert r2["files"][0] != name

    assert a.get(f"/preview/gen/{name}", base_url=BASE).status_code == 200
    assert b.get(f"/preview/gen/{name}", base_url=BASE).status_code == 404
    assert b.post("/api/gen-delete", base_url=BASE, json={"files": [name]}).get_json()["deleted"] == []
    assert (ws.GEN_DIR / f"user_{a.id}" / name).exists()
    # traversal attempts are ignored
    assert a.post("/api/gen-delete", base_url=BASE,
                  json={"files": ["../user_1/x.png", "..\\x.png"]}).get_json()["deleted"] == []


def test_old_root_files_without_owner_are_not_served(make_user, ws):
    u = make_user()
    (ws.OUTPUT_DIR / "historical.mp4").write_bytes(b"old")
    assert u.get("/files/output/historical.mp4", base_url=BASE).status_code == 404
    assert u.get("/files/output/..%2Fhistorical.mp4", base_url=BASE).status_code == 404


def test_timeline_clips_are_owner_scoped(make_user, media):
    a, b = make_user(), make_user()
    r = a.post("/api/veditor-upload", base_url=BASE, data={"files": file_tuple(media["video"])},
               content_type="multipart/form-data").get_json()
    clip = r["clips"][0]
    assert a.get(clip["url"], base_url=BASE).status_code == 200
    assert b.get(clip["url"], base_url=BASE).status_code == 404
    rb = b.post("/api/auto-cut", base_url=BASE, json={"clip_id": clip["id"]}).get_json()
    assert rb["ok"] is False and "not found" in rb["error"].lower()
    rb = b.post("/api/video-edit-export", base_url=BASE,
                json={"clips": [{"id": clip["id"]}]}).get_json()
    assert rb["ok"] is False


# ── Asset tokens ────────────────────────────────────────────────────────────

def test_asset_token_is_owner_scoped_and_paths_refused(make_user, media):
    a, b = make_user(), make_user()
    tok = a.post("/api/upload-asset", base_url=BASE, data={"file": file_tuple(media["srt"])},
                 content_type="multipart/form-data").get_json()["path"]
    assert tok.startswith("asset_") and "\\" not in tok and "/" not in tok

    r = b.post("/api/process", base_url=BASE, json={"burn_subtitles": True, "srt_path": tok})
    assert r.status_code == 400
    r = a.post("/api/process", base_url=BASE,
               json={"burn_subtitles": True, "srt_path": str(media["srt"])})
    assert r.status_code == 400
    r = a.post("/api/process", base_url=BASE,
               json={"add_watermark": True, "watermark_path": tok})   # wrong kind
    assert r.status_code == 400


def test_upload_asset_rejects_non_media(make_user, tmp_path):
    u = make_user()
    bad = tmp_path / "evil.srt"
    bad.write_bytes(b"\xff\xfe not utf8 \x00")
    r = u.post("/api/upload-asset", base_url=BASE, data={"file": file_tuple(bad)},
               content_type="multipart/form-data")
    assert r.status_code == 400


# ── Socket.IO authentication + isolation ───────────────────────────────────

def test_socket_requires_login(ws, app):
    c = app.test_client()
    c.environ_base["HTTP_HOST"] = "localhost"
    sc = ws.socketio.test_client(app, flask_test_client=c)
    assert not sc.is_connected()


def test_socket_events_are_isolated_per_user(ws, app, make_user):
    a, b = make_user(), make_user()
    sa = ws.socketio.test_client(app, flask_test_client=a.client)
    sb = ws.socketio.test_client(app, flask_test_client=b.client)
    assert sa.is_connected() and sb.is_connected()
    sa.get_received(); sb.get_received()
    ws.socketio.emit("job_progress", {"id": "x", "pct": 5, "msg": "a"}, to=ws._room(a.id))
    got_a = [m["name"] for m in sa.get_received()]
    got_b = [m["name"] for m in sb.get_received()]
    assert "job_progress" in got_a and "job_progress" not in got_b
    sa.disconnect(); sb.disconnect()


def test_disconnect_does_not_cancel_generation(ws, app, make_user):
    a = make_user()
    s = ws.socketio.test_client(app, flask_test_client=a.client)
    ws._gen_cancel.clear()
    s.disconnect()
    assert not ws._gen_cancel.is_set()


def test_other_user_cannot_cancel_generation(ws, make_user):
    a, b = make_user(), make_user()
    ws._gen_cancel.clear()
    ws._gen_owner = a.id
    ws._gen_running.set()
    try:
        b.post("/api/gen-cancel", base_url=BASE)
        assert not ws._gen_cancel.is_set()
        r = b.post("/api/generate", base_url=BASE, json={"mode": "slideshow", "images": []})
        assert r.status_code == 409
        a.post("/api/gen-cancel", base_url=BASE)
        assert ws._gen_cancel.is_set()
    finally:
        ws._gen_running.clear(); ws._gen_cancel.clear(); ws._gen_owner = 0


# ── Music URL SSRF guard ────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "http://cdns-preview-1.dzcdn.net/x.mp3",          # not https
    "https://evil.example/x.mp3",                      # wrong host
    "https://dzcdn.net.evil.example/x.mp3",            # suffix trick
    "https://user:pw@cdns-preview-1.dzcdn.net/x.mp3",  # credentials
    "https://cdns-preview-1.dzcdn.net:8443/x.mp3",     # odd port
    "file:///C:/Windows/win.ini",
])
def test_music_url_allow_list(url, tmp_path):
    from studio_api.security import download_music_preview
    with pytest.raises(PermissionError):
        download_music_preview(url, tmp_path / "m.mp3")


def test_music_redirect_to_other_host_refused():
    import urllib.request
    from studio_api.security import _CheckedRedirects
    h = _CheckedRedirects()
    req = urllib.request.Request("https://cdns-preview-1.dzcdn.net/x.mp3")
    with pytest.raises(PermissionError):
        h.redirect_request(req, None, 302, "Found", {}, "http://169.254.169.254/latest")


def test_forgot_password_is_honest(anon):
    html = anon.get("/forgot-password", base_url=BASE).get_data(as_text=True)
    assert "not available" in html and "reset link has been sent" not in html
