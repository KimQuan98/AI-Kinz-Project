"""Security baseline: login guard, CSRF, Host/Origin checks, removed old-app routes, sockets."""
import pytest

from conftest import BASE, ORIGIN, file_tuple

PROJECTS = "/api/v2/projects"
NEW_PROJECT = {"name": "Security check", "kind": "image"}

# A sample of the old app's routes; the old app was removed, so none may answer.
REMOVED_OLD_APP_ROUTES = [
    ("GET", "/api/jobs"), ("GET", "/api/presets"), ("GET", "/api/sd-status"),
    ("POST", "/api/upload"), ("POST", "/api/process"), ("POST", "/api/generate"),
    ("POST", "/api/veditor-upload"), ("POST", "/api/merge-videos"),
    ("GET", "/files/output/x.mp4"), ("GET", "/preview/gen/x.png"),
]


# ── Anonymous access ────────────────────────────────────────────────────────

def test_anonymous_root_goes_to_the_studio_then_login(anon):
    r = anon.get("/", base_url=BASE)
    assert r.status_code == 302 and r.headers["Location"].endswith("/studio")
    r = anon.get("/studio", base_url=BASE)
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_anonymous_post_rejected_even_with_valid_csrf(anon):
    import re
    page = anon.get("/login", base_url=BASE).get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    r = anon.post(PROJECTS, base_url=BASE, json=NEW_PROJECT,
                  headers={"X-CSRFToken": token, **ORIGIN})
    assert r.status_code == 401


@pytest.mark.parametrize("method,url", REMOVED_OLD_APP_ROUTES)
def test_removed_old_app_routes_are_gone(make_user, method, url):
    u = make_user()
    r = u.get(url, base_url=BASE) if method == "GET" else u.post(url, base_url=BASE, json={})
    assert r.status_code == 404


# ── CSRF / Host / Origin ────────────────────────────────────────────────────

def test_post_without_csrf_rejected(make_user):
    u = make_user()
    r = u.client.post(PROJECTS, base_url=BASE, headers=ORIGIN, json=NEW_PROJECT)
    assert r.status_code == 400 and "CSRF" in r.get_json()["error"]


def test_csrf_header_works_with_multipart_formdata(make_user, media):
    u = make_user()
    p = u.post(PROJECTS, base_url=BASE, json=NEW_PROJECT).get_json()["project"]
    r = u.post(f"{PROJECTS}/{p['id']}/media", base_url=BASE, data={"file": file_tuple(media["image"])},
               content_type="multipart/form-data")
    assert r.status_code == 201


def test_foreign_host_header_rejected(make_user):
    u = make_user()
    r = u.client.get(PROJECTS, base_url="http://evil.example:5000")
    assert r.status_code == 400


def test_cross_origin_post_rejected(make_user):
    u = make_user()
    r = u.client.post(PROJECTS, base_url=BASE, json=NEW_PROJECT,
                      headers={"X-CSRFToken": u.token, "Origin": "https://evil.example"})
    assert r.status_code == 403


def test_cross_site_referer_rejected(make_user):
    u = make_user()
    r = u.client.post(PROJECTS, base_url=BASE, json=NEW_PROJECT,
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


# ── Socket.IO authentication + isolation ───────────────────────────────────

def test_socket_requires_login(ws, app):
    c = app.test_client()
    c.environ_base["HTTP_HOST"] = "localhost"
    sc = ws.socketio.test_client(app, flask_test_client=c)
    assert not sc.is_connected()


def test_socket_events_are_isolated_per_user(ws, app, make_user):
    from studio_api import sockets
    a, b = make_user(), make_user()
    sa = ws.socketio.test_client(app, flask_test_client=a.client)
    sb = ws.socketio.test_client(app, flask_test_client=b.client)
    assert sa.is_connected() and sb.is_connected()
    sa.get_received(); sb.get_received()
    ws.socketio.emit("job_progress", {"id": "x", "pct": 5, "msg": "a"}, to=sockets.room(a.id))
    got_a = [m["name"] for m in sa.get_received()]
    got_b = [m["name"] for m in sb.get_received()]
    assert "job_progress" in got_a and "job_progress" not in got_b
    sa.disconnect(); sb.disconnect()


def test_forgot_password_is_honest(anon):
    html = anon.get("/forgot-password", base_url=BASE).get_data(as_text=True)
    assert "not available" in html and "reset link has been sent" not in html
