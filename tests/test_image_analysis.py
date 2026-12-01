"""Phase 2 / milestone 2: the analysis engine detects real problems in real
photographs, and the API is owner-scoped and cached."""
import numpy as np
import pytest

from conftest import BASE, file_tuple
from imagelib import DEGRADATIONS, photo, save
from studio_api.image import analysis

PHOTOS = ("astronaut", "coffee", "chelsea", "rocket", "camera")


def findings(arr, tmp_path, name="x.png", **save_kw):
    p = save(arr, tmp_path / name, **save_kw)
    res = analysis.analyze_path(p)
    return {f["id"]: f for f in res["findings"]}, res


@pytest.mark.parametrize("name", ["astronaut", "coffee", "camera"])
def test_clean_photos_have_no_major_problems(tmp_path, name):
    f, res = findings(photo(name), tmp_path)
    assert not [x for x in f.values() if x["severity"] == "major"], f
    assert "exposure_ok" in f and "sharp_ok" in f and "noise_ok" in f


def test_known_properties_of_sample_photos(tmp_path):
    # Twilight launch photo: flagged as dark, but only minor (night scenes are meant to be dark).
    f, _ = findings(photo("rocket"), tmp_path)
    assert f["underexposed"]["severity"] == "minor"
    # Indoor cat photo: warm light, measured by every estimator; flagged with the "intentional" note.
    f, _ = findings(photo("chelsea"), tmp_path)
    assert f["colour_cast"]["metric"]["hue"] in ("orange", "yellow")
    assert "intentional" in f["colour_cast"]["detail"]
    # The camera image is greyscale.
    f, _ = findings(photo("camera"), tmp_path)
    assert "monochrome" in f and "colour_cast" not in f and "muted_colour" not in f


EXPECT = {
    "blue_cast": ("colour_cast", {"blue", "cyan", "purple"}),
    "warm_cast": ("colour_cast", {"orange", "yellow"}),
    "green_cast": ("colour_cast", {"green", "cyan", "yellow"}),
    "under": ("underexposed", None),
    "over": ("overexposed", None),
    "flat": ("low_contrast", None),
    "blur": ("blurry", None),
    "soft": ("blurry", None),
    "noise": ("noisy", None),
    "muted": ("muted_colour", None),
}


@pytest.mark.parametrize("deg", list(EXPECT))
@pytest.mark.parametrize("name", ["astronaut", "coffee"])
def test_degradations_are_detected(tmp_path, name, deg):
    clean_f, clean = findings(photo(name), tmp_path, "clean.png")
    f, res = findings(DEGRADATIONS[deg](photo(name)), tmp_path, "deg.png")
    fid, hues = EXPECT[deg]
    assert fid in f, f"{deg}: expected {fid}, got {sorted(f)}"
    assert f[fid]["severity"] in ("minor", "major")
    assert 0 < f[fid]["confidence"] <= 1 and f[fid]["detail"] and f[fid]["metric"]
    if hues:
        assert f[fid]["metric"]["hue"] in hues
    if deg in ("blur", "noise", "under", "over"):
        assert f[fid]["severity"] == "major"


def test_cast_gets_worse_with_stronger_tint(tmp_path):
    base = photo("astronaut")
    from imagelib import cast
    angles = [analysis.measure(cast(base, (1, 1, g)))["cast_angle_deg"] for g in (1.0, 1.1, 1.25, 1.5)]
    assert angles == sorted(angles) and angles[0] < 2 and angles[-1] > analysis.CAST_MINOR_DEG + 3


def test_noise_estimate_tracks_real_noise():
    from imagelib import noise
    base = photo("camera")
    sig = [analysis.measure(noise(base, s))["noise_sigma"] for s in (0, 4, 8, 16)]
    assert sig == sorted(sig) and sig[0] < 2 and sig[-1] > 8


def test_resolution_jpeg_quality_alpha_and_16bit(tmp_path):
    big = np.tile(photo("astronaut"), (4, 4, 1))            # 2048 × 2048
    f, res = findings(big, tmp_path, "big.png")
    assert f["resolution"]["severity"] == "good" and res["width"] == 2048
    f, res = findings(photo("astronaut"), tmp_path, "q.jpg", quality=40)
    assert f["jpeg_quality"]["metric"]["jpeg_quality"] in range(35, 46)
    assert res["source"]["format"] == "JPEG"
    f, res = findings(photo("astronaut"), tmp_path, "q90.jpg", quality=92)
    assert "jpeg_quality" not in f
    from PIL import Image
    rgba = Image.fromarray(photo("coffee")).convert("RGBA")
    a = np.array(rgba); a[:, :200, 3] = 0
    Image.fromarray(a).save(tmp_path / "alpha.png")
    assert analysis.analyze_path(tmp_path / "alpha.png")["has_alpha"] is True
    g16 = (photo("camera")[..., 0].astype(np.uint16) * 257)
    Image.fromarray(g16).save(tmp_path / "g16.png")
    res = analysis.analyze_path(tmp_path / "g16.png")
    assert res["source"]["bit_depth"] == 16
    assert {x["id"] for x in res["findings"]} >= {"bit_depth", "monochrome"}


def test_exif_orientation_is_applied(tmp_path):
    from PIL import Image
    im = Image.fromarray(photo("coffee"))                    # 600 × 400
    exif = im.getexif(); exif[0x0112] = 6                    # rotate 90° on display
    im.save(tmp_path / "rot.jpg", exif=exif.tobytes())
    res = analysis.analyze_path(tmp_path / "rot.jpg")
    assert (res["width"], res["height"]) == (400, 600)


# ── API ────────────────────────────────────────────────────────────────────

def _project_with_image(u, path):
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "P", "kind": "image"}).get_json()["project"]["id"]
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    return pid, r.get_json()["media"]["id"]


def test_analyze_api_caches_and_is_owner_scoped(make_user, tmp_path, monkeypatch):
    a, b = make_user(), make_user()
    p = save(DEGRADATIONS["blue_cast"](photo("astronaut")), tmp_path / "blue.jpg", quality=92)
    _, mid = _project_with_image(a, p)
    r0 = a.get(f"/api/v2/media/{mid}/analysis", base_url=BASE)
    assert r0.status_code == 200 and r0.get_json() == {"analysis": None}
    r = a.post(f"/api/v2/media/{mid}/analyze", base_url=BASE)
    assert r.status_code == 200
    res = r.get_json()["analysis"]
    assert any(f["id"] == "colour_cast" for f in res["findings"])
    assert res["summary"]["issues"] >= 1
    calls = []
    monkeypatch.setattr(analysis, "analyze_path", lambda p: calls.append(p) or {})
    assert a.post(f"/api/v2/media/{mid}/analyze", base_url=BASE).get_json()["analysis"] == res  # cached
    assert a.get(f"/api/v2/media/{mid}/analysis", base_url=BASE).get_json()["analysis"] == res
    assert calls == []
    # another user can neither run nor read it
    assert b.post(f"/api/v2/media/{mid}/analyze", base_url=BASE).status_code == 404
    assert b.get(f"/api/v2/media/{mid}/analysis", base_url=BASE).status_code == 404
    # CSRF / Origin required
    assert a.client.post(f"/api/v2/media/{mid}/analyze", base_url=BASE).status_code in (400, 403)
    assert a.post("/api/v2/media/not-an-id/analyze", base_url=BASE).status_code == 404


def test_analyze_rejects_non_images(make_user, media):
    u = make_user()
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "V", "kind": "video"}).get_json()["project"]["id"]
    mid = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(media["video"])},
                 content_type="multipart/form-data").get_json()["media"]["id"]
    assert u.post(f"/api/v2/media/{mid}/analyze", base_url=BASE).status_code == 400
