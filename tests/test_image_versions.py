"""Phase 2 / milestone 6: version management and export."""
import hashlib
import io

import numpy as np
import pytest
from PIL import Image, ImageCms

from conftest import BASE, file_tuple
from imagelib import ev, photo, save
from studio_api import storage
from studio_api.db import connect
from studio_api.image import analysis
from studio_api.image.jobs import validate_export
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker

PLAN = {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.6}}]}


@pytest.fixture
def worker():
    w = Worker()
    yield w
    drain(w)
    w.conn.close()


def drain(w):
    while True:
        row = repo.claim_next(w.conn)
        if row is None:
            return
        w.run_one(row)


def media_path(owner, mid):
    c = connect()
    r = c.execute("SELECT storage_relpath, project_id FROM media_assets WHERE id=?", (mid,)).fetchone()
    c.close()
    return storage.resolve_media(r["storage_relpath"], owner, r["project_id"])


@pytest.fixture
def setup(make_user, tmp_path, worker):
    u = make_user()
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    im = Image.fromarray(ev(photo("coffee"), -0.5))
    exif = im.getexif(); exif[0x010F] = "TestCam"                      # camera make
    p = tmp_path / "cafe.jpg"
    im.save(p, quality=95, exif=exif.tobytes(), icc_profile=srgb)
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "V", "kind": "image"}).get_json()["project"]["id"]
    orig = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(p)},
                  content_type="multipart/form-data").get_json()["media"]
    for _ in range(2):          # V1, then V2 edited from V1
        target = orig["id"] if _ == 0 else vers(u, orig)[-1]["media"]["id"]
        assert u.post(f"/api/v2/media/{target}/edits", base_url=BASE, json={"plan": PLAN}).status_code == 202
        drain(worker)
    return u, orig, srgb, worker


def vers(u, orig):
    return u.get(f"/api/v2/media/{orig['id']}/versions", base_url=BASE).get_json()["versions"]


def test_rename_and_remove_versions(setup, make_user):
    u, orig, _, _ = setup
    other = make_user()
    v1, v2 = vers(u, orig)
    assert v2["parent_version_id"] == v1["id"]
    h0 = hashlib.sha256(media_path(u.id, orig["id"]).read_bytes()).hexdigest()

    assert u.client.patch(f"/api/v2/versions/{v1['id']}", base_url=BASE, json={"label": "Warm"}, headers=u.h
                          ).get_json() == {"ok": True, "label": "Warm"}
    assert vers(u, orig)[0]["label"] == "Warm"
    for bad in ("", "x" * 121, 5, None):
        assert u.client.patch(f"/api/v2/versions/{v1['id']}", base_url=BASE, json={"label": bad},
                              headers=u.h).status_code == 422
    assert other.client.patch(f"/api/v2/versions/{v1['id']}", base_url=BASE, json={"label": "x"},
                              headers=other.h).status_code == 404
    assert other.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 404
    assert u.client.patch(f"/api/v2/versions/{v1['id']}", base_url=BASE, json={"label": "x"}).status_code in (400, 403)

    # remove V1: hidden, file kept, V2 (made from V1) still listed and viewable, original untouched
    v1_file = media_path(u.id, v1["media"]["id"])
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).get_json() == {"ok": True}
    left = vers(u, orig)
    assert [v["id"] for v in left] == [v2["id"]]
    assert v1_file.exists()
    assert u.get(v1["media"]["url"], base_url=BASE).status_code == 404
    assert u.get(left[0]["media"]["url"], base_url=BASE).status_code == 200
    assert u.delete(f"/api/v2/versions/{v1['id']}", base_url=BASE).status_code == 404     # already gone
    assert hashlib.sha256(media_path(u.id, orig["id"]).read_bytes()).hexdigest() == h0
    # the original itself is not a version and cannot be removed through this route
    assert u.delete(f"/api/v2/versions/{orig['id']}", base_url=BASE).status_code == 404


@pytest.mark.parametrize("fmt, pil", [("jpg", "JPEG"), ("png", "PNG"), ("webp", "WEBP"), ("tiff", "TIFF")])
def test_export_formats(setup, fmt, pil):
    u, orig, _, worker = setup
    v2 = vers(u, orig)[-1]
    r = u.post(f"/api/v2/media/{v2['media']['id']}/export", base_url=BASE, json={"format": fmt, "quality": 80})
    assert r.status_code == 202
    jid = r.get_json()["job"]["id"]
    drain(worker)
    job = u.get(f"/api/v2/jobs/{jid}", base_url=BASE).get_json()["job"]
    assert job["status"] == "completed", job
    body = u.get(f"/api/v2/media/{orig['id']}/versions", base_url=BASE).get_json()
    ex = next(e for e in body["exports"] if e["id"] == job["output_media_id"])
    assert ex["role"] == "export" and ex["parent_media_id"] == v2["media"]["id"]
    d = u.get(ex["url"] + "?download=1", base_url=BASE)
    assert d.status_code == 200 and "attachment" in d.headers["Content-Disposition"]
    with Image.open(io.BytesIO(d.data)) as im:
        assert im.format == pil and im.size == (600, 400)
        if pil == "JPEG":
            assert 76 <= analysis.estimate_jpeg_quality(im.quantization) <= 84


def test_export_size_and_metadata(setup):
    u, orig, srgb, worker = setup
    keep = u.post(f"/api/v2/media/{orig['id']}/export", base_url=BASE, json={"format": "jpg"}).get_json()["job"]["id"]
    strip = u.post(f"/api/v2/media/{orig['id']}/export", base_url=BASE,
                   json={"format": "jpg", "max_long_side": 300, "strip_metadata": True}).get_json()["job"]["id"]
    drain(worker)

    def opened(jid):
        out = u.get(f"/api/v2/jobs/{jid}", base_url=BASE).get_json()["job"]["output_media_id"]
        return Image.open(media_path(u.id, out))
    with opened(keep) as k:
        assert k.size == (600, 400) and k.info.get("icc_profile") == srgb and k.getexif().get(0x010F) == "TestCam"
    with opened(strip) as s:
        assert s.size == (300, 200) and not s.info.get("icc_profile") and not s.getexif()


def test_export_flattens_transparency_for_jpeg(make_user, tmp_path, worker):
    u = make_user()
    rgba = np.dstack([photo("coffee"), np.full((400, 600), 255, np.uint8)])
    rgba[:, :100, 3] = 0
    p = tmp_path / "cut.png"
    Image.fromarray(rgba, "RGBA").save(p)
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "A", "kind": "image"}).get_json()["project"]["id"]
    m = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(p)},
               content_type="multipart/form-data").get_json()["media"]
    jid = u.post(f"/api/v2/media/{m['id']}/export", base_url=BASE, json={"format": "jpg"}).get_json()["job"]["id"]
    png = u.post(f"/api/v2/media/{m['id']}/export", base_url=BASE, json={"format": "png"}).get_json()["job"]["id"]
    drain(worker)
    out = u.get(f"/api/v2/jobs/{jid}", base_url=BASE).get_json()["job"]["output_media_id"]
    arr = np.asarray(Image.open(media_path(u.id, out)).convert("RGB"))
    assert arr[:, :90].mean() > 250                       # transparent area became white
    out = u.get(f"/api/v2/jobs/{png}", base_url=BASE).get_json()["job"]["output_media_id"]
    with Image.open(media_path(u.id, out)) as im:
        assert im.mode == "RGBA" and np.asarray(im)[:, :90, 3].max() == 0


@pytest.mark.parametrize("body", [
    {"format": "exe"}, {"format": "jpg", "quality": 101}, {"quality": 59}, {"quality": True},
    {"max_long_side": 10}, {"max_long_side": "big"}, {"strip_metadata": "yes"}, {"path": "C:/x.jpg"}, [],
])
def test_export_validation(body):
    with pytest.raises(ValueError):
        validate_export(body)


def test_export_api_rejections(setup, make_user):
    u, orig, _, worker = setup
    other = make_user()
    assert u.post(f"/api/v2/media/{orig['id']}/export", base_url=BASE, json={"format": "bmp"}).status_code == 422
    assert other.post(f"/api/v2/media/{orig['id']}/export", base_url=BASE, json={}).status_code == 404
    assert u.client.post(f"/api/v2/media/{orig['id']}/export", base_url=BASE, json={}).status_code in (400, 403)
