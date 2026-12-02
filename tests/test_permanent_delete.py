"""Remove / restore / delete permanently for media and projects.

Remove keeps the file (restorable). Delete permanently removes the item, its
versions and their files, refuses while a sequence or a queued job uses them,
never crosses owners or projects, and keeps the database rows consistent."""
import pytest

from conftest import BASE, file_tuple
from imagelib import photo
from PIL import Image
from studio_api import storage
from studio_api.db import connect
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker

PLAN = {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.4}}]}


def drain(w):
    while (row := repo.claim_next(w.conn)) is not None:
        w.run_one(row)


def project(u, kind="video", name="P"):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": kind}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]


def path_of(owner, mid):
    c = connect()
    r = c.execute("SELECT storage_relpath, project_id FROM media_assets WHERE id=?", (mid,)).fetchone()
    c.close()
    return storage.resolve_media(r["storage_relpath"], owner, r["project_id"])


def row(mid):
    c = connect()
    r = c.execute("SELECT * FROM media_assets WHERE id=?", (mid,)).fetchone()
    c.close()
    return r


def purge(u, mid):
    return u.delete(f"/api/v2/media/{mid}?permanent=1", base_url=BASE)


def live_ids(u, pid):
    return [m["id"] for m in u.get(f"/api/v2/projects/{pid}", base_url=BASE).get_json()["media"]]


@pytest.fixture
def image_with_versions(make_user, tmp_path):
    """An original image with V1 and V2 (V2 edited from V1)."""
    u = make_user()
    p = tmp_path / "cafe.jpg"
    Image.fromarray(photo("coffee")).save(p, quality=92)
    pid = project(u, "image")
    orig = upload(u, pid, p)
    w = Worker()
    try:
        target = orig["id"]
        for _ in range(2):
            assert u.post(f"/api/v2/media/{target}/edits", base_url=BASE, json={"plan": PLAN}).status_code == 202
            drain(w)
            vs = u.get(f"/api/v2/media/{orig['id']}/versions", base_url=BASE).get_json()["versions"]
            target = vs[-1]["media"]["id"]
    finally:
        w.conn.close()
    return u, pid, orig, [v["media"]["id"] for v in vs]


def test_remove_keeps_file_and_restore_brings_it_back(make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    f = path_of(u.id, m["id"])
    assert u.delete(f"/api/v2/media/{m['id']}", base_url=BASE).status_code == 200
    assert f.is_file() and live_ids(u, pid) == []
    removed = u.get(f"/api/v2/projects/{pid}/removed", base_url=BASE).get_json()["media"]
    assert [x["id"] for x in removed] == [m["id"]] and removed[0]["removed_at"]
    r = u.post(f"/api/v2/media/{m['id']}/restore", base_url=BASE)
    assert r.status_code == 200 and r.get_json()["media"]["id"] == m["id"]
    assert live_ids(u, pid) == [m["id"]]
    assert u.get(f"/api/v2/projects/{pid}/removed", base_url=BASE).get_json()["media"] == []
    assert u.post(f"/api/v2/media/{m['id']}/restore", base_url=BASE).status_code == 404   # not removed


def test_delete_permanently_removes_file_and_cannot_be_restored(make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    f = path_of(u.id, m["id"])
    usage = u.get(f"/api/v2/media/{m['id']}/usage", base_url=BASE).get_json()
    assert usage["items"] == 1 and usage["size_bytes"] == f.stat().st_size and usage["sequences"] == []
    r = purge(u, m["id"])
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["deleted"] == 1 and body["freed_bytes"] == usage["size_bytes"] and body["pending_files"] == 0
    assert not f.exists()
    assert row(m["id"])["purged_at"] and row(m["id"])["deleted_at"]
    assert live_ids(u, pid) == []
    assert u.get(f"/api/v2/projects/{pid}/removed", base_url=BASE).get_json()["media"] == []
    assert u.post(f"/api/v2/media/{m['id']}/restore", base_url=BASE).status_code == 404
    assert u.get(f"/api/v2/media/{m['id']}/file", base_url=BASE).status_code == 404
    assert purge(u, m["id"]).status_code == 404                     # already gone


def test_a_removed_item_can_be_deleted_permanently_later(make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    f = path_of(u.id, m["id"])
    u.delete(f"/api/v2/media/{m['id']}", base_url=BASE)
    assert purge(u, m["id"]).status_code == 200 and not f.exists()


def test_delete_permanently_takes_versions_and_keeps_other_media(image_with_versions, tmp_path):
    u, pid, orig, version_ids = image_with_versions
    other = upload(u, pid, tmp_path / "cafe.jpg")
    files = [path_of(u.id, i) for i in [orig["id"], *version_ids]]
    assert all(f.is_file() for f in files)
    usage = u.get(f"/api/v2/media/{orig['id']}/usage", base_url=BASE).get_json()
    assert usage["items"] == 3 and usage["versions"] == 2
    assert purge(u, orig["id"]).status_code == 200
    assert not any(f.exists() for f in files)
    assert path_of(u.id, other["id"]).is_file()
    assert live_ids(u, pid) == [other["id"]]
    c = connect()
    assert c.execute("SELECT COUNT(*) FROM versions WHERE source_media_id=? AND deleted_at IS NULL",
                     (orig["id"],)).fetchone()[0] == 0
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    c.close()


def test_refused_while_a_sequence_uses_it(make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    seq = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Cut 1"}).get_json()
    t = seq["timeline"]
    t["tracks"][0]["items"].append({"id": "c_a", "media_id": m["id"], "start_us": 0, "in_us": 0, "out_us": 500_000})
    assert u.put(f"/api/v2/sequences/{seq['sequence']['id']}/timeline", base_url=BASE,
                 json={"base_revision": 1, "timeline": t}).status_code == 200
    # also refused after only removing it from the project
    u.delete(f"/api/v2/media/{m['id']}", base_url=BASE)
    r = purge(u, m["id"])
    assert r.status_code == 409 and "Cut 1" in r.get_json()["error"]
    assert r.get_json()["usage"]["sequences"][0]["name"] == "Cut 1"
    assert path_of(u.id, m["id"]).is_file() and row(m["id"])["purged_at"] is None
    # once the sequence is deleted, it can go
    assert u.delete(f"/api/v2/sequences/{seq['sequence']['id']}", base_url=BASE).status_code == 200
    assert purge(u, m["id"]).status_code == 200


def test_refused_while_a_queued_job_uses_it(make_user, tmp_path):
    u = make_user()
    p = tmp_path / "a.jpg"
    Image.fromarray(photo("coffee")).save(p)
    pid = project(u, "image")
    m = upload(u, pid, p)
    job = u.post(f"/api/v2/media/{m['id']}/edits", base_url=BASE, json={"plan": PLAN}).get_json()["job"]
    try:
        r = purge(u, m["id"])
        assert r.status_code == 409 and "job" in r.get_json()["error"]
        assert path_of(u.id, m["id"]).is_file()
    finally:
        u.post(f"/api/v2/jobs/{job['id']}/cancel", base_url=BASE)
    assert purge(u, m["id"]).status_code == 200


def test_other_users_cannot_see_restore_or_delete(make_user, media):
    u, other = make_user(), make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    assert other.get(f"/api/v2/media/{m['id']}/usage", base_url=BASE).status_code == 404
    assert purge(other, m["id"]).status_code == 404
    u.delete(f"/api/v2/media/{m['id']}", base_url=BASE)
    assert other.post(f"/api/v2/media/{m['id']}/restore", base_url=BASE).status_code == 404
    assert other.get(f"/api/v2/projects/{pid}/removed", base_url=BASE).status_code == 404
    assert path_of(u.id, m["id"]).is_file()


def test_writes_need_csrf(app, make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    raw = u.client
    assert raw.delete(f"/api/v2/media/{m['id']}?permanent=1", base_url=BASE).status_code in (400, 403)
    assert raw.post(f"/api/v2/media/{m['id']}/restore", base_url=BASE).status_code in (400, 403)
    assert raw.delete(f"/api/v2/projects/{pid}?permanent=1", base_url=BASE).status_code in (400, 403)
    assert path_of(u.id, m["id"]).is_file()


def test_project_delete_permanently_removes_its_folder(make_user, media):
    u = make_user()
    keep, gone = project(u, name="Keep"), project(u, name="Gone")
    a = upload(u, keep, media["video"])
    b = upload(u, gone, media["video"])
    u.post(f"/api/v2/projects/{gone}/sequences", base_url=BASE, json={"name": "S"})
    gdir = storage.project_dir(u.id, gone)
    assert gdir.is_dir()
    r = u.delete(f"/api/v2/projects/{gone}?permanent=1", base_url=BASE)
    assert r.status_code == 200 and r.get_json()["freed_bytes"] > 0 and r.get_json()["pending_files"] == 0
    assert not gdir.exists()
    assert row(b["id"])["purged_at"]
    assert path_of(u.id, a["id"]).is_file()
    ids = [p["id"] for p in u.get("/api/v2/projects", base_url=BASE).get_json()["projects"]]
    assert ids == [keep]
    assert u.get(f"/api/v2/projects/{gone}", base_url=BASE).status_code == 404


def test_project_soft_delete_keeps_files(make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    assert u.delete(f"/api/v2/projects/{pid}", base_url=BASE).status_code == 200
    assert path_of(u.id, m["id"]).is_file()


def test_startup_sweep_removes_files_that_were_locked(make_user, media):
    from studio_api.media_delete import sweep_purged
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    f = path_of(u.id, m["id"])
    data = f.read_bytes()
    assert purge(u, m["id"]).status_code == 200
    f.write_bytes(data)                                  # simulate a file that was locked at delete time
    c = connect()
    try:
        assert sweep_purged(c) >= 1
    finally:
        c.close()
    assert not f.exists()
