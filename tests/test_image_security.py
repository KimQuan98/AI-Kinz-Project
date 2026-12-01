"""Phase 2 / milestone 8: security sweep over every Image Studio route —
login, CSRF, Origin, cross-owner isolation, socket isolation, and input
abuse."""
import pytest

from conftest import BASE, ORIGIN, file_tuple
from imagelib import ev, photo, save
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker

PLAN = {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.4}}]}


def drain(notify=lambda j: None):
    w = Worker(notify=notify)
    try:
        while (row := repo.claim_next(w.conn)) is not None:
            w.run_one(row)
    finally:
        w.conn.close()


@pytest.fixture
def world(make_user, tmp_path):
    """User A with an original, a version and an export; user B with nothing."""
    a, b = make_user(), make_user()
    pid = a.post("/api/v2/projects", base_url=BASE, json={"name": "S", "kind": "image"}).get_json()["project"]["id"]
    orig = a.post(f"/api/v2/projects/{pid}/media", base_url=BASE,
                  data={"file": file_tuple(save(ev(photo("coffee"), -1), tmp_path / "s.jpg", quality=92))},
                  content_type="multipart/form-data").get_json()["media"]
    edit_job = a.post(f"/api/v2/media/{orig['id']}/edits", base_url=BASE, json={"plan": PLAN}).get_json()["job"]
    drain()
    v = a.get(f"/api/v2/media/{orig['id']}/versions", base_url=BASE).get_json()["versions"][0]
    exp_job = a.post(f"/api/v2/media/{orig['id']}/export", base_url=BASE, json={"format": "png"}).get_json()["job"]
    drain()
    ex = a.get(f"/api/v2/jobs/{exp_job['id']}", base_url=BASE).get_json()["job"]["output_media_id"]
    return {"a": a, "b": b, "orig": orig["id"], "ver_media": v["media"]["id"], "ver": v["id"],
            "export": ex, "job": edit_job["id"]}


def routes(w):
    o, vm, vid, ex, job = w["orig"], w["ver_media"], w["ver"], w["export"], w["job"]
    return [
        ("GET", f"/api/v2/media/{o}/analysis", None),
        ("POST", f"/api/v2/media/{o}/analyze", {}),
        ("POST", f"/api/v2/media/{vm}/plan", {}),
        ("POST", f"/api/v2/media/{o}/preview", {"plan": PLAN}),
        ("POST", f"/api/v2/media/{vm}/edits", {"plan": PLAN}),
        ("GET", f"/api/v2/media/{o}/versions", None),
        ("GET", f"/api/v2/media/{vm}/versions", None),
        ("PATCH", f"/api/v2/versions/{vid}", {"label": "x"}),
        ("DELETE", f"/api/v2/versions/{vid}", None),
        ("POST", f"/api/v2/media/{vm}/export", {"format": "jpg"}),
        ("GET", f"/api/v2/media/{vm}/file", None),
        ("GET", f"/api/v2/media/{ex}/file", None),
        ("GET", f"/api/v2/jobs/{job}", None),
        ("POST", f"/api/v2/jobs/{job}/retry", None),
    ]


def call(client, method, url, body, headers=None):
    kw = {"base_url": BASE, "headers": headers or {}}
    if body is not None:
        kw["json"] = body
    return getattr(client, method.lower())(url, **kw)


def test_other_users_get_404_everywhere(world):
    b = world["b"]
    for method, url, body in routes(world):
        r = call(b.client, method, url, body, b.h)
        assert r.status_code == 404, (method, url, r.status_code)


def test_anonymous_gets_401_everywhere(world, anon):
    for method, url, body in routes(world) + [("GET", "/api/v2/image/operations", None),
                                              ("GET", "/api/v2/models", None)]:
        r = call(anon, method, url, body, dict(ORIGIN))
        assert r.status_code in (401, 400, 403), (method, url, r.status_code)
        assert r.status_code != 200


def test_state_changes_need_csrf_and_same_origin(world):
    a = world["a"]
    for method, url, body in routes(world):
        if method == "GET":
            continue
        no_token = call(a.client, method, url, body, dict(ORIGIN))
        assert no_token.status_code in (400, 403), (method, url, "no csrf", no_token.status_code)
        evil = call(a.client, method, url, body, {"X-CSRFToken": a.token, "Origin": "https://evil.example"})
        assert evil.status_code == 403, (method, url, "bad origin", evil.status_code)


def test_owner_can_use_every_route(world):
    a = world["a"]
    for method, url, body in routes(world):
        if method == "DELETE" or url.endswith("/retry"):
            continue
        r = call(a.client, method, url, body, a.h)
        assert r.status_code in (200, 201, 202), (method, url, r.status_code, r.get_data(as_text=True)[:200])
    drain()


def test_image_job_events_reach_only_the_owner(ws, app, world):
    from studio_api import sockets
    a, b = world["a"], world["b"]
    sa = ws.socketio.test_client(app, flask_test_client=a.client)
    sb = ws.socketio.test_client(app, flask_test_client=b.client)
    sa.get_received(); sb.get_received()
    a.post(f"/api/v2/media/{world['orig']}/edits", base_url=BASE, json={"plan": PLAN})
    drain(notify=sockets.emit_job)
    got_a = [m for m in sa.get_received() if m["name"] == "studio:job"]
    got_b = [m for m in sb.get_received() if m["name"] == "studio:job"]
    statuses = [m["args"][0]["status"] for m in got_a]
    assert "queued" in statuses and "completed" in statuses
    assert all(m["args"][0]["type"] == "image.edit" for m in got_a)
    assert got_b == []
    sa.disconnect(); sb.disconnect()


@pytest.mark.parametrize("body", [
    {"plan": "exposure"},
    {"plan": {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 1}}] * 500}},
    {"plan": {"version": 1, "steps": [{"op": "../../processors"}]}},
    {"plan": {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 1e308}}]}},
    {"plan": {"version": 1, "steps": [{"op": "auto_crop", "params": {"ratio": "1:1; rm -rf /"}}]}},
    {"plan": {"version": 1, "steps": [{"op": "replace_background",
                                       "params": {"mode": "color", "color": "#fff'); --"}}]}},
])
def test_abusive_plans_are_rejected_before_anything_runs(world, body, monkeypatch):
    from studio_api.image import operations
    monkeypatch.setattr(operations, "_u2net", lambda: (True, ""))
    a = world["a"]
    for path in ("preview", "edits"):
        r = a.post(f"/api/v2/media/{world['orig']}/{path}", base_url=BASE, json=body)
        assert r.status_code == 422, (path, r.status_code)
    c = Worker().conn
    assert repo.claim_next(c) is None                     # nothing was queued
    c.close()


def test_preview_and_analysis_never_leak_paths(world):
    a = world["a"]
    r = a.post(f"/api/v2/media/{world['orig']}/analyze", base_url=BASE)
    text = r.get_data(as_text=True)
    assert "\\\\" not in text and ":/" not in text.replace("https:/", "") and ".aikinz" not in text
    v = a.get(f"/api/v2/media/{world['orig']}/versions", base_url=BASE).get_data(as_text=True)
    assert "storage_relpath" not in v and ".aikinz" not in v and "media/" not in v.replace("/api/v2/media/", "")
