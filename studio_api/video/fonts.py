"""
Bundled caption fonts (PHASE3_M6_PLAN.md §4).

  assets/fonts/            the only fonts captions use: served to the browser
                           and given to libass as `fontsdir` (M7)
  assets/fonts/fonts.json  the manifest: one entry per file with family,
                           weight, version, source, size, SHA-256, coverage

At startup `status()` checks that every manifest file exists with its
SHA-256 and that timeline.FONTS equals the manifest's families. If not,
captions report Unavailable (editing and export still work).

Coverage comes from a small pure reader of the font's `cmap` table (formats 4
and 12). Per character the fallback order is: the style's font, then Noto Sans
SC, then "not covered" (a warning). The ASS writer and the browser use the
same chain. Nothing here downloads or loads a system font.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import struct
import threading
from pathlib import Path

from . import graphemes

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
MANIFEST = FONT_DIR / "fonts.json"
FALLBACK = "Noto Sans SC"
# Regional-forms warning (C9): only the Simplified Chinese font is bundled.
REGIONAL_LANGS = ("ja", "ko", "zh-TW", "zh-HK", "zh-MO", "zh-Hant", "yue")
REGIONAL_WARNING = "Regional glyph forms: only the Simplified Chinese font is bundled"
MIME = {".ttf": "font/ttf", ".otf": "font/otf"}

# Characters every font is treated as covering (they draw nothing).
_NEUTRAL = {0x0A, 0x0D, 0x20, 0x200B, 0x200C, 0x200D, 0x2060, 0xFE0E, 0xFE0F}


class FontError(ValueError):
    pass


# ── sfnt reading (pure) ────────────────────────────────────────────────────

def _tables(data: bytes) -> dict:
    if len(data) < 12 or data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise FontError("not a TrueType/OpenType font")
    n = struct.unpack(">H", data[4:6])[0]
    out = {}
    for i in range(n):
        tag, _sum, off, length = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
        if off + length > len(data):
            raise FontError(f"table {tag!r} runs past the end of the file")
        out[tag.decode("latin-1")] = data[off: off + length]
    return out


def _cmap_ranges(cmap: bytes) -> list:
    """Covered code points as sorted, merged [lo, hi] ranges (glyph 0 excluded)."""
    n = struct.unpack(">H", cmap[2:4])[0]
    points, ranges = set(), []
    for i in range(n):
        pid, eid, off = struct.unpack(">HHI", cmap[4 + 8 * i: 12 + 8 * i])
        if not (pid == 0 or (pid == 3 and eid in (1, 10))):
            continue                                   # Unicode subtables only
        fmt = struct.unpack(">H", cmap[off: off + 2])[0]
        if fmt == 4:
            seg2 = struct.unpack(">H", cmap[off + 6: off + 8])[0]
            seg = seg2 // 2
            ends = struct.unpack(f">{seg}H", cmap[off + 14: off + 14 + seg2])
            p = off + 16 + seg2
            starts = struct.unpack(f">{seg}H", cmap[p: p + seg2])
            deltas = struct.unpack(f">{seg}h", cmap[p + seg2: p + 2 * seg2])
            ro_pos = p + 2 * seg2
            ros = struct.unpack(f">{seg}H", cmap[ro_pos: ro_pos + seg2])
            for k in range(seg):
                s, e, d, ro = starts[k], ends[k], deltas[k], ros[k]
                if s == 0xFFFF:
                    continue
                for c in range(s, e + 1):
                    if ro == 0:
                        g = (c + d) & 0xFFFF
                    else:
                        gp = ro_pos + 2 * k + ro + 2 * (c - s)
                        g = struct.unpack(">H", cmap[gp: gp + 2])[0]
                        if g:
                            g = (g + d) & 0xFFFF
                    if g:
                        points.add(c)
        elif fmt == 12:
            ngroups = struct.unpack(">I", cmap[off + 12: off + 16])[0]
            for k in range(ngroups):
                s, e, g0 = struct.unpack(">III", cmap[off + 16 + 12 * k: off + 28 + 12 * k])
                if g0 == 0:
                    s += 1                             # code point s maps to .notdef
                if s <= e:
                    ranges.append([s, e])
    for c in sorted(points):
        ranges.append([c, c])
    ranges.sort()
    merged = []
    for lo, hi in ranges:
        if merged and lo <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged


def _names(name: bytes) -> dict:
    count, string_off = struct.unpack(">HH", name[2:6])
    best: dict = {}
    for i in range(count):
        pid, eid, lang, nid, length, off = struct.unpack(">HHHHHH", name[6 + 12 * i: 18 + 12 * i])
        raw = name[string_off + off: string_off + off + length]
        if pid == 3 and eid == 1 and lang == 0x409:
            rank, text = 0, raw.decode("utf-16-be", "replace")
        elif pid == 1 and eid == 0:
            rank, text = 1, raw.decode("mac_roman", "replace")
        else:
            continue
        if nid not in best or rank < best[nid][0]:
            best[nid] = (rank, text)
    return {k: v[1] for k, v in best.items()}


def read_font(data: bytes) -> dict:
    """Family, weight, version, copyright, metrics and coverage of one font file."""
    t = _tables(data)
    for need in ("cmap", "name", "head", "OS/2", "hhea"):
        if need not in t:
            raise FontError(f"the font has no {need} table")
    names = _names(t["name"])
    os2, head, hhea = t["OS/2"], t["head"], t["hhea"]
    upm = struct.unpack(">H", head[18:20])[0]
    weight = struct.unpack(">H", os2[4:6])[0]
    win_asc, win_desc = struct.unpack(">HH", os2[74:78])
    cap = struct.unpack(">h", os2[88:90])[0] if struct.unpack(">H", os2[0:2])[0] >= 2 else 0
    asc, desc = struct.unpack(">hh", hhea[4:8])
    return {"family": names.get(16) or names.get(1, ""), "subfamily": names.get(17) or names.get(2, ""),
            "version": names.get(5, ""), "copyright": names.get(0, ""), "weight": weight,
            "units_per_em": upm, "cap_height": cap, "win_ascent": win_asc, "win_descent": win_desc,
            "hhea_ascender": asc, "hhea_descender": desc, "ranges": _cmap_ranges(t["cmap"])}


def covers(ranges: list, cp: int) -> bool:
    i = bisect.bisect_right(ranges, [cp, 0x7FFFFFFF]) - 1
    return i >= 0 and ranges[i][0] <= cp <= ranges[i][1]


# ── the manifest and its check ─────────────────────────────────────────────

_lock = threading.Lock()
_state: dict | None = None


def _load() -> dict:
    """Check the manifest once; keep each family's coverage (from its regular
    file) for the warnings, the writer and the browser."""
    from .timeline import FONTS
    st = {"available": False, "reason": None, "manifest": None, "coverage": {}}
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        families = []
        for f in manifest["files"]:
            name = f["file"]
            if Path(name).name != name or Path(name).suffix not in MIME:
                raise FontError(f"bad file name in the manifest: {name!r}")
            path = FONT_DIR / name
            if not path.is_file():
                raise FontError(f"{name} is missing")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != f["sha256"] or len(data) != f["size"]:
                raise FontError(f"{name} does not match its SHA-256 in fonts.json")
            if f["family"] not in families:
                families.append(f["family"])
            if not f["bold"]:
                st["coverage"][f["family"]] = read_font(data)["ranges"]
        if tuple(families) != tuple(FONTS):
            raise FontError(f"the manifest's families {families} differ from the allowed fonts {list(FONTS)}")
        st["manifest"], st["available"] = manifest, True
    except (OSError, ValueError, KeyError, TypeError, struct.error) as exc:
        st["reason"] = f"Caption fonts are unavailable: {exc}"
        st["coverage"] = {}
    return st


def state(reload: bool = False) -> dict:
    global _state
    with _lock:
        if _state is None or reload:
            _state = _load()
        return _state


def status() -> dict:
    s = state()
    return {"available": s["available"], "reason": s["reason"]}


def public_manifest() -> dict:
    """What GET /api/v2/video/fonts returns: files (names only), families with
    their menu label, ASS→CSS size ratio and coverage ranges."""
    s = state()
    if not s["available"]:
        return {"available": False, "reason": s["reason"], "files": [], "families": []}
    m = s["manifest"]
    files = [{k: f[k] for k in ("file", "family", "weight", "bold", "version", "size", "sha256")}
             for f in m["files"]]
    fams = [{**fam, "ranges": s["coverage"].get(fam["family"], [])} for fam in m["families"]]
    return {"available": True, "reason": None, "fallback": FALLBACK, "files": files, "families": fams,
            "regional_langs": list(REGIONAL_LANGS), "regional_warning": REGIONAL_WARNING}


def font_file(name: str) -> Path | None:
    """A manifest file by name (never a path from the request), else None."""
    s = state()
    if not s["available"] or not isinstance(name, str):
        return None
    for f in s["manifest"]["files"]:
        if f["file"] == name:
            return FONT_DIR / name
    return None


# ── fallback runs and coverage warnings ────────────────────────────────────

def _cluster_font(cluster: str, family: str, cov: dict) -> str | None:
    pts = [ord(ch) for ch in cluster if ord(ch) not in _NEUTRAL]
    if not pts:
        return family
    for fam in (family, FALLBACK):
        r = cov.get(fam)
        if r is not None and all(covers(r, p) for p in pts):
            return fam
    return None


def runs(text: str, family: str) -> list:
    """[(text, font)] where font is `family`, FALLBACK, or None (not covered,
    drawn in `family`). Splits only between grapheme clusters."""
    cov = state()["coverage"]
    out: list = []
    for c in graphemes.clusters(text):
        f = _cluster_font(c, family, cov) if cov else family
        if out and out[-1][1] == f:
            out[-1] = (out[-1][0] + c, f)
        else:
            out.append((c, f))
    return out


def uncovered(text: str, family: str) -> list:
    """Clusters neither the style font nor the fallback can show (deduplicated)."""
    seen = []
    for t, f in runs(text, family):
        if f is None:
            for c in graphemes.clusters(t):
                if c not in seen:
                    seen.append(c)
    return seen


def regional(language: str) -> bool:
    """Languages whose characters need glyph forms the Simplified Chinese font
    does not have: Japanese, Korean, Traditional Chinese (any region), Cantonese."""
    lang = language.lower()
    if lang in (x.lower() for x in REGIONAL_LANGS):
        return True
    if lang.startswith("yue-"):
        return not lang.startswith("yue-hans")          # Cantonese is written in Traditional characters unless marked Hans
    return lang.startswith(("ja-", "ko-", "zh-hant-", "zh-tw-", "zh-hk-", "zh-mo-"))
