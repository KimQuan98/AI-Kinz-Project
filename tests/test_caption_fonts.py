"""M6 S2: bundled caption fonts — manifest, hashes, OFL notices, the cmap
reader, coverage and fallback, regional forms, and the font routes
(PHASE3_M6_PLAN.md §4, §10.2 "Fonts"). S2 UX follow-up: 12 families, each
with its own Regular and Bold file and its own libass measurement."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from conftest import BASE
from studio_api.video import fonts
from studio_api.video.timeline import FONTS

FAMILIES = ("Inter", "Roboto", "Open Sans", "Lato", "Montserrat", "Poppins", "Nunito Sans", "Noto Sans",
            "Oswald", "Merriweather", "Playfair Display", "Noto Sans SC")
STEMS = ["Inter", "Roboto", "OpenSans", "Lato", "Montserrat", "Poppins", "NunitoSans", "NotoSans", "Oswald",
         "Merriweather", "PlayfairDisplay"]
FILES = [f"{s}-{w}.ttf" for s in STEMS for w in ("Regular", "Bold")] + ["NotoSansSC-Regular.otf", "NotoSansSC-Bold.otf"]
NEW_IN_UX_FOLLOW_UP = {"Roboto", "Open Sans", "Lato", "Montserrat", "Poppins", "Nunito Sans", "Oswald", "Merriweather",
                       "Playfair Display"}


def manifest():
    return json.loads(fonts.MANIFEST.read_text(encoding="utf-8"))


def test_manifest_lists_the_24_files_with_matching_hashes():
    m = manifest()
    assert [f["file"] for f in m["files"]] == FILES
    for f in m["files"]:
        data = (fonts.FONT_DIR / f["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == f["sha256"] and len(data) == f["size"]
        assert f["source_url"].startswith("https://") and f["release"] and f["version"]
        assert f["bold"] == ("Bold" in f["file"]) and f["weight"] == (700 if f["bold"] else 400)
    assert fonts.status() == {"available": True, "reason": None}
    assert len(m["files"]) == 24 and sum(f["size"] for f in m["files"]) == 23_703_496


def test_every_family_has_its_own_regular_and_bold_static_file():
    m = manifest()
    for fam in FAMILIES:
        faces = sorted((f["weight"], f["bold"]) for f in m["files"] if f["family"] == fam)
        assert faces == [(400, False), (700, True)], fam
    for f in m["files"]:
        meta = fonts.read_font((fonts.FONT_DIR / f["file"]).read_bytes())
        assert meta["family"] == f["family"] and meta["weight"] == f["weight"], f["file"]
        assert "fvar" not in fonts._tables((fonts.FONT_DIR / f["file"]).read_bytes()), f"{f['file']} is a variable font"


def test_new_fonts_come_from_pinned_official_sources():
    for f in manifest()["files"]:
        if f["family"] in NEW_IN_UX_FOLLOW_UP:
            url = f["source_url"]
            assert url.startswith(("https://raw.githubusercontent.com/", "https://github.com/googlefonts/")), url
            assert "fonts.googleapis.com" not in url and "fonts.gstatic.com" not in url
            assert "/releases/download/" in url or len(url.split("/")[5]) == 40, url   # a release, or a full commit SHA


def test_fonts_allow_list_equals_the_manifest_families():
    assert FONTS == FAMILIES and FONTS[0] == "Inter"
    m = manifest()
    assert [f["family"] for f in m["families"]] == list(FONTS)
    assert m["families"][-1]["menu_label"] == "Noto Sans SC (Simplified Chinese)"
    groups = {f["family"]: f["group"] for f in m["families"]}
    assert groups["Oswald"] == "Condensed / display" and groups["Playfair Display"] == groups["Merriweather"] == "Serif"
    assert groups["Noto Sans SC"] == "CJK" and all(groups[f] == "Sans-serif" for f in FAMILIES[:8])


def test_each_family_has_its_own_measurement_and_bold_agrees_within_3_percent():
    fams = manifest()["families"]
    assert len({f["libass_cap_px_at_200"] / f["cap_height_em"] for f in fams}) == len(fams)    # no ratio reused
    for f in fams:
        bold = f["libass_cap_px_at_200_bold"] / (200 * f["bold_cap_height_em"])
        assert abs(bold / f["ass_to_css"] - 1) <= 0.03, (f["family"], f["ass_to_css"], bold)


def test_the_s2_families_kept_their_measurements():
    by = {f["family"]: f["ass_to_css"] for f in manifest()["families"]}
    assert (by["Inter"], by["Noto Sans"], by["Noto Sans SC"]) == (0.8247, 0.6583, 0.6889)


def test_default_style_font_is_inter_and_saved_fonts_are_kept():
    from studio_api.video import timeline
    assert timeline._caption_style({}, "s")["font"] == "Inter"                  # a new or unstyled track
    for fam in FONTS:                                                            # an existing choice is kept as saved
        assert timeline._caption_style({"font": fam}, "s")["font"] == fam
    for bad in ("Arial", "inter", "Noto Sans JP", "", 3):
        with pytest.raises(timeline.TimelineError):
            timeline._caption_style({"font": bad}, "s")


@pytest.mark.parametrize("code", ["en", "ms", "zh-Hans", "zh-Hant", "ta", "id", "ja", "ko", "th", "vi", "yue", "es", "fr",
                                  "de", "pt-BR", "ar", "hi", "fil", "sw", "pt-PT", "zh-Hant-HK", "sr-Latn-RS", "es-419",
                                  "de-CH-1996", "ZH-HANT", "en-abc", "zh"])
def test_language_codes_accepted(code):
    from studio_api.video import timeline
    assert timeline.valid_language(code), code


@pytest.mark.parametrize("code", ["", "e", "english", "en_US", "en-", "-en", "zh-Hant-HK-x", "pt-BR-", "1en", "en US",
                                  "zh-Hans-Hant", "en-<b>", "a" * 40, "en-" + "a" * 9, None, 5,
                                  # S2 UX review: outside the supported BCP 47 subset, and a trailing newline
                                  "en-u-ca-gregory", "x-klingon", "en-x-private", "i-klingon", "en\n", "zh-Hant\n"])
def test_language_codes_rejected(code):
    from studio_api.video import timeline
    assert not timeline.valid_language(code), code


def test_ofl_notices_are_present_and_unchanged():
    for fam in manifest()["families"]:
        text = (fonts.FONT_DIR / fam["licence_file"]).read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE Version 1.1" in text or "SIL Open Font License, Version 1.1" in text, fam
        assert "Copyright" in text and ("PERMISSION & CONDITIONS" in text or "PERMISSION AND CONDITIONS" in text), fam
    for f in manifest()["files"]:                       # each file's own licence field says OFL 1.1 too
        names = fonts._names(fonts._tables((fonts.FONT_DIR / f["file"]).read_bytes())["name"])
        assert "OFL" in names.get(14, "") or "Open Font License" in names.get(13, ""), f["file"]
    notice = (fonts.FONT_DIR / "FONTS.md").read_text(encoding="utf-8")
    for f in FILES:
        assert f in notice
    assert "Open Font License 1.1" in notice and "Reserved Font Names" in notice


def test_cmap_reader_on_all_24_files():
    for name in FILES:
        meta = fonts.read_font((fonts.FONT_DIR / name).read_bytes())
        assert meta["family"] in FONTS and meta["ranges"]
        r = meta["ranges"]
        assert fonts.covers(r, ord("A")) and fonts.covers(r, ord("é"))
        assert not fonts.covers(r, ord("안"))                       # no bundled font has Hangul
        if "SC" in name:
            assert fonts.covers(r, ord("中")) and fonts.covers(r, ord("あ"))
            assert meta["units_per_em"] == 1000
        elif name.startswith("Poppins"):                           # Latin and Devanagari only
            assert not fonts.covers(r, ord("ệ")) and not fonts.covers(r, ord("Ж"))
            assert fonts.covers(r, ord("ह"))
        else:
            assert not fonts.covers(r, ord("中"))
            assert fonts.covers(r, ord("ệ")) and fonts.covers(r, ord("Ж")), name   # Vietnamese, Cyrillic


def test_uncovered_text_in_a_new_font_still_warns():
    # Poppins has no Cyrillic or Vietnamese: those letters are drawn in the Noto Sans SC fallback (a mixed look) …
    assert fonts.runs("Hi Привет", "Poppins") == [("Hi ", "Poppins"), ("Привет", "Noto Sans SC")]
    assert fonts.runs("ệ", "Poppins") == [("ệ", "Noto Sans SC")]
    # … and letters no bundled font has (Armenian here) still give the "boxes" warning
    assert fonts.uncovered("Բարեւ", "Poppins") == list("Բարեւ")
    assert fonts.runs("Hi 你好", "Playfair Display") == [("Hi ", "Playfair Display"), ("你好", "Noto Sans SC")]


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
    for lang in ("ja", "ko", "zh-TW", "zh-HK", "zh-MO", "zh-Hant", "ja-JP", "zh-Hant-HK", "zh-Hant-TW", "yue", "yue-HK",
                 "yue-Hant", "JA", "zh-hant", "ko-KR"):
        assert fonts.regional(lang), lang
    for lang in ("zh", "zh-CN", "zh-Hans", "zh-Hans-HK", "yue-Hans", "en", "vi", "ms", "ta", "pt-BR", "fil"):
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


# ── M8 S4 R11: the burn-in uses the same font files, and its fallback draws real glyphs (H13) ──────────────

@pytest.fixture(scope="module")
def burn_fx(tmp_path_factory):
    import test_render_measured as tm
    from PIL import Image
    from studio_api.video import compiler, render
    fx = tm.make_fixtures(tmp_path_factory.mktemp("m8s4fonts"))
    blk = fx["dir"] / "black.png"
    Image.new("RGB", (640, 360), (0, 0, 0)).save(blk)
    fx["paths"]["0" * 32], fx["shas"]["0" * 32] = blk, render.file_sha256(blk)
    fx["src"]["0" * 32] = compiler.Source("image", 640, 360)
    return fx


def _burn(fx, name, text, font, size=64):
    """One cue burned in through the real render pipeline (640 × 360, white on black): (grey frame, work dir)."""
    import renderlib as rl
    import test_render_measured as tm
    it = tm.vitem(1, "0" * 32, 0, 0, 10, fit="stretch")
    cue = {"id": "q_1", "start_us": 0, "end_us": 333_333, "text": text}
    st = tm.style(font=font, size=size, color="#FFFFFF", outline_px=0, position="middle")
    out, _ = tm.render_doc(fx, tm.mkdoc([[it]], w=640, h=360, captions=[([cue], st)]), name,
                           {"format": "mp4_h264", "captions": "burn"})
    return rl.read_gray(out, 640, 360)[5], fx["dir"] / f"work_{name}"


def _glyph_mask(g):
    """The ink cropped to its bounding box, as a boolean array."""
    import numpy as np
    m = g > 128
    ys, xs = np.nonzero(m)
    return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def test_burn_in_reads_the_caption_fonts_from_the_manifest_folder(burn_fx):
    """The segment filter the renderer runs points libass at fonts.FONT_DIR: the folder whose files the manifest
    hashes and /studio-assets/fonts/ serves (test_font_files_are_served_by_manifest_name_without_login)."""
    from processors import _ffmpeg_filter_path
    _, work = _burn(burn_fx, "fontsdir", "Hello", "Inter")
    scripts = list(work.glob("seg*.filter"))
    assert scripts, "no segment filter was written"
    assert f"fontsdir={_ffmpeg_filter_path(str(fonts.FONT_DIR))}" in scripts[0].read_text(encoding="utf-8")
    for f in manifest()["files"]:
        assert hashlib.sha256((fonts.FONT_DIR / f["file"]).read_bytes()).hexdigest() == f["sha256"], f["file"]


def test_burn_in_fallback_draws_the_noto_sans_sc_glyphs_not_tofu(burn_fx):
    """Chinese text in an Inter caption: the writer switches to Noto Sans SC (a {\\fn} run) and libass draws the
    same glyphs as a caption whose style font is Noto Sans SC (ink compared with ink). A hollow box (tofu) would
    neither match them nor fill its inner half with strokes."""
    import numpy as np
    from PIL import Image
    import renderlib as rl
    g_fallback, _ = _burn(burn_fx, "fb_inter", "中文字幕", "Inter")
    g_direct, _ = _burn(burn_fx, "fb_sc", "中文字幕", "Noto Sans SC")
    a, b = _glyph_mask(g_fallback), _glyph_mask(g_direct)
    if a.shape != b.shape:
        b = np.array(Image.fromarray(b).resize((a.shape[1], a.shape[0])))
    iou = float((a & b).sum() / max(1, (a | b).sum()))
    h, w = a.shape
    inner = float(a[h // 4:3 * h // 4, w // 8:7 * w // 8].mean())
    rl.record("R11", "burn_in_fallback", {"iou_with_noto_sans_sc": round(iou, 3), "inner_ink_fraction": round(inner, 3),
                                          "ink_box": [int(w), int(h)], "direct_box": list(_glyph_mask(g_direct).shape)})
    assert iou >= 0.9, iou
    assert inner > 0.1, inner
