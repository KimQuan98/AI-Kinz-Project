"""Phase 2 / milestone 1: operation registry, model manager, face detector fix,
explicit U2Net background-removal session."""
import hashlib
import io
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

import processors
from conftest import BASE
from studio_api import models
from studio_api.image import operations


# ── shared real-model fixture ──────────────────────────────────────────────

REAL_MODELS = Path.home() / ".aikinz" / "models"


@pytest.fixture
def yunet_installed(tmp_root):
    """Copy the user's verified YuNet model into the throwaway data dir.
    Skips (does not fake) when the model was never downloaded."""
    src = REAL_MODELS / models.MODELS["yunet_face"].filename
    if not src.exists():
        pytest.skip("YuNet model not downloaded on this machine")
    dest = models.model_path("yunet_face")
    shutil.copy(src, dest)
    yield dest
    dest.unlink(missing_ok=True)


@pytest.fixture
def portrait(tmp_path):
    from skimage import data
    from PIL import Image
    p = tmp_path / "astronaut.png"
    Image.fromarray(data.astronaut()).save(p)
    return p


# ── registry ───────────────────────────────────────────────────────────────

def test_registry_lists_every_op_with_schema_and_availability(make_user):
    u = make_user()
    ops = u.get("/api/v2/image/operations", base_url=BASE).get_json()["operations"]
    ids = [o["id"] for o in ops]
    assert ids == list(operations.CANONICAL_ORDER)
    for o in ops:
        assert isinstance(o["available"], bool)
        if not o["available"]:
            assert o["unavailable_reason"]                  # never silently hidden
        for p in o["params"]:
            assert p["kind"] in ("float", "int", "enum", "color", "media")
            if p["kind"] in ("float", "int"):
                assert p["min"] <= p["default"] <= p["max"]
            if p["kind"] == "enum":
                assert p["default"] in p["choices"]


def test_ai_deblur_reports_missing_pytorch_honestly():
    import importlib.util
    ok, reason = operations.available("ai_deblur")
    if importlib.util.find_spec("torch") is None:
        assert not ok and "PyTorch" in reason


def test_registry_requires_login(anon):
    assert anon.get("/api/v2/image/operations", base_url=BASE).status_code == 401


# ── face detector (OpenCV 5 removed Haar) ──────────────────────────────────

def test_face_detector_unavailable_is_reported_not_faked(tmp_root, monkeypatch):
    if hasattr(processors.cv2, "CascadeClassifier"):
        pytest.skip("this OpenCV still has the Haar detector")
    models.model_path("yunet_face").unlink(missing_ok=True)
    ok, engine, detail = processors.face_detector_status()
    assert not ok and "Model Center" in detail
    with pytest.raises(processors.FaceDetectorUnavailable):
        processors.detect_faces(np.zeros((64, 64, 3), np.uint8))
    assert operations.available("face_blur")[0] is False


def test_face_blur_and_retouch_work_with_yunet(yunet_installed, portrait, tmp_path):
    from PIL import Image
    arr = np.array(Image.open(portrait).convert("RGB"))
    faces = processors.detect_faces(arr)
    assert len(faces) == 1
    x, y, w, h = faces[0]
    assert 150 <= x <= 210 and 40 <= y <= 90 and w > 60 and h > 80   # the astronaut's face
    out = tmp_path / "blur.png"
    assert processors.ImageProcessor.face_blur(str(portrait), str(out)) is True
    res = np.array(Image.open(out))
    face_before = arr[y:y + h, x:x + w].astype(float)
    face_after = res[y:y + h, x:x + w].astype(float)
    # The face region lost most of its detail; the rest of the image is unchanged.
    assert np.abs(np.diff(face_after, axis=1)).mean() < 0.5 * np.abs(np.diff(face_before, axis=1)).mean()
    assert np.array_equal(res[:, : max(0, x - 5)], arr[:, : max(0, x - 5)])
    out2 = tmp_path / "retouch.png"
    assert processors.ImageProcessor.auto_retouch(str(portrait), str(out2)) is True
    assert operations.available("face_blur") == (True, "")


# ── background removal uses U2Net explicitly ───────────────────────────────

def test_background_removal_uses_u2net_session(portrait, tmp_path, monkeypatch):
    if processors.rembg_model_path() is None:
        pytest.skip("U2Net model not downloaded on this machine")
    seen = {}
    real = processors._rembg_remove

    def spy(data, session=None, **kw):
        seen["session"] = session
        return real(data, session=session, **kw)
    monkeypatch.setattr(processors, "_rembg_remove", spy)
    out = tmp_path / "cut.png"
    assert processors.ImageProcessor.remove_background(str(portrait), str(out))
    assert type(seen["session"]).__name__ == "U2netSession"
    from PIL import Image
    im = Image.open(out)
    assert im.mode == "RGBA"
    alpha = np.array(im)[..., 3]
    assert (alpha < 10).mean() > 0.05 and (alpha > 245).mean() > 0.2    # real cut-out


# ── model manager: allow-list, integrity, atomicity (no network) ───────────

class _FakeResp(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _fake_opener(data, final_url):
    class O:
        def open(self, req, timeout=None):
            return _FakeResp(data, final_url)
    return lambda spec: O()


@pytest.fixture
def fake_model(monkeypatch):
    payload = os.urandom(4096)
    spec = models.ModelSpec("fake", "Fake", "test", "fake.onnx", "https://github.com/x/fake.onnx",
                            hashlib.sha256(payload).hexdigest(), len(payload), "test", ("github.com",))
    monkeypatch.setitem(models.MODELS, "fake", spec)
    yield spec, payload
    models.model_path("fake").unlink(missing_ok=True)


def test_model_download_verified_and_atomic(fake_model, monkeypatch):
    spec, payload = fake_model
    monkeypatch.setattr(models, "_opener", _fake_opener(payload, spec.url))
    assert not models.is_installed("fake")
    models.download("fake")
    assert models.is_installed("fake")
    assert models.model_path("fake").read_bytes() == payload
    assert not list(models.models_dir().glob("*.part-*"))


@pytest.mark.parametrize("case", ["bad_hash", "too_big", "bad_redirect", "http_url"])
def test_model_download_rejections(fake_model, monkeypatch, case):
    spec, payload = fake_model
    if case == "bad_hash":
        monkeypatch.setattr(models, "_opener", _fake_opener(b"x" * len(payload), spec.url))
    elif case == "too_big":
        monkeypatch.setattr(models, "_opener", _fake_opener(payload + b"x", spec.url))
    elif case == "bad_redirect":
        monkeypatch.setattr(models, "_opener", _fake_opener(payload, "https://evil.example/f.onnx"))
    with pytest.raises((ValueError, PermissionError)):
        if case == "http_url":
            models.download("fake", url_override="http://github.com/x/fake.onnx")
        else:
            models.download("fake")
    assert not models.model_path("fake").exists()
    assert not list(models.models_dir().glob("*.part-*"))


def test_model_endpoints(make_user, anon, monkeypatch):
    u = make_user()
    body = u.get("/api/v2/models", base_url=BASE).get_json()
    assert {m["name"] for m in body["models"]} >= {"yunet_face"}
    assert u.post("/api/v2/models/not-a-model/download", base_url=BASE).status_code == 404
    started = []
    monkeypatch.setattr(models, "start_download", lambda n: started.append(n) or {"started": True})
    assert u.post("/api/v2/models/yunet_face/download", base_url=BASE).status_code == 202
    assert started == ["yunet_face"]
    # CSRF and Origin are enforced on the download trigger
    assert u.client.post("/api/v2/models/yunet_face/download", base_url=BASE).status_code in (400, 403)
    assert anon.post("/api/v2/models/yunet_face/download", base_url=BASE).status_code in (400, 401, 403)
