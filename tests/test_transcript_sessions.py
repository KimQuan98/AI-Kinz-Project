"""Transcription sessions per caption track (M6 S4 owner UI follow-up).

A transcription names the caption track it is made for (sequence_id +
caption_track_id). Each track has its own transcript and jobs: a new track
starts with none, clearing one track's transcript leaves the others, and
Generate captions never uses another track's transcript. The same request for
the same track is still deduplicated (active job, then the stored transcript);
requests without a session keep their old keys and behaviour.

Uses the fake engine of test_transcribe_job.py (no model). Run it in its own
pytest process, like test_transcribe_job.py (asr_eval.use_real_models leaks).
"""
from __future__ import annotations

import copy

from conftest import BASE
from studio_api.video import transcribe as tr
from test_transcribe_job import BODY, drain, fake, project, stored, tone, upload, worker  # noqa: F401 (fixtures)


def _sequence(u, pid, mid, tracks=2):
    """A sequence with the file on its first audio track and `tracks` caption tracks (t_c1, t_c2)."""
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "S"}).get_json()
    sid, tl = s["sequence"]["id"], s["timeline"]
    tl["tracks"][1]["items"] = [{"id": "c_a1", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": 25_000_000}]
    cap = next(t for t in tl["tracks"] if t["id"] == "t_c1")
    for n in range(2, tracks + 1):
        extra = copy.deepcopy(cap)
        extra["id"], extra["name"], extra["cues"] = f"t_c{n}", f"Captions {n}", []
        tl["tracks"].append(extra)
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE, json={"base_revision": 1, "timeline": tl, "reason": "manual"})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    return sid, r.get_json()["revision"]


def _start(u, mid, sid, track, **kw):
    return u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE,
                  json={**BODY, "sequence_id": sid, "caption_track_id": track, **kw})


def _get(u, mid, sid=None, track=None):
    q = f"?sequence_id={sid}&caption_track_id={track}" if sid else ""
    return u.get(f"/api/v2/media/{mid}/transcript{q}", base_url=BASE)


def test_a_new_caption_track_starts_with_no_transcript_and_no_job(make_user, worker, tone, fake):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    sid, _ = _sequence(u, pid, mid)
    a = _start(u, mid, sid, "t_c1")
    assert a.status_code == 202 and a.get_json()["job"]["session"] == {"sequence_id": sid, "caption_track_id": "t_c1"}
    # while track 1's job is active, track 2 sees no job and no transcript
    assert _get(u, mid, sid, "t_c2").get_json() == {"transcript": None, "job": None}
    drain(worker)
    one = _get(u, mid, sid, "t_c1").get_json()
    assert one["transcript"]["session"] == {"sequence_id": sid, "caption_track_id": "t_c1"}
    assert one["job"]["status"] == "completed"
    assert _get(u, mid, sid, "t_c2").get_json() == {"transcript": None, "job": None}
    # without a session the file's newest transcript is returned, as before
    assert _get(u, mid).get_json()["transcript"]["id"] == one["transcript"]["id"]


def test_same_request_same_track_is_deduplicated_another_track_is_a_new_job(make_user, worker, tone, fake):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    sid, _ = _sequence(u, pid, mid)
    a, b = _start(u, mid, sid, "t_c1"), _start(u, mid, sid, "t_c1")
    assert a.status_code == b.status_code == 202 and a.get_json()["job_id"] == b.get_json()["job_id"]
    c = _start(u, mid, sid, "t_c2")
    assert c.status_code == 202 and c.get_json()["job_id"] != a.get_json()["job_id"]
    drain(worker)
    assert stored(mid) == 2
    again = _start(u, mid, sid, "t_c1")
    assert again.status_code == 200 and again.get_json()["cached"] is True
    assert again.get_json()["transcript"]["session"]["caption_track_id"] == "t_c1"


def test_the_key_without_a_session_is_unchanged_and_the_session_is_part_of_it(make_user, tone, fake):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    p = tr.request_params(mid, "faster-whisper", "whisper_base", "auto", "standard", True)
    assert p["session"] is None
    legacy = {k: v for k, v in p.items() if k != "session"}
    assert tr.request_key(p) == tr.request_key({**legacy, "session": None})
    s1 = tr.request_params(mid, "faster-whisper", "whisper_base", "auto", "standard", True,
                           session=tr.session_of("a" * 32, "t_c1"))
    s2 = tr.request_params(mid, "faster-whisper", "whisper_base", "auto", "standard", True,
                           session=tr.session_of("a" * 32, "t_c2"))
    assert len({tr.request_key(p), tr.request_key(s1), tr.request_key(s2)}) == 3


def test_clear_for_one_track_leaves_the_other_tracks(make_user, worker, tone, fake):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    sid, _ = _sequence(u, pid, mid)
    _start(u, mid, sid, "t_c1")
    _start(u, mid, sid, "t_c2")
    drain(worker)
    r = u.delete(f"/api/v2/media/{mid}/transcript?sequence_id={sid}&caption_track_id=t_c2", base_url=BASE)
    assert r.status_code == 200 and r.get_json()["cleared"] == 1
    assert _get(u, mid, sid, "t_c2").get_json()["transcript"] is None
    assert _get(u, mid, sid, "t_c1").get_json()["transcript"] is not None
    # an active job of track 1 is not cancelled by clearing track 2
    j = _start(u, mid, sid, "t_c1", quality="fast").get_json()["job_id"]
    out = u.delete(f"/api/v2/media/{mid}/transcript?sequence_id={sid}&caption_track_id=t_c2", base_url=BASE).get_json()
    assert out["cancelled_jobs"] == []
    assert _get(u, mid, sid, "t_c1").get_json()["job"]["id"] == j


def test_generate_never_uses_another_tracks_transcript(make_user, worker, tone, fake):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    sid, rev = _sequence(u, pid, mid)
    url = f"/api/v2/sequences/{sid}/captions/from-transcript"
    body = {"base_revision": rev, "audio_track_id": "t_a1", "media_id": mid, "rules": None}
    _start(u, mid, sid, "t_c1")
    drain(worker)
    t1 = _get(u, mid, sid, "t_c1").get_json()["transcript"]["id"]
    ok = u.post(url, base_url=BASE, json={**body, "caption_track_id": "t_c1", "transcript_id": t1})
    assert ok.status_code == 200 and ok.get_json()["transcript_id"] == t1 and ok.get_json()["cues"]
    # track 1's transcript named for track 2: refused
    r = u.post(url, base_url=BASE, json={**body, "caption_track_id": "t_c2", "transcript_id": t1})
    assert r.status_code == 422 and r.get_json()["code"] == "transcript_other_track"
    # no transcript named: track 2 has none of its own and there is none without a track
    r = u.post(url, base_url=BASE, json={**body, "caption_track_id": "t_c2"})
    assert r.status_code == 422 and r.get_json()["code"] == "no_transcript"
    # an unknown transcript id is no transcript
    r = u.post(url, base_url=BASE, json={**body, "caption_track_id": "t_c1", "transcript_id": "f" * 32})
    assert r.status_code == 422 and r.get_json()["code"] == "no_transcript"
    assert u.post(url, base_url=BASE, json={**body, "caption_track_id": "t_c1", "transcript_id": "nope"}).status_code == 400
    # track 2's own transcript is used for track 2
    _start(u, mid, sid, "t_c2")
    drain(worker)
    t2 = _get(u, mid, sid, "t_c2").get_json()["transcript"]["id"]
    r = u.post(url, base_url=BASE, json={**body, "caption_track_id": "t_c2"})
    assert r.status_code == 200 and r.get_json()["transcript_id"] == t2 != t1


def test_session_validation(make_user, worker, tone, fake):
    u, v = make_user(), make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    sid, _ = _sequence(u, pid, mid)
    only_seq = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json={**BODY, "sequence_id": sid})
    assert only_seq.status_code == 400
    assert _start(u, mid, sid, "T_C1").status_code == 400
    assert _start(u, mid, sid, 5).status_code == 400
    assert _start(u, mid, "0" * 32, "t_c1").status_code == 404                       # no such sequence
    other_pid = project(u)
    other_sid, _ = _sequence(u, other_pid, upload(u, other_pid, tone["wav"]))
    assert _start(u, mid, other_sid, "t_c1").status_code == 404                     # another project's sequence
    vpid = project(v)
    vsid, _ = _sequence(v, vpid, upload(v, vpid, tone["wav"]))
    assert _start(u, mid, vsid, "t_c1").status_code == 404                          # another user's sequence
    assert u.get(f"/api/v2/media/{mid}/transcript?sequence_id={sid}", base_url=BASE).status_code == 400
    assert u.delete(f"/api/v2/media/{mid}/transcript?caption_track_id=t_c1", base_url=BASE).status_code == 400
    assert stored(mid) == 0


def test_the_current_client_request_is_accepted_and_stored_under_its_session(make_user, worker, tone, fake):
    """Regression for the owner's report: the exact body the Captions tab sends (the five ASR fields and the
    two session fields, with or without quiet_speech) is accepted, never refused as a schema error; the job
    and its transcript belong to that sequence and track; unknown fields are still refused."""
    import json

    from studio_api.db import connect
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    sid, _ = _sequence(u, pid, mid, tracks=3)
    seven = {"engine": "faster-whisper", "model": "whisper_base", "language": "auto", "quality": "standard",
             "vad_filter": True, "sequence_id": sid, "caption_track_id": "t_c1"}
    r = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=seven)
    assert r.status_code == 202, r.get_data(as_text=True)
    j1 = r.get_json()["job_id"]
    assert r.get_json()["job"]["session"] == {"sequence_id": sid, "caption_track_id": "t_c1"}
    eight = {**seven, "caption_track_id": "t_c2", "quiet_speech": True}
    r2 = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=eight)
    assert r2.status_code == 202, r2.get_data(as_text=True)
    j2 = r2.get_json()["job_id"]
    assert j2 != j1                                                     # another track: its own job
    # the same request again, before the jobs ran: the same job, nothing new queued
    again = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=seven)
    assert again.status_code == 202 and again.get_json()["job_id"] == j1
    c = connect()
    cfg = {row["id"]: json.loads(row["config_json"]) for row in c.execute("SELECT id, config_json FROM jobs WHERE id IN (?, ?)", (j1, j2))}
    c.close()
    assert cfg[j1]["params"]["session"] == {"sequence_id": sid, "caption_track_id": "t_c1"}
    assert cfg[j2]["params"]["session"] == {"sequence_id": sid, "caption_track_id": "t_c2"} and cfg[j2]["params"]["quiet_speech"] is True
    drain(worker)
    one, two = _get(u, mid, sid, "t_c1").get_json(), _get(u, mid, sid, "t_c2").get_json()
    assert one["job"]["id"] == j1 and one["job"]["status"] == "completed"
    assert two["job"]["id"] == j2 and two["job"]["status"] == "completed"
    assert one["transcript"]["session"]["caption_track_id"] == "t_c1"
    assert two["transcript"]["session"]["caption_track_id"] == "t_c2"
    assert one["transcript"]["id"] != two["transcript"]["id"]
    assert _get(u, mid, sid, "t_c3").get_json() == {"transcript": None, "job": None}    # a third track: still clean
    done = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=seven)        # repeated after it finished
    assert done.status_code == 200 and done.get_json()["cached"] is True and done.get_json()["transcript"]["id"] == one["transcript"]["id"]
    assert stored(mid) == 2
    for extra in ({"translate": True}, {"session": "x"}, {"track": "t_c1"}):
        bad = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json={**seven, **extra})
        assert bad.status_code == 400 and "sequence_id and caption_track_id" in bad.get_json()["error"]
    assert u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE,
                  json={k: v for k, v in seven.items() if k != "vad_filter"}).status_code == 400
