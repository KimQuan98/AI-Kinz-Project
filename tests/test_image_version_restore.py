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

from conftest import BASE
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
