"""
Write assets/fonts/fonts.json and assets/fonts/FONTS.md from the bundled font
files (PHASE3_M6_PLAN.md §4.1). Run after adding or changing a font:

    .venv/Scripts/python tools/build_font_manifest.py

For each file: family (from the font's name table), weight, version, source,
size, SHA-256 and a coverage summary from fonts.py's cmap reader. For each
family: the ASS→CSS size ratio, measured by rendering capital H with libass
(the bundled FFmpeg, test-only) and dividing by the font's own cap height,
which is what a browser draws for 1 CSS px.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from studio_api.video import fonts  # noqa: E402

SC_COMMIT = "523d033d6cb47f4a80c58a35753646f5c3608a78"
SOURCES = {
    "Inter-Regular.ttf": ("v4.1 (2024-11-16)", "https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip",
                          "extras/ttf/Inter-Regular.ttf"),
    "Inter-Bold.ttf": ("v4.1 (2024-11-16)", "https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip",
                       "extras/ttf/Inter-Bold.ttf"),
    "NotoSans-Regular.ttf": ("NotoSans-v2.015 (2024-11-20)",
                             "https://github.com/notofonts/latin-greek-cyrillic/releases/download/NotoSans-v2.015/"
                             "NotoSans-v2.015.zip", "NotoSans/unhinted/ttf/NotoSans-Regular.ttf"),
    "NotoSans-Bold.ttf": ("NotoSans-v2.015 (2024-11-20)",
                          "https://github.com/notofonts/latin-greek-cyrillic/releases/download/NotoSans-v2.015/"
                          "NotoSans-v2.015.zip", "NotoSans/unhinted/ttf/NotoSans-Bold.ttf"),
    "NotoSansSC-Regular.otf": (f"Sans2.004 (commit {SC_COMMIT[:12]})",
                               f"https://raw.githubusercontent.com/notofonts/noto-cjk/{SC_COMMIT}/Sans/SubsetOTF/SC/"
                               "NotoSansSC-Regular.otf", None),
    "NotoSansSC-Bold.otf": (f"Sans2.004 (commit {SC_COMMIT[:12]})",
                            f"https://raw.githubusercontent.com/notofonts/noto-cjk/{SC_COMMIT}/Sans/SubsetOTF/SC/"
                            "NotoSansSC-Bold.otf", None),
}
FAMILIES = [("Inter", "Inter", "OFL-Inter.txt"),
            ("Noto Sans", "Noto Sans", "OFL-NotoSans.txt"),
            ("Noto Sans SC", "Noto Sans SC (Simplified Chinese)", "OFL-NotoSansSC.txt")]
BLOCKS = [("Basic Latin", 0x20, 0x7E), ("Latin-1", 0xA0, 0xFF), ("Latin Extended-A", 0x100, 0x17F),
          ("Latin Extended-B", 0x180, 0x24F), ("Vietnamese (Latin Extended Additional)", 0x1E00, 0x1EFF),
          ("Greek", 0x370, 0x3FF), ("Cyrillic", 0x400, 0x4FF), ("Arabic", 0x600, 0x6FF),
          ("Devanagari", 0x900, 0x97F), ("CJK punctuation", 0x3000, 0x303F), ("Hiragana", 0x3040, 0x309F),
          ("Katakana", 0x30A0, 0x30FF), ("CJK Unified Ideographs", 0x4E00, 0x9FFF),
          ("Hangul Syllables", 0xAC00, 0xD7A3)]
MEASURE_SIZE = 200


def coverage_summary(ranges) -> dict:
    out = {}
    for name, lo, hi in BLOCKS:
        n = sum(1 for cp in range(lo, hi + 1) if fonts.covers(ranges, cp))
        out[name] = f"{n}/{hi - lo + 1}"
    return out


def libass_cap_px(family: str) -> int:
    import libass_render as L
    from studio_api.video import captions
    style = {"font": family, "size": MEASURE_SIZE, "color": "#FFFFFF", "outline": "#000000", "outline_px": 0,
             "bold": False, "box": False, "box_color": "#000000", "box_opacity": 0.6, "position": "middle",
             "margin_v": 0, "max_chars_per_line": 80}
    track = {"style": style, "cues": [{"id": "q_m", "start_us": 0, "end_us": 2_000_000, "text": "HHHHHH"}]}
    frame, log = L.render(captions.write_ass(track, 1920, 1080))
    picked = " ".join(L.fontselect(log))
    if family.replace(" ", "") not in picked.replace(" ", ""):
        raise SystemExit(f"libass did not use the bundled {family}: {picked}")
    top, bottom, _l, _r = L.ink_box(frame)
    return bottom - top + 1


def main() -> None:
    files, info = [], {}
    for name, (release, url, member) in SOURCES.items():
        data = (fonts.FONT_DIR / name).read_bytes()
        meta = fonts.read_font(data)
        info[name] = meta
        files.append({"file": name, "family": meta["family"], "weight": meta["weight"],
                      "bold": meta["weight"] >= 600, "version": meta["version"].split(";")[0],
                      "release": release, "source_url": url, "archive_member": member,
                      "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                      "copyright": meta["copyright"], "coverage": coverage_summary(meta["ranges"])})
    families = []
    for fam, label, licence in FAMILIES:
        reg = next(info[f["file"]] for f in files if f["family"] == fam and not f["bold"])
        cap_em = reg["cap_height"] / reg["units_per_em"]
        cap_px = libass_cap_px(fam)
        families.append({"family": fam, "menu_label": label, "licence_file": licence,
                         "cap_height_em": round(cap_em, 5),
                         "libass_cap_px_at_200": cap_px,
                         "ass_to_css": round(cap_px / (MEASURE_SIZE * cap_em), 4)})
    manifest = {"version": 1,
                "note": "Generated by tools/build_font_manifest.py. The same files are served to the browser "
                        "and given to libass as fontsdir. ass_to_css: CSS px per ASS font-size unit at the "
                        "same frame height, measured from libass cap height.",
                "families": families, "files": files}
    (fonts.FONT_DIR / "fonts.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                               encoding="utf-8")
    md = ["# Caption fonts", "",
          "These fonts are bundled with AI Kinz Studio for captions. They are used for the caption preview in "
          "the browser and, from M7, by libass when captions are burned in. No other font is downloaded or used "
          "on purpose.", "",
          "All three families are licensed under the **SIL Open Font License 1.1**; each licence is kept unchanged "
          "beside the files. The fonts are unmodified. Reserved Font Names in the licences are kept.", "",
          "| File | Family | Version | Release | Copyright | Licence | Size | SHA-256 |", "|---|---|---|---|---|---|---|---|"]
    for f in files:
        lic = next(x[2] for x in FAMILIES if x[0] == f["family"])
        md.append(f"| {f['file']} | {f['family']} | {f['version']} | {f['release']} | {f['copyright']} | "
                  f"[{lic}]({lic}) | {f['size']:,} | `{f['sha256']}` |")
    md += ["", "Sources:", ""]
    for f in files:
        md.append(f"- `{f['file']}`: {f['source_url']}" + (f" (`{f['archive_member']}`)" if f["archive_member"] else ""))
    md += ["", "**Noto Sans SC** is the Simplified Chinese region subset. Japanese, Traditional Chinese and Korean "
           "are not supported: characters this file contains are drawn with Simplified Chinese glyph shapes, and "
           "others (most Hangul) are not covered.", ""]
    (fonts.FONT_DIR / "FONTS.md").write_text("\n".join(md), encoding="utf-8")
    for fam in families:
        print(fam["family"], fam["libass_cap_px_at_200"], fam["ass_to_css"])


if __name__ == "__main__":
    main()
