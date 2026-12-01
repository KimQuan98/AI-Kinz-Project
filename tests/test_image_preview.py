"""Phase 2 / milestone 5: previews render the real plan at reduced size and
never store anything."""
import io
import threading

import numpy as np
from PIL import Image

from conftest import BASE, file_tuple
from imagelib import photo, save
from studio_api import storage
from studio_api.db import connect
from studio_api.image import analysis


def _setup(u, tmp_path, arr=None):
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "Prev", "kind": "image"}).get_json()["project"]["id"]
    big = arr if arr is not None else np.tile(photo("coffee"), (4, 4, 1))       # 2400 × 1600
    m = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE,
               data={"file": file_tuple(save(big, tmp_path / "big.jpg", quality=92))},
               content_type="multipart/form-data").get_json()["media"]
    return pid, m


def _preview(u, mid, steps):
    return u.post(f"/api/v2/media/{mid}/preview", base_url=BASE, json={"plan": {"version": 1, "steps": steps}})


def _img(resp):
    return np.asarray(Image.open(io.BytesIO(resp.data)).convert("RGB"))


def _project_files(owner, pid):
    return sorted(p.name for p in storage.project_dir(owner, pid).rglob("*") if p.is_file())


def _media_count(pid):
    c = connect()
    n = c.execute("SELECT COUNT(*) FROM media_assets WHERE project_id=?", (pid,)).fetchone()[0]
    c.close()
    return n


def test_preview_renders_plan_small_and_stores_nothing(make_user, tmp_path):
    u = make_user()
    pid, m = _setup(u, tmp_path)
    files, n = _project_files(u.id, pid), _media_count(pid)
    tmp_before = set(storage.tmp_root().iterdir())

    same = _preview(u, m["id"], [{"op": "exposure", "params": {"ev": 0}}])
    assert same.status_code == 200 and same.mimetype == "image/jpeg"
    assert same.headers["Cache-Control"] == "no-store"
    base = _img(same)
    assert max(base.shape[:2]) == 1280 and base.shape[1] > base.shape[0]

    bright = _img(_preview(u, m["id"], [{"op": "exposure", "params": {"ev": 1.0}}]))
    assert analysis.measure(bright)["lightness"]["median"] > analysis.measure(base)["lightness"]["median"] + 10

    up = _img(_preview(u, m["id"], [{"op": "upscale", "params": {"scale": 4}}]))
    assert up.shape == base.shape                          # size changes only on apply

    off = _img(_preview(u, m["id"], [{"op": "exposure", "params": {"ev": 1.0}, "enabled": False}]))
    assert np.abs(off.astype(int) - base.astype(int)).mean() < 1.5   # disabled steps do nothing

    assert _project_files(u.id, pid) == files and _media_count(pid) == n
    assert set(storage.tmp_root().iterdir()) == tmp_before          # scratch cleaned up


def test_preview_security(make_user, tmp_path, monkeypatch):
    a, b = make_user(), make_user()
    _, m = _setup(a, tmp_path, photo("astronaut"))
    _, theirs = _setup(b, tmp_path, photo("chelsea"))
    assert _preview(b, m["id"], [{"op": "sharpen"}]).status_code == 404
    assert a.client.post(f"/api/v2/media/{m['id']}/preview", base_url=BASE,
                         json={"plan": {"version": 1, "steps": [{"op": "sharpen"}]}}).status_code in (400, 403)
    assert _preview(a, m["id"], [{"op": "system", "params": {}}]).status_code == 422
    assert a.post(f"/api/v2/media/{m['id']}/preview", base_url=BASE, json={}).status_code == 422
    from studio_api.image import operations
    monkeypatch.setattr(operations, "_u2net", lambda: (True, ""))
    r = _preview(a, m["id"], [{"op": "replace_background",
                               "params": {"mode": "image", "background_media_id": theirs["id"]}}])
    assert r.status_code == 422


def test_preview_concurrency_is_bounded(make_user, tmp_path, monkeypatch):
    import studio_api.image_api as image_api
    u = make_user()
    _, m = _setup(u, tmp_path, photo("astronaut"))
    full = threading.BoundedSemaphore(1)
    full.acquire()                                   # simulate every slot busy
    monkeypatch.setattr(image_api, "_heavy", full)
    monkeypatch.setattr(full, "acquire", lambda timeout=None: False)
    assert _preview(u, m["id"], [{"op": "sharpen"}]).status_code == 503
