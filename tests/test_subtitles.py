"""M6 S2: the strict SRT/VTT parser and the SRT/VTT writers
(PHASE3_M6_PLAN.md §3.4, §3.5, §10.2: ≥ 50 cases)."""
import time

import pytest

from studio_api.video.subtitles import SubtitleError, export_srt, export_vtt, parse

S = 1_000_000
FPS30 = (30, 1)


def srt(*blocks, nl="\n"):
    return nl.join(blocks).encode("utf-8")


def cues(data, fps=None):
    return parse(data, fps)["cues"]


def codes(data, fps=None):
    return [r["code"] for r in parse(data, fps)["report"]]


def refused(data, line=None, part=""):
    with pytest.raises(SubtitleError) as e:
        parse(data)
    if line is not None:
        assert e.value.line == line, (e.value.line, e.value.reason)
    assert part in e.value.reason
    return e.value


# ── valid SRT ──────────────────────────────────────────────────────────────

def test_basic_srt():
    out = parse(srt("1", "00:00:01,000 --> 00:00:02,500", "Hello", "", "2", "00:00:03,000 --> 00:00:04,000",
                    "Two", "lines", ""))
    assert out["format"] == "srt"
    assert out["cues"] == [{"start_us": S, "end_us": 2_500_000, "text": "Hello"},
                           {"start_us": 3 * S, "end_us": 4 * S, "text": "Two\nlines"}]
    assert out["report"] == []


def test_srt_with_bom():
    assert cues(b"\xef\xbb\xbf" + srt("1", "00:00:01,000 --> 00:00:02,000", "Hi"))[0]["text"] == "Hi"


def test_srt_crlf():
    assert len(cues(srt("1", "00:00:01,000 --> 00:00:02,000", "A", "", "2", "00:00:03,000 --> 00:00:04,000", "B",
                        nl="\r\n"))) == 2


def test_srt_lone_cr():
    assert cues(srt("1", "00:00:01,000 --> 00:00:02,000", "A", nl="\r"))[0]["text"] == "A"


def test_srt_missing_indices():
    out = cues(srt("00:00:01,000 --> 00:00:02,000", "A", "", "00:00:03,000 --> 00:00:04,000", "B"))
    assert [c["text"] for c in out] == ["A", "B"]


def test_srt_dot_milliseconds_are_read_and_reported():
    data = srt("1", "00:00:01.250 --> 00:00:02.000", "A")
    assert cues(data)[0]["start_us"] == 1_250_000
    assert "srt_dot" in codes(data)


def test_srt_coordinates_ignored_and_reported():
    data = srt("1", "00:00:01,000 --> 00:00:02,000 X1:10 X2:20 Y1:5 Y2:9", "A")
    assert cues(data)[0]["text"] == "A" and "srt_coords" in codes(data)


def test_srt_extra_blank_lines_between_cues():
    out = cues(srt("1", "00:00:01,000 --> 00:00:02,000", "A", "", "", "", "2", "00:00:03,000 --> 00:00:04,000", "B"))
    assert len(out) == 2


def test_srt_single_digit_hour_and_three_digit_hours_limit():
    assert cues(srt("0:00:01,000 --> 0:00:02,000", "A"))[0]["start_us"] == S
    refused(srt("1", "100:00:01,000 --> 100:00:02,000", "A"), line=2, part="hours over 99")


def test_srt_out_of_order_is_sorted_and_reported():
    data = srt("1", "00:00:05,000 --> 00:00:06,000", "B", "", "2", "00:00:01,000 --> 00:00:02,000", "A")
    assert [c["text"] for c in cues(data)] == ["A", "B"] and "reordered" in codes(data)


def test_srt_numeric_text_line():
    assert cues(srt("1", "00:00:01,000 --> 00:00:02,000", "42"))[0]["text"] == "42"


def test_srt_unicode_text_kept():
    assert cues(srt("1", "00:00:01,000 --> 00:00:02,000", "中文 😀 Tiếng Việt"))[0]["text"] == "中文 😀 Tiếng Việt"


# ── markup ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tagged,plain", [
    ("<i>it</i>", "it"), ("<b>bold</b>", "bold"), ("<u>under</u>", "under"),
    ('<font color="#ff0000">red</font>', "red"), ("<c.yellow>class</c>", "class"),
    ("<v Roger>voice</v>", "voice"), ("<ruby>漢<rt>kan</rt></ruby>", "漢kan"),
    ("a <00:00:01.500>timed", "a timed"),
])
def test_every_tag_type_removed(tagged, plain):
    data = srt("1", "00:00:01,000 --> 00:00:02,000", tagged)
    assert cues(data)[0]["text"] == plain and "markup" in codes(data)


def test_srt_ass_position_codes_removed():
    data = srt("1", "00:00:01,000 --> 00:00:02,000", "{\\an8}Top")
    assert cues(data)[0]["text"] == "Top" and "ass_codes" in codes(data)


def test_entities_decoded_after_tags_removed():
    data = srt("1", "00:00:01,000 --> 00:00:02,000", "&lt;i&gt; &amp; a&nbsp;b")
    assert cues(data)[0]["text"] == "<i> & a b"


def test_deeply_nested_tags():
    deep = "<b>" * 200 + "x" + "</b>" * 200            # 1,401 characters on one line
    assert cues(srt("1", "00:00:01,000 --> 00:00:02,000", deep))[0]["text"] == "x"
    assert cues(srt("1", "00:00:01,000 --> 00:00:02,000", "<i><b><u>x</u></b></i>"))[0]["text"] == "x"


def test_bidi_overrides_and_controls_removed():
    data = srt("1", "00:00:01,000 --> 00:00:02,000", "a‮b⁦c\u0007d")
    assert cues(data)[0]["text"] == "abcd" and "control_chars" in codes(data)


def test_more_than_three_lines_joined():
    data = srt("1", "00:00:01,000 --> 00:00:02,000", "1", "2", "3", "4", "5")
    assert cues(data)[0]["text"] == "1\n2\n3 4 5" and "joined_lines" in codes(data)


def test_empty_text_after_tags_dropped():
    data = srt("1", "00:00:01,000 --> 00:00:02,000", "<i></i>", "", "2", "00:00:03,000 --> 00:00:04,000", "B")
    assert [c["text"] for c in cues(data)] == ["B"] and "empty" in codes(data)


def test_unclosed_angle_bracket_kept():
    assert cues(srt("1", "00:00:01,000 --> 00:00:02,000", "a < b"))[0]["text"] == "a < b"


# ── valid VTT ──────────────────────────────────────────────────────────────

def test_basic_vtt():
    out = parse(b"WEBVTT\n\n00:01.000 --> 00:02.000\nHello\n\n00:00:03.000 --> 00:00:04.000\nWorld\n")
    assert out["format"] == "vtt"
    assert [(c["start_us"], c["text"]) for c in out["cues"]] == [(S, "Hello"), (3 * S, "World")]


def test_vtt_header_with_text():
    assert cues(b"WEBVTT - my captions\n\n00:01.000 --> 00:02.000\nA\n")[0]["text"] == "A"


def test_vtt_note_style_region_skipped():
    data = (b"WEBVTT\n\nNOTE a comment\nmore\n\nSTYLE\n::cue { color: red }\n\nREGION\nid:r1\n\n"
            b"00:01.000 --> 00:02.000\nA\n")
    assert [c["text"] for c in cues(data)] == ["A"] and "vtt_blocks" in codes(data)


def test_vtt_identifiers():
    assert cues(b"WEBVTT\n\nintro-1\n00:01.000 --> 00:02.000\nA\n")[0]["text"] == "A"


def test_vtt_cue_settings_ignored_and_reported():
    data = b"WEBVTT\n\n00:01.000 --> 00:02.000 position:10% align:start size:50%\nA\n"
    assert cues(data)[0]["text"] == "A" and "vtt_settings" in codes(data)


def test_vtt_voice_and_class_tags():
    assert cues(b"WEBVTT\n\n00:01.000 --> 00:02.000\n<v.loud Bob>Hey</v>\n")[0]["text"] == "Hey"


def test_vtt_without_header_is_read_as_srt_and_fails():
    refused(b"00:01.000 --> 00:02.000\nA\n", part="timing line")


def test_vtt_comma_milliseconds_refused():
    refused(b"WEBVTT\n\n00:01,000 --> 00:02,000\nA\n", line=3)


def test_vtt_identifier_without_timing():
    refused(b"WEBVTT\n\njust-an-id\n", line=3)


# ── malformed and hostile ──────────────────────────────────────────────────

@pytest.mark.parametrize("timing", [
    "00:00:01,000 -> 00:00:02,000", "00:00:01,000 --> 00:00:02", "00:0:01,000 --> 00:00:02,000",
    "aa:00:01,000 --> 00:00:02,000", "00:00:01,00 --> 00:00:02,000",
])
def test_bad_timing_lines(timing):
    refused(srt("1", timing, "A"), line=2)


def test_minutes_over_59_refused():
    refused(srt("1", "00:61:01,000 --> 00:62:00,000", "A"), line=2, part="below 60")


def test_end_not_after_start():
    refused(srt("1", "00:00:02,000 --> 00:00:02,000", "A"), line=2, part="not after")
    refused(srt("1", "00:00:03,000 --> 00:00:02,000", "A"), line=2, part="not after")


def test_end_after_four_hours():
    refused(srt("1", "03:59:59,000 --> 04:00:00,001", "A"), line=2, part="after 4 hours")


def test_more_than_10000_cues():
    blocks = []
    for i in range(10_001):
        s = i * 300
        blocks.append(f"{i + 1}\n00:{s // 60000 % 60:02d}:{s // 1000 % 60:02d},{s % 1000:03d} --> "
                      f"00:{(s + 250) // 60000 % 60:02d}:{(s + 250) // 1000 % 60:02d},{(s + 250) % 1000:03d}\nx\n")
    refused("\n".join(blocks).encode(), part="more than 10,000")


def test_line_over_2000_characters():
    refused(srt("1", "00:00:01,000 --> 00:00:02,000", "x" * 2001), line=3, part="longer than 2000")


def test_2mb_single_line():
    refused(b"x" * (2 * 1024 * 1024), line=1)


def test_nul_bytes():
    refused(srt("1", "00:00:01,000 --> 00:00:02,000", "a\x00b"), line=3, part="NUL")


def test_invalid_utf8():
    refused(b"1\n00:00:01,000 --> 00:00:02,000\n\xff\xfe\n", line=3, part="UTF-8")


def test_text_over_500_characters():
    refused(srt("1", "00:00:01,000 --> 00:00:02,000", "y" * 501), line=2, part="longer than 500")


def test_ass_file_given_as_srt():
    refused(b"[Script Info]\nScriptType: v4.00+\n\n[Events]\n", part="ASS import is not implemented")


def test_empty_file():
    refused(b"", part="no captions")
    refused(b"\n\n   \n", part="no captions")


def test_garbage_first_block():
    refused(b"hello world\nthis is not srt\n", line=1)


def test_timing_line_flood_is_fast():
    line = "00:00:01,000 --> " * 115 + "x"            # ~2,000 characters, no match possible
    data = ("\n".join(["1", line[:1999], "A", ""] * 1) * 1).encode()
    t = time.perf_counter()
    for _ in range(200):
        with pytest.raises(SubtitleError):
            parse(data)
    flood = ("1\n" + "0" * 1990 + ":00:01,000 --> 0:00:02,000\nA\n\n").encode()
    with pytest.raises(SubtitleError):
        parse(flood)
    many = "".join(f"{i}\n00:00:01,000 -> 00:00:02,000\n\n" for i in range(5000)).encode()
    with pytest.raises(SubtitleError):
        parse(many)
    assert time.perf_counter() - t < 1.0


def test_large_valid_file_parses_quickly():
    blocks = []
    for i in range(10_000):
        s = i * 1000
        h, m, sec = s // 3_600_000, s // 60_000 % 60, s // 1000 % 60
        blocks.append(f"{i + 1}\n{h:02d}:{m:02d}:{sec:02d},000 --> {h:02d}:{m:02d}:{sec:02d},800\nLine {i}\n")
    t = time.perf_counter()
    assert len(cues("\n".join(blocks).encode())) == 10_000
    assert time.perf_counter() - t < 3.0


# ── fixes ──────────────────────────────────────────────────────────────────

def test_short_cue_extended_when_there_is_room():
    data = srt("1", "00:00:01,000 --> 00:00:01,100", "A", "", "2", "00:00:03,000 --> 00:00:04,000", "B")
    out = cues(data)
    assert out[0]["end_us"] - out[0]["start_us"] == 200_000 and "short_extended" in codes(data)


def test_short_cue_dropped_when_there_is_no_room():
    data = srt("1", "00:00:01,000 --> 00:00:01,100", "A", "", "2", "00:00:01,150 --> 00:00:03,000", "B")
    assert [c["text"] for c in cues(data)] == ["B"] and "short_dropped" in codes(data)


def test_overlap_trimmed():
    data = srt("1", "00:00:01,000 --> 00:00:03,000", "A", "", "2", "00:00:02,000 --> 00:00:04,000", "B")
    out = cues(data)
    assert out[0]["end_us"] == 2 * S and "overlap_trimmed" in codes(data)


def test_overlap_that_leaves_under_02s_is_dropped():
    data = srt("1", "00:00:01,000 --> 00:00:03,000", "A", "", "2", "00:00:01,100 --> 00:00:04,000", "B")
    assert [c["text"] for c in cues(data)] == ["B"]


def test_frame_grid_snapping_30fps():
    data = srt("1", "00:00:01,010 --> 00:00:02,020", "A")
    c = cues(data, FPS30)[0]
    assert c["start_us"] == 1_000_000 and c["end_us"] == 2_033_334 and "frames" in codes(data, FPS30)


def test_frame_grid_snapping_ntsc():
    c = cues(srt("1", "00:00:01,000 --> 00:00:03,000", "A"), (30000, 1001))[0]
    assert c["start_us"] == 1_001_000 and c["end_us"] == 3_003_000


def test_short_cue_extended_on_the_frame_grid():
    c = cues(srt("1", "00:00:01,000 --> 00:00:01,050", "A"), FPS30)[0]
    assert c["end_us"] - c["start_us"] >= 200_000 and c["end_us"] == 1_200_000


def test_report_counts_repeated_fixes():
    data = srt("1", "00:00:01.000 --> 00:00:02.000", "A", "", "2", "00:00:03.000 --> 00:00:04.000", "B")
    rep = parse(data)["report"]
    assert rep[0]["code"] == "srt_dot" and rep[0]["count"] == 2 and "(2 places)" in rep[0]["message"]


# ── export and round trip ──────────────────────────────────────────────────

CUES = [{"start_us": 1_000_000, "end_us": 2_500_000, "text": "Hello"},
        {"start_us": 3_033_334, "end_us": 5_000_000, "text": "Two\nlines & <tags>"},
        {"start_us": 3_600_000_000 + 1_234_000, "end_us": 3_600_000_000 + 2_000_000, "text": "中文 😀"}]


def test_srt_export_format():
    text, warn = export_srt(CUES)
    assert text.startswith("1\r\n00:00:01,000 --> 00:00:02,500\r\nHello\r\n\r\n2\r\n00:00:03,033 --> ")
    assert "01:00:01,234 --> 01:00:02,000" in text and "\n" not in text.replace("\r\n", "")
    assert warn == [2]                                    # literal <…> written unchanged, listed


def test_vtt_export_format_escapes():
    text = export_vtt(CUES)
    assert text.startswith("WEBVTT\n\n00:00:01.000 --> 00:00:02.500\nHello\n")
    assert "Two\nlines &amp; &lt;tags&gt;" in text


def test_vtt_round_trip_identical_within_1ms():
    back = cues(export_vtt(CUES).encode())
    assert [c["text"] for c in back] == [c["text"] for c in CUES]
    for a, b in zip(CUES, back):
        assert abs(a["start_us"] - b["start_us"]) <= 1000 and abs(a["end_us"] - b["end_us"]) <= 1000


def test_srt_round_trip_without_markup():
    plain = [dict(c, text=c["text"].replace("<tags>", "tags")) for c in CUES]
    back = cues(export_srt(plain)[0].encode())
    for a, b in zip(plain, back):
        assert a["text"] == b["text"] and abs(a["start_us"] - b["start_us"]) <= 1000


def test_round_trip_on_the_frame_grid_is_exact():
    snapped = cues(srt("1", "00:00:01,010 --> 00:00:02,020", "A", "", "2", "00:00:02,500 --> 00:00:04,000", "B"),
                   FPS30)
    assert cues(export_vtt(snapped).encode(), FPS30) == snapped
    assert cues(export_srt(snapped)[0].encode(), FPS30) == snapped


# ── M6 amendment A1: cues over 20 s are imported and exported exactly ────────

LONG = [(0, 20_100_000), (20_100_000, 50_100_000), (50_100_000, 170_100_000), (170_100_000, 3_770_100_000),
        (7_200_000_000, 14_400_000_000)]


def test_long_cues_import_exactly_from_srt_and_vtt_and_export_back():
    srt_text = srt("1", "00:00:00,000 --> 00:00:20,100", "a", "", "2", "00:00:20,100 --> 00:00:50,100", "b", "",
                   "3", "00:00:50,100 --> 00:02:50,100", "c", "", "4", "00:02:50,100 --> 01:02:50,100", "d", "",
                   "5", "02:00:00,000 --> 04:00:00,000", "e", "")
    vtt_text = "\n".join(["WEBVTT", "", "00:00.000 --> 00:20.100", "a", "", "00:20.100 --> 00:50.100", "b", "",
                          "00:50.100 --> 02:50.100", "c", "", "00:02:50.100 --> 01:02:50.100", "d", "",
                          "02:00:00.000 --> 04:00:00.000", "e", ""])
    for data in (srt_text, vtt_text.encode()):
        out = parse(data, FPS30)
        assert [(c["start_us"], c["end_us"]) for c in out["cues"]] == LONG
        assert out["report"] == []                                   # nothing trimmed, moved or dropped
        text, _ = export_srt(out["cues"])
        assert [(c["start_us"], c["end_us"]) for c in cues(text.encode(), FPS30)] == LONG
        assert [(c["start_us"], c["end_us"]) for c in cues(export_vtt(out["cues"]).encode(), FPS30)] == LONG


def test_a_long_cue_still_stops_at_4_hours():
    refused(srt("1", "02:00:00,000 --> 04:00:00,001", "x", ""), part="4 hours")
