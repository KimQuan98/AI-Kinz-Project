"""Phase 2 / milestone 7: background replacement (the first advanced AI
capability) end to end, and honest status for everything not built."""
import numpy as np
import pytest

import processors
from conftest import BASE, file_tuple
from imagelib import photo, save
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker

u2net = pytest.mark.skipif(processors.rembg_model_path() is None, reason="U2Net model not downloaded")


def test_advanced_capabilities_are_reported_honestly(make_user):
    u = make_user()
    caps = {c["id"]: c for c in u.get("/api/v2/capabilities?refresh=1", base_url=BASE).get_json()["capabilities"]}
    for cid in ("text_detection", "text_removal", "object_removal", "generative_fill", "bg_generation"):
        assert caps[cid]["status"] == "not_implemented", cid
        assert caps[cid]["detail"]
    assert "ocr" not in caps                                     # detection and removal are separate now
    assert caps["image_analysis"]["status"] == "available"
    bg = caps["bg_removal"]
    assert bg["status"] == ("available" if processors.rembg_model_path() else "missing")
    ops = {o["id"]: o for o in u.get("/api/v2/image/operations", base_url=BASE).get_json()["operations"]}
    assert not {"inpaint", "remove_text", "generative_fill"} & set(ops)   # nothing fake is offered


@u2net
def test_blur_background_has_no_subject_halo(tmp_path):
    import cv2
    from studio_api.image.engine import ImageState, OpContext, op_replace_background, subject_matte
    img = photo("astronaut")
    ctx = OpContext(tmp_dir=tmp_path, resolve_media=lambda m: None)
    out = op_replace_background(ImageState(img, None),
                                {"mode": "blur", "blur": 25, "color": "#ffffff", "background_media_id": None}, ctx).rgb
    m = subject_matte(img)
    near = cv2.dilate((m > 0.5).astype(np.uint8), np.ones((31, 31), np.uint8)).astype(bool)
    ring = near & (m < 0.02)                                     # background just outside the subject
    naive = cv2.GaussianBlur(img, (0, 0), 25 * 512 / 1000)
    orig_bg = img[ring].astype(float).mean(0)
    ours = np.abs(out[ring].astype(float).mean(0) - orig_bg).sum()
    halo = np.abs(naive[ring].astype(float).mean(0) - orig_bg).sum()
    assert ours < halo * 0.6, (ours, halo)
    # the subject itself is unchanged
    core = cv2.erode((m > 0.95).astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    assert np.abs(out[core].astype(int) - img[core].astype(int)).mean() < 3


@u2net
@pytest.mark.parametrize("params", [{"mode": "color", "color": "#20a060"}, {"mode": "blur", "blur": 40}])
def test_replace_background_job(make_user, tmp_path, params):
    u = make_user()
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "BG", "kind": "image"}).get_json()["project"]["id"]
    m = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE,
               data={"file": file_tuple(save(photo("astronaut"), tmp_path / "a.jpg", quality=94))},
               content_type="multipart/form-data").get_json()["media"]
    plan = {"version": 1, "steps": [{"op": "replace_background", "params": params}]}
    assert u.post(f"/api/v2/media/{m['id']}/preview", base_url=BASE, json={"plan": plan}).status_code == 200
    r = u.post(f"/api/v2/media/{m['id']}/edits", base_url=BASE, json={"plan": plan})
    assert r.status_code == 202
    w = Worker()
    try:
        while (row := repo.claim_next(w.conn)) is not None:
            w.run_one(row)
    finally:
        w.conn.close()
    v = u.get(f"/api/v2/media/{m['id']}/versions", base_url=BASE).get_json()["versions"]
    assert len(v) == 1 and v[0]["plan"]["steps"][0]["op"] == "replace_background"
    from PIL import Image
    import io
    im = np.asarray(Image.open(io.BytesIO(u.get(v[0]["media"]["url"], base_url=BASE).data)).convert("RGB"))
    corner = im[:24, -24:].reshape(-1, 3).mean(0)
    if params["mode"] == "color":
        assert np.abs(corner - [0x20, 0xa0, 0x60]).max() < 20
    else:
        assert np.abs(im[:24, -24:].astype(int) - photo("astronaut")[:24, -24:].astype(int)).mean() > 2
