"""M6 S2: caption routes — parse a project subtitle file (no write) and export
a saved revision as SRT/VTT (PHASE3_M6_PLAN.md §3.4, §3.5, §5.4)."""
import json

import pytest

from conftest import BASE, ORIGIN
from studio_api.video.subtitles import parse
from test_video_sequences import new_seq, project, save, upload

S = 1_000_000


@pytest.fixture
def cap(make_user, media, tmp_path):
    u = make_user()
    pid = project(u)
    seq = new_seq(u, pid)
    vtt = tmp_path / "subs.vtt"
    vtt.write_text("WEBVTT\n\nNOTE x\n\n00:01.010 --> 00:02.000\n<i>Hello</i> &amp; bye\n\n"
                   "00:00:03.000 --> 00:00:04.000 align:start\nTwo\nlines\n", encoding="utf-8")
    sub = upload(u, pid, vtt)
    srt = upload(u, pid, media["srt"])
    return {"u": u, "pid": pid, "sid": seq["sequence"]["id"], "seq": seq, "vtt": sub["id"], "srt": srt["id"],
            "vid": upload(u, pid, media["video"])["id"]}


def parse_route(u, sid, body, headers=None):
    return u.post(f"/api/v2/sequences/{sid}/captions/parse", base_url=BASE, json=body, **({"headers": headers}
                                                                                          if headers else {}))


def test_parse_returns_cues_and_report_and_writes_nothing(cap):
    u, sid = cap["u"], cap["sid"]
    r = parse_route(u, sid, {"media_id": cap["vtt"]})
    assert r.status_code == 200, r.get_json()
    out = r.get_json()
    assert out["format"] == "vtt" and out["name"] == "subs.vtt"
    assert out["cues"] == [{"start_us": 1_000_000, "end_us": 2_000_000, "text": "Hello & bye"},
                           {"start_us": 3_000_000, "end_us": 4_000_000, "text": "Two\nlines"}]
    assert {x["code"] for x in out["report"]} >= {"vtt_blocks", "markup", "vtt_settings", "frames"}
    after = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert after["sequence"]["revision"] == 1 and after["timeline"]["tracks"][3]["cues"] == []


def test_parse_srt_file(cap):
    out = parse_route(cap["u"], cap["sid"], {"media_id": cap["srt"]}).get_json()
    assert out["format"] == "srt" and out["cues"][0]["text"] == "Hello, [AI] Kinz!"


def test_parse_error_names_the_line(cap, tmp_path):
    bad = tmp_path / "bad.srt"
    bad.write_text("1\n00:00:01,000 --> 00:00:02,000\nA\n\n2\n00:00:05,000 --> 00:00:04,000\nB\n", encoding="utf-8")
    m = upload(cap["u"], cap["pid"], bad)
    r = parse_route(cap["u"], cap["sid"], {"media_id": m["id"]})
    assert r.status_code == 422 and r.get_json() == {"error": "the end time is not after the start time", "line": 6}


def test_parse_ass_is_not_implemented(cap, tmp_path):
    ass = tmp_path / "x.ass"
    ass.write_text("[Script Info]\nScriptType: v4.00+\n\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,x\n",
                   encoding="utf-8")
    m = upload(cap["u"], cap["pid"], ass)
    r = parse_route(cap["u"], cap["sid"], {"media_id": m["id"]})
    assert r.status_code == 422 and "ASS import is not implemented" in r.get_json()["error"]


def test_parse_body_is_closed(cap):
    u, sid = cap["u"], cap["sid"]
    assert parse_route(u, sid, {"media_id": cap["vtt"], "path": "C:/x.srt"}).status_code == 400
    assert parse_route(u, sid, {}).status_code == 400
    assert parse_route(u, sid, {"media_id": "../../etc"}).status_code == 404
    # M8 S1 B13 (plan §6.2): a wrong-typed id is a 400; a well-typed id that names nothing stays 404
    assert parse_route(u, sid, {"media_id": 5}).status_code == 400


def test_parse_refuses_non_subtitle_media(cap):
    r = parse_route(cap["u"], cap["sid"], {"media_id": cap["vid"]})
    assert r.status_code == 422 and "not a subtitle" in r.get_json()["error"]


def test_parse_refuses_another_projects_file(cap, tmp_path):
    other = project(cap["u"], name="Other")
    m = upload(cap["u"], other, cap_file(tmp_path))
    assert parse_route(cap["u"], cap["sid"], {"media_id": m["id"]}).status_code == 404


def cap_file(tmp_path):
    p = tmp_path / "other.srt"
    p.write_text("1\n00:00:01,000 --> 00:00:02,000\nOther\n", encoding="utf-8")
    return p


def test_parse_refuses_another_users_file_and_sequence(cap, make_user, tmp_path):
    b = make_user()
    bpid = project(b)
    bseq = new_seq(b, bpid)["sequence"]["id"]
    bm = upload(b, bpid, cap_file(tmp_path))
    assert parse_route(cap["u"], cap["sid"], {"media_id": bm["id"]}).status_code == 404
    assert parse_route(b, cap["sid"], {"media_id": cap["vtt"]}).status_code == 404
    assert parse_route(b, bseq, {"media_id": cap["vtt"]}).status_code == 404


def test_parse_refuses_a_removed_file(cap):
    u = cap["u"]
    assert u.delete(f"/api/v2/media/{cap['srt']}", base_url=BASE).status_code == 200
    assert parse_route(u, cap["sid"], {"media_id": cap["srt"]}).status_code == 404


def test_parse_needs_csrf_and_same_origin(cap):
    u, sid = cap["u"], cap["sid"]
    assert u.client.post(f"/api/v2/sequences/{sid}/captions/parse", base_url=BASE, headers=dict(ORIGIN),
                         json={"media_id": cap["vtt"]}).status_code in (400, 403)
    evil = u.client.post(f"/api/v2/sequences/{sid}/captions/parse", base_url=BASE,
                         headers={"X-CSRFToken": u.token, "Origin": "https://evil.example"},
                         json={"media_id": cap["vtt"]})
    assert evil.status_code == 403


def test_anonymous_requests_are_refused(cap, anon):
    sid = cap["sid"]
    assert anon.post(f"/api/v2/sequences/{sid}/captions/parse", base_url=BASE, headers=dict(ORIGIN),
                     json={"media_id": cap["vtt"]}).status_code in (400, 401, 403)
    assert anon.get(f"/api/v2/sequences/{sid}/captions/t_c1.srt", base_url=BASE).status_code == 401


# ── export ─────────────────────────────────────────────────────────────────

CUES = [{"id": "q_1", "start_us": 1_000_000, "end_us": 2_500_000, "text": "Hello <b>&</b>"},
        {"id": "q_2", "start_us": 3_000_000, "end_us": 4_000_000, "text": "中文\nline"}]


def saved_with_cues(cap, cues=CUES, base=1, **extra):
    t = json.loads(json.dumps(cap["seq"]["timeline"]))
    t["tracks"][3]["cues"] = cues
    r = save(cap["u"], cap["sid"], base, t, **extra)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["revision"]


def test_export_srt_and_vtt_headers_and_content(cap):
    rev = saved_with_cues(cap)
    u, sid = cap["u"], cap["sid"]
    r = u.get(f"/api/v2/sequences/{sid}/captions/t_c1.srt", base_url=BASE)
    assert r.status_code == 200
    assert r.headers["Content-Type"] == "application/x-subrip; charset=utf-8"
    assert r.headers["Content-Disposition"] == 'attachment; filename="Main-Captions.srt"'
    assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Caption-Revision"] == str(rev) and r.headers["X-Caption-Warnings"] == "1"
    assert r.data.decode() == ("1\r\n00:00:01,000 --> 00:00:02,500\r\nHello <b>&</b>\r\n\r\n"
                               "2\r\n00:00:03,000 --> 00:00:04,000\r\n中文\r\nline\r\n\r\n")
    v = u.get(f"/api/v2/sequences/{sid}/captions/t_c1.vtt", base_url=BASE)
    assert v.headers["Content-Type"] == "text/vtt; charset=utf-8" and "X-Caption-Warnings" not in v.headers
    assert "Hello &lt;b&gt;&amp;&lt;/b&gt;" in v.data.decode()


def test_export_round_trip_equals_the_track(cap):
    saved_with_cues(cap)
    for fmt in ("vtt", "srt"):
        data = cap["u"].get(f"/api/v2/sequences/{cap['sid']}/captions/t_c1.{fmt}", base_url=BASE).data
        back = parse(data, (30, 1))["cues"]
        if fmt == "vtt":
            assert [c["text"] for c in back] == [c["text"] for c in CUES]
        assert [(c["start_us"], c["end_us"]) for c in back] == [(1_000_000, 2_500_000), (3_000_000, 4_000_000)]


def test_export_an_older_saved_revision(cap):
    r2 = saved_with_cues(cap, reason="manual")               # a kept checkpoint (autosaves coalesce)
    saved_with_cues(cap, [{"id": "q_9", "start_us": 0, "end_us": S, "text": "Newer"}], base=r2)
    u, sid = cap["u"], cap["sid"]
    old = u.get(f"/api/v2/sequences/{sid}/captions/t_c1.vtt?revision={r2}", base_url=BASE)
    assert "Hello" in old.data.decode() and old.headers["X-Caption-Revision"] == str(r2)
    assert "Newer" in u.get(f"/api/v2/sequences/{sid}/captions/t_c1.vtt", base_url=BASE).data.decode()
    assert u.get(f"/api/v2/sequences/{sid}/captions/t_c1.vtt?revision=99", base_url=BASE).status_code == 404
    assert u.get(f"/api/v2/sequences/{sid}/captions/t_c1.vtt?revision=abc", base_url=BASE).status_code == 422


def test_export_unknown_track_format_or_user_is_404(cap, make_user):
    saved_with_cues(cap)
    u, sid = cap["u"], cap["sid"]
    assert u.get(f"/api/v2/sequences/{sid}/captions/t_v1.srt", base_url=BASE).status_code == 404   # not captions
    assert u.get(f"/api/v2/sequences/{sid}/captions/t_c9.srt", base_url=BASE).status_code == 404
    assert u.get(f"/api/v2/sequences/{sid}/captions/t_c1.ass", base_url=BASE).status_code == 404
    assert make_user().get(f"/api/v2/sequences/{sid}/captions/t_c1.srt", base_url=BASE).status_code == 404


def test_export_file_name_is_sanitised(cap):
    u, sid = cap["u"], cap["sid"]
    u.patch(f"/api/v2/sequences/{sid}", base_url=BASE, json={"name": 'My "clip"/../\\x\r\nname'})
    saved_with_cues(cap)
    cd = u.get(f"/api/v2/sequences/{sid}/captions/t_c1.srt", base_url=BASE).headers["Content-Disposition"]
    name = cd.split('filename="', 1)[1].rstrip('"')
    assert all(ch.isalnum() or ch in " ._-" for ch in name), name
    assert name.endswith(".srt")


def test_noto_sans_sc_is_an_allowed_caption_font(cap):
    t = json.loads(json.dumps(cap["seq"]["timeline"]))
    t["tracks"][3]["style"] = {"font": "Noto Sans SC"}
    assert save(cap["u"], cap["sid"], 1, t).status_code == 200
    t["tracks"][3]["style"] = {"font": "Arial"}
    assert save(cap["u"], cap["sid"], 2, t).status_code == 422


# ── M6 amendment A1: captions over 20 s save, reload, restore and export exactly ──

LONG_CUES = [{"id": "q_a", "start_us": 0, "end_us": 20_100_000, "text": "20.1 s"},
             {"id": "q_b", "start_us": 20_100_000, "end_us": 50_100_000, "text": "30 s"},
             {"id": "q_c", "start_us": 50_100_000, "end_us": 170_100_000, "text": "2 min"},
             {"id": "q_d", "start_us": 170_100_000, "end_us": 3_770_100_000, "text": "1 hour"},
             {"id": "q_e", "start_us": 7_200_000_000, "end_us": 14_400_000_000, "text": "2 hours, to the 4-hour end"}]


def test_long_captions_save_reload_restore_and_export_exactly(cap):
    from studio_api.video.captions import reading_warnings
    u, sid = cap["u"], cap["sid"]
    spans = [(c["start_us"], c["end_us"]) for c in LONG_CUES]
    r2 = saved_with_cues(cap, LONG_CUES, reason="manual")
    got = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert [(c["start_us"], c["end_us"]) for c in got["timeline"]["tracks"][3]["cues"]] == spans
    assert got["sequence"]["duration_us"] == 14_400_000_000
    for fmt in ("srt", "vtt"):
        data = u.get(f"/api/v2/sequences/{sid}/captions/t_c1.{fmt}", base_url=BASE).data
        assert [(c["start_us"], c["end_us"]) for c in parse(data, (30, 1))["cues"]] == spans
    r3 = saved_with_cues(cap, [{"id": "q_z", "start_us": 0, "end_us": S, "text": "short"}], base=r2)
    r = u.post(f"/api/v2/sequences/{sid}/restore", base_url=BASE, json={"revision": r2, "base_revision": r3})
    assert r.status_code == 200, r.get_json()
    back = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]["tracks"][3]["cues"]
    assert [(c["start_us"], c["end_us"]) for c in back] == spans
    # Long captions are warned about, never refused.
    assert [w["code"] for w in reading_warnings("2 min", 0, 120 * S, {}, "en")] == ["long"]


def test_saving_still_refuses_a_caption_under_0_2_s_or_past_4_hours(cap):
    t = json.loads(json.dumps(cap["seq"]["timeline"]))
    for cues, part in [([{"id": "q_1", "start_us": 0, "end_us": 199_999, "text": "x"}], "0.2 s"),
                       ([{"id": "q_1", "start_us": 0, "end_us": 14_400_000_001, "text": "x"}], "between")]:
        t["tracks"][3]["cues"] = cues
        r = save(cap["u"], cap["sid"], 1, t)
        assert r.status_code == 422 and part in json.dumps(r.get_json()), r.get_json()
