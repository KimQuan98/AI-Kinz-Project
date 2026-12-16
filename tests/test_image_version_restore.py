"""
S7-F3: restoring a single removed version (plan §11.1, "version rename, delete
and restore").

Image Studio can remove one version (DELETE /api/v2/versions/<id>: the version
and its media row are soft-deleted and the file stays on disk), but it has no
way to bring that one version back. The only restore is for an image removed
from the project. These tests state the required behaviour. They fail until
the owner approves and the restore is implemented.

The API shape is the one proposed with S7-F3, pending owner approval:
- GET /api/v2/media/<original>/versions also returns "removed_versions": the
  removed versions whose files are still on disk, newest removal first;
- POST /api/v2/versions/<id>/restore brings one removed version back, with the
  same id, label, parent and file.
If the owner chooses another shape, these tests change with it, in their own
commit, before the implementation.
"""
import hashlib
import shutil

from conftest import BASE
from studio_api.db import connect
from test_image_versions import drain, media_path, setup, vers, worker  # noqa: F401 (fixtures)


def removed(u, orig):
    return u.get(f"/api/v2/media/{orig['id']}/versions", base_url=BASE).get_json().get("removed_versions")


def test_a_removed_version_is_listed_and_restored(setup):
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    path = media_path(u.id, v1["media"]["id"])
    h1 = hashlib.sha256(path.read_bytes()).hexdigest()

    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).get_json() == {"ok": True}
    assert [v["id"] for v in vers(u, orig)] == [v2["id"]]
    listed = removed(u, orig)
    assert listed is not None, "the versions response lists no removed versions"
    assert [v["id"] for v in listed] == [v1["id"]]
    assert listed[0]["label"] == v1["label"] and listed[0]["removed_at"]

    r = u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE)
    assert r.status_code == 200, r.get_data(as_text=True)
    back = r.get_json()["version"]
    assert (back["id"], back["label"], back["parent_version_id"]) == (v1["id"], v1["label"], v1["parent_version_id"])
    assert back["media"]["id"] == v1["media"]["id"]

    assert [v["id"] for v in vers(u, orig)] == [v1["id"], v2["id"]]
    assert removed(u, orig) == []
    assert hashlib.sha256(media_path(u.id, v1["media"]["id"]).read_bytes()).hexdigest() == h1
    assert u.get(f"/api/v2/media/{v1['media']['id']}/versions", base_url=BASE).status_code == 200
    assert u.get(v1["media"]["url"], base_url=BASE).status_code == 200


def test_restore_refusals(setup, make_user):
    u, orig, _, _ = setup
    other = make_user()
    v1, v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200

    # Another account cannot see or restore it.
    assert other.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 404
    # A version that was not removed, an unknown id and the original are not restorable.
    assert u.post(f"/api/v2/versions/{v2['id']}/restore", base_url=BASE).status_code == 404
    assert u.post(f"/api/v2/versions/{'0' * 32}/restore", base_url=BASE).status_code == 404
    assert u.post(f"/api/v2/versions/{orig['id']}/restore", base_url=BASE).status_code == 404

    # The file is gone from disk: refused with 410, and the version stays removed.
    media_path(u.id, v1["media"]["id"]).unlink()
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 410
    assert [v["id"] for v in vers(u, orig)] == [v2["id"]]


# Added with the owner's approval of the S7-F3 proposal, before the implementation.

def test_media_restore_refuses_a_version(setup):
    """The generic media restore must not bring back a removed version's file on its own: that left the
    version removed while its media was live again (the half-restored state found with S7-F3)."""
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200

    assert u.post(f"/api/v2/media/{v1['media']['id']}/restore", base_url=BASE).status_code == 404
    assert u.get(v1["media"]["url"], base_url=BASE).status_code == 404
    assert [v["id"] for v in vers(u, orig)] == [v2["id"]]
    assert [v["id"] for v in removed(u, orig)] == [v1["id"]]


def test_original_restore_unchanged_and_needed_first(setup):
    """Restoring the image (the original) works as before, and a version of a removed original is not
    restorable until the original is back."""
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    assert u.delete(f"/api/v2/media/{orig['id']}", base_url=BASE).status_code == 200

    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 404
    r = u.post(f"/api/v2/media/{orig['id']}/restore", base_url=BASE)
    assert r.status_code == 200 and r.get_json()["media"]["id"] == orig["id"]
    # The image comes back with the versions it had; the removed one stays removed until restored.
    assert [v["id"] for v in vers(u, orig)] == [v2["id"]]
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 200
    assert [v["id"] for v in vers(u, orig)] == [v1["id"], v2["id"]]


def test_removed_list_order_and_missing_files(setup):
    """Newest removal first; a removed version whose file is gone is not offered."""
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    assert u.delete(f"/api/v2/versions/{v2['id']}", base_url=BASE).status_code == 200
    listed = removed(u, orig)
    assert [v["id"] for v in listed] == [v2["id"], v1["id"]]
    assert listed[0]["removed_at"] >= listed[1]["removed_at"]
    assert listed[0]["media"]["id"] == v2["media"]["id"]

    media_path(u.id, v2["media"]["id"]).unlink()
    assert [v["id"] for v in removed(u, orig)] == [v1["id"]]


def test_purged_version_is_not_restorable(setup):
    """After "Delete permanently" of the image, its removed versions are gone for good."""
    u, orig, _, _ = setup
    v1, _v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    assert u.delete(f"/api/v2/media/{orig['id']}?permanent=1", base_url=BASE).get_json()["ok"] is True
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 404


# Added with the independent review of S7-F3 (corrections 2 to 4), before the changes they test.

def rows(vid):
    """The version row and its media row, as stored."""
    c = connect()
    v = dict(c.execute("SELECT * FROM versions WHERE id=?", (vid,)).fetchone())
    m = dict(c.execute("SELECT * FROM media_assets WHERE id=?", (v["output_media_id"],)).fetchone())
    c.close()
    return v, m


def sql(q, args=()):
    c = connect()
    with c:
        c.execute(q, args)
    c.close()


def test_half_restored_state_is_recovered(setup):
    """The state the generic media restore could leave before S7-F3: the version row removed, its media row live
    again, the file present. The version is offered, and the dedicated restore makes both rows live."""
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    path = media_path(u.id, v1["media"]["id"])
    h1 = hashlib.sha256(path.read_bytes()).hexdigest()
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    sql("UPDATE media_assets SET deleted_at=NULL WHERE id=?", (v1["media"]["id"],))
    v, m = rows(v1["id"])
    assert v["deleted_at"] is not None and m["deleted_at"] is None          # the half-restored state

    assert [x["id"] for x in removed(u, orig)] == [v1["id"]]
    r = u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE)
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["version"]["media"]["id"] == v1["media"]["id"]
    v, m = rows(v1["id"])
    assert v["deleted_at"] is None and m["deleted_at"] is None and m["purged_at"] is None
    assert [x["id"] for x in vers(u, orig)] == [v1["id"], v2["id"]]
    assert removed(u, orig) == []
    assert hashlib.sha256(path.read_bytes()).hexdigest() == h1


def test_second_restore_is_refused(setup):
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 200
    before = rows(v1["id"])
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 404
    assert rows(v1["id"]) == before
    assert [x["id"] for x in vers(u, orig)] == [v1["id"], v2["id"]]


def test_restore_requires_original_and_version_in_the_same_project(setup):
    """The original and the version's media must belong to the same owner and project, checked by the restore
    itself (not left to how versions are made). A mismatched version is not offered, not restored and nothing
    is changed."""
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    other_pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "W", "kind": "image"}).get_json()["project"]["id"]
    # The original now belongs to another (live) project of the same owner, with its file there too, so it is a
    # valid original of that project. The version's media row and file stay in the first project, so the version's
    # file is still found: only the project check can refuse it.
    src = media_path(u.id, orig["id"])
    sql("UPDATE media_assets SET project_id=?, storage_relpath=replace(storage_relpath, ?, ?) WHERE id=?",
        (other_pid, orig["project_id"], other_pid, orig["id"]))
    dst = media_path(u.id, orig["id"])
    assert dst != src
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    assert u.get(orig["url"], base_url=BASE).status_code == 200
    before = rows(v1["id"])

    assert [x["id"] for x in removed(u, orig)] == []
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 404
    assert rows(v1["id"]) == before
    assert [x["id"] for x in vers(u, orig)] == [v2["id"]]


def test_restore_requires_the_source_to_be_a_live_original(setup):
    """The version's source must be an original (not another version) of the same owner."""
    u, orig, _, _ = setup
    v1, v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    sql("UPDATE versions SET source_media_id=? WHERE id=?", (v2["media"]["id"], v1["id"]))
    before = rows(v1["id"])
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 404
    assert rows(v1["id"]) == before


def test_restore_refused_while_the_project_is_removed(setup):
    u, orig, _, _ = setup
    v1, _v2 = vers(u, orig)
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 200
    assert u.delete(f"/api/v2/projects/{orig['project_id']}", base_url=BASE).status_code == 200
    # Added with the final S7-F3 review, before the fix: the list must not offer what the restore refuses.
    r = u.get(f"/api/v2/media/{orig['id']}/versions", base_url=BASE)
    offered = [x["id"] for x in (r.get_json() or {}).get("removed_versions") or []]
    assert v1["id"] not in offered, (r.status_code, offered)
    before = rows(v1["id"])
    assert u.post(f"/api/v2/versions/{v1['id']}/restore", base_url=BASE).status_code == 404
    assert rows(v1["id"]) == before
