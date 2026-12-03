"""M6 S2: grapheme counting, reading-rule warnings and the `regex` pin
(PHASE3_M6_PLAN.md §3.1, §9.4). The fixtures here are shared with vitest
(captionRules.test.ts), so Python and TypeScript count and warn identically.
Regenerate with UPDATE_FIXTURES=1."""
import json
import os
import re
from pathlib import Path

from studio_api.video import captions, fonts, graphemes

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "captions"
S = 1_000_000

STYLE = {"font": "Inter", "max_chars_per_line": 42}
FAMILY_EMOJI = "\U0001F468‍\U0001F469‍\U0001F467"

WARNING_CASES = [
    ("fine", "Hello there", 0, 2 * S, STYLE, "en"),
    ("exactly at every limit", "a" * 42 + "\n" + "b" * 42, 0, 5 * S, STYLE, "en"),
    ("three lines", "one\ntwo\nthree", 0, 3 * S, STYLE, "en"),
    ("line over 42", "x" * 43, 0, 4 * S, STYLE, "en"),
    ("second line over the limit", "short\n" + "y" * 50, 0, 6 * S, STYLE, "en"),
    ("custom limit 30", "z" * 31, 0, 3 * S, {"font": "Inter", "max_chars_per_line": 30}, "en"),
    ("CJK 17 clusters at 16", "中" * 17, 0, 3 * S, {"font": "Noto Sans SC", "max_chars_per_line": 16}, "zh"),
    ("CJK 16 clusters at 16", "中" * 16, 0, 3 * S, {"font": "Noto Sans SC", "max_chars_per_line": 16}, "zh"),
    ("42 ZWJ emoji are 42 characters", FAMILY_EMOJI * 42, 0, 6 * S, STYLE, "en"),
    ("43 ZWJ emoji", FAMILY_EMOJI * 43, 0, 6 * S, STYLE, "en"),
    ("combining marks count once", "é" * 42, 0, 6 * S, STYLE, "en"),
    ("too short", "Hi", 0, 500_000, STYLE, "en"),
    ("short rounding 0.25 s", "Hi", 0, 250_000, STYLE, "en"),
    ("exactly 1 s", "Hi", 0, S, STYLE, "en"),
    ("too long", "Hello", 0, 8 * S, STYLE, "en"),
    ("exactly 7 s", "Hello", 0, 7 * S, STYLE, "en"),
    ("too fast", "a" * 40, 0, 2 * S, STYLE, "en"),
    ("exactly 17 cps", "a" * 34, 0, 2 * S, STYLE, "en"),
    ("cps rounding half up", "a" * 35, 0, 2 * S, STYLE, "en"),
    ("line breaks are not counted for cps", "a" * 17 + "\n" + "b" * 17, 0, 2 * S, STYLE, "en"),
    ("Chinese in Inter falls back to Noto Sans SC", "你好 world", 0, 2 * S, STYLE, "en"),
    ("kana on an English track", "こんにちは", 0, 2 * S, STYLE, "en"),
    ("kana on a Japanese track", "こんにちは", 0, 2 * S, STYLE, "ja"),
    ("Hangul is shown as boxes", "안녕하세요", 0, 2 * S, STYLE, "en"),
    ("Hangul on a Korean track", "안녕하세요", 0, 2 * S, STYLE, "ko"),
    ("Arabic is shown as boxes", "مرحبا", 0, 2 * S, STYLE, "en"),
    # S2 UX review: Arabic and Hindi are offered as track languages, but no bundled font has Arabic and only
    # Poppins has (part of) Devanagari, so the per-character warning must still appear on those tracks.
    ("Arabic on an Arabic track is shown as boxes", "مرحبا", 0, 2 * S, STYLE, "ar"),
    ("Hindi on a Hindi track is shown as boxes", "नमस्ते", 0, 2 * S, STYLE, "hi"),
    ("Hindi in Poppins", "नमस्ते", 0, 2 * S, {"font": "Poppins", "max_chars_per_line": 42}, "hi"),
    ("Vietnamese is covered", "Tiếng Việt có dấu", 0, 2 * S, STYLE, "vi"),
    ("Cyrillic in Noto Sans", "Привет мир", 0, 2 * S, {"font": "Noto Sans", "max_chars_per_line": 42}, "ru"),
    ("everything at once", "x" * 50 + "\n2\n3\n안", 0, 300_000, STYLE, "en"),
    # S2 UX follow-up: language dropdown codes and the 12 fonts
    ("kana on a Traditional Chinese (Hong Kong) track", "こんにちは", 0, 2 * S, STYLE, "zh-Hant-HK"),
    ("kana on a Cantonese track", "こんにちは", 0, 2 * S, STYLE, "yue"),
    ("kana on a Simplified Chinese track", "こんにちは", 0, 2 * S, STYLE, "zh-Hans"),
    ("kana on a Cantonese track marked Simplified", "こんにちは", 0, 2 * S, STYLE, "yue-Hans"),
    ("upper-case JA is Japanese", "こんにちは", 0, 2 * S, STYLE, "JA"),
    ("Chinese in Roboto falls back to Noto Sans SC", "你好 world", 0, 2 * S, {"font": "Roboto", "max_chars_per_line": 42}, "en"),
    ("Vietnamese in Playfair Display", "Tiếng Việt có dấu", 0, 2 * S,
     {"font": "Playfair Display", "max_chars_per_line": 42}, "vi"),
    ("Cyrillic in Oswald", "Привет мир", 0, 2 * S, {"font": "Oswald", "max_chars_per_line": 42}, "ru"),
    ("Hangul in Merriweather is shown as boxes", "안녕", 0, 2 * S, {"font": "Merriweather", "max_chars_per_line": 42}, "en"),
]


def _case_coverage(texts):
    """The real font coverage, restricted to the code points the cases use
    (the TS side gets exactly what the API would tell it for these)."""
    st = fonts.state()
    pts = sorted({ord(ch) for t in texts for ch in t})
    out = {}
    for fam, ranges in st["coverage"].items():
        cov = [p for p in pts if fonts.covers(ranges, p)]
        out[fam] = [[p, p] for p in cov]
    return out


def _maybe_write(path: Path, data):
    if os.environ.get("UPDATE_FIXTURES") == "1":
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def test_grapheme_corpus():
    corpus = json.loads((FIX / "grapheme_corpus.json").read_text(encoding="utf-8"))["cases"]
    assert len(corpus) >= 15
    names = {c["name"] for c in corpus}
    for need in ("family ZWJ emoji", "two regional-indicator flags", "three combining marks",
                 "Hangul jamo sequences", "Devanagari conjunct", "CJK ideographs"):
        assert need in names
    bad = [(c["name"], graphemes.count(c["text"]), c["count"]) for c in corpus
           if graphemes.count(c["text"]) != c["count"]]
    assert not bad, bad


def test_split_points_never_inside_a_cluster():
    text = "a" + FAMILY_EMOJI + "é" + "\U0001F1EC\U0001F1E7"
    pts = graphemes.split_points(text)
    assert pts == [0, 1, 1 + len(FAMILY_EMOJI), 3 + len(FAMILY_EMOJI), 5 + len(FAMILY_EMOJI)]
    assert graphemes.line_counts("ab\n" + FAMILY_EMOJI) == [2, 1]


def test_reading_warnings_fixture():
    cases = [{"name": n, "text": t, "start_us": s, "end_us": e, "style": st, "language": lang,
              "warnings": captions.reading_warnings(t, s, e, st, lang)}
             for n, t, s, e, st, lang in WARNING_CASES]
    data = {"note": "Reading-rule and font warnings (M6 §3.1, §4.2). Python captions.reading_warnings and "
                    "TS captionWarnings must both give these. coverage: the real font cmaps restricted to the "
                    "code points used here.",
            "fallback": fonts.FALLBACK, "regional_langs": list(fonts.REGIONAL_LANGS),
            "regional_warning": fonts.REGIONAL_WARNING,
            "coverage": _case_coverage([c[1] for c in WARNING_CASES]), "cases": cases}
    stored = _maybe_write(FIX / "warnings.json", data)
    assert stored == json.loads(json.dumps(data, ensure_ascii=False))


def test_reading_warnings_examples():
    w = {c[0]: [x["code"] for x in captions.reading_warnings(*c[1:])] for c in WARNING_CASES}
    assert w["fine"] == [] and w["exactly at every limit"] == [] and w["exactly 7 s"] == []
    # Emoji are in none of the bundled fonts: honest "boxes or a system font", but no length warning at 42.
    assert w["42 ZWJ emoji are 42 characters"] == ["boxes"] and w["combining marks count once"] == []
    assert w["43 ZWJ emoji"] == ["chars", "boxes"] and w["CJK 17 clusters at 16"] == ["chars"]
    assert w["CJK 16 clusters at 16"] == []
    assert w["too fast"] == ["cps"] and w["exactly 17 cps"] == []
    assert w["Chinese in Inter falls back to Noto Sans SC"] == []
    assert w["kana on an English track"] == ["regional"] and w["kana on a Japanese track"] == []
    assert w["Hangul is shown as boxes"] == ["regional", "boxes"] and w["Arabic is shown as boxes"] == ["boxes"]
    assert w["Arabic on an Arabic track is shown as boxes"] == ["boxes"]
    assert w["Hindi on a Hindi track is shown as boxes"] == ["boxes"]
    assert w["everything at once"] == ["lines", "chars", "short", "cps", "regional", "boxes"]
    msgs = {c[0]: captions.reading_warnings(*c[1:]) for c in WARNING_CASES}
    assert msgs["short rounding 0.25 s"][0]["message"] == "0.3 s on screen (at least 1 s)"
    assert msgs["cps rounding half up"][0]["message"] == "18 characters per second (at most 17)"


def test_regex_is_the_only_new_core_pin_and_versions_agree():
    hash_line = (ROOT / "tools" / "regex.hash.txt").read_text().strip()
    m = re.fullmatch(r"regex==(\S+) --hash=sha256:([0-9a-f]{64})", hash_line)
    assert m, hash_line
    assert m.group(2) == "3b896ba13443de0048e7adc18632ea04a163641a77e977a010cc178f45b2352c"
    req = (ROOT / "requirements.txt").read_text()
    assert f"regex=={m.group(1)}" in req.splitlines()
    import regex
    assert regex.__version__ == m.group(1) == "2026.11.15"
    lock = ROOT / "requirements-asr.lock.txt"           # created in S4; then the same version is required
    if lock.exists():
        assert f"regex=={m.group(1)}" in lock.read_text()


def test_graphemes_module_imports_no_asr_package():
    src = (ROOT / "studio_api" / "video" / "graphemes.py").read_text()
    imports = re.findall(r"^\s*(?:import|from)\s+([\w.]+)", src, re.M)
    assert set(imports) <= {"__future__", "regex"}, imports
