"""
Captions that work without transcription (PHASE3_M6_PLAN.md §3): reading-rule
warnings, the ASS writer and (M6 S4) cue generation from a stored transcript.
Pure functions; nothing here writes a file or imports an ASR package.

Reading rules (§3.1), counted in grapheme clusters (graphemes.py):
  ≤ max_chars_per_line per line, ≤ 2 lines, 1–7 s, ≤ 17 characters/second.
Typed and imported cues keep the validator's hard limits; a broken reading
rule is a warning, never a silent change (C7). The browser shows the same
warnings (captionRules.ts); tests/fixtures/captions/warnings.json keeps the
two equal.

ASS writer (§3.6): the file M7 gives to libass. User text can never form an
override tag: every backslash is followed by U+2060 WORD JOINER, braces become
libass's literal-brace escapes, and the only tags in a dialogue line are the
writer's own {\\fnNoto Sans SC}…{\\fn} fallback runs, made from the font cmap,
and, for a caption placed in the frame, one leading {\\an5\\pos(x,y)} made from
its validated position (its own pos, else its track's style.pos) in whole
pixels of the output size.
"""
from __future__ import annotations

import math
import unicodedata

from . import fonts, graphemes, loops
from .timebase import frame_of, item_length_us, time_of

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


def position_tag(pos, width: int, height: int) -> str:
    """The override for a caption moved in the frame (owner request before S5): its text block centred
    (\\an5) on the stored point, the frame fractions turned into whole pixels of the output size, so the
    place is the same at every resolution. "" for a caption without a position: the style places it, as
    before. A track's Caption position may give another anchor (owner amendment A3): \\an1 … \\an9, the
    block's corner, edge or centre on the point. Only numbers from the validated document go into the tag."""
    if not pos:
        return ""
    x = round(min(max(float(pos["x"]), 0.0), 1.0) * int(width))
    y = round(min(max(float(pos["y"]), 0.0), 1.0) * int(height))
    an = int(pos.get("anchor") or 5)
    if not 1 <= an <= 9:
        an = 5
    return "{\\an" + str(an) + "\\pos(" + str(x) + "," + str(y) + ")}"


def write_ass(track: dict, width: int, height: int, ts=None) -> str:
    """The ASS file for one validated caption track at the output size. `ts` (M7): another
    timestamp formatter (the renderer rounds down so a cue never starts after its frame);
    default: _ts, as before."""
    ts = ts or _ts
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
        lines.append(f"Dialogue: 0,{ts(c['start_us'])},{ts(c['end_us'])},Default,,0,0,0,,"
                     + position_tag(c.get("pos") or style.get("pos"), width, height) + dialogue_text(c["text"], style["font"]))
    return "\n".join(lines) + "\n"



# ── cues from a transcript (§3.2) ──────────────────────────────────────────
#
# Inputs: the stored transcript's words (source seconds), the sequence, the
# audio track whose clips use the transcribed file, the target caption track
# and the rules. Output: {cues, report}. Nothing is written: the browser
# applies the cues as one edit, followed by a pinned checkpoint (C8).
#
#  1. Clip-bounded mapping: for each clip of the file on the track, a word is
#     taken only if its midpoint is inside the clip's source range [in, out);
#     it is clamped to that range and mapped with start + (t − in) / speed. A
#     looped clip maps through every pass of its body, so each pass repeats
#     its words. Muted clips count (a caption shows what was said).
#  2. Grouping: a clip (or loop pass) boundary always ends a cue; inside one,
#     a cue closes before a word that would break the 2-line limit, pass
#     max_s, or follow a pause ≥ pause_s; after a sentence end — or the last
#     word of a Whisper segment, the only line boundary in unpunctuated
#     output such as Chinese — it closes once ≥ min_s; after a comma once it
#     is over 60 % full.
#  3. Timing: a cue that is too short or too fast is extended into the gap
#     after it — never past its clip's end, never into the next cue (minus 2
#     frames), never beyond max_s; then it may merge with a neighbour in the
#     same clip if the result fits every rule; what still breaks a rule is
#     kept and reported. Nothing said is cut; no cue leaves its clip.
#  4. Wrapping at the space nearest the middle that lets both lines fit,
#     preferring a break after punctuation; CJK breaks between clusters,
#     never before closing punctuation; never inside a word or a cluster.
#  5. Snapping to sequence frames (halves up), then clamped back inside the
#     clip.

SENTENCE_END = (".", "?", "!", "。", "？", "！")
COMMA_END = (",", "，", "、", ";", "；")
NO_BREAK_BEFORE = set(")]}»”’」』】》〉、。，．？！：；,.?!:;")
NO_BREAK_AFTER = set("([{«“‘「『【《〈")
CUE_RULES = {"max_chars_per_line": (int, 16, 80), "max_lines": (int, 1, 2), "min_s": ((int, float), 0.2, 10),
             "max_s": ((int, float), 1, 60), "max_cps": ((int, float), 5, 40), "pause_s": ((int, float), 0.1, 5)}
CJK_LANGS = ("zh", "ja", "ko")


class CueError(ValueError):
    pass


def cue_rules(raw, track: dict) -> dict:
    """The generator's rules, closed and range-checked; defaults from the
    track (max_chars_per_line, 16 offered for zh/ja/ko) and §3.2."""
    lang = (track.get("language") or "").split("-")[0].lower()
    out = {"max_chars_per_line": 16 if lang in CJK_LANGS else track["style"].get("max_chars_per_line", 42),
           "max_lines": 2, "min_s": 1.0, "max_s": 7.0, "max_cps": 17.0, "pause_s": 0.5}
    if raw is None:
        return out
    if not isinstance(raw, dict) or set(raw) - set(CUE_RULES):
        raise CueError("rules: unknown field")
    for k, v in raw.items():
        typ, lo, hi = CUE_RULES[k]
        if isinstance(v, bool) or not isinstance(v, typ) or not (lo <= v <= hi):
            raise CueError(f"rules.{k} must be a number from {lo} to {hi}")
        out[k] = v
    if out["min_s"] > out["max_s"]:
        raise CueError("rules.min_s must not exceed rules.max_s")
    return out


def _cjk(ch: str) -> bool:
    cp = ord(ch[0])
    return (0x3000 <= cp <= 0x9FFF or 0xAC00 <= cp <= 0xD7AF or 0xF900 <= cp <= 0xFAFF
            or 0xFF00 <= cp <= 0xFFEF or 0x20000 <= cp <= 0x2FA1F)


def join_words(words: list) -> str:
    """The cue text of consecutive words: Whisper words carry their own
    leading spaces, so they are concatenated; runs of spaces collapse."""
    return " ".join("".join(w["text"] for w in words).split())


def wrap_text(text: str, max_chars: int, max_lines: int = 2):
    """[line] or [line1, line2] fitting max_chars per line, or None."""
    if graphemes.count(text) <= max_chars:
        return [text]
    if max_lines < 2:
        return None
    best = None
    pos = 0
    cl = graphemes.clusters(text)
    for i in range(1, len(cl)):
        pos += len(cl[i - 1])
        prev, nxt = cl[i - 1], cl[i]
        if nxt == " ":
            l1, l2 = text[:pos].rstrip(), text[pos:].strip()
        elif prev != " " and (_cjk(prev) or _cjk(nxt)) and nxt not in NO_BREAK_BEFORE and prev not in NO_BREAK_AFTER:
            l1, l2 = text[:pos].rstrip(), text[pos:].lstrip()
        else:
            continue
        if not l1 or not l2:
            continue
        c1, c2 = graphemes.count(l1), graphemes.count(l2)
        if c1 > max_chars or c2 > max_chars:
            continue
        score = abs(c1 - c2) - (3 if l1[-1] in SENTENCE_END + COMMA_END else 0)
        if best is None or (score, pos) < best[0]:
            best = ((score, pos), [l1, l2])
    return best[1] if best else None


def _us(t_s: float) -> int:
    return int(t_s * 1_000_000 + 0.5) if t_s >= 0 else -int(-t_s * 1_000_000 + 0.5)


def map_words(doc: dict, track: dict, media_id: str, words: list, rng=None) -> list:
    """Clip-bounded mapping (§3.2 step 1). Returns units: one per clip (or
    loop pass) of the file, in timeline order: {start, end (timeline µs),
    words: [{t0, t1 (timeline µs), s0, s1 (source µs), text}]}."""
    rate = doc["settings"]["sample_rate"]
    src = [(_us(w["start"]), _us(w["end"]), w["word"], bool(w.get("seg_end"))) for w in words]
    units = []
    for it in sorted((i for i in track.get("items", []) if i["media_id"] == media_id), key=lambda i: i["start_us"]):
        if loops.is_looped(it):
            passes = [(seg["start_us"], seg["end_us"], seg["src_us"], seg["src_us"] + (seg["end_us"] - seg["start_us"]))
                      for seg in loops.segments(it, it["start_us"], loops.item_end_us(it), rate)]
            mapper = [(ts, te, si, so, lambda t, ts=ts, si=si: ts + (t - si)) for ts, te, si, so in passes]
        else:
            i0, o0, sp, st = it["in_us"], it["out_us"], it["speed"], it["start_us"]
            te = st + item_length_us(i0, o0, sp)
            mapper = [(st, te, i0, o0, lambda t, st=st, i0=i0, sp=sp: st + int(round((t - i0) / sp)))]
        for ts, te, si, so, f in mapper:
            ua, ub = ts, te
            if rng:
                ua, ub = max(ua, rng[0]), min(ub, rng[1])
                if ua >= ub:
                    continue
            ws = []
            for a, b, text, seg_end in src:
                if not (si * 2 <= a + b < so * 2):              # midpoint inside [in, out)
                    continue
                ca, cb = max(a, si), min(b, so)
                t0, t1 = max(f(ca), ts), min(f(cb), te)
                if rng and not (ua * 2 <= t0 + t1 < ub * 2):
                    continue
                t0, t1 = max(t0, ua), min(t1, ub)
                if t1 <= t0:
                    t1 = min(ub, t0 + 1)
                    if t1 <= t0:
                        continue
                ws.append({"t0": t0, "t1": t1, "s0": a, "s1": b, "text": text, "seg_end": seg_end})
            if ws:
                units.append({"start": ua, "end": ub, "words": ws})
    units.sort(key=lambda u: u["start"])
    return units


def _group(unit: dict, r: dict) -> list:
    max_us, min_us, pause_us = _us(r["max_s"]), _us(r["min_s"]), _us(r["pause_s"])
    full = r["max_chars_per_line"] * r["max_lines"]
    cues, cur = [], []

    def close():
        if cur:
            cues.append(list(cur))
            cur.clear()
    for w in unit["words"]:
        if cur:
            gap = w["t0"] - cur[-1]["t1"]
            if (gap >= pause_us or w["t1"] - cur[0]["t0"] > max_us
                    or wrap_text(join_words(cur + [w]), r["max_chars_per_line"], r["max_lines"]) is None):
                close()
        cur.append(w)
        text = join_words(cur)
        dur = cur[-1]["t1"] - cur[0]["t0"]
        if (text.endswith(SENTENCE_END) or w["seg_end"]) and dur >= min_us:
            close()
        elif text.endswith(COMMA_END) and (graphemes.count(text) > 0.6 * full
                                            or (len(text) > 1 and _cjk(text[-2]) and dur >= min_us)):
            # In Chinese, Japanese and Korean a comma usually ends a spoken line (Whisper joins two
            # subtitle lines with one): close there once the cue is long enough (owner sync report).
            close()
    close()
    return [{"words": ws, "start": ws[0]["t0"], "end": max(x["t1"] for x in ws)} for ws in cues]


def _ceil_frame(t: int, fps) -> int:
    f = frame_of(t, *fps)
    if time_of(f, *fps) < t:
        f += 1
    return time_of(f, *fps)


def _need_end(c: dict, r: dict, fps=None) -> int:
    """The end a cue needs to last ≥ min_s and read at ≤ max_cps — on the
    frame grid (rounded up), so the final snap cannot undo it."""
    n = graphemes.count(join_words(c["words"]))
    need = c["start"] + max(_us(r["min_s"]), math.ceil(n * 1_000_000 / r["max_cps"]))
    return _ceil_frame(need, fps) if fps else need


def _fits(c: dict, r: dict) -> bool:
    text = join_words(c["words"])
    dur = c["end"] - c["start"]
    n = graphemes.count(text)
    return (wrap_text(text, r["max_chars_per_line"], r["max_lines"]) is not None
            and _us(r["min_s"]) <= dur <= _us(r["max_s"]) and n * 1_000_000 <= r["max_cps"] * dur)


def _fix_timing(cues: list, unit: dict, r: dict, frame_us: int, fps=None) -> list:
    max_us = _us(r["max_s"])

    def extend(i):
        c = cues[i]
        nxt = cues[i + 1]["start"] - 2 * frame_us if i + 1 < len(cues) else unit["end"]
        limit = min(unit["end"], nxt, c["start"] + max_us)
        need = _need_end(c, r, fps)
        if c["end"] < need:
            c["end"] = max(c["end"], min(need, limit))
    for i in range(len(cues)):
        extend(i)
    i = 0
    while i < len(cues):
        if _fits(cues[i], r):
            i += 1
            continue
        merged = False
        for j in (i + 1, i - 1):
            if 0 <= j < len(cues):
                a, b = (cues[i], cues[j]) if j > i else (cues[j], cues[i])
                m = {"words": a["words"] + b["words"], "start": a["start"], "end": max(a["end"], b["end"])}
                k = min(i, j)
                trial = cues[:k] + [m] + cues[k + 2:]
                nxt = trial[k + 1]["start"] - 2 * frame_us if k + 1 < len(trial) else unit["end"]
                need = _need_end(m, r, fps)
                if m["end"] < need:
                    m["end"] = max(m["end"], min(need, unit["end"], nxt, m["start"] + max_us))
                if _fits(m, r):
                    cues[:] = trial
                    i = k
                    merged = True
                    break
        if not merged:
            i += 1
    return cues


def _frame_bounds(a: int, b: int, fps) -> tuple:
    num, den = fps
    f = frame_of(a, num, den)
    if time_of(f, num, den) < a:
        f += 1
    g = frame_of(b, num, den)
    if time_of(g, num, den) > b:
        g -= 1
    return f, g


def _clock(us: int) -> str:
    s = us // 1_000_000
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def cues_from_transcript(doc: dict, audio_track_id: str, caption_track_id: str, media_id: str,
                         transcript: dict, rules=None, rng=None) -> dict:
    """{cues: [{start_us, end_us, text}], report: [...], stats: {...}} (§3.2)."""
    atrack = next((t for t in doc["tracks"] if t["id"] == audio_track_id), None)
    ctrack = next((t for t in doc["tracks"] if t["id"] == caption_track_id), None)
    if not atrack or atrack["kind"] != "audio":
        raise CueError("audio_track_id must name an audio track")
    if not ctrack or ctrack["kind"] != "caption":
        raise CueError("caption_track_id must name a caption track")
    r = cue_rules(rules, ctrack)
    fps = (doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"])
    frame_us = time_of(1, *fps)
    words = [{**w, "seg_end": i == len(s["words"]) - 1}
             for s in transcript.get("segments", []) for i, w in enumerate(s.get("words", []))]
    units = map_words(doc, atrack, media_id, words, rng)
    uncertain = []
    for b in transcript.get("blocks", []):
        if b.get("cut_after") is not None and not b.get("reliable", True):
            pts = [_us(b["cut_after"])] + [_us(u["start"]) for u in b.get("uncertain_words", [])]
            uncertain.append((min(pts) - 1_000_000, max(pts) + 1_000_000, b["cut_after"]))
    out, report = [], []
    for unit in units:
        f_lo, f_hi = _frame_bounds(unit["start"], unit["end"], fps)
        lo, hi = time_of(f_lo, *fps), time_of(f_hi, *fps)
        grouped = _group(unit, r)
        for c in grouped:                                  # starts on the frame grid first
            c["start"] = max(lo, time_of(frame_of(c["start"], *fps), *fps))
        cues = _fix_timing(grouped, unit, r, frame_us, fps)
        snapped = []
        for c in cues:
            s = max(lo, time_of(frame_of(c["start"], *fps), *fps))
            e = min(hi, time_of(frame_of(c["end"], *fps), *fps))
            if snapped and s < snapped[-1]["end_us"]:
                s = snapped[-1]["end_us"]
            if e - s < 200_000:                                    # the validator's minimum
                f = frame_of(s + 200_000, *fps)
                if time_of(f, *fps) < s + 200_000:
                    f += 1
                e = min(hi, time_of(f, *fps))
            if e - s < 200_000:
                if snapped and snapped[-1]["unit"] is unit:
                    prev = snapped[-1]
                    prev["words"] += c["words"]
                    prev["end_us"] = max(prev["end_us"], min(hi, e))
                    continue
                report.append({"cue": None, "code": "dropped",
                               "message": f"words at {_clock(c['start'])} were not captioned: their clip is shorter than 0.2 s"})
                continue
            snapped.append({"start_us": s, "end_us": e, "words": c["words"], "unit": unit})
        out.extend(snapped)
    final = []
    for n, c in enumerate(out, 1):
        text = join_words(c["words"])
        lines = wrap_text(text, r["max_chars_per_line"], r["max_lines"])
        dur = c["end_us"] - c["start_us"]
        nchar = graphemes.count(text)
        if lines is None:
            report.append({"cue": n, "code": "chars",
                           "message": f"cue {n}: does not fit {r['max_lines']} lines of {r['max_chars_per_line']} characters"})
            lines = [text]
        if dur < _us(r["min_s"]):
            report.append({"cue": n, "code": "short", "message": f"cue {n}: {_tenths(dur)} s on screen"})
        if dur > _us(r["max_s"]):
            report.append({"cue": n, "code": "long", "message": f"cue {n}: {_tenths(dur)} s on screen"})
        if nchar * 1_000_000 > r["max_cps"] * dur:
            cps = (2 * nchar * 1_000_000 + dur) // (2 * dur)
            report.append({"cue": n, "code": "cps", "message": f"cue {n}: {cps} cps"})
        s0, s1 = min(w["s0"] for w in c["words"]), max(w["s1"] for w in c["words"])
        for a, b, at in uncertain:
            if s0 < b and a < s1:
                report.append({"cue": n, "code": "uncertain_join",
                               "message": f"cue {n}: uncertain join near {_clock(_us(at))} in the transcript; listen and check"})
                break
        final.append({"start_us": c["start_us"], "end_us": c["end_us"], "text": "\n".join(lines)})
    return {"cues": final, "report": report, "rules": r,
            "stats": {"words": len(words), "words_used": sum(len(u["words"]) for u in units),
                      "clips": len(units), "cues": len(final)}}
