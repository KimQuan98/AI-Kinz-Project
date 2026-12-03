"""M6 S2: the ASS writer and sanitising (PHASE3_M6_PLAN.md §3.6, §10.2 "ASS
writer"), including the libass test with the bundled FFmpeg (test-only:
burn-in itself is M7)."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

from studio_api.video import captions, fonts

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import libass_render as L  # noqa: E402

GOLDEN = ROOT / "tests" / "fixtures" / "captions" / "golden.ass"
BS = "\\"
S = 1_000_000


def style(**kw):
    s = {"font": "Inter", "size": 54, "color": "#FFFFFF", "outline": "#000000", "outline_px": 3, "bold": False,
         "box": False, "box_color": "#000000", "box_opacity": 0.6, "position": "bottom", "margin_v": 60,
         "max_chars_per_line": 42}
    s.update(kw)
    return s


def track(*texts, **kw):
    return {"style": style(**kw), "cues": [{"id": f"q_{i}", "start_us": i * 2 * S, "end_us": i * 2 * S + 1_500_000,
                                            "text": t} for i, t in enumerate(texts)]}


def dialogue(ass: str) -> list[str]:
    return [ln.split(",,", 1)[1] for ln in ass.splitlines() if ln.startswith("Dialogue:")]


HOSTILE = "{" + BS + "fs200}Hi " + BS + "N there {" + BS + "pos(0,0)} {" + BS + "fnArial}"


def test_golden_file():
    ass = captions.write_ass(track("Hello", "Two\nlines", "Mixed 中文 text", HOSTILE, "a" + BS + "b {c}",
                                   color="#FFCC00", outline="#102030", bold=True), 1920, 1080)
    if os.environ.get("UPDATE_FIXTURES") == "1":
        GOLDEN.write_text(ass, encoding="utf-8", newline="\n")
    assert ass == GOLDEN.read_text(encoding="utf-8")


def test_header_and_style_line():
    ass = captions.write_ass(track("x", position="top", margin_v=80), 1280, 720)
    assert "PlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\nScaledBorderAndShadow: yes" in ass
    st = next(ln for ln in ass.splitlines() if ln.startswith("Style:")).split(": ", 1)[1].split(",")
    assert st[1] == "Inter" and st[2] == "54" and st[18] == "8" and st[19] == st[20] == "64" and st[21] == "80"


def test_colour_conversion():
    st = captions.style_line(style(color="#112233", outline="#ABCDEF"), 1920).split(",")
    assert st[3] == "&H00332211" and st[5] == "&H00EFCDAB" and st[15] == "1"


def test_box_uses_border_style_3_with_opacity():
    st = captions.style_line(style(box=True, box_color="#FF0000", box_opacity=0.25, outline_px=0), 1920).split(",")
    assert st[15] == "3" and st[5] == "&HBF0000FF" and st[16] == "2"   # 75% transparent, padding ≥ 2


@pytest.mark.parametrize("pos,align", [("bottom", "2"), ("middle", "5"), ("top", "8")])
def test_alignment(pos, align):
    assert captions.style_line(style(position=pos), 1920).split(",")[18] == align


def test_times_in_centiseconds():
    ass = captions.write_ass({"style": style(), "cues": [{"id": "q_1", "start_us": 3_600_000_000 + 1_234_567,
                                                          "end_us": 3_600_000_000 + 2_005_000, "text": "t"}]},
                             1920, 1080)
    assert "Dialogue: 0,1:00:01.23,1:00:02.01,Default,,0,0,0,,t" in ass


def test_braces_and_backslashes_are_escaped():
    assert captions.dialogue_text("{x}", "Inter") == BS + "{x" + BS + "}"
    assert captions.dialogue_text("a" + BS + "b", "Inter") == "a" + BS + "\u2060b"
    assert captions.dialogue_text(BS + "{", "Inter") == BS + "\u2060" + BS + "{"


def test_line_breaks_become_N():
    assert captions.dialogue_text("one\ntwo", "Inter") == "one" + BS + "Ntwo"


def test_control_and_bidi_characters_removed():
    assert captions.dialogue_text("a\u202Eb\u0007c", "Inter") == "abc"


def test_user_override_tags_stay_literal():
    out = captions.dialogue_text(HOSTILE, "Inter")
    # Every brace is escaped, and every backslash is followed by U+2060 or is a brace escape.
    assert not re.search(r"(?<!\\)[{}]", out), out
    assert not re.search(r"\\(?![\u2060{}])", out), out


def test_fallback_runs_are_the_only_tags():
    out = captions.dialogue_text("Hi 中文 {x}", "Inter")
    assert out == "Hi {" + BS + "fnNoto Sans SC}中文{" + BS + "fn} " + BS + "{x" + BS + "}"
    tags = re.findall(r"(?<!\\)\{[^}]*\}", out)
    assert tags == ["{" + BS + "fnNoto Sans SC}", "{" + BS + "fn}"]


def test_no_fallback_runs_when_the_style_font_covers_it():
    assert captions.dialogue_text("中文 abc", "Noto Sans SC") == "中文 abc"
    assert captions.dialogue_text("Tiếng Việt", "Noto Sans") == "Tiếng Việt"


def test_uncovered_characters_are_not_wrapped():
    assert captions.dialogue_text("a안b", "Inter") == "a안b"


def test_track_and_font_names_come_from_the_allow_list_only():
    ass = captions.write_ass(track("x", font="Noto Sans SC"), 1920, 1080)
    assert ",Noto Sans SC,54," in ass


# ── libass (real rendering with the bundled FFmpeg) ────────────────────────

def ink(text: str, raw: bool = False, **kw):
    ass = captions.write_ass(track(text, outline_px=0, **kw), 1920, 1080)
    if raw:
        ass = ass.rsplit(",,", 1)[0] + ",," + text + "\n"
    frame, log = L.render(ass, at_s=0.5)
    return L.ink_box(frame), L.fontselect(log)


def test_libass_renders_hostile_text_literally_on_one_line_at_the_style_size():
    box, picked = ink(HOSTILE)
    top, bottom, left, right = box
    height = bottom - top + 1
    assert height < 60, box                       # one line at size 54 (cap ≈ 32 px, braces ≈ 42 px)
    assert bottom >= 1080 - 60 - 20 and top > 900, box   # bottom-centred at the style's margin, not at \pos(0,0)
    assert right - left > 600, box                # the whole literal text, braces and backslashes included
    assert all("Arial" not in p for p in picked), picked


def test_negative_control_unsanitised_text_is_large():
    box, picked = ink("{" + BS + "fs200}Hi", raw=True)
    assert box[1] - box[0] + 1 > 120, box         # \fs200 took effect without sanitising
    safe, _ = ink("{" + BS + "fs200}Hi")
    assert safe[1] - safe[0] + 1 < 60


def test_brace_escapes_are_supported_by_this_libass():
    plain, _ = ink("x")
    braced, _ = ink("{x}")
    assert braced[3] - braced[2] > (plain[3] - plain[2]) + 20   # both braces drawn
    assert braced[1] - braced[0] > plain[1] - plain[0]          # braces are taller than x


def test_fontselect_names_the_bundled_inter_and_noto_sans_sc():
    box, picked = ink("Hello 中文")
    assert box is not None
    joined = " ".join(picked)
    assert "(Inter, 400, 0) -> Inter-Regular" in joined
    assert "(Noto Sans SC, 400, 0) -> NotoSansSC-Regular" in joined
    assert len(picked) == 2, picked


def test_bold_uses_the_bundled_bold_files():
    _box, picked = ink("Bold 中文", bold=True)
    joined = " ".join(picked)
    assert "Inter-Bold" in joined and "NotoSansSC-Bold" in joined


def test_noto_sans_style_uses_the_bundled_noto_sans():
    _box, picked = ink("Noto", font="Noto Sans")
    assert "(Noto Sans, 400, 0) -> NotoSans-Regular" in " ".join(picked)


def test_manifest_records_the_measured_ratio():
    fams = {f["family"]: f for f in json.loads(fonts.MANIFEST.read_text(encoding="utf-8"))["families"]}
    for fam, f in fams.items():
        box, _ = ink("HHHHHH", size=200, position="middle", margin_v=0, font=fam)
        assert abs((box[1] - box[0] + 1) - f["libass_cap_px_at_200"]) <= 1, fam
