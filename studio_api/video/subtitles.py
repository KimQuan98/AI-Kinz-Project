"""
SRT/VTT import and export (PHASE3_M6_PLAN.md §3.4, §3.5). Pure functions.

parse(data, fps) → {"format", "cues", "report"} or raises SubtitleError(line, reason).

  * UTF-8 with an optional BOM; CRLF, LF (and lone CR) line ends; NUL bytes
    refused; at most 2,000 characters per line.
  * A line-by-line state machine. Timestamps are matched with fixed-shape
    patterns (no nested or overlapping repeats), so no input can make the
    matcher backtrack; every pattern runs on one line of ≤ 2,000 characters.
  * SRT: optional numeric index; `HH:MM:SS,mmm --> HH:MM:SS,mmm` (`.` accepted
    and reported); text up to a blank line.
  * VTT: `WEBVTT` header required; NOTE, STYLE and REGION blocks skipped;
    optional identifiers; `mm:ss.ttt` or `hh:mm:ss.ttt`; cue settings ignored
    and reported.
  * Markup (tags, inline timestamps, SRT `{\\anN}` codes) is removed and
    reported; &amp; &lt; &gt; &nbsp; are decoded; the timeline text rule is
    applied (control and format characters, bidi overrides included, removed).
  * Fixes, each reported: < 0.2 s extended if there is room, else dropped;
    > 3 lines joined; overlaps trimmed (dropped if < 0.2 s remain); times
    moved to the sequence's frame grid.
  * Refused, with the line: > 10,000 cues, hours > 99, an end after 4 h,
    end ≤ start, text over 500 characters, an ASS file.

A structural error refuses the whole file; nothing is ever partly applied.
"""
from __future__ import annotations

import re
import unicodedata

from .timebase import frame_of, time_of
from .timeline import LIMITS

MAX_LINE = 2000
MAX_CUES = LIMITS["cues"]
MIN_US = LIMITS["cue_min_us"]
MAX_END_US = LIMITS["duration_us"]
MAX_TEXT = LIMITS["cue_text"]

# Fixed-shape timestamp patterns, matched with fullmatch on one line.
_SRT_TS = r"(\d+):(\d\d):(\d\d)([,.])(\d\d\d)"
_SRT_TIMING = re.compile(_SRT_TS + r"[ \t]+-->[ \t]+" + _SRT_TS + r"(?:[ \t]+(.*))?")
_VTT_TS = r"(?:(\d+):)?(\d\d):(\d\d)\.(\d\d\d)"
_VTT_TIMING = re.compile(_VTT_TS + r"[ \t]+-->[ \t]+" + _VTT_TS + r"(?:[ \t]+(.*))?")
_INDEX = re.compile(r"\d{1,9}")
_TAG = re.compile(r"<[^<>\n]*>")
_ASS_CODE = re.compile(r"\{\\[^{}\n]*\}")
_ENTITIES = (("&lt;", "<"), ("&gt;", ">"), ("&nbsp;", " "), ("&amp;", "&"))


class SubtitleError(ValueError):
    def __init__(self, line: int | None, reason: str):
        super().__init__(f"line {line}: {reason}" if line else reason)
        self.line, self.reason = line, reason


class _Report:
    def __init__(self):
        self.items: list = []
        self._seen: dict = {}

    def add(self, code: str, message: str, line: int | None = None, once: bool = False):
        if once and code in self._seen:
            self._seen[code]["count"] += 1
            return
        item = {"code": code, "message": message, "line": line, "count": 1}
        self._seen.setdefault(code, item)
        self.items.append(item)


def _lines(data: bytes) -> list[str]:
    if b"\x00" in data:
        raise SubtitleError(data[: data.index(b"\x00")].count(b"\n") + 1, "the file contains NUL bytes")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SubtitleError(data[: exc.start].count(b"\n") + 1, "the file is not valid UTF-8") from None
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for i, ln in enumerate(lines, 1):
        if len(ln) > MAX_LINE:
            raise SubtitleError(i, f"a line is longer than {MAX_LINE} characters")
    return lines


def _us(h, m, s, ms, line) -> int:
    h = int(h or 0)
    m, s, ms = int(m), int(s), int(ms)
    if h > 99:
        raise SubtitleError(line, "hours over 99")
    if m > 59 or s > 59:
        raise SubtitleError(line, "minutes and seconds must be below 60")
    return ((h * 60 + m) * 60 + s) * 1_000_000 + ms * 1000


def _clean_text(lines: list[str], line_no: int, report: _Report) -> str:
    text = "\n".join(lines)
    stripped = _ASS_CODE.sub("", text)
    if stripped != text:
        report.add("ass_codes", "SRT position codes such as {\\an8} were removed.", line_no, once=True)
    no_tags = _TAG.sub("", stripped)
    if no_tags != stripped:
        report.add("markup", "Formatting tags (<i>, <b>, <font>, voices, inline times…) were removed; "
                             "the plain text was kept.", line_no, once=True)
    for ent, ch in _ENTITIES:
        no_tags = no_tags.replace(ent, ch)
    clean = "".join(ch for ch in no_tags if ch == "\n" or unicodedata.category(ch)[0] != "C")
    if clean != no_tags:
        report.add("control_chars", "Control and direction-override characters were removed.", line_no, once=True)
    out = [ln.strip() for ln in clean.split("\n")]
    out = [ln for ln in out if ln]
    if len(out) > 3:
        out = out[:2] + [" ".join(out[2:])]
        report.add("joined_lines", "Cues with more than 3 lines had their extra lines joined.", line_no, once=True)
    return "\n".join(out)


def _blocks(lines: list[str], start: int):
    """(first line number, [lines]) for each run of non-blank lines."""
    block, first = [], 0
    for i in range(start, len(lines)):
        if lines[i].strip() == "":
            if block:
                yield first, block
                block = []
        else:
            if not block:
                first = i + 1
            block.append(lines[i])
    if block:
        yield first, block


def _detect(lines: list[str]) -> str:
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s == "WEBVTT" or s.startswith(("WEBVTT ", "WEBVTT\t")):
            return "vtt"
        if s.lower() == "[script info]" or s.lower().startswith("[v4"):
            raise SubtitleError(None, "this is an ASS/SSA file; ASS import is not implemented (use SRT or VTT)")
        return "srt"
    raise SubtitleError(None, "the file has no captions")


def _parse_srt(lines, report):
    raw = []
    for first, block in _blocks(lines, 0):
        k = 0
        if _INDEX.fullmatch(block[0].strip()) and len(block) > 1:
            k = 1
        m = _SRT_TIMING.fullmatch(block[k].strip())
        if not m:
            if "-->" in block[k]:
                raise SubtitleError(first + k, "the timing line is not HH:MM:SS,mmm --> HH:MM:SS,mmm")
            raise SubtitleError(first + k, "expected a cue number or a timing line")
        g = m.groups()
        if "." in (g[3], g[8]):
            report.add("srt_dot", "Some SRT times use '.' before the milliseconds; they were read as ','.",
                       first + k, once=True)
        if g[10]:
            report.add("srt_coords", "Position coordinates after SRT times were ignored.", first + k, once=True)
        s = _us(g[0], g[1], g[2], g[4], first + k)
        e = _us(g[5], g[6], g[7], g[9], first + k)
        raw.append((first + k, s, e, block[k + 1:]))
    return raw


def _parse_vtt(lines, report):
    raw = []
    blocks = list(_blocks(lines, 0))
    for n, (first, block) in enumerate(blocks):
        if n == 0:
            continue                                  # the WEBVTT header block
        head = block[0].strip()
        word = head.split(None, 1)[0] if head else ""
        if word in ("NOTE", "STYLE", "REGION") and "-->" not in head:
            report.add("vtt_blocks", "NOTE, STYLE and REGION blocks were skipped.", first, once=True)
            continue
        k = 0 if "-->" in block[0] else 1
        if k >= len(block):
            raise SubtitleError(first, "a cue identifier has no timing line after it")
        m = _VTT_TIMING.fullmatch(block[k].strip())
        if not m:
            raise SubtitleError(first + k, "the timing line is not [hh:]mm:ss.ttt --> [hh:]mm:ss.ttt")
        g = m.groups()
        if g[8]:
            report.add("vtt_settings", "Cue settings (position, alignment, size…) were ignored.", first + k, once=True)
        s = _us(g[0], g[1], g[2], g[3], first + k)
        e = _us(g[4], g[5], g[6], g[7], first + k)
        raw.append((first + k, s, e, block[k + 1:]))
    return raw


def parse(data: bytes, fps: tuple[int, int] | None = None) -> dict:
    lines = _lines(data)
    fmt = _detect(lines)
    report = _Report()
    raw = _parse_vtt(lines, report) if fmt == "vtt" else _parse_srt(lines, report)
    if len(raw) > MAX_CUES:
        raise SubtitleError(None, f"more than {MAX_CUES:,} captions")
    cues = []
    for line, s, e, text_lines in raw:
        if e <= s:
            raise SubtitleError(line, "the end time is not after the start time")
        if e > MAX_END_US:
            raise SubtitleError(line, "a caption ends after 4 hours")
        text = _clean_text(text_lines, line, report)
        if len(text) > MAX_TEXT:
            raise SubtitleError(line, f"the caption text is longer than {MAX_TEXT} characters")
        if not text:
            report.add("empty", "Captions with no text were dropped.", line, once=True)
            continue
        cues.append({"line": line, "start_us": s, "end_us": e, "text": text})
    if any(b["start_us"] < a["start_us"] for a, b in zip(cues, cues[1:])):
        report.add("reordered", "Captions were sorted by start time.", None)
    cues.sort(key=lambda c: (c["start_us"], c["end_us"], c["line"]))
    if fps:
        moved = False
        for c in cues:
            s = time_of(frame_of(c["start_us"], *fps), *fps)
            e = time_of(frame_of(c["end_us"], *fps), *fps)
            moved = moved or (s, e) != (c["start_us"], c["end_us"])
            c["start_us"], c["end_us"] = s, max(e, s)
        if moved:
            report.add("frames", "Times were moved to the sequence's frame grid (at most half a frame).", None)
    out = []
    for i, c in enumerate(cues):
        nxt = cues[i + 1]["start_us"] if i + 1 < len(cues) else MAX_END_US
        if c["end_us"] > nxt:
            c["end_us"] = nxt
            report.add("overlap_trimmed", "Overlapping captions: the earlier one now ends where the next starts.",
                       c["line"], once=True)
        if c["end_us"] - c["start_us"] < MIN_US:
            want = c["start_us"] + MIN_US
            if fps:                                   # the first frame start at least 0.2 s later
                f = frame_of(want, *fps)
                while time_of(f, *fps) - c["start_us"] < MIN_US:
                    f += 1
                want = time_of(f, *fps)
            if want <= nxt and want <= MAX_END_US:
                c["end_us"] = want
                report.add("short_extended", "Captions shorter than 0.2 s were lengthened to 0.2 s.",
                           c["line"], once=True)
            else:
                report.add("short_dropped", "Captions shorter than 0.2 s with no room to lengthen were dropped.",
                           c["line"], once=True)
                continue
        out.append(c)
    if not out:
        raise SubtitleError(None, "the file has no captions")
    for it in report.items:
        if it.get("count", 1) > 1:
            it["message"] += f" ({it['count']} places)"
    return {"format": fmt, "cues": [{"start_us": c["start_us"], "end_us": c["end_us"], "text": c["text"]}
                                    for c in out],
            "report": report.items}


# ── export ─────────────────────────────────────────────────────────────────

def _clock(us: int, sep: str) -> str:
    ms = (us + 500) // 1000
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def export_srt(cues: list) -> tuple[str, list]:
    """SRT text (CRLF) and warnings: SRT has no escaping, so a literal <…>
    is written unchanged and listed."""
    out, warnings = [], []
    for i, c in enumerate(cues, 1):
        if _TAG.search(c["text"]):
            warnings.append(i)
        out += [str(i), f"{_clock(c['start_us'], ',')} --> {_clock(c['end_us'], ',')}", *c["text"].split("\n"), ""]
    return "\r\n".join(out) + ("\r\n" if out else ""), warnings


def export_vtt(cues: list) -> str:
    out = ["WEBVTT", ""]
    for c in cues:
        text = c["text"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        out += [f"{_clock(c['start_us'], '.')} --> {_clock(c['end_us'], '.')}", *text.split("\n"), ""]
    return "\n".join(out) + "\n"
