"""
Captions that work without transcription (PHASE3_M6_PLAN.md §3): reading-rule
warnings and the ASS writer. Pure functions; nothing here writes a file or
imports an ASR package. (Cue generation from a transcript arrives in S4.)

Reading rules (§3.1), counted in grapheme clusters (graphemes.py):
  ≤ max_chars_per_line per line, ≤ 2 lines, 1–7 s, ≤ 17 characters/second.
Typed and imported cues keep the validator's hard limits; a broken reading
rule is a warning, never a silent change (C7). The browser shows the same
warnings (captionRules.ts); tests/fixtures/captions/warnings.json keeps the
two equal.

ASS writer (§3.6): the file M7 gives to libass. User text can never form an
override tag: every backslash is followed by U+2060 WORD JOINER, braces become
libass's literal-brace escapes, and the only tags in a dialogue line are the
writer's own {\\fnNoto Sans SC}…{\\fn} fallback runs, made from the font cmap.
"""
from __future__ import annotations

import unicodedata

from . import fonts, graphemes

US = 1_000_000
RULES = {"max_lines": 2, "min_us": 1 * US, "max_us": 7 * US, "max_cps": 17}
SIDE_MARGIN = 0.05            # of the output width, each side (fixed)
ALIGN = {"bottom": 2, "middle": 5, "top": 8}
WORD_JOINER = "⁠"


def _is_regional_script(cp: int) -> bool:
    return (0x3040 <= cp <= 0x30FF or 0x31F0 <= cp <= 0x31FF            # kana
            or 0x1100 <= cp <= 0x11FF or 0x3130 <= cp <= 0x318F or 0xAC00 <= cp <= 0xD7AF)  # Hangul


def _tenths(us: int) -> str:
    t = (us + 50_000) // 100_000                        # halves up, integer only (same in TS)
    return f"{t // 10}.{t % 10}"


def reading_warnings(text: str, start_us: int, end_us: int, style: dict, language: str) -> list:
    """Reading-rule and font warnings for one cue, as [{code, message}]."""
    out = []
    lines = text.split("\n")
    if len(lines) > RULES["max_lines"]:
        out.append({"code": "lines", "message": f"{len(lines)} lines (at most {RULES['max_lines']} are easy to read)"})
    limit = style.get("max_chars_per_line", 42)
    for i, line in enumerate(lines, 1):
        n = graphemes.count(line)
        if n > limit:
            out.append({"code": "chars", "message": f"line {i}: {n} characters (at most {limit})"})
    dur = end_us - start_us
    if dur < RULES["min_us"]:
        out.append({"code": "short", "message": f"{_tenths(dur)} s on screen (at least 1 s)"})
    elif dur > RULES["max_us"]:
        out.append({"code": "long", "message": f"{_tenths(dur)} s on screen (at most 7 s)"})
    n = graphemes.count(text)
    if dur > 0 and n * US > RULES["max_cps"] * dur:
        cps = (2 * n * US + dur) // (2 * dur)
        out.append({"code": "cps", "message": f"{cps} characters per second (at most {RULES['max_cps']})"})
    if any(_is_regional_script(ord(ch)) for ch in text) and not fonts.regional(language):
        out.append({"code": "regional", "message": fonts.REGIONAL_WARNING})
    missing = fonts.uncovered(text, style.get("font", "Inter"))
    if missing:
        out.append({"code": "boxes", "message": "shown as boxes or as a system font: " + " ".join(missing[:12])})
    return out


# ── ASS writer ─────────────────────────────────────────────────────────────

def _clean(text: str) -> str:
    """The timeline text rule: control and format characters removed (bidi
    overrides included), line breaks kept."""
    return "".join(ch for ch in text.replace("\r\n", "\n")
                   if ch == "\n" or unicodedata.category(ch)[0] != "C").strip()


def _escape(s: str) -> str:
    s = s.replace("\\", "\\" + WORD_JOINER)          # no escape sequence can form
    s = s.replace("{", "\\{").replace("}", "\\}")     # literal braces
    return s.replace("\n", "\\N")


def _colour(hex_rgb: str, alpha: int = 0) -> str:
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ts(us: int) -> str:
    cs = (us + 5_000) // 10_000
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def dialogue_text(text: str, family: str) -> str:
    """One cue's sanitised dialogue text with the writer's fallback runs."""
    out = []
    for run, font in fonts.runs(_clean(text), family):
        esc = _escape(run)
        if font == fonts.FALLBACK and family != fonts.FALLBACK:
            out.append("{\\fn" + fonts.FALLBACK + "}" + esc + "{\\fn}")
        else:
            out.append(esc)
    return "".join(out)


def style_line(style: dict, width: int) -> str:
    box = bool(style.get("box"))
    alpha = round((1 - float(style.get("box_opacity", 0.6))) * 255)
    outline_colour = _colour(style["box_color"], alpha) if box else _colour(style["outline"])
    back = _colour(style["box_color"], alpha)
    outline = max(int(style["outline_px"]), 2) if box else int(style["outline_px"])
    side = round(width * SIDE_MARGIN)
    fields = ["Default", style["font"], str(int(style["size"])), _colour(style["color"]), _colour(style["color"]),
              outline_colour, back, "-1" if style.get("bold") else "0", "0", "0", "0", "100", "100", "0", "0",
              "3" if box else "1", str(outline), "0", str(ALIGN[style["position"]]), str(side), str(side),
              str(int(style["margin_v"])), "1"]
    return "Style: " + ",".join(fields)


def write_ass(track: dict, width: int, height: int) -> str:
    """The ASS file for one validated caption track at the output size."""
    style = track["style"]
    lines = ["[Script Info]", "; Written by AI Kinz Studio", "ScriptType: v4.00+",
             f"PlayResX: {int(width)}", f"PlayResY: {int(height)}", "WrapStyle: 2",
             "ScaledBorderAndShadow: yes", "YCbCr Matrix: None", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
             "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
             "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             style_line(style, width), "",
             "[Events]",
             "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for c in track["cues"]:
        lines.append(f"Dialogue: 0,{_ts(c['start_us'])},{_ts(c['end_us'])},Default,,0,0,0,,"
                     + dialogue_text(c["text"], style["font"]))
    return "\n".join(lines) + "\n"
