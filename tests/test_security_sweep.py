"""M8 S1: route-by-route security sweep (PHASE3_M8_PLAN §6.1–§6.4, checklist B).

The inventory is read from the running app.url_map (methods minus HEAD and
OPTIONS) and compared with CLASSIFICATION below, one row per rule–method pair.
A pair missing from the table, or a table row the app does not have, fails.

Generated cases, for every applicable pair:
  * anonymous: the exact status (and Location) for the pair's class, no state change;
  * header policy on every state-changing pair: no token → 400; foreign Origin → 403;
    no Origin + foreign Referer → 403; neither header + token → allowed; neither header,
    no token → 400; `Origin: null` → 403 (Q13, approved); foreign Host → 400;
  * another user's ids (each id kind, on real objects of user A) → 404 for user B, and
    A's database rows and files are unchanged (hashed before and after); the owner's
    own GET of the same URL is not 404, so the ids are real;
  * a GET leaves the database and files unchanged;
  * malformed ids and parameters → 400 or 404, never 500;
  * malformed and oversized bodies → 4xx with a readable error, never 500; a handler that
    reads a JSON body refuses a non-object body with 400/422 and changes nothing (F2);
    well-formed and empty bodies keep their answers;
  * path containment on every file-serving rule (§6.3), and storage.resolve_media;
  * jobs (§6.4): another user cannot read, list, cancel or retry a job.

The Socket.IO checks (§6.5) are in test_socket_origin.py (a running server);
/logout in test_logout.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path

import pytest

from conftest import BASE, ORIGIN, _token, file_tuple

EVIL = "https://evil.example"
UNKNOWN = "0123456789abcdef0123456789abcdef"            # a well-formed id nobody owns
IMG_PLAN = {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.4}}]}

# ── §6.1 the classification table ─────────────────────────────────────────
# (method, rule, authentication class, files).  Behaviour, CSRF and the
# Origin/Referer policy follow from the method: every non-GET pair is
# state-changing, needs the CSRF token and the same-origin check.  The id
# kinds are derived from the rule's variables (ID_KIND) and asserted too.
PUBLIC, REDIRECT, PAGE, API, ACTION = "public", "public-redirect", "login-page", "login-api", "login-action"
NONE, OWNER_FILE, SHARED_FILE = "none", "owner-file", "shared-file"

CLASSIFICATION = [
    ("GET", "/", REDIRECT, NONE),
    ("GET", "/favicon.ico", REDIRECT, NONE),
    ("GET", "/login", PUBLIC, NONE),
    ("POST", "/login", PUBLIC, NONE),
    ("GET", "/register", PUBLIC, NONE),
    ("POST", "/register", PUBLIC, NONE),
    ("GET", "/forgot-password", PUBLIC, NONE),
    ("POST", "/logout", ACTION, NONE),
    ("GET", "/static/<path:filename>", PUBLIC, SHARED_FILE),
    ("GET", "/studio-assets/fonts/<name>", PUBLIC, SHARED_FILE),
    ("GET", "/studio", PAGE, SHARED_FILE),
    ("GET", "/studio/<path:subpath>", PAGE, SHARED_FILE),
    ("GET", "/api/v2/activity", API, NONE),
    ("GET", "/api/v2/capabilities", API, NONE),
    ("GET", "/api/v2/csrf", API, NONE),
    ("GET", "/api/v2/me", API, NONE),
    ("GET", "/api/v2/settings", API, NONE),
    ("PUT", "/api/v2/settings", API, NONE),
    ("GET", "/api/v2/image/operations", API, NONE),
    ("GET", "/api/v2/models", API, NONE),
    ("POST", "/api/v2/models/<name>/download", API, NONE),
    ("POST", "/api/v2/models/<name>/remove-superseded", API, NONE),
    ("GET", "/api/v2/video/fonts", API, NONE),
    ("GET", "/api/v2/video/render-formats", API, NONE),
    ("GET", "/api/v2/video/transcription", API, NONE),
    ("GET", "/api/v2/jobs", API, NONE),
    ("GET", "/api/v2/jobs/<jid>", API, NONE),
    ("POST", "/api/v2/jobs/<jid>/cancel", API, NONE),
    ("POST", "/api/v2/jobs/<jid>/retry", API, NONE),
    ("GET", "/api/v2/projects", API, NONE),
    ("POST", "/api/v2/projects", API, NONE),
    ("GET", "/api/v2/projects/<pid>", API, NONE),
    ("PATCH", "/api/v2/projects/<pid>", API, NONE),
    ("DELETE", "/api/v2/projects/<pid>", API, NONE),
    ("GET", "/api/v2/projects/<pid>/derivatives", API, NONE),
    ("POST", "/api/v2/projects/<pid>/media", API, NONE),
    ("GET", "/api/v2/projects/<pid>/removed", API, NONE),
    ("GET", "/api/v2/projects/<pid>/sequences", API, NONE),
    ("POST", "/api/v2/projects/<pid>/sequences", API, NONE),
    ("GET", "/api/v2/media/<mid>", API, NONE),
    ("DELETE", "/api/v2/media/<mid>", API, NONE),
    ("GET", "/api/v2/media/<mid>/analysis", API, NONE),
    ("POST", "/api/v2/media/<mid>/analyze", API, NONE),
    ("GET", "/api/v2/media/<mid>/derivatives", API, NONE),
    ("GET", "/api/v2/media/<mid>/derivatives/<kind>", API, OWNER_FILE),
    ("POST", "/api/v2/media/<mid>/edits", API, NONE),
    ("POST", "/api/v2/media/<mid>/export", API, NONE),
    ("POST", "/api/v2/media/<mid>/extract-audio", API, NONE),
    ("GET", "/api/v2/media/<mid>/file", API, OWNER_FILE),
    ("GET", "/api/v2/media/<mid>/metadata", API, NONE),
    ("POST", "/api/v2/media/<mid>/plan", API, NONE),
    ("POST", "/api/v2/media/<mid>/prepare", API, NONE),
    ("POST", "/api/v2/media/<mid>/preview", API, NONE),
    ("POST", "/api/v2/media/<mid>/restore", API, NONE),
    ("POST", "/api/v2/media/<mid>/stabilize", API, NONE),
    ("GET", "/api/v2/media/<mid>/stabilize", API, NONE),
    ("POST", "/api/v2/media/<mid>/transcribe", API, NONE),
    ("GET", "/api/v2/media/<mid>/transcript", API, NONE),
    ("DELETE", "/api/v2/media/<mid>/transcript", API, NONE),
    ("GET", "/api/v2/media/<mid>/usage", API, NONE),
    ("GET", "/api/v2/media/<mid>/versions", API, NONE),
    ("GET", "/api/v2/media/<mid>/video-analysis", API, NONE),
    ("DELETE", "/api/v2/media/<mid>/video-analysis", API, NONE),
    ("POST", "/api/v2/media/<mid>/video-analyze", API, NONE),
    ("PATCH", "/api/v2/versions/<vid>", API, NONE),
    ("DELETE", "/api/v2/versions/<vid>", API, NONE),
    ("POST", "/api/v2/versions/<vid>/restore", API, NONE),       # M8 S7-F3
    ("GET", "/api/v2/plans/<pid>", API, NONE),
    ("POST", "/api/v2/plans/<pid>/apply", API, NONE),
    ("POST", "/api/v2/plans/<pid>/discard", API, NONE),
    ("POST", "/api/v2/plans/<pid>/preview", API, NONE),
    ("POST", "/api/v2/plans/<pid>/sequences", API, NONE),
    ("GET", "/api/v2/previews/<key>", API, OWNER_FILE),
    ("GET", "/api/v2/sequences/<sid>", API, NONE),
    ("PATCH", "/api/v2/sequences/<sid>", API, NONE),
    ("DELETE", "/api/v2/sequences/<sid>", API, NONE),
    ("GET", "/api/v2/sequences/<sid>/captions/<track_id>.<fmt>", API, OWNER_FILE),
    ("POST", "/api/v2/sequences/<sid>/captions/from-transcript", API, NONE),
    ("POST", "/api/v2/sequences/<sid>/captions/parse", API, NONE),
    ("GET", "/api/v2/sequences/<sid>/duck-envelope", API, NONE),
    ("POST", "/api/v2/sequences/<sid>/duplicate", API, NONE),
    ("GET", "/api/v2/sequences/<sid>/plan-preflight", API, NONE),
    ("GET", "/api/v2/sequences/<sid>/plans", API, NONE),
    ("POST", "/api/v2/sequences/<sid>/plans", API, NONE),
    ("POST", "/api/v2/sequences/<sid>/preview", API, NONE),
    ("POST", "/api/v2/sequences/<sid>/render", API, NONE),
    ("GET", "/api/v2/sequences/<sid>/renders", API, NONE),
    ("POST", "/api/v2/sequences/<sid>/renders/delete", API, NONE),
    ("POST", "/api/v2/sequences/<sid>/restore", API, NONE),
    ("GET", "/api/v2/sequences/<sid>/revisions", API, NONE),
    ("GET", "/api/v2/sequences/<sid>/revisions/<int:rev>", API, NONE),
    ("PUT", "/api/v2/sequences/<sid>/timeline", API, NONE),
]

# Which id kind each rule variable is (§6.1 "Owner/resource isolation").
def id_kinds(rule: str) -> list[str]:
    kinds = []
    for var in re.findall(r"<(?:[a-z]+:)?([a-z_]+)>", rule):
        if var == "pid":
            kinds.append("plan" if rule.startswith("/api/v2/plans/") else "project")
        else:
            kinds.append({"jid": "job", "mid": "media", "sid": "sequence", "vid": "version", "key": "preview",
                          "track_id": "track", "fmt": "format", "kind": "derivative", "rev": "revision",
                          "name": "font" if "fonts" in rule else "model",
                          "filename": "path", "subpath": "path"}[var])
    return kinds


SHARED_KINDS = {"model", "font", "path", "format", "derivative"}     # not owned by a user
STATE = lambda m: m != "GET"                                        # noqa: E731


def app_pairs(app) -> set:
    out = set()
    for r in app.url_map.iter_rules():
        for m in set(r.methods) - {"HEAD", "OPTIONS"}:
            out.add((m, r.rule))
    return out


# ── the inventory ─────────────────────────────────────────────────────────

def test_inventory_matches_the_classification_table(app):
    rules = list(app.url_map.iter_rules())   # Rule objects: 76 distinct paths, some with a GET
                                            # rule and a separate POST rule
    pairs = app_pairs(app)
    table = {(m, r) for m, r, _, _ in CLASSIFICATION}
    assert len(CLASSIFICATION) == len(table), "duplicate rows in the table"
    assert pairs - table == set(), f"pairs missing from the table: {sorted(pairs - table)}"
    assert table - pairs == set(), f"table rows the app does not have: {sorted(table - pairs)}"
    assert (len(rules), len(pairs)) == (90, 92)                # 89, 91 before S7-F3 (+ POST /versions/<vid>/restore)


def test_no_get_is_state_changing_and_every_state_change_is_csrf_protected(app):
    """No GET changes state (checked against the database below); Flask-WTF protects every
    non-GET method on every view (none is exempted)."""
    csrf = app.extensions["csrf"]
    assert not getattr(csrf, "_exempt_views", set()), "a view is exempt from CSRF"
    assert not getattr(csrf, "_exempt_blueprints", set()), "a blueprint is exempt from CSRF"
    assert set(app.config.get("WTF_CSRF_METHODS", ["POST", "PUT", "PATCH", "DELETE"])) >= {"POST", "PUT", "PATCH",
                                                                                               "DELETE"}
    assert app.config.get("WTF_CSRF_ENABLED", True) is True


def test_id_kinds_are_classified(app):
    known = {"job", "media", "project", "plan", "sequence", "version", "preview", "track", "format",
             "derivative", "revision", "model", "font", "path"}
    for m, rule, _, _ in CLASSIFICATION:
        assert set(id_kinds(rule)) <= known, rule


# ── users and a real world for user A ─────────────────────────────────────

class U:
    def __init__(self, client, token, uid):
        self.c, self.token, self.id = client, token, uid

    def h(self, **extra):
        return {"X-CSRFToken": self.token, **ORIGIN, **extra}


def new_user(app) -> U:
    c = app.test_client()
    c.environ_base["HTTP_HOST"] = "localhost"
    name = "w" + uuid.uuid4().hex[:10]
    t = _token(c.get("/register", base_url=BASE).get_data(as_text=True))
    assert c.post("/register", base_url=BASE, headers=ORIGIN, data={
        "csrf_token": t, "username": name, "email": f"{name}@example.test",
        "password": "secret123", "confirm": "secret123"}).status_code == 200
    t = _token(c.get("/login", base_url=BASE).get_data(as_text=True))
    assert c.post("/login", base_url=BASE, headers=ORIGIN, data={
        "csrf_token": t, "identifier": name, "password": "secret123"}).status_code == 302
    token = c.get("/api/v2/csrf", base_url=BASE).get_json()["token"]
    uid = c.get("/api/v2/me", base_url=BASE).get_json()["id"]
    return U(c, token, uid)


def call(client, method, url, headers=None, body=None, **kw):
    kw.setdefault("base_url", BASE)
    if body is not None and "data" not in kw:
        kw["json"] = body
    return client.open(url, method=method, headers=headers or {}, **kw)


class Crash:
    """An unhandled exception in a view: in production this is a 500 (TESTING propagates it)."""
    def __init__(self, exc):
        self.status_code, self.exc, self.data, self.is_json = 500, exc, repr(exc).encode(), False
        self.headers = {}

    def get_data(self, as_text=False):
        return repr(self.exc) if as_text else self.data


def safe_call(*args, **kw):
    try:
        return call(*args, **kw)
    except Exception as exc:                          # noqa: BLE001 - recorded as a 500
        return Crash(exc)


def drain(types=None):
    from studio_api.jobs import repository as repo
    from studio_api.jobs.runner import Worker
    w = Worker()
    try:
        while (row := repo.claim_next(w.conn, include_types=types)) is not None:
            w.run_one(row)
    finally:
        w.conn.close()


@pytest.fixture(scope="module")
def world(app, media):
    """User A's real objects, one of each id kind; user B; an anonymous client."""
    a, b = new_user(app), new_user(app)
    post = lambda url, body=None, **kw: call(a.c, "POST", url, a.h(), body if body is not None else {}, **kw)  # noqa

    pi = post("/api/v2/projects", {"name": "Img", "kind": "image"}).get_json()["project"]["id"]
    r = call(a.c, "POST", f"/api/v2/projects/{pi}/media", a.h(), data={"file": file_tuple(media["image"])},
             content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    mi = r.get_json()["media"]["id"]
    r = post(f"/api/v2/media/{mi}/edits", {"plan": IMG_PLAN})
    assert r.status_code == 202, r.get_data(as_text=True)[:300]
    job = r.get_json()["job"]["id"]
    drain()
    versions = a.c.get(f"/api/v2/media/{mi}/versions", base_url=BASE).get_json()["versions"]
    vid, mver = versions[-1]["id"], versions[-1]["media"]["id"]

    pv = post("/api/v2/projects", {"name": "Vid", "kind": "video"}).get_json()["project"]["id"]
    r = call(a.c, "POST", f"/api/v2/projects/{pv}/media", a.h(), data={"file": file_tuple(media["video"])},
             content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    mv = r.get_json()["media"]["id"]
    post(f"/api/v2/media/{mv}/prepare")
    post(f"/api/v2/media/{mv}/video-analyze")
    drain()

    seq = post(f"/api/v2/projects/{pv}/sequences", {"name": "Main"}).get_json()
    sid, t = seq["sequence"]["id"], seq["timeline"]
    out = 1_500_000
    t["tracks"][0]["items"].append({"id": "c_v", "media_id": mv, "start_us": 0, "in_us": 0, "out_us": out,
                                    "link": "l_1"})
    t["tracks"][1]["items"].append({"id": "c_a", "media_id": mv, "start_us": 0, "in_us": 0, "out_us": out,
                                    "link": "l_1"})
    cap = next(tr for tr in t["tracks"] if tr["kind"] == "caption")
    cap["cues"] = [{"id": "q_1", "start_us": 0, "end_us": 1_000_000, "text": "hello"}]
    r = call(a.c, "PUT", f"/api/v2/sequences/{sid}/timeline", a.h(),
             {"base_revision": seq["sequence"]["revision"], "timeline": t})
    assert r.status_code == 200, r.get_data(as_text=True)[:400]
    rev = r.get_json()["revision"]

    r = post(f"/api/v2/sequences/{sid}/plans", {"goal": "remove_silences", "params": {}, "base_revision": rev})
    assert r.status_code in (200, 202), r.get_data(as_text=True)[:300]
    drain()
    plan = a.c.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"][0]["id"]

    r = post(f"/api/v2/sequences/{sid}/preview", {"revision": rev})
    assert r.status_code == 202, r.get_data(as_text=True)[:300]
    pjob = r.get_json()["job_id"]
    drain()
    res = a.c.get(f"/api/v2/jobs/{pjob}", base_url=BASE).get_json()
    key = (res.get("job") or res)["result"]["key"]

    ids = {"jid": job, "mid": mv, "mid_image": mi, "mid_version": mver, "pid": pv, "pid_image": pi, "plan": plan,
           "sid": sid, "vid": vid, "key": key, "track_id": cap["id"], "fmt": "srt", "kind": "proxy", "rev": rev,
           "name_model": "yunet", "name_font": None, "filename": "favicon.svg", "subpath": "projects"}
    from studio_api.video import fonts
    names = [f["file"] for f in fonts.public_manifest().get("files", []) if f.get("file")]
    ids["name_font"] = names[0] if names else "missing.ttf"
    anon = app.test_client()
    anon.environ_base["HTTP_HOST"] = "localhost"
    return {"a": a, "b": b, "anon": anon, "ids": ids, "timeline": t}


def concrete(rule: str, ids: dict, image: bool = False) -> str:
    """The rule with user A's real ids (the image media for image-only routes)."""
    def sub(m):
        var = m.group(1)
        if var == "pid":
            return ids["plan"] if rule.startswith("/api/v2/plans/") else ids["pid"]
        if var == "mid":
            return ids["mid_image"] if image else ids["mid"]
        if var == "name":
            return ids["name_font"] if "fonts" in rule else ids["name_model"]
        return str(ids[var])
    return re.sub(r"<(?:[a-z]+:)?([a-z_]+)>", sub, rule)


IMAGE_ROUTES = {"/api/v2/media/<mid>/analysis", "/api/v2/media/<mid>/analyze", "/api/v2/media/<mid>/edits",
                "/api/v2/media/<mid>/export", "/api/v2/media/<mid>/plan", "/api/v2/media/<mid>/preview",
                "/api/v2/media/<mid>/versions"}


def body_for(method: str, rule: str, w: dict):
    """A well-formed body, so a refusal comes from the owner check, not from validation."""
    rev = w["ids"]["rev"]
    return {
        ("POST", "/api/v2/media/<mid>/edits"): {"plan": IMG_PLAN},
        ("POST", "/api/v2/media/<mid>/preview"): {"plan": IMG_PLAN},
        ("POST", "/api/v2/media/<mid>/export"): {"format": "png"},
        ("PATCH", "/api/v2/projects/<pid>"): {"name": "Renamed"},
        ("POST", "/api/v2/projects/<pid>/sequences"): {"name": "Other"},
        ("PATCH", "/api/v2/sequences/<sid>"): {"name": "Renamed"},
        ("PATCH", "/api/v2/versions/<vid>"): {"label": "Renamed"},
        ("POST", "/api/v2/sequences/<sid>/plans"): {"goal": "remove_silences", "params": {}, "base_revision": rev},
        ("POST", "/api/v2/sequences/<sid>/preview"): {"revision": rev},
        ("POST", "/api/v2/sequences/<sid>/render"): {"revision": rev, "settings": {"format": "mp4_h264",
                                                                                   "captions": "none"}},
        ("POST", "/api/v2/sequences/<sid>/restore"): {"revision": 1, "base_revision": rev},
        ("PUT", "/api/v2/sequences/<sid>/timeline"): {"base_revision": rev, "timeline": w["timeline"]},
        ("POST", "/api/v2/sequences/<sid>/captions/parse"): {"text": "1\n00:00:00,000 --> 00:00:01,000\nHi\n",
                                                             "format": "srt"},
        ("POST", "/api/v2/sequences/<sid>/captions/from-transcript"): {"media_id": w["ids"]["mid"]},
        ("POST", "/api/v2/plans/<pid>/apply"): {"base_revision": rev},
        ("POST", "/api/v2/media/<mid>/transcribe"): {"engine": "faster-whisper", "model": "whisper_base",
                                                     "language": "auto", "quality": "standard",
                                                     "vad_filter": True},
    }.get((method, rule), {})


# ── state snapshot: every row of studio.db and every file in the data folder ──

def snapshot() -> str:
    from studio_api import config
    from studio_api.db import connect
    h = hashlib.sha256()
    conn = connect()
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for t in tables:
            h.update(t.encode())
            for row in conn.execute(f'SELECT * FROM "{t}" ORDER BY rowid'):
                h.update(json.dumps([row[k] for k in row.keys()], default=str).encode())
    finally:
        conn.close()
    root = Path(config.data_dir())
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.name.startswith("studio.db"):
            h.update(str(p.relative_to(root)).encode())
            h.update(hashlib.sha256(p.read_bytes()).digest())
    with sqlite3.connect(os.environ["AIKINZ_USERS_DB"]) as u:
        for row in u.execute("SELECT * FROM users ORDER BY id"):
            h.update(json.dumps(row, default=str).encode())
    return h.hexdigest()


def is_csrf(r) -> bool:
    text = r.get_data(as_text=True)
    return r.status_code == 400 and ("CSRF token" in text or "Security token" in text)


# ── anonymous: the exact answer of every pair ─────────────────────────────

def test_anonymous_answers_are_exact_and_change_nothing(world, app):
    anon, ids = world["anon"], world["ids"]
    t = _token(anon.get("/login", base_url=BASE).get_data(as_text=True))   # anon's own valid token
    before = snapshot()
    wrong = []
    for method, rule, auth, _ in CLASSIFICATION:
        if (method, rule) in {("POST", "/login"), ("POST", "/register")}:
            continue                                   # public forms: covered by test_security.py
        url = concrete(rule, ids, image=rule in IMAGE_ROUTES)
        r = call(anon, method, url, {"X-CSRFToken": t, **ORIGIN}, {} if STATE(method) else None)
        loc = r.headers.get("Location", "")
        if auth == API:
            ok = r.status_code == 401 and r.is_json and r.get_json().get("error") == "Login required"
        elif auth == PAGE:
            ok = r.status_code == 302 and loc.endswith(f"/login?next={url}")
        elif auth == ACTION:
            ok = r.status_code == 302 and "/login" in loc
        elif auth == REDIRECT:
            ok = (r.status_code, loc) in {(302, "/studio"), (301, "/static/favicon.svg")}
        else:
            ok = r.status_code == 200
        if not ok:
            wrong.append((method, url, r.status_code, loc))
    assert wrong == [], "\n".join(map(repr, wrong))
    assert snapshot() == before
    # the redirect chains end where §6.1 says
    assert anon.get("/studio", base_url=BASE).headers["Location"].endswith("/login?next=/studio")
    assert anon.get("/static/favicon.svg", base_url=BASE).status_code == 200


# ── header policy on every state-changing pair ────────────────────────────

def _policy_url(rule: str) -> str:
    """Unknown, well-formed ids: a request that passes the guard ends in the view's 404 or a
    validation error, never in a state change of A's objects."""
    return re.sub(r"<int:[a-z_]+>", "1", re.sub(r"<(?:[a-z]+:)?[a-z_]+>", UNKNOWN, rule))


STATE_PAIRS = [(m, r) for m, r, _, _ in CLASSIFICATION if STATE(m) and r != "/logout"]


@pytest.mark.parametrize("method,rule", STATE_PAIRS, ids=[f"{m} {r}" for m, r in STATE_PAIRS])
def test_header_policy(world, method, rule):
    a = world["a"]
    url = _policy_url(rule)
    body = {}
    send = lambda headers, **kw: call(a.c, method, url, headers, body, **kw)  # noqa: E731
    same_ref = BASE + "/studio"

    r = send(dict(ORIGIN))
    assert is_csrf(r), ("no token", r.status_code)
    r = send({"X-CSRFToken": a.token, "Origin": EVIL})
    assert r.status_code == 403, ("foreign Origin", r.status_code)
    r = send({"X-CSRFToken": a.token, "Referer": EVIL + "/x"})
    assert r.status_code == 403, ("foreign Referer", r.status_code)
    r = send({"X-CSRFToken": a.token})
    assert r.status_code != 403 and not is_csrf(r) and r.status_code < 500, ("no headers + token", r.status_code)
    r = send({})
    assert is_csrf(r), ("no headers, no token", r.status_code)
    r = send({"X-CSRFToken": a.token, "Origin": "null"})
    assert r.status_code == 403, ("Origin: null", r.status_code)
    r = send({"X-CSRFToken": a.token, "Origin": "null", "Referer": same_ref})
    assert r.status_code == 403, ("Origin: null + same-site Referer", r.status_code)
    r = call(a.c, method, url, {"X-CSRFToken": a.token, **ORIGIN, "Host": "evil.example"}, body,
             base_url="http://evil.example")
    assert r.status_code == 400, ("foreign Host", r.status_code)


def test_logout_header_policy(app):
    """/logout separately: the allowed cases sign the user out, so each case has its own user."""
    for headers, expected in (
            (lambda u: dict(ORIGIN), "csrf"),
            (lambda u: {"X-CSRFToken": u.token, "Origin": EVIL}, 403),
            (lambda u: {"X-CSRFToken": u.token, "Referer": EVIL + "/x"}, 403),
            (lambda u: {"X-CSRFToken": u.token, "Origin": "null"}, 403),
            (lambda u: {}, "csrf"),
            (lambda u: {"X-CSRFToken": u.token}, 302),
            (lambda u: {"X-CSRFToken": u.token, **ORIGIN}, 302)):
        u = new_user(app)
        r = call(u.c, "POST", "/logout", headers(u))
        if expected == "csrf":
            assert is_csrf(r), r.status_code
        else:
            assert r.status_code == expected, (headers(u), r.status_code)
        signed_in = u.c.get("/api/v2/me", base_url=BASE).status_code == 200
        assert signed_in == (expected != 302)


# ── another user's ids ────────────────────────────────────────────────────

OWNED = [(m, r) for m, r, auth, _ in CLASSIFICATION
         if auth == API and set(id_kinds(r)) - SHARED_KINDS]


def test_owner_get_controls_prove_the_ids_are_real(world):
    """A's own GET of each owned URL is not 404 (the 404s for B below are about ownership)."""
    a, ids = world["a"], world["ids"]
    missing = []
    for m, rule in OWNED:
        if m != "GET":
            continue
        url = concrete(rule, ids, image=rule in IMAGE_ROUTES)
        r = a.c.get(url, base_url=BASE)
        if r.status_code == 404:
            missing.append((url, r.get_data(as_text=True)[:120]))
    assert missing == [], "\n".join(map(repr, missing))


def test_other_users_ids_answer_404_and_change_nothing(world):
    a, b, ids = world["a"], world["b"], world["ids"]
    before = snapshot()
    wrong = []
    for m, rule in OWNED:
        url = concrete(rule, ids, image=rule in IMAGE_ROUTES)
        if rule == "/api/v2/projects/<pid>/media":
            r = call(b.c, m, url, b.h(), data={"file": (open(__file__, "rb"), "x.png")},
                     content_type="multipart/form-data")
        else:
            r = call(b.c, m, url, b.h(), body_for(m, rule, world) if STATE(m) else None)
        if r.status_code != 404:
            wrong.append((m, url, r.status_code, r.get_data(as_text=True)[:120]))
    # the image-only routes with the version's media id too
    for rule in sorted(IMAGE_ROUTES):
        m = next(mm for mm, rr, _, _ in CLASSIFICATION if rr == rule)
        url = rule.replace("<mid>", ids["mid_version"])
        r = call(b.c, m, url, b.h(), body_for(m, rule, world) if STATE(m) else None)
        if r.status_code != 404:
            wrong.append((m, url, r.status_code, r.get_data(as_text=True)[:120]))
    assert wrong == [], "\n".join(map(repr, wrong))
    assert snapshot() == before, "another user's refused requests changed A's rows or files"


def test_other_users_job_is_not_listed_or_reachable(world):
    a, b, ids = world["a"], world["b"], world["ids"]
    jobs = b.c.get("/api/v2/jobs", base_url=BASE).get_json()
    listed = {j["id"] for j in (jobs.get("jobs") if isinstance(jobs, dict) else jobs)}
    assert ids["jid"] not in listed
    projects = b.c.get("/api/v2/projects", base_url=BASE).get_json()
    assert ids["pid"] not in json.dumps(projects) and ids["pid_image"] not in json.dumps(projects)
    activity = b.c.get("/api/v2/activity", base_url=BASE).get_data(as_text=True)
    assert ids["jid"] not in activity and ids["pid"] not in activity


# ── a GET changes nothing ─────────────────────────────────────────────────

def test_gets_change_nothing(world):
    a, ids = world["a"], world["ids"]
    before = snapshot()
    for m, rule, auth, _ in CLASSIFICATION:
        if m == "GET":
            a.c.get(concrete(rule, ids, image=rule in IMAGE_ROUTES), base_url=BASE)
    assert snapshot() == before


# ── malformed ids and parameters ──────────────────────────────────────────

BAD_IDS = ["x" * 300, "zz-not-hex", "..", "%2e%2e", "a%5Cb", "a\\b", "%00", "a%00b", "-1",
           "\u0661\u0662\u0663", "%ff%fe", " ", "%20"]
BAD_INTS = ["99999999999999999999999999", "0", "18446744073709551616"]


def test_malformed_ids_never_500(world):
    a, ids = world["a"], world["ids"]
    wrong = []
    for m, rule, auth, files in CLASSIFICATION:
        if auth != API:
            continue
        variables = re.findall(r"<((?:[a-z]+:)?[a-z_]+)>", rule)
        for var in variables:
            values = BAD_INTS if var.startswith("int:") else BAD_IDS
            for bad in values:
                url = concrete(rule.replace(f"<{var}>", "\x00SLOT\x00"), ids, image=rule in IMAGE_ROUTES)
                url = url.replace("\x00SLOT\x00", bad)
                r = safe_call(a.c, m, url, a.h(), {} if STATE(m) else None)
                if r.status_code not in (400, 404, 405, 409, 422):
                    wrong.append((m, url[:90], r.status_code, r.get_data(as_text=True)[:80]))
    assert wrong == [], "\n".join(map(repr, wrong))


# ── path containment (§6.3) ───────────────────────────────────────────────

TRAVERSAL = ["../web_server.py", "..%2fweb_server.py", "..%2Fweb_server.py", "%2e%2e/web_server.py",
             "..\\web_server.py", "..%5cweb_server.py", "../../web_server.py", "assets/../../web_server.py",
             "/web_server.py", "C:/Windows/win.ini", "C:%5CWindows%5Cwin.ini", "c:", "favicon.svg::$DATA",
             "CON", "NUL", "nul.txt", "favicon.svg.", "favicon.svg ", "favicon.svg%20", "....//web_server.py",
             "%252e%252e/web_server.py"]
SENTINELS = [b"allow_unsafe_werkzeug", b"[fonts]", b"for 16-bit app support", b"SECRET_KEY"]


def _leak(r) -> bool:
    return any(s in r.data for s in SENTINELS)


# The exact answer of /studio/<path> when the frontend is not built (studio_api.init_studio).
STUDIO_NOT_BUILT = (b"<h2>AI Kinz Studio is not built yet</h2>"
                    b"<p>Run <code>npm install</code> and <code>npm run build</code> in "
                    b"<code>frontend/</code>, then reload.</p>")


def studio_answer_ok(r, spa_index) -> bool:
    """/studio/<path> exception, accepted in the S1 review (F3): /studio serves the SPA shell
    for deep links, so besides 400/404 the only acceptable answers are the exact index.html
    bytes (build present) or the exact not-built 503 page (build absent). Any other file or
    response is wrong."""
    if r.status_code in (400, 404):
        return True
    if spa_index is not None:
        return r.status_code == 200 and r.data == spa_index
    return r.status_code == 503 and r.data == STUDIO_NOT_BUILT


def test_shared_file_rules_are_contained(world):
    """/static/ and /studio-assets/fonts/: 400/404 only. /studio/: 400/404, or the SPA shell
    (studio_answer_ok). No traversal form or Windows alias of a real file is served (F3)."""
    from studio_api import STUDIO_DIST
    a = world["a"]
    spa_index = (STUDIO_DIST / "index.html").read_bytes() if (STUDIO_DIST / "index.html").exists() else None
    wrong = []
    for prefix in ("/static/", "/studio-assets/fonts/", "/studio/"):
        for bad in TRAVERSAL:
            r = safe_call(a.c, "GET", prefix + bad, follow_redirects=True)   # "//" → 308 to the merged path
            ok = studio_answer_ok(r, spa_index) if prefix == "/studio/" else r.status_code in (400, 404)
            if _leak(r) or not ok:
                wrong.append((prefix + bad, r.status_code, r.data[:60]))
    assert wrong == [], "\n".join(map(repr, wrong))


def test_studio_answers_only_the_exact_not_built_page_without_a_build(world, monkeypatch, tmp_path):
    """With no frontend build, /studio/<path> answers 400/404 or exactly the known 503 page."""
    import studio_api
    monkeypatch.setattr(studio_api, "STUDIO_DIST", tmp_path / "no-build")
    a = world["a"]
    wrong = []
    for bad in TRAVERSAL + ["projects", "assets/index.js"]:
        r = safe_call(a.c, "GET", "/studio/" + bad, follow_redirects=True)
        if _leak(r) or not studio_answer_ok(r, None):
            wrong.append(("/studio/" + bad, r.status_code, r.data[:60]))
    assert wrong == [], "\n".join(map(repr, wrong))


def test_missing_studio_assets_are_404_not_the_spa(world):
    """A missing build asset under /studio/assets/ is a real 404, never the SPA fallback,
    including Windows aliases of a real asset name."""
    from studio_api import STUDIO_DIST
    a = world["a"]
    real = sorted(p.name for p in (STUDIO_DIST / "assets").glob("*.js"))[:1] if (STUDIO_DIST / "assets").is_dir() else []
    names = ["missing-0000.js", "missing.css", "sub/missing.js", "../assets/missing.js"]
    names += [f"{n}{suffix}" for n in real for suffix in (".", " ", "%20", "::$DATA")]
    wrong = []
    for n in names:
        r = safe_call(a.c, "GET", "/studio/assets/" + n, follow_redirects=True)
        if r.status_code != 404:
            wrong.append(("/studio/assets/" + n, r.status_code, r.data[:60]))
    if real:   # the control: the real asset itself is served
        assert a.c.get("/studio/assets/" + real[0], base_url=BASE).status_code == 200
    assert wrong == [], "\n".join(map(repr, wrong))


def test_owner_file_rules_are_contained(world):
    a, ids = world["a"], world["ids"]
    wrong = []
    urls = []
    for bad in TRAVERSAL:
        urls += [f"/api/v2/media/{ids['mid']}/derivatives/{bad}", f"/api/v2/previews/{bad}",
                 f"/api/v2/sequences/{ids['sid']}/captions/{bad}.srt",
                 f"/api/v2/sequences/{ids['sid']}/captions/{ids['track_id']}.{bad}", f"/api/v2/media/{bad}/file"]
    for url in urls:
        r = safe_call(a.c, "GET", url, follow_redirects=True)
        if _leak(r) or r.status_code not in (400, 404):
            wrong.append((url, r.status_code))
    assert wrong == [], "\n".join(map(repr, wrong))


def test_resolve_media_refuses_every_traversal_form():
    from studio_api import storage
    pid = "a" * 32
    forms = ["../../secret.txt", "..\\..\\secret.txt", "media/2/" + pid + "/x.png", "C:/Windows/win.ini",
             "C:\\Windows\\win.ini", "/etc/passwd", "\\\\server\\share\\x", f"media/1/{pid}/../../../x",
             f"media/1/{pid}/x.png::$DATA", f"media/1/{pid}/CON", f"media/1/{pid}/x.png.", f"media/1/{pid}/x.png ",
             "", "."]
    allowed = []
    for bad in forms:
        try:
            p = storage.resolve_media(bad, 1, pid)
        except (PermissionError, ValueError, OSError):
            continue
        allowed.append((bad, str(p)))
    assert allowed == [], "\n".join(map(repr, allowed))


# ── malformed and oversized bodies ────────────────────────────────────────

# Top-level values that are not a JSON object, and bodies that are not JSON.
NON_OBJECT_BODIES = [("raw", "this is not json"), ("raw", "{"), ("json", []), ("json", None), ("json", "text"),
                     ("json", 7)]
# JSON objects of the wrong shape.
BAD_OBJECT_BODIES = [("json", {"name": 5, "label": [], "revision": "x", "base_revision": [], "timeline": 7,
                               "plan": 3, "settings": 1, "format": 9, "goal": 1, "params": [], "range": "x",
                               "text": 4, "media_id": {}, "ids": "x", "kind": [], "unknown_field": 1,
                               "refresh": "x", "enabled": 5, "confirm": "x", "suggestions": 5, "job_ids": 5}),
                     ("json", {"revision": 10 ** 30, "base_revision": -1}), ("json", {"plan": {"version": 1, "steps": 5}}),
                     ("json", {"timeline": {"tracks": "x"}, "base_revision": 1})]
BAD_BODIES = NON_OBJECT_BODIES + BAD_OBJECT_BODIES


def reads_json_body(app, method: str, rule: str) -> bool:
    """The view parses a JSON request body (directly, or through api.json_object or video_api._json_body)."""
    import inspect
    for r in app.url_map.iter_rules():
        if r.rule == rule and method in r.methods:
            src = inspect.getsource(app.view_functions[r.endpoint])
            return any(k in src for k in ("get_json", "_json_body(", "json_object("))
    raise AssertionError(f"no such pair {method} {rule}")


def body_routes(app):
    """(method, rule) of every authenticated API pair that reads a JSON body (no model downloads)."""
    return [(m, rule) for m, rule, auth, _ in CLASSIFICATION
            if auth == API and m in ("POST", "PUT", "PATCH") and "/models/" not in rule
            and reads_json_body(app, m, rule)]


def readable_error(r) -> bool:
    return r.is_json and isinstance(r.get_json(), dict) and bool(r.get_json().get("error"))


def test_oversized_bodies_are_refused(world, app, monkeypatch):
    a, ids = world["a"], world["ids"]
    from studio_api.video.timeline import LIMITS
    big = dict(world["timeline"])
    big["markers"] = [{"id": f"m_{i}", "at_us": i, "label": "x" * 100} for i in range(LIMITS["doc_bytes"] // 100)]
    r = call(a.c, "PUT", f"/api/v2/sequences/{ids['sid']}/timeline", a.h(), {"base_revision": ids["rev"],
                                                                                "timeline": big})
    assert r.status_code in (413, 422), r.status_code
    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 4096)
    r = call(a.c, "POST", f"/api/v2/projects/{ids['pid_image']}/media", a.h(),
             data={"file": (open(Path(__file__), "rb"), "big.png")}, content_type="multipart/form-data")
    assert r.status_code == 413, r.status_code


EMPTY = object()   # a request with no body at all (how the Studio calls these routes without options)


def valid_controls(w):
    """(method, rule, body, status): well-formed requests to handlers that read a JSON body,
    with their answers at 8e61744, before the F2 fix. Destructive ones stop at validation."""
    rev = w["ids"]["rev"]
    return [
        ("POST", "/api/v2/projects", {"name": "Ctl", "kind": "image"}, 201),
        ("POST", "/api/v2/projects", EMPTY, 400),
        ("PATCH", "/api/v2/projects/<pid>", {"name": "Vid"}, 200),
        ("PATCH", "/api/v2/projects/<pid>", EMPTY, 400),
        ("POST", "/api/v2/media/<mid>/analyze", {}, 200),
        ("POST", "/api/v2/media/<mid>/analyze", EMPTY, 200),
        ("POST", "/api/v2/media/<mid>/analyze", {"refresh": True}, 200),
        ("POST", "/api/v2/media/<mid>/edits", {"plan": IMG_PLAN}, 202),
        ("POST", "/api/v2/media/<mid>/edits", EMPTY, 422),
        ("POST", "/api/v2/media/<mid>/preview", {"plan": IMG_PLAN}, 200),
        ("POST", "/api/v2/media/<mid>/preview", EMPTY, 422),
        ("PATCH", "/api/v2/versions/<vid>", {"label": "Ctl"}, 200),
        ("PATCH", "/api/v2/versions/<vid>", EMPTY, 422),
        ("POST", "/api/v2/media/<mid>/export", {"format": "png"}, 202),
        ("POST", "/api/v2/media/<mid>/export", EMPTY, 202),
        ("POST", "/api/v2/projects/<pid>/sequences", {"name": "Ctl"}, 201),
        ("POST", "/api/v2/projects/<pid>/sequences", EMPTY, 201),
        ("PATCH", "/api/v2/sequences/<sid>", {"name": "Main"}, 200),
        ("PATCH", "/api/v2/sequences/<sid>", EMPTY, 422),
        ("POST", "/api/v2/sequences/<sid>/duplicate", {"name": "Copy"}, 201),
        ("POST", "/api/v2/sequences/<sid>/duplicate", EMPTY, 201),
        ("POST", "/api/v2/sequences/<sid>/restore", {"revision": rev, "base_revision": rev + 1000}, 409),
        ("POST", "/api/v2/sequences/<sid>/restore", EMPTY, 422),
        ("POST", "/api/v2/plans/<pid>/preview", {}, 422),
        ("POST", "/api/v2/plans/<pid>/preview", EMPTY, 422),
        ("POST", "/api/v2/plans/<pid>/apply", {"base_revision": rev}, 422),
        ("POST", "/api/v2/plans/<pid>/apply", EMPTY, 422),
        ("POST", "/api/v2/plans/<pid>/sequences", {"suggestions": []}, 409),
        ("POST", "/api/v2/plans/<pid>/sequences", EMPTY, 409),
        # B13 controls: the documented optional fields keep their defaults, and a well-typed
        # id that names nothing is still a 404 (not the new 400 for a wrong type).
        ("POST", "/api/v2/projects", {"name": "Only a name"}, 201),
        ("POST", "/api/v2/projects", {"name": "Null kind", "kind": None}, 201),
        ("POST", "/api/v2/media/<mid>/analyze", {"refresh": False}, 200),
        ("POST", "/api/v2/projects/<pid>/sequences", {}, 201),
        ("POST", "/api/v2/projects/<pid>/sequences", {"name": None}, 201),
        ("POST", "/api/v2/sequences/<sid>/duplicate", {}, 201),
        ("POST", "/api/v2/sequences/<sid>/duplicate", {"name": None}, 201),
        ("POST", "/api/v2/sequences/<sid>/captions/parse", {"media_id": "0" * 32}, 404),
    ]


def test_valid_and_empty_bodies_keep_their_behaviour(world):
    """F2 control: well-formed object bodies, and requests with no body, answer as before the fix."""
    a, ids = world["a"], world["ids"]
    got = []
    for m, rule, body, want in valid_controls(world):
        url = concrete(rule, ids, image=rule in IMAGE_ROUTES)
        r = safe_call(a.c, m, url, a.h()) if body is EMPTY else safe_call(a.c, m, url, a.h(), body)
        if r.status_code != want:
            got.append((m, rule, "no body" if body is EMPTY else json.dumps(body)[:50], want, r.status_code,
                        r.get_data(as_text=True)[:120]))
    assert got == [], "\n".join(map(repr, got))


def test_non_object_bodies_are_refused_without_change(world, app):
    """F2: a handler that reads a JSON body refuses a body that is not a JSON object
    (invalid JSON, an array, null, a string or a number) with 400/422 and a readable error,
    and nothing in the database or the data folder changes. Replacing such a body with {}
    would let an invalid state-changing request succeed with default values."""
    a, ids = world["a"], world["ids"]
    routes = body_routes(app)
    assert len(routes) >= 25, routes
    wrong = []
    for m, rule in routes:
        url = concrete(rule, ids, image=rule in IMAGE_ROUTES)
        for kind, body in NON_OBJECT_BODIES:
            before = snapshot()
            data = body if kind == "raw" else json.dumps(body)
            r = safe_call(a.c, m, url, a.h(), data=data, content_type="application/json")
            changed = snapshot() != before
            if r.status_code not in (400, 422) or not readable_error(r) or changed:
                wrong.append((m, rule, kind, str(body)[:20], r.status_code, "changed" if changed else "",
                              r.get_data(as_text=True)[:80]))
    assert wrong == [], "\n".join(map(repr, wrong))


# ── B13: route-specific malformed objects (§6.2) ──────────────────────────
#
# Each case is one well-formed request with ONE field broken: a wrong type, a
# missing required field, an unknown field where the route's schema is closed,
# or an invalid timeline structure. Every case must be refused with 400/422 and
# a readable error, and must not create or change any row, job or file.

DROP = object()   # remove the field from the base body


def _with(base: dict, **changes) -> dict:
    out = dict(base)
    for k, v in changes.items():
        if v is DROP:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def _timeline_with(w, mutate) -> dict:
    t = json.loads(json.dumps(w["timeline"]))
    mutate(t)
    return t


def _short_form_plan(w) -> str:
    """A proposed short-form plan of A's sequence, so /plans/<pid>/sequences reaches its
    body validation (the world's remove_silences plan is refused first by its state, 409)."""
    a, ids = w["a"], w["ids"]
    if "plan_short" not in ids:
        r = call(a.c, "POST", f"/api/v2/sequences/{ids['sid']}/plans", a.h(),
                 {"goal": "short_form", "params": {"window_s": 15, "count": 1}, "base_revision": ids["rev"]})
        assert r.status_code in (200, 202), r.get_data(as_text=True)[:300]
        drain()
        plans = a.c.get(f"/api/v2/sequences/{ids['sid']}/plans", base_url=BASE).get_json()["plans"]
        short = [p for p in plans if p.get("goal") == "short_form" and p.get("status") == "proposed"]
        assert short, plans
        ids["plan_short"] = short[0]["id"]
    return ids["plan_short"]


def malformed_object_cases(w):
    """(method, rule, label, body, url_override): the route-specific B13 cases."""
    ids, rev, t = w["ids"], w["ids"]["rev"], w["timeline"]
    audio_track = next(tr["id"] for tr in t["tracks"] if tr["kind"] == "audio")
    cases = []

    def add(m, rule, base, label, body, url=None):
        cases.append((m, rule, label, body, url))

    # settings (closed schema)
    S = ("PUT", "/api/v2/settings")
    add(*S, None, "language wrong type", {"language": 5})
    add(*S, None, "reduce_motion wrong type", {"reduce_motion": "yes"})
    add(*S, None, "default_project_kind wrong type", {"default_project_kind": []})
    add(*S, None, "unknown setting", {"unknown_setting": True})
    add(*S, None, "language unhashable", {"language": []})

    # projects
    P = ("POST", "/api/v2/projects")
    base = {"name": "Typed", "kind": "image"}
    add(*P, base, "name missing", _with(base, name=DROP))
    for v in (5, 1.5, True, ["x"], {"a": 1}):
        add(*P, base, f"name {type(v).__name__}", _with(base, name=v))
    for v in ([], {}, 0, False, 5, ""):
        add(*P, base, f"kind {v!r}", _with(base, kind=v))
    add(*P, base, "kind unknown value", _with(base, kind="podcast"))

    R = ("PATCH", "/api/v2/projects/<pid>")
    add(*R, None, "name missing", {})
    for v in (5, True, ["Vid"], {"a": 1}):
        add(*R, None, f"name {type(v).__name__}", {"name": v})

    # sequences
    C = ("POST", "/api/v2/projects/<pid>/sequences")
    for v in (5, True, ["x"], {"a": 1}):
        add(*C, None, f"name {type(v).__name__}", {"name": v})
    add(*C, None, "settings wrong type", {"settings": "x"})
    add(*C, None, "settings.fps wrong type", {"settings": {"fps": "x"}})
    add(*C, None, "settings.width wrong type", {"settings": {"width": "1920"}})
    add(*C, None, "settings unknown key", {"settings": {"unknown_key": 1}})

    N = ("PATCH", "/api/v2/sequences/<sid>")
    add(*N, None, "name missing", {})
    for v in (5, True, ["Main"], {"a": 1}):
        add(*N, None, f"name {type(v).__name__}", {"name": v})

    D = ("POST", "/api/v2/sequences/<sid>/duplicate")
    for v in (5, True, ["x"], {"a": 1}):
        add(*D, None, f"name {type(v).__name__}", {"name": v})

    # image media
    A = ("POST", "/api/v2/media/<mid>/analyze")
    for v in ("yes", 1, [], {}):
        add(*A, None, f"refresh {v!r}", {"refresh": v})

    E = ("POST", "/api/v2/media/<mid>/edits")
    add(*E, None, "plan missing", {})
    add(*E, None, "plan wrong type", {"plan": 3})
    add(*E, None, "plan.steps wrong type", {"plan": {"version": 1, "steps": 5}})
    add(*E, None, "step params wrong type", {"plan": {"version": 1, "steps": [{"op": "exposure",
                                                                               "params": {"ev": "x"}}]}})
    add(*E, None, "label wrong type", {"plan": IMG_PLAN, "label": 5})

    V = ("POST", "/api/v2/media/<mid>/preview")
    add(*V, None, "plan missing", {})
    add(*V, None, "plan wrong type", {"plan": 3})
    add(*V, None, "plan.steps wrong type", {"plan": {"version": 1, "steps": "x"}})

    X = ("POST", "/api/v2/media/<mid>/export")
    for k, v in (("format", 9), ("format", []), ("quality", "90"), ("quality", True), ("max_long_side", "100"),
                 ("strip_metadata", "no"), ("unknown_option", 1)):
        add(*X, None, f"{k} {v!r}", {"format": "png", k: v})

    L = ("PATCH", "/api/v2/versions/<vid>")
    add(*L, None, "label missing", {})
    for v in (5, True, ["x"], {"a": 1}):
        add(*L, None, f"label {type(v).__name__}", {"label": v})

    # video media (empty-object routes)
    for rule in ("/api/v2/media/<mid>/extract-audio", "/api/v2/media/<mid>/stabilize"):
        add("POST", rule, None, "unknown field", {"unknown_field": 1})

    T = ("POST", "/api/v2/media/<mid>/transcribe")
    tb = body_for(*T, w)
    for k in ("engine", "model", "language", "quality", "vad_filter"):
        add(*T, tb, f"{k} missing", _with(tb, **{k: DROP}))
    for k, v in (("engine", 5), ("engine", []), ("model", 5), ("language", 5), ("language", {}),
                 ("quality", []), ("vad_filter", "true"),
                 ("quiet_speech", "yes"), ("unknown_field", 1)):
        add(*T, tb, f"{k} {v!r}", _with(tb, **{k: v}))
    add(*T, tb, "sequence_id wrong type", _with(tb, sequence_id=5, caption_track_id=ids["track_id"]))
    add(*T, tb, "caption_track_id without sequence_id", _with(tb, caption_track_id=ids["track_id"]))

    # sequences: timeline, revisions, plans, captions, render
    TL = ("PUT", "/api/v2/sequences/<sid>/timeline")
    tlb = {"base_revision": rev, "timeline": t}
    add(*TL, tlb, "timeline missing", _with(tlb, timeline=DROP))
    add(*TL, tlb, "base_revision missing", _with(tlb, base_revision=DROP))
    for v in ("1", 1.0, True, [rev], 0):
        add(*TL, tlb, f"base_revision {v!r}", _with(tlb, base_revision=v))
    add(*TL, tlb, "reason wrong type", _with(tlb, reason=5))
    add(*TL, tlb, "reason unhashable", _with(tlb, reason=[]))
    add(*TL, tlb, "label wrong type", _with(tlb, label=5))
    add(*TL, tlb, "timeline wrong type", _with(tlb, timeline=7))
    add(*TL, tlb, "tracks wrong type", _with(tlb, timeline=_timeline_with(w, lambda d: d.update(tracks="x"))))
    add(*TL, tlb, "tracks missing", _with(tlb, timeline=_timeline_with(w, lambda d: d.pop("tracks"))))
    add(*TL, tlb, "settings missing", _with(tlb, timeline=_timeline_with(w, lambda d: d.pop("settings"))))
    add(*TL, tlb, "unknown timeline key", _with(tlb, timeline=_timeline_with(w, lambda d: d.update(extra=1))))
    add(*TL, tlb, "fps wrong type", _with(tlb, timeline=_timeline_with(
        w, lambda d: d["settings"].update(fps="30"))))
    add(*TL, tlb, "items wrong type", _with(tlb, timeline=_timeline_with(
        w, lambda d: d["tracks"][0].update(items="x"))))
    add(*TL, tlb, "clip start_us wrong type", _with(tlb, timeline=_timeline_with(
        w, lambda d: d["tracks"][0]["items"][0].update(start_us="0"))))
    add(*TL, tlb, "clip media_id wrong type", _with(tlb, timeline=_timeline_with(
        w, lambda d: d["tracks"][0]["items"][0].update(media_id=5))))
    add(*TL, tlb, "clip out before in", _with(tlb, timeline=_timeline_with(
        w, lambda d: d["tracks"][0]["items"][0].update(out_us=0))))
    add(*TL, tlb, "cue text wrong type", _with(tlb, timeline=_timeline_with(
        w, lambda d: next(x for x in d["tracks"] if x["kind"] == "caption")["cues"][0].update(text=5))))

    RS = ("POST", "/api/v2/sequences/<sid>/restore")
    rsb = {"revision": 1, "base_revision": rev}
    for k in ("revision", "base_revision"):
        add(*RS, rsb, f"{k} missing", _with(rsb, **{k: DROP}))
        for v in ("1", 1.0, True, [1]):
            add(*RS, rsb, f"{k} {v!r}", _with(rsb, **{k: v}))

    PL = ("POST", "/api/v2/sequences/<sid>/plans")
    plb = body_for(*PL, w)
    add(*PL, plb, "goal missing", _with(plb, goal=DROP))
    add(*PL, plb, "base_revision missing", _with(plb, base_revision=DROP))
    add(*PL, plb, "goal wrong type", _with(plb, goal=1))
    add(*PL, plb, "goal unhashable", _with(plb, goal=[]))
    add(*PL, plb, "params wrong type", _with(plb, params=[]))
    add(*PL, plb, "unknown parameter", _with(plb, params={"unknown_param": 1}))
    add(*PL, plb, "base_revision wrong type", _with(plb, base_revision=str(rev)))

    PV = ("POST", "/api/v2/sequences/<sid>/preview")
    add(*PV, None, "revision missing", {})
    for v in ("1", 1.0, True):
        add(*PV, None, f"revision {v!r}", {"revision": v})
    add(*PV, None, "range wrong type", {"revision": rev, "range": "x"})
    add(*PV, None, "range values wrong type", {"revision": rev, "range": {"in_us": "0", "out_us": 100_000}})
    add(*PV, None, "unknown field", {"revision": rev, "unknown_field": 1})

    RN = ("POST", "/api/v2/sequences/<sid>/render")
    rnb = body_for(*RN, w)
    add(*RN, rnb, "revision missing", _with(rnb, revision=DROP))
    add(*RN, rnb, "settings missing", _with(rnb, settings=DROP))
    add(*RN, rnb, "revision wrong type", _with(rnb, revision=str(rev)))
    add(*RN, rnb, "settings wrong type", _with(rnb, settings="x"))
    add(*RN, rnb, "format wrong type", _with(rnb, settings={"format": 9, "captions": "none"}))
    for k, v in (("format", []), ("quality", []), ("resolution", {}), ("captions", []), ("loudness", [])):
        add(*RN, rnb, f"settings.{k} {v!r}", _with(rnb, settings={"format": "mp4_h264", "captions": "none", k: v}))
    add(*RN, rnb, "unknown setting", _with(rnb, settings={"format": "mp4_h264", "captions": "none", "x": 1}))
    add(*RN, rnb, "unknown field", _with(rnb, unknown_field=1))

    RD = ("POST", "/api/v2/sequences/<sid>/renders/delete")
    add(*RD, None, "job_ids missing", {})
    add(*RD, None, "job_ids wrong type", {"job_ids": "x"})
    add(*RD, None, "job_ids items wrong type", {"job_ids": [5]})
    add(*RD, None, "unknown field", {"job_ids": [ids["jid"]], "unknown_field": 1})

    CP = ("POST", "/api/v2/sequences/<sid>/captions/parse")
    add(*CP, None, "media_id missing", {})
    for v in (5, [], {"a": 1}, True):
        add(*CP, None, f"media_id {type(v).__name__}", {"media_id": v})
    add(*CP, None, "unknown field", {"media_id": ids["mid"], "unknown_field": 1})

    FT = ("POST", "/api/v2/sequences/<sid>/captions/from-transcript")
    ftb = {"base_revision": rev, "audio_track_id": audio_track, "caption_track_id": ids["track_id"],
           "media_id": ids["mid"], "rules": None}
    for k in ("base_revision", "audio_track_id", "caption_track_id", "media_id", "rules"):
        add(*FT, ftb, f"{k} missing", _with(ftb, **{k: DROP}))
    for k, v in (("base_revision", "1"), ("audio_track_id", 5), ("caption_track_id", []), ("media_id", {}),
                 ("range", "x"), ("range", [5, 1]), ("transcript_id", 5), ("unknown_field", 1)):
        add(*FT, ftb, f"{k} {v!r}", _with(ftb, **{k: v}))

    # cut plans
    PP = ("POST", "/api/v2/plans/<pid>/preview")
    add(*PP, None, "enabled missing", {})
    for v in ("all", [5], {}, True):
        add(*PP, None, f"enabled {v!r}", {"enabled": v})

    PA = ("POST", "/api/v2/plans/<pid>/apply")
    pab = {"confirm": True, "base_revision": rev, "enabled": ["op_missing"]}
    add(*PA, pab, "confirm missing", _with(pab, confirm=DROP))
    add(*PA, pab, "confirm wrong type", _with(pab, confirm="true"))
    add(*PA, pab, "base_revision missing", _with(pab, base_revision=DROP))
    add(*PA, pab, "base_revision wrong type", _with(pab, base_revision=str(rev)))
    for v in ("all", [5], {}, True):
        add(*PA, pab, f"enabled {v!r}", _with(pab, enabled=v))

    PS = ("POST", "/api/v2/plans/<pid>/sequences")
    short = _short_form_plan(w)
    for label, body in (("suggestions missing", {}), ("suggestions wrong type", {"suggestions": "x"}),
                        ("suggestions items wrong type", {"suggestions": [5]}),
                        ("suggestions empty", {"suggestions": []})):
        add(*PS, None, label, body, f"/api/v2/plans/{short}/sequences")
    return cases


def test_route_specific_malformed_objects_are_refused_without_change(world, app):
    """B13 (§6.2): every authenticated route that reads a JSON body refuses a JSON object
    with a wrong field type, a missing required field, an unknown field where its schema is
    closed, or an invalid timeline structure: 400/422 with a readable error, and no row,
    job or file is created or changed. Each case is snapshotted on its own."""
    a, ids = world["a"], world["ids"]
    cases = malformed_object_cases(world)
    covered = {(m, rule) for m, rule, *_ in cases}
    missing = set(body_routes(app)) - covered
    assert missing == set(), f"body routes without route-specific cases: {sorted(missing)}"
    wrong = []
    for m, rule, label, body, url in cases:
        url = url or concrete(rule, ids, image=rule in IMAGE_ROUTES)
        before = snapshot()
        r = safe_call(a.c, m, url, a.h(), data=json.dumps(body), content_type="application/json")
        changed = snapshot() != before
        if r.status_code not in (400, 422) or not readable_error(r) or changed:
            wrong.append((m, rule, label, r.status_code, "changed" if changed else "",
                          r.get_data(as_text=True)[:90]))
    assert wrong == [], f"{len(wrong)} of {len(cases)} cases:\n" + "\n".join(map(repr, wrong))


# The only generic-bag answers below 400 from a handler that reads a JSON body. Each of
# these handlers has an open schema (unknown fields are ignored) and only optional fields,
# and the body has none of its fields, so the request is the same as an empty one; the
# field-level checks of these routes are in malformed_object_cases. Key: (method, rule,
# index in BAD_OBJECT_BODIES).
GENERIC_BAG_ACCEPTED = {
    ("POST", "/api/v2/media/<mid>/analyze", i): "options {refresh}; unknown fields ignored" for i in (1, 2, 3)
} | {
    ("POST", "/api/v2/projects/<pid>/sequences", i): "optional {name, settings}; unknown fields ignored"
    for i in (1, 2, 3)
} | {
    ("POST", "/api/v2/sequences/<sid>/duplicate", i): "optional {name}; unknown fields ignored" for i in (1, 2, 3)
}


def test_malformed_bodies_never_500(world, app):
    """Last in the module. Every authenticated POST/PUT/PATCH pair, every malformed body:
    never 500; a refusal (4xx) is readable and changes nothing; and a handler that reads a
    JSON body accepts a malformed body only where GENERIC_BAG_ACCEPTED says why (B13, S1
    review: a 2xx answer is no longer counted as readable, and every answer is snapshotted).
    Handlers that read no body ignore it, as before."""
    a, ids = world["a"], world["ids"]
    reads_body = set(body_routes(app))
    wrong = []
    for m, rule, auth, _ in CLASSIFICATION:
        if auth != API or m not in ("POST", "PUT", "PATCH") or rule == "/api/v2/projects/<pid>/media":
            continue
        if "/models/" in rule:
            continue                                  # never start a model download from a test
        url = concrete(rule, ids, image=rule in IMAGE_ROUTES)
        for kind, body in BAD_BODIES:
            data = body if kind == "raw" else json.dumps(body)
            before = snapshot()
            r = safe_call(a.c, m, url, a.h(), data=data, content_type="application/json")
            changed = snapshot() != before
            index = next((i for i, (_, b) in enumerate(BAD_OBJECT_BODIES) if b is body), None)
            if r.status_code >= 500:
                problem = "500"
            elif r.status_code >= 400:
                problem = "unreadable" if not readable_error(r) else "changed" if changed else ""
            elif (m, rule) in reads_body and (m, rule, index) not in GENERIC_BAG_ACCEPTED:
                problem = "accepted" + (" and changed" if changed else "")
            else:
                problem = ""
            if problem:
                wrong.append((m, rule, kind, str(body)[:40], r.status_code, problem))
    r = safe_call(a.c, "POST", f"/api/v2/projects/{ids['pid_image']}/media", a.h(), data={},
                  content_type="multipart/form-data")
    if r.status_code >= 500 or r.status_code < 400:
        wrong.append(("POST", "upload without a file", r.status_code))
    assert wrong == [], "\n".join(map(repr, wrong))
