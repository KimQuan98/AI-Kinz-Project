"""Permanent delete vs concurrent uploads, jobs and timeline saves.

Each race is reproduced deterministically: the API's early check passes, then
a second connection commits a remove / permanent delete *before* the
operation's own transaction starts. The operation must then refuse inside its
transaction and leave nothing behind."""
import uuid

import pytest
from PIL import Image

from conftest import BASE, file_tuple
from imagelib import photo
from studio_api import media_delete, storage
from studio_api.db import connect, transaction, utcnow
from studio_api.jobs import repository as repo
from studio_api.jobs import runner
from studio_api.video import sequences as seqs

PLAN = {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.4}}]}


def project(u, kind="video", name="P"):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": kind}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]


def jpg(tmp_path, name="a.jpg"):
    p = tmp_path / name
    Image.fromarray(photo("coffee")).save(p)
    return p


def other_conn(fn):
    c = connect()
    try:
        return fn(c)
    finally:
        c.close()


def count(sql, args=()):
    return other_conn(lambda c: c.execute(sql, args).fetchone()[0])


def files_in(d):
    return sorted(p.name for p in d.rglob("*") if p.is_file()) if d.exists() else []


# ── A. project purge re-checks active jobs inside its transaction ──────────

def test_project_purge_is_refused_by_a_job_queued_after_the_api_check(make_user, tmp_path):
    u = make_user()
    pid = project(u, "image")
    m = upload(u, pid, jpg(tmp_path))
    # a job is queued (as if between an outer check and the purge)
    jid = other_conn(lambda c: repo.create_job(c, u.id, "image.edit", {"plan": PLAN}, [m["id"]], pid))
    try:
        with pytest.raises(media_delete.Blocked):
            other_conn(lambda c: media_delete.purge_project(c, u.id, pid))
        r = u.delete(f"/api/v2/projects/{pid}?permanent=1", base_url=BASE)
        assert r.status_code == 409 and "Cancel" in r.get_json()["error"]
        assert storage.project_dir(u.id, pid).is_dir()
        assert count("SELECT COUNT(*) FROM projects WHERE id=? AND purged_at IS NULL", (pid,)) == 1
    finally:
        u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE)
    assert u.delete(f"/api/v2/projects/{pid}?permanent=1", base_url=BASE).status_code == 200


def test_no_job_can_be_queued_in_a_purged_project(make_user, tmp_path):
    u = make_user()
    pid = project(u, "image")
    m = upload(u, pid, jpg(tmp_path))
    assert u.delete(f"/api/v2/projects/{pid}?permanent=1", base_url=BASE).status_code == 200
    with pytest.raises(repo.InputUnavailable):
        other_conn(lambda c: repo.create_job(c, u.id, "image.edit", {"plan": PLAN}, [m["id"]], pid))
    assert count("SELECT COUNT(*) FROM jobs WHERE project_id=?", (pid,)) == 0


# ── B. uploads vs concurrent project purge ─────────────────────────────────

def test_upload_finishing_after_project_purge_is_refused_and_leaves_nothing(make_user, media, monkeypatch):
    u = make_user()
    pid = project(u)
    real = runner.media_facts

    def facts_then_purge(path):
        facts = real(path)                         # the file is validated...
        other_conn(lambda c: media_delete.purge_project(c, u.id, pid))   # ...then the project is purged
        return facts
    monkeypatch.setattr(runner, "media_facts", facts_then_purge)
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(media["video"])},
               content_type="multipart/form-data")
    assert r.status_code == 409 and "deleted" in r.get_json()["error"]
    assert files_in(storage.project_dir(u.id, pid)) == []                # no orphan in the project
    assert [p for p in storage.tmp_root().glob("upload_*")] == []        # no scratch left
    assert count("SELECT COUNT(*) FROM media_assets WHERE project_id=?", (pid,)) == 0


def test_upload_failing_after_the_move_removes_the_moved_file(make_user, media, monkeypatch):
    u = make_user()
    pid = project(u)

    def boom(*a, **k):
        raise RuntimeError("database write failed")
    monkeypatch.setattr(runner, "insert_media_row", boom)
    with pytest.raises(RuntimeError):
        u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(media["video"])},
               content_type="multipart/form-data")
    assert files_in(storage.project_dir(u.id, pid)) == []
    assert [p for p in storage.tmp_root().glob("upload_*")] == []


# ── C. job creation vs concurrent media delete ─────────────────────────────

@pytest.mark.parametrize("how", ["purge", "remove"])
def test_job_created_after_its_input_was_deleted_is_refused(make_user, tmp_path, monkeypatch, how):
    u = make_user()
    pid = project(u, "image")
    m = upload(u, pid, jpg(tmp_path))
    real = repo.create_job

    def delete_then_create(conn, owner, *a, **k):
        def act(c):
            if how == "purge":
                media_delete.purge_media(c, owner, m["id"])
            else:
                with transaction(c):
                    c.execute("UPDATE media_assets SET deleted_at=? WHERE id=?", (utcnow(), m["id"]))
        other_conn(act)                            # commits after the API's checks
        return real(conn, owner, *a, **k)
    monkeypatch.setattr(repo, "create_job", delete_then_create)
    r = u.post(f"/api/v2/media/{m['id']}/edits", base_url=BASE, json={"plan": PLAN})
    assert r.status_code == 409, r.get_json()
    assert count("SELECT COUNT(*) FROM jobs WHERE project_id=?", (pid,)) == 0
    assert count("SELECT COUNT(*) FROM job_inputs WHERE media_id=?", (m["id"],)) == 0


def test_job_inputs_must_be_live_and_in_the_job_project(make_user, tmp_path):
    u = make_user()
    p1, p2 = project(u, "image", "One"), project(u, "image", "Two")
    a = upload(u, p1, jpg(tmp_path, "a.jpg"))
    b = upload(u, p2, jpg(tmp_path, "b.jpg"))
    with pytest.raises(repo.InputUnavailable, match="another project"):
        other_conn(lambda c: repo.create_job(c, u.id, "image.edit", {}, [a["id"], b["id"]], p1))
    with pytest.raises(repo.InputUnavailable, match="deleted"):
        other_conn(lambda c: repo.create_job(c, u.id, "image.edit", {}, [uuid.uuid4().hex], p1))
    assert count("SELECT COUNT(*) FROM jobs WHERE project_id IN (?,?)", (p1, p2)) == 0


# ── D. timeline saves vs concurrent media delete ───────────────────────────

def _clip(timeline, mid, cid="c_a"):
    t = {**timeline, "tracks": [dict(tr) for tr in timeline["tracks"]]}
    t["tracks"][0]["items"] = [*t["tracks"][0]["items"],
                               {"id": cid, "media_id": mid, "start_us": 0, "in_us": 0, "out_us": 500_000}]
    return t


@pytest.mark.parametrize("how", ["purge", "remove"])
def test_save_cannot_reintroduce_media_deleted_after_validation(make_user, media, monkeypatch, how):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    seq = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "S"}).get_json()
    sid = seq["sequence"]["id"]
    real = seqs.save

    def delete_then_save(conn, owner, *a, **k):
        def act(c):
            if how == "purge":
                media_delete.purge_media(c, owner, m["id"])     # allowed: not in the sequence yet
            else:
                with transaction(c):
                    c.execute("UPDATE media_assets SET deleted_at=? WHERE id=?", (utcnow(), m["id"]))
        other_conn(act)
        return real(conn, owner, *a, **k)
    monkeypatch.setattr(seqs, "save", delete_then_save)
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": 1, "timeline": _clip(seq["timeline"], m["id"])})
    assert r.status_code == 422, r.get_json()
    assert count("SELECT revision FROM sequences WHERE id=?", (sid,)) == 1
    assert count("SELECT COUNT(*) FROM sequence_revisions WHERE sequence_id=?", (sid,)) == 1
    assert count("SELECT COUNT(*) FROM sequence_media WHERE media_id=?", (m["id"],)) == 0


def test_save_keeps_working_for_a_removed_item_the_sequence_already_uses(make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    seq = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "S"}).get_json()
    sid, t = seq["sequence"]["id"], _clip(seq["timeline"], m["id"])
    assert u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                 json={"base_revision": 1, "timeline": t}).status_code == 200
    u.delete(f"/api/v2/media/{m['id']}", base_url=BASE)                  # soft remove
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE, json={"base_revision": 2, "timeline": t})
    assert r.status_code == 200, r.get_json()


def test_sequence_create_in_a_project_purged_meanwhile_is_refused(make_user, monkeypatch):
    u = make_user()
    pid = project(u)
    real = seqs.create

    def purge_then_create(conn, owner, project_id, *a, **k):
        other_conn(lambda c: media_delete.purge_project(c, owner, project_id))
        return real(conn, owner, project_id, *a, **k)
    monkeypatch.setattr(seqs, "create", purge_then_create)
    r = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "S"})
    assert r.status_code == 404
    assert count("SELECT COUNT(*) FROM sequences WHERE project_id=?", (pid,)) == 0


# ── E. derivative paths stay inside their media's project ──────────────────

def _derivative(owner, mid, relpath, size):
    def ins(c):
        with transaction(c):
            c.execute("INSERT INTO media_derivatives(id, owner_user_id, media_id, kind, storage_relpath,"
                      " size_bytes, created_at) VALUES (?,?,?,?,?,?,?)",
                      (uuid.uuid4().hex, owner, mid, "waveform", relpath, size, utcnow()))
    other_conn(ins)


def test_derivative_paths_are_contained_to_the_media_project(make_user, media):
    u = make_user()
    pa, pb = project(u, name="A"), project(u, name="B")
    a = upload(u, pa, media["video"])
    b = upload(u, pb, media["video"])
    b_path = storage.resolve_media(other_conn(lambda c: c.execute(
        "SELECT storage_relpath FROM media_assets WHERE id=?", (b["id"],)).fetchone()[0]), u.id, pb)
    good = storage.project_subdir(u.id, pa, "derived") / f"{a['id']}_wave.json"
    good.write_bytes(b"x" * 1234)
    _derivative(u.id, a["id"], storage.relpath_for(good), 1234)
    _derivative(u.id, a["id"], storage.relpath_for(b_path), b_path.stat().st_size)   # points into B
    r = u.delete(f"/api/v2/media/{a['id']}?permanent=1", base_url=BASE)
    assert r.status_code == 200
    assert not good.exists()                       # its own derivative is deleted
    assert b_path.is_file()                        # another project's file is never touched
    assert r.get_json()["freed_bytes"] == a["size_bytes"] + 1234      # bytes actually removed


# ── F. project purge reports the bytes actually removed ────────────────────

def test_project_purge_counts_derivatives_and_other_files(make_user, media):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, media["video"])
    d = storage.project_subdir(u.id, pid, "derived") / f"{m['id']}_proxy.mp4"
    d.write_bytes(b"p" * 50_000)
    _derivative(u.id, m["id"], storage.relpath_for(d), 50_000)
    expected = sum(f.stat().st_size for f in storage.project_dir(u.id, pid).rglob("*") if f.is_file())
    r = u.delete(f"/api/v2/projects/{pid}?permanent=1", base_url=BASE)
    assert r.status_code == 200
    assert r.get_json()["freed_bytes"] == expected == m["size_bytes"] + 50_000
    assert not storage.project_dir(u.id, pid).exists()
