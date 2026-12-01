"""Phase 3 / M1: persistent sequences — save, revision conflicts, immutable
history, restore, sequence_media integrity, same-project media, removed
media, and the security rules of every new route."""
import json
import sqlite3
from datetime import timedelta

import pytest

from conftest import BASE, ORIGIN, file_tuple
from studio_api.db import connect, utcnow
from studio_api.jobs import repository as repo
from studio_api.video import sequences as seqs


@pytest.fixture
def conn():
    c = connect()
    yield c
    c.close()


def project(u, kind="video", name="Edit"):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": kind}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]


def new_seq(u, pid, name="Main"):
    r = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": name})
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()


def with_clip(timeline, media_id, cid="c_a", start=0, out=1_000_000):
    t = json.loads(json.dumps(timeline))
    t["tracks"][0]["items"].append({"id": cid, "media_id": media_id, "start_us": start,
                                    "in_us": 0, "out_us": out, "link": "l_1"})
    t["tracks"][1]["items"].append({"id": cid + "s", "media_id": media_id, "start_us": start,
                                    "in_us": 0, "out_us": out, "link": "l_1"})
    return t


def save(u, sid, base, timeline, **extra):
    return u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                 json={"base_revision": base, "timeline": timeline, **extra})


@pytest.fixture
def edit(make_user, media):
    u = make_user()
    pid = project(u)
    vid = upload(u, pid, media["video"])
    seq = new_seq(u, pid)
    return {"u": u, "pid": pid, "vid": vid["id"], "sid": seq["sequence"]["id"], "seq": seq}


# ── create / read ──────────────────────────────────────────────────────────

def test_create_list_and_get(edit):
    u, pid, sid = edit["u"], edit["pid"], edit["sid"]
    s = edit["seq"]
    assert s["sequence"]["revision"] == 1 and s["sequence"]["duration_us"] == 0
    assert [t["kind"] for t in s["timeline"]["tracks"]] == ["video", "audio", "audio", "caption"]
    lst = u.get(f"/api/v2/projects/{pid}/sequences", base_url=BASE).get_json()["sequences"]
    assert [x["id"] for x in lst] == [sid]
    got = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert got["timeline"] == s["timeline"] and got["media"] == [] and got["warnings"] == []


def test_sequences_only_in_video_or_mixed_projects(make_user):
    u = make_user()
    r = u.post(f"/api/v2/projects/{project(u, 'image')}/sequences", base_url=BASE, json={"name": "x"})
    assert r.status_code == 400
    assert u.post(f"/api/v2/projects/{project(u, 'mixed')}/sequences", base_url=BASE,
                  json={"name": "x"}).status_code == 201


def test_create_with_settings_is_validated(make_user):
    u = make_user()
    pid = project(u)
    r = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE,
               json={"name": "Vertical", "settings": {"width": 1080, "height": 1920, "fps": {"num": 30000, "den": 1001}}})
    assert r.status_code == 201
    assert r.get_json()["timeline"]["settings"]["height"] == 1920
    bad = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "x", "settings": {"width": 1081}})
    assert bad.status_code == 422 and "even" in bad.get_json()["error"]
    assert u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": " "}).status_code == 422


# ── save, conflict, history ────────────────────────────────────────────────

def test_save_validates_normalises_and_restores_after_reload(edit):
    u, sid, vid = edit["u"], edit["sid"], edit["vid"]
    t = with_clip(edit["seq"]["timeline"], vid, out=1_500_000)
    r = save(u, sid, 1, t)
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["revision"] == 2 and body["duration_us"] == 1_500_000
    item = body["timeline"]["tracks"][0]["items"][0]
    assert item["fit"] == "contain" and item["speed"] == 1.0          # defaults filled
    # A fresh read (as after an app restart) returns exactly what was saved.
    got = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert got["sequence"]["revision"] == 2 and got["timeline"] == body["timeline"]
    assert got["media"][0]["id"] == vid and got["media"][0]["has_audio"] is True
    assert got["media"][0]["duration_us"] == pytest.approx(2_000_000, abs=50_000)


def test_stale_base_revision_is_a_conflict_and_writes_nothing(edit, conn):
    u, sid, vid = edit["u"], edit["sid"], edit["vid"]
    t = with_clip(edit["seq"]["timeline"], vid)
    assert save(u, sid, 1, t).status_code == 200                     # tab A saves → rev 2
    t2 = with_clip(edit["seq"]["timeline"], vid, out=500_000)
    r = save(u, sid, 1, t2)                                          # tab B still on rev 1
    assert r.status_code == 409
    cur = r.get_json()["current"]
    assert cur["sequence"]["revision"] == 2
    assert cur["timeline"]["tracks"][0]["items"][0]["out_us"] == 1_000_000
    row = conn.execute("SELECT revision FROM sequences WHERE id=?", (sid,)).fetchone()
    assert row["revision"] == 2
    # "Keep mine": re-save on top of the newer revision; it is pinned in history.
    r = save(u, sid, 2, t2, reason="keep_mine")
    assert r.status_code == 200 and r.get_json()["revision"] == 3
    revs = {x["revision"]: x for x in u.get(f"/api/v2/sequences/{sid}/revisions", base_url=BASE).get_json()["revisions"]}
    assert revs[3]["reason"] == "keep_mine" and revs[3]["pinned"]


def test_invalid_document_is_rejected_with_its_path(edit):
    u, sid = edit["u"], edit["sid"]
    t = json.loads(json.dumps(edit["seq"]["timeline"]))
    t["tracks"][0]["items"].append({"id": "c_x", "media_id": "f" * 32, "start_us": 0, "in_us": 0, "out_us": 10})
    r = save(u, sid, 1, t)
    assert r.status_code == 422
    assert "not available" in r.get_json()["error"] and "items[0].media_id" in r.get_json()["path"]
    for bad in ({"base_revision": "1", "timeline": t}, {"base_revision": True, "timeline": t},
                {"base_revision": 1, "timeline": t, "reason": "render"},
                {"base_revision": 1, "timeline": t, "label": "x" * 121}):
        assert u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE, json=bad).status_code == 422


def test_oversized_body_is_refused(edit):
    u, sid = edit["u"], edit["sid"]
    big = json.dumps({"base_revision": 1, "timeline": {"pad": "x" * (2 * 1024 * 1024 + 70 * 1024)}})
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE, data=big, content_type="application/json")
    assert r.status_code == 413


def test_manual_save_label_restore_and_immutable_history(edit, conn):
    u, sid, vid = edit["u"], edit["sid"], edit["vid"]
    base_doc = edit["seq"]["timeline"]
    assert save(u, sid, 1, with_clip(base_doc, vid), reason="manual", label="First cut").status_code == 200
    assert save(u, sid, 2, with_clip(base_doc, vid, out=600_000)).status_code == 200
    revs = u.get(f"/api/v2/sequences/{sid}/revisions", base_url=BASE).get_json()
    assert revs["current"] == 3
    by = {r["revision"]: r for r in revs["revisions"]}
    assert by[1]["reason"] == "create" and by[1]["pinned"]
    assert by[2]["label"] == "First cut" and by[2]["pinned"]
    assert by[3]["reason"] == "autosave" and not by[3]["pinned"]
    old = u.get(f"/api/v2/sequences/{sid}/revisions/2", base_url=BASE).get_json()["timeline"]
    assert old["tracks"][0]["items"][0]["out_us"] == 1_000_000
    r = u.post(f"/api/v2/sequences/{sid}/restore", base_url=BASE, json={"revision": 2, "base_revision": 3})
    assert r.status_code == 200 and r.get_json()["revision"] == 4
    assert u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"] == old
    assert u.post(f"/api/v2/sequences/{sid}/restore", base_url=BASE,
                  json={"revision": 1, "base_revision": 3}).status_code == 409     # stale base
    assert u.get(f"/api/v2/sequences/{sid}/revisions/99", base_url=BASE).status_code == 404
    # The database itself refuses to rewrite history.
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        conn.execute("UPDATE sequence_revisions SET timeline_json='{}' WHERE sequence_id=? AND revision=2", (sid,))
    with pytest.raises(sqlite3.DatabaseError, match="cannot be deleted"):
        conn.execute("DELETE FROM sequence_revisions WHERE sequence_id=? AND revision=2", (sid,))
    with pytest.raises(sqlite3.DatabaseError, match="cannot be unpinned"):
        conn.execute("UPDATE sequence_revisions SET pinned=0 WHERE sequence_id=? AND revision=2", (sid,))


def test_autosave_history_is_coalesced_and_capped(edit, conn, monkeypatch):
    u, sid, vid = edit["u"], edit["sid"], edit["vid"]
    base_doc = edit["seq"]["timeline"]
    for i in range(4):                                           # quick autosaves → only the newest is kept
        assert save(u, sid, 1 + i, with_clip(base_doc, vid, out=100_000 * (i + 2))).status_code == 200
    kept = [r["revision"] for r in conn.execute(
        "SELECT revision FROM sequence_revisions WHERE sequence_id=? AND pinned=0", (sid,))]
    assert kept == [5]
    monkeypatch.setattr(seqs, "AUTOSAVE_COALESCE", timedelta(0))
    monkeypatch.setattr(seqs, "AUTOSAVE_KEEP", 3)
    for i in range(5):
        assert save(u, sid, 5 + i, with_clip(base_doc, vid, out=100_000 * (i + 2))).status_code == 200
    kept = [r["revision"] for r in conn.execute(
        "SELECT revision FROM sequence_revisions WHERE sequence_id=? AND pinned=0 ORDER BY revision", (sid,))]
    assert kept == [8, 9, 10]
    # The current revision is always in history; pinned ones are never pruned.
    assert conn.execute("SELECT pinned FROM sequence_revisions WHERE sequence_id=? AND revision=1",
                        (sid,)).fetchone()["pinned"] == 1


def test_pinning_a_revision_protects_it_from_pruning(edit, conn, monkeypatch):
    u, sid, vid = edit["u"], edit["sid"], edit["vid"]
    owner = conn.execute("SELECT owner_user_id FROM sequences WHERE id=?", (sid,)).fetchone()[0]
    assert save(u, sid, 1, with_clip(edit["seq"]["timeline"], vid)).status_code == 200
    assert seqs.pin(conn, owner, sid, 2)                           # e.g. a render was queued on rev 2
    assert save(u, sid, 2, with_clip(edit["seq"]["timeline"], vid, out=700_000)).status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM sequence_revisions WHERE sequence_id=? AND revision=2",
                        (sid,)).fetchone()[0] == 1


# ── sequence_media and database integrity ──────────────────────────────────

def test_sequence_media_tracks_the_current_revision(edit, conn):
    u, sid, vid = edit["u"], edit["sid"], edit["vid"]
    assert save(u, sid, 1, with_clip(edit["seq"]["timeline"], vid)).status_code == 200
    rows = conn.execute("SELECT media_id FROM sequence_media WHERE sequence_id=?", (sid,)).fetchall()
    assert [r[0] for r in rows] == [vid]
    assert save(u, sid, 2, edit["seq"]["timeline"]).status_code == 200      # clip removed
    assert conn.execute("SELECT COUNT(*) FROM sequence_media WHERE sequence_id=?", (sid,)).fetchone()[0] == 0


def test_composite_foreign_keys_block_cross_owner_rows(edit, conn):
    sid, vid = edit["sid"], edit["vid"]
    owner = conn.execute("SELECT owner_user_id FROM sequences WHERE id=?", (sid,)).fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):                   # media of "another owner"
        conn.execute("INSERT INTO sequence_media(sequence_id, owner_user_id, media_id) VALUES (?,?,?)",
                     (sid, owner + 999, vid))
    with pytest.raises(sqlite3.IntegrityError):                   # sequence that does not exist
        conn.execute("INSERT INTO sequence_media(sequence_id, owner_user_id, media_id) VALUES (?,?,?)",
                     ("e" * 32, owner, vid))
    with pytest.raises(sqlite3.IntegrityError):                   # render of a revision that was never stored
        conn.execute("INSERT INTO renders(id, owner_user_id, sequence_id, revision, settings_json, created_at)"
                     " VALUES (?,?,?,?,?,?)", ("9" * 32, owner, sid, 77, "{}", utcnow()))
    conn.execute("INSERT INTO renders(id, owner_user_id, sequence_id, revision, settings_json, created_at)"
                 " VALUES (?,?,?,?,?,?)", ("8" * 32, owner, sid, 1, "{}", utcnow()))
    with pytest.raises(sqlite3.IntegrityError):                   # derivative of someone else's media
        conn.execute("INSERT INTO media_derivatives(id, owner_user_id, media_id, kind, storage_relpath,"
                     " size_bytes, created_at) VALUES (?,?,?,?,?,?,?)",
                     ("7" * 32, owner + 999, vid, "proxy", "x/y.mp4", 1, utcnow()))


def test_media_must_be_in_the_same_project(edit, media):
    u, sid = edit["u"], edit["sid"]
    other = upload(u, project(u, name="Other"), media["video"])
    r = save(u, sid, 1, with_clip(edit["seq"]["timeline"], other["id"]))
    assert r.status_code == 422 and "not available" in r.get_json()["error"]


def test_other_users_media_is_not_available(edit, make_user, media):
    v = make_user()
    theirs = upload(v, project(v), media["video"])
    r = save(edit["u"], edit["sid"], 1, with_clip(edit["seq"]["timeline"], theirs["id"]))
    assert r.status_code == 422


def test_removed_media_keeps_saving_but_is_flagged(edit, media):
    u, pid, sid, vid = edit["u"], edit["pid"], edit["sid"], edit["vid"]
    t = with_clip(edit["seq"]["timeline"], vid)
    assert save(u, sid, 1, t).status_code == 200
    assert u.delete(f"/api/v2/media/{vid}", base_url=BASE).status_code == 200
    r = save(u, sid, 2, t)                                       # existing work never gets stuck
    assert r.status_code == 200
    assert [w["code"] for w in r.get_json()["warnings"]] == ["media_removed"]
    assert u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["media"][0]["removed"] is True
    fresh = new_seq(u, pid, "Second")                            # but it cannot be newly added
    assert save(u, fresh["sequence"]["id"], 1, with_clip(fresh["timeline"], vid)).status_code == 422


def test_rename_duplicate_delete(edit, conn):
    u, pid, sid, vid = edit["u"], edit["pid"], edit["sid"], edit["vid"]
    assert save(u, sid, 1, with_clip(edit["seq"]["timeline"], vid)).status_code == 200
    r = u.patch(f"/api/v2/sequences/{sid}", base_url=BASE, json={"name": "Final"})
    assert r.status_code == 200 and r.get_json()["sequence"]["name"] == "Final"
    d = u.post(f"/api/v2/sequences/{sid}/duplicate", base_url=BASE, json={})
    assert d.status_code == 201
    dup = d.get_json()
    assert dup["sequence"]["name"] == "Final copy" and dup["sequence"]["revision"] == 1
    assert dup["timeline"] == u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]
    assert u.delete(f"/api/v2/sequences/{sid}", base_url=BASE).status_code == 200
    assert u.get(f"/api/v2/sequences/{sid}", base_url=BASE).status_code == 404
    names = [s["name"] for s in u.get(f"/api/v2/projects/{pid}/sequences", base_url=BASE).get_json()["sequences"]]
    assert names == ["Final copy"]
    # history stays on disk after removal
    assert conn.execute("SELECT COUNT(*) FROM sequence_revisions WHERE sequence_id=?", (sid,)).fetchone()[0] >= 2


# ── security ───────────────────────────────────────────────────────────────

def _routes(e):
    sid, pid = e["sid"], e["pid"]
    t = e["seq"]["timeline"]
    return [("GET", f"/api/v2/projects/{pid}/sequences", None),
            ("POST", f"/api/v2/projects/{pid}/sequences", {"name": "x"}),
            ("GET", f"/api/v2/sequences/{sid}", None),
            ("PUT", f"/api/v2/sequences/{sid}/timeline", {"base_revision": 1, "timeline": t}),
            ("PATCH", f"/api/v2/sequences/{sid}", {"name": "y"}),
            ("POST", f"/api/v2/sequences/{sid}/duplicate", {}),
            ("GET", f"/api/v2/sequences/{sid}/revisions", None),
            ("GET", f"/api/v2/sequences/{sid}/revisions/1", None),
            ("POST", f"/api/v2/sequences/{sid}/restore", {"revision": 1, "base_revision": 1}),
            ("DELETE", f"/api/v2/sequences/{sid}", None)]


def _call(client, method, url, body, headers):
    kw = {"base_url": BASE, "headers": headers}
    if body is not None:
        kw["json"] = body
    return getattr(client, method.lower())(url, **kw)


def test_other_users_get_404_on_every_route(edit, make_user):
    b = make_user()
    for method, url, body in _routes(edit):
        r = _call(b.client, method, url, body, b.h)
        assert r.status_code == 404, (method, url, r.status_code)


def test_anonymous_requests_are_refused(edit, anon):
    for method, url, body in _routes(edit):
        r = _call(anon, method, url, body, dict(ORIGIN))
        assert r.status_code in (400, 401, 403), (method, url, r.status_code)


def test_state_changes_need_csrf_and_same_origin(edit):
    a = edit["u"]
    for method, url, body in _routes(edit):
        if method == "GET":
            continue
        assert _call(a.client, method, url, body, dict(ORIGIN)).status_code in (400, 403), (method, url)
        evil = _call(a.client, method, url, body, {"X-CSRFToken": a.token, "Origin": "https://evil.example"})
        assert evil.status_code == 403, (method, url)


def test_sequence_events_reach_only_the_owner(ws, app, edit, make_user):
    a, b = edit["u"], make_user()
    sa = ws.socketio.test_client(app, flask_test_client=a.client)
    sb = ws.socketio.test_client(app, flask_test_client=b.client)
    sa.get_received(); sb.get_received()
    assert save(a, edit["sid"], 1, edit["seq"]["timeline"], tab="tab123abc").status_code == 200
    got_a = [m["args"][0] for m in sa.get_received() if m["name"] == "studio:sequence"]
    assert got_a == [{"sequence_id": edit["sid"], "revision": 2, "tab": "tab123abc"}]
    assert [m for m in sb.get_received() if m["name"] == "studio:sequence"] == []
    sa.disconnect(); sb.disconnect()


def test_per_owner_queue_limit_answers_429(make_user, media, conn):
    u = make_user()
    pid = project(u, "image")
    img = upload(u, pid, media["image"])
    conn.execute("UPDATE jobs SET status='cancelled' WHERE status='queued'")
    for _ in range(repo.MAX_QUEUED_PER_OWNER):
        repo.create_job(conn, u.id, "test.never", {}, [], pid)
    r = u.post(f"/api/v2/media/{img['id']}/edits", base_url=BASE,
               json={"plan": {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.3}}]}})
    assert r.status_code == 429 and "waiting" in r.get_json()["error"]
    conn.execute("UPDATE jobs SET status='cancelled' WHERE status='queued' AND owner_user_id=?", (u.id,))
