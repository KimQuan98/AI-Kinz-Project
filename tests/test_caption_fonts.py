"""M6 S2: bundled caption fonts — manifest, hashes, OFL notices, the cmap
reader, coverage and fallback, regional forms, and the font routes
(PHASE3_M6_PLAN.md §4, §10.2 "Fonts")."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from conftest import BASE
from studio_api.video import fonts
from studio_api.video.timeline import FONTS

FILES = ["Inter-Regular.ttf", "Inter-Bold.ttf", "NotoSans-Regular.ttf", "NotoSans-Bold.ttf",
         "NotoSansSC-Regular.otf", "NotoSansSC-Bold.otf"]


def manifest():
    return json.loads(fonts.MANIFEST.read_text(encoding="utf-8"))


def test_manifest_lists_the_six_files_with_matching_hashes():
    m = manifest()
    assert [f["file"] for f in m["files"]] == FILES
    for f in m["files"]:
        data = (fonts.FONT_DIR / f["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == f["sha256"] and len(data) == f["size"]
        assert f["source_url"].startswith("https://") and f["release"] and f["version"]
        assert f["bold"] == ("Bold" in f["file"]) and f["weight"] == (700 if f["bold"] else 400)
    assert fonts.status() == {"available": True, "reason": None}


def test_fonts_allow_list_equals_the_manifest_families():
    assert FONTS == ("Inter", "Noto Sans", "Noto Sans SC")
    assert [f["family"] for f in manifest()["families"]] == list(FONTS)
    assert manifest()["families"][2]["menu_label"] == "Noto Sans SC (Simplified Chinese)"


def test_ofl_notices_are_present_and_unchanged():
    for fam in manifest()["families"]:
        text = (fonts.FONT_DIR / fam["licence_file"]).read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE Version 1.1" in text
    notice = (fonts.FONT_DIR / "FONTS.md").read_text(encoding="utf-8")
    for f in FILES:
        assert f in notice
    assert "Open Font License 1.1" in notice and "Reserved Font Names" in notice


def test_cmap_reader_on_all_six_files():
    for name in FILES:
        meta = fonts.read_font((fonts.FONT_DIR / name).read_bytes())
        assert meta["family"] in FONTS and meta["ranges"]
        r = meta["ranges"]
        assert fonts.covers(r, ord("A")) and fonts.covers(r, ord("é"))
        assert not fonts.covers(r, ord("안"))                       # no bundled font has Hangul
        if "SC" in name:
            assert fonts.covers(r, ord("中")) and fonts.covers(r, ord("あ"))
            assert meta["units_per_em"] == 1000
        else:
            assert not fonts.covers(r, ord("中"))
            assert fonts.covers(r, ord("ệ")) and fonts.covers(r, ord("Ж"))   # Vietnamese, Cyrillic


def test_cmap_reader_rejects_non_fonts():
    with pytest.raises(fonts.FontError):
        fonts.read_font(b"not a font at all")


def test_fallback_runs_follow_the_chain():
    assert fonts.runs("Hi 你好!", "Inter") == [("Hi ", "Inter"), ("你好", "Noto Sans SC"), ("!", "Inter")]
    assert fonts.runs("你好 abc", "Noto Sans SC") == [("你好 abc", "Noto Sans SC")]
    assert fonts.runs("a안b", "Inter") == [("a", "Inter"), ("안", None), ("b", "Inter")]
    assert fonts.runs("éx", "Inter") == [("éx", "Inter")]    # a cluster is never split


def test_coverage_warnings():
    assert fonts.uncovered("你好", "Inter") == []                  # covered by the SC fallback
    assert fonts.uncovered("안녕 안", "Inter") == ["안", "녕"]
    assert fonts.uncovered("مرحبا", "Noto Sans") == list("مرحبا")


def test_regional_forms_languages():
    for lang in ("ja", "ko", "zh-TW", "zh-HK", "zh-Hant", "ja-JP"):
        assert fonts.regional(lang), lang
    for lang in ("zh", "zh-CN", "en", "vi"):
        assert not fonts.regional(lang), lang


@pytest.fixture
def font_copy(tmp_path, monkeypatch):
    d = tmp_path / "fonts"
    shutil.copytree(fonts.FONT_DIR, d)
    monkeypatch.setattr(fonts, "FONT_DIR", d)
    monkeypatch.setattr(fonts, "MANIFEST", d / "fonts.json")
    yield d
    monkeypatch.undo()
    fonts.state(reload=True)


def test_a_missing_file_makes_captions_unavailable(font_copy):
    (font_copy / "NotoSansSC-Bold.otf").unlink()
    st = fonts.state(reload=True)
    assert not st["available"] and "NotoSansSC-Bold.otf is missing" in st["reason"]
    assert fonts.font_file("Inter-Regular.ttf") is None
    assert fonts.runs("你好", "Inter") == [("你好", "Inter")]           # no coverage claims


def test_a_changed_file_makes_captions_unavailable(font_copy):
    p = font_copy / "Inter-Regular.ttf"
    data = bytearray(p.read_bytes())
    data[-1] ^= 0xFF
    p.write_bytes(bytes(data))
    st = fonts.state(reload=True)
    assert not st["available"] and "SHA-256" in st["reason"]


def test_families_must_equal_the_allow_list(font_copy):
    m = json.loads((font_copy / "fonts.json").read_text(encoding="utf-8"))
    m["files"] = [f for f in m["files"] if f["family"] != "Noto Sans SC"]
    (font_copy / "fonts.json").write_text(json.dumps(m), encoding="utf-8")
    st = fonts.state(reload=True)
    assert not st["available"] and "differ from the allowed fonts" in st["reason"]


def test_manifest_file_names_cannot_be_paths(font_copy):
    m = json.loads((font_copy / "fonts.json").read_text(encoding="utf-8"))
    m["files"][0]["file"] = "../fonts.json"
    (font_copy / "fonts.json").write_text(json.dumps(m), encoding="utf-8")
    assert not fonts.state(reload=True)["available"]


# ── routes ─────────────────────────────────────────────────────────────────

def test_font_files_are_served_by_manifest_name_without_login(anon):
    for name in FILES:
        r = anon.get(f"/studio-assets/fonts/{name}", base_url=BASE)
        assert r.status_code == 200, name
        assert r.headers["Content-Type"] == ("font/otf" if name.endswith(".otf") else "font/ttf")
        assert "immutable" in r.headers["Cache-Control"] and r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.data == (fonts.FONT_DIR / name).read_bytes()


@pytest.mark.parametrize("name", ["fonts.json", "FONTS.md", "OFL-Inter.txt", "nope.ttf", "..%2Ffonts.json",
                                  "..%5Cfonts.json", "%2E%2E%2Fweb_server.py", "Inter-Regular.TTF"])
def test_only_manifest_fonts_are_served(anon, name):
    assert anon.get(f"/studio-assets/fonts/{name}", base_url=BASE).status_code == 404


def test_traversal_paths_are_404(anon):
    for url in ("/studio-assets/fonts/../fonts/fonts.json", "/studio-assets/fonts/sub/Inter-Regular.ttf",
                "/studio-assets/fonts/"):
        assert anon.get(url, base_url=BASE).status_code == 404, url


def test_font_manifest_api(make_user, anon):
    assert anon.get("/api/v2/video/fonts", base_url=BASE).status_code == 401
    r = make_user().get("/api/v2/video/fonts", base_url=BASE).get_json()
    assert r["available"] and r["fallback"] == "Noto Sans SC"
    assert [f["family"] for f in r["families"]] == list(FONTS)
    assert all(f["ass_to_css"] > 0.5 and f["ranges"] for f in r["families"])
    assert {f["file"] for f in r["files"]} == set(FILES)
    assert all(set(f) == {"file", "family", "weight", "bold", "version", "size", "sha256"} for f in r["files"])
    assert r["regional_warning"].startswith("Regional glyph forms")


def test_capability_report_says_captions_are_available(make_user):
    from studio_api import capabilities
    caps = {c["id"]: c for c in capabilities.report(force=True)["capabilities"]}
    assert caps["captions"]["status"] == "available"
    assert "without speech-to-text" in caps["captions"]["detail"]


def test_ass_to_css_ratio_matches_the_font_metrics():
    """libass sizes a font so that winAscent + winDescent equals the font size;
    the measured ratio must agree with that within 1% (the measurement is real)."""
    for fam in manifest()["families"]:
        reg = next(f for f in manifest()["files"] if f["family"] == fam["family"] and not f["bold"])
        meta = fonts.read_font((fonts.FONT_DIR / reg["file"]).read_bytes())
        predicted = meta["units_per_em"] / (meta["win_ascent"] + meta["win_descent"])
        assert abs(fam["ass_to_css"] / predicted - 1) < 0.01, (fam["family"], fam["ass_to_css"], predicted)
