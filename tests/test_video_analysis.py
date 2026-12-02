"""Phase 3 / M4: video and audio analysis (plan §6).

  * parsers and rules (pure)
  * calibration: every generated clip with a known defect gives the expected
    finding and severity, and clean clips give no major (or minor) findings —
    with energy-based sound detection, and with Silero VAD when the model file
    is available (AIKINZ_TEST_SILERO=<path to silero_vad v5.1.2 .onnx>)
  * silence parity with the existing detect_silence
  * the job: proxy use, caching per analyser version, dedup, cancel, purge
    races, lane and time limit
  * ownership, CSRF, removed and purged items
"""
import json
import os
import shutil
import threading
import time
from pathlib import Path

import numpy as np
import pytest

import videolib
from calibrate_video_analysis import analyse_file
from conftest import BASE, file_tuple
from processors import VideoProcessor
from studio_api import media_delete, models
from studio_api.db import connect
from studio_api.jobs import procs, repository as repo
from studio_api.jobs.runner import JOB_TYPES, Worker
from studio_api.video import analysis as an, analyze, vad

ANALYZE = ["video.analyze"]
PREP = ["video.prepare"]
SILERO = os.environ.get("AIKINZ_TEST_SILERO")


# ── pure parts ─────────────────────────────────────────────────────────────

def test_range_helpers():
    assert an.merge([(0, 1), (0.5, 2), (3, 4)]) == [(0, 2), (3, 4)]
    assert an.merge([(0, 1), (1.1, 2)], gap=0.2) == [(0, 2)]
    assert an.subtract([(0, 10)], [(2, 3), (5, 6)]) == [(0, 2), (3, 5), (6, 10)]
    assert an.intersect([(0, 5), (8, 12)], [(4, 9)]) == [(4, 5), (8, 9)]
    assert an.total([(0, 1.5), (2, 3)]) == 2.5


LOG = """[Parsed_metadata_2 @ 0] frame:0    pts:0       pts_time:0
[Parsed_metadata_2 @ 0] lavfi.scd.score=0.000
[Parsed_metadata_2 @ 0] frame:90   pts:46080   pts_time:3
[Parsed_metadata_2 @ 0] lavfi.scd.score=41.863
[Parsed_metadata_2 @ 0] frame:91   pts:46592   pts_time:3.0333
[Parsed_metadata_2 @ 0] lavfi.scd.score=12.5
[Parsed_blackdetect_3 @ 0] black_start:3 black_end:5 black_duration:2
[Parsed_freezedetect_4 @ 0] lavfi.freezedetect.freeze_start: 3
[Parsed_freezedetect_4 @ 0] lavfi.freezedetect.freeze_end: 8
[Parsed_freezedetect_4 @ 0] lavfi.freezedetect.freeze_start: 15
[Parsed_silencedetect_7 @ 0] silence_start: -0.01
[Parsed_silencedetect_7 @ 0] silence_end: 1.5 | silence_duration: 1.51
[Parsed_silencedetect_7 @ 0] silence_start: 18.2
[Parsed_cropdetect_6 @ 0] x1:639 x2:0 y1:359 y2:0 w:-638 h:-358 x:640 y:360 pts:6 t:3.000000 crop=-638:-358:640:360
[Parsed_cropdetect_6 @ 0] x1:0 x2:639 y1:45 y2:314 w:640 h:268 x:0 y:46 pts:20 t:10.000000 crop=640:268:0:46
[Parsed_cropdetect_6 @ 0] x1:0 x2:639 y1:45 y2:314 w:640 h:268 x:0 y:46 pts:22 t:11.000000 crop=640:268:0:46
[Parsed_ebur128_8 @ 0] Summary:

  Integrated loudness:
    I:         -21.9 LUFS
    Threshold: -32.0 LUFS

  Loudness range:
    LRA:         4.8 LU

  True peak:
    Peak:      -17.6 dBFS
"""


def test_parsers():
    scores = an.parse_scene_scores(LOG)
    assert scores == [(0.0, 0.0), (3.0, 41.863), (3.0333, 12.5)]
    assert an.scene_cuts(scores) == [(3.0, 41.863)]              # the second frame of the same cut is merged
    assert an.parse_black(LOG) == [(3.0, 5.0)]
    assert an.parse_freeze(LOG, 20.0) == [(3.0, 8.0), (15.0, 20.0)]    # an open freeze runs to the end
    assert an.parse_silence(LOG, 20.0) == [(0.0, 1.5), (18.2, 20.0)]   # negative start clamps; open runs to end
    assert an.parse_ebur128(LOG) == {"integrated_lufs": -21.9, "lra_lu": 4.8, "true_peak_dbtp": -17.6}
    crop = an.parse_crop(LOG, 640, 360, black=[(2.5, 5.0)])
    assert crop["frames"] == 2 and crop["box"] == [0, 45, 640, 270]     # the all-black frame is skipped
    assert round(crop["top"], 3) == 0.125
    assert an.parse_ebur128("no summary")["integrated_lufs"] is None


def test_confirm_cuts_uses_the_correlation_response():
    resp = [0.99] * 100
    resp[49] = 0.05                                     # pair (49, 50) straddles t = 5.0 at 10 fps
    cands = [(5.0, 20.0), (7.0, 15.0)]                  # 7.0 s: a high score but the frames still match (shake)
    assert an.confirm_cuts(cands, resp) == [(5.0, 20.0)]
    assert an.confirm_cuts(cands, []) == cands          # no samples: the score decides


def test_energy_activity_and_noise_rules():
    step = int(1 / an.RMS_WINDOW_S)
    speech_and_pauses = np.array(([-20.0] * step * 2 + [-70.0] * step) * 5)
    st = an.sound_level_stats(speech_and_pauses, None)
    assert st["noise_floor_db"] == pytest.approx(-70.0) and st["snr_db"] == pytest.approx(50.0, abs=0.5)
    steady = np.full(step * 10, -15.0)                  # a steady tone: all sound, noise not measured
    st = an.sound_level_stats(steady, None)
    assert st["active_share"] == 1.0 and st["noise_floor_db"] is None and "no pauses" in st["noise_from"]
    st = an.sound_level_stats(steady, [])               # VAD found no speech
    assert st["noise_floor_db"] is None and "no speech" in st["noise_from"]
    zeros = np.full(step * 10, -120.0)
    assert an.sound_level_stats(zeros, None)["active_share"] == 0.0


def test_clip_meter_counts_samples_at_full_scale():
    m = an.ClipMeter(1000, 2)
    x = np.zeros((1000, 2), dtype="<f4")
    x[100:110, 0] = 1.0                                 # 10 clipped samples in the first 100 ms window
    x[500, 1] = -0.995                                  # ≥ −0.1 dBFS counts (negative too)
    x[600, 1] = 0.98                                    # −0.18 dBFS does not
    data = x.tobytes()
    m.feed(data[:1234])                                 # chunk boundaries inside a frame
    m.feed(data[1234:])
    r = m.result()
    assert r["clipped"] == 11 and r["samples"] == 2000
    assert r["ranges"] == [(0.1, 0.2)]


def test_findings_say_energy_based_and_never_speech_without_vad():
    m = {"duration_s": 10, "has_video": False, "has_audio": True,
         "sound": {"silence": [], "loudness": {"integrated_lufs": -16, "lra_lu": 3, "true_peak_dbtp": -2},
                   "clipping": {"share": 0, "ranges": []}, "levels": {},
                   "levels_stats": {"noise_floor_db": -70, "snr_db": 50, "noise_from": "pauses",
                                    "active_ranges": [(0, 8)], "active_share": 0.8},
                   "speech_engine": "energy"}}
    fs = {f.id: f for f in an.findings_for(m)}
    assert "speech" not in fs
    assert "energy-based" in fs["sound_activity"].title and "not speech detection" in fs["sound_activity"].detail
    assert fs["sound_ok"].severity == "good"
    for f in fs.values():
        assert 0.0 <= f.confidence <= 1.0


def _meter_with(dx, resp):
    m = an.ShakeMeter.__new__(an.ShakeMeter)
    m.w, m.h, m.fps, m.unreliable = 160, 90, 10, 0
    m.dx, m.dy, m.resp = list(dx), [0.0] * len(dx), list(resp)
    return m


def test_shake_only_trusts_windows_whose_frames_match():
    rng = np.random.default_rng(0)
    jitter = rng.normal(0, 3, 200)                   # ±3 px of 160 per 0.1 s: clearly shaky
    good = _meter_with(jitter, [0.97] * 200).result()
    assert good["reliable_share"] == 1.0 and good["rms_pct"] > an.SHAKE_MAJOR
    # the same motion measured on frames that barely match (water, crowds): not trusted
    weak = _meter_with(jitter, [0.6] * 200).result()
    assert weak["reliable_share"] == 0.0 and weak["rms_pct"] is None and weak["rms_all_pct"] > an.SHAKE_MAJOR
    # half the windows trusted: only those count
    mixed = _meter_with(np.r_[np.zeros(100), jitter[:100]], [0.97] * 100 + [0.6] * 100).result()
    assert mixed["reliable_share"] == 0.5 and mixed["rms_pct"] < 0.05


def test_unreliable_shake_is_reported_as_unmeasured_not_as_shake():
    base = {"duration_s": 20, "has_video": True, "has_audio": False,
            "picture": {"scenes": [], "black": [], "frozen": [], "letterbox": None}}
    weak = _meter_with(np.random.default_rng(1).normal(0, 3, 200), [0.6] * 200).result()
    fs = {f.id: f for f in an.findings_for({**base, "picture": {**base["picture"], "shake": weak}})}
    assert "shake" not in fs and fs["shake_unmeasured"].severity == "info"
    assert "could not be checked" in fs["picture_ok"].detail


def test_heuristic_confidence_is_bounded():
    assert an.heuristic_confidence(0.3, 0.3, 1) == 0.5
    assert an.heuristic_confidence(10, 0.3, 1) == 0.95


def test_vad_speech_ranges_follow_silero_rules():
    p = np.zeros(200, dtype=np.float32)
    p[10:60] = 0.9                                       # 1.6 s of speech
    p[62:64] = 0.9                                       # a 64 ms blip after a 64 ms gap: same segment
    p[100:104] = 0.9                                     # 128 ms alone: shorter than 250 ms, dropped
    r = vad.speech_ranges(p)
    assert len(r) == 1 and r[0][0] == pytest.approx(10 * 0.032 - 0.03, abs=1e-3)


def test_silero_is_allow_listed_and_pinned():
    spec = models.MODELS["silero_vad"]
    assert spec.url.startswith("https://github.com/snakers4/silero-vad/raw/v5.1.2/")
    assert len(spec.sha256) == 64 and spec.size_bytes == 2327524 and "MIT" in spec.license
    assert set(spec.hosts) <= {"github.com", "raw.githubusercontent.com"}


# ── calibration on generated clips ─────────────────────────────────────────

@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("m4clips")
    return d, {name: videolib.build(name, d) for name in videolib.CLIPS}


def _check(result, must, must_not):
    got = {f["id"]: f["severity"] for f in result["findings"]}
    for k, sev in must.items():
        assert got.get(k) == sev, f"expected {k}={sev}, got {got}"
    for k in must_not:
        assert k not in got, f"unexpected {k}: {got}"
    unexpected_major = [k for k, v in got.items() if v == "major" and k not in must]
    assert not unexpected_major, got
    for f in result["findings"]:
        assert set(f) >= {"severity", "ranges", "metric", "confidence", "title", "detail"}
        assert f["confidence"] <= 0.95 or f["severity"] in ("good", "info") or f["id"] == "hdr"
    return got


@pytest.mark.parametrize("name", list(videolib.CLIPS))
def test_generated_clip_energy_based(built, name, tmp_path):
    d, paths = built
    _fn, must, must_not = videolib.CLIPS[name]
    r = analyse_file(paths[name], tmp_path)
    got = _check(r, must, must_not)
    if "sound" in r["measurements"]:
        assert r["speech_engine"] == "energy" and "speech" not in got


def test_clean_clip_has_nothing_to_fix(built, tmp_path):
    r = analyse_file(built[1]["clean"], tmp_path)
    assert r["summary"]["issues"] == 0 and r["summary"]["headline"] == "Nothing to fix"


def test_known_defect_positions_are_reported(built, tmp_path):
    d, paths = built
    find = lambda r, k: next(f for f in r["findings"] if f["id"] == k)   # noqa: E731
    r = analyse_file(paths["black"], tmp_path)
    (s, e), = find(r, "black")["ranges"]
    assert abs(s - 8) < 0.1 and abs(e - 11.5) < 0.1
    r = analyse_file(paths["frozen"], tmp_path)
    (s, e), = find(r, "frozen")["ranges"]
    # an encoded freeze is reported up to ~0.65 s late: x264 keeps refining the held
    # picture for a few frames, above the −50 dB tolerance (−40 dB flags camera noise)
    assert 8.0 <= s <= 8.7 and abs(e - 12) < 0.15
    r = analyse_file(paths["dead_air"], tmp_path)
    (s, e), = find(r, "dead_air")["ranges"]
    assert abs(s - 8) < 0.3 and abs(e - 11.5) < 0.3
    r = analyse_file(paths["scenes"], tmp_path)
    cuts = [a for a, _b in find(r, "scenes")["ranges"]]
    assert [round(c) for c in cuts] == [5, 10, 15]
    r = analyse_file(paths["level_jump"], tmp_path)
    jumps = find(r, "level_jumps")["ranges"]
    assert jumps[0][0] >= 6 and jumps[-1][1] <= 17
    r = analyse_file(paths["letterbox"], tmp_path)
    assert find(r, "letterbox")["metric"]["value"] == pytest.approx(112 / 720 * 100, abs=1.0)


def test_silence_matches_the_existing_detect_silence(built, tmp_path):
    """Same filter, parameters and rules: the gaps between detect_silence's
    padded non-silent segments are exactly analysis' silences (± padding)."""
    path = built[1]["long_silence"]
    r = analyse_file(path, tmp_path)
    sil = next(f for f in r["findings"] if f["id"] == "silence")["ranges"]
    segs = VideoProcessor.detect_silence(str(path))
    gaps = [(a["end"] - 0.1, b["start"] + 0.1) for a, b in zip(segs, segs[1:])]   # segments are padded outwards
    inner = [s for s in sil if s[0] > 0.05 and s[1] < r["duration_s"] - 0.05]
    assert len(gaps) == len(inner)
    for (gs, ge), (s, e) in zip(gaps, inner):
        assert abs(gs - s) < 0.01 and abs(ge - e) < 0.01


@pytest.fixture
def silero(monkeypatch, tmp_path):
    if not SILERO or not Path(SILERO).is_file():
        pytest.skip("AIKINZ_TEST_SILERO not set (Silero VAD model file)")
    d = tmp_path / "models"
    d.mkdir()
    shutil.copy(SILERO, d / models.MODELS["silero_vad"].filename)
    monkeypatch.setattr(models, "models_dir", lambda: d)
    assert vad.available()          # size and SHA-256 match the pinned model


@pytest.mark.parametrize("name", ["clean", "long_silence", "noisy", "hiss", "tone_wav", "speech_wav", "dead_air"])
def test_generated_clip_with_silero_vad(built, silero, name, tmp_path):
    _fn, must, must_not = videolib.CLIPS[name]
    r = analyse_file(built[1][name], tmp_path)
    got = _check(r, must, must_not)
    assert r["speech_engine"] == vad.ENGINE and "speech" in got and "sound_activity" not in got
    share = r["measurements"]["sound"]["active_share"]
    if name == "tone_wav":
        assert share == 0.0                              # a tone is sound, not speech
    else:
        assert 0.55 < share < 0.85


def test_vad_finds_the_long_pause(built, silero, tmp_path):
    r = analyse_file(built[1]["long_silence"], tmp_path)
    speech = next(f for f in r["findings"] if f["id"] == "speech")["ranges"]
    assert not any(s < 11.0 and e > 8.6 for s, e in speech)    # nothing inside the 8–11.5 s pause


def test_model_with_a_wrong_hash_is_not_used(monkeypatch, tmp_path):
    d = tmp_path / "models"
    d.mkdir()
    (d / models.MODELS["silero_vad"].filename).write_bytes(b"x" * models.MODELS["silero_vad"].size_bytes)
    monkeypatch.setattr(models, "models_dir", lambda: d)
    assert not vad.available()


# ── the job and the API ────────────────────────────────────────────────────

@pytest.fixture
def worker():
    w = Worker()
    yield w
    w.conn.close()


def drain(w, types):
    ran = []
    while (row := repo.claim_next(w.conn, include_types=types)) is not None:
        w.run_one(row)
        ran.append(row["id"])
    return ran


def project(u, name="M4"):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]["id"]


def test_job_type_is_light_lane_data_only():
    jt = JOB_TYPES["video.analyze"]
    assert jt.lane == "light" and jt.output_kind == "data"
    assert "video.analyze" in media_delete.CACHE_JOB_TYPES


def test_analyze_flow_uses_the_proxy_and_caches(make_user, worker, built, monkeypatch):
    monkeypatch.setenv("AIKINZ_AUTO_PREPARE", "1")
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, built[1]["black"])
    drain(worker, PREP)
    assert u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()["analysis"] is None
    r = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    assert r.status_code == 202 and r.get_json()["job"]["status"] == "queued"
    jid = r.get_json()["job_id"]
    assert u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"] == jid   # dedup
    drain(worker, ANALYZE)
    body = u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()
    a = body["analysis"]
    assert body["job"]["status"] == "completed" and a["analyzer_version"] == an.ANALYZER_VERSION
    assert a["ran_on"] == {"picture": "proxy", "sound": "original"}
    assert {f["id"]: f["severity"] for f in a["findings"]}["black"] == "major"
    assert "not calibrated probabilities" in a["note"]
    assert a["timings"]["total_s"] > 0
    # cached: no new job unless forced
    r = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    assert r.status_code == 200 and r.get_json()["cached"] is True
    r = u.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE)
    assert r.status_code == 202 and r.get_json()["job_id"] != jid
    drain(worker, ANALYZE)
    assert worker.conn.execute("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", (mid,)).fetchone()[0] == 1


def test_without_a_proxy_the_original_is_analysed(make_user, worker, built):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, built[1]["clean"])                # auto-prepare is off in tests
    u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    drain(worker, ANALYZE)
    a = u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()["analysis"]
    assert a["ran_on"]["picture"] == "original" and a["summary"]["issues"] == 0


def test_new_analyser_version_is_a_cache_miss(make_user, worker, built, monkeypatch):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, built[1]["speech_wav"])
    u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    drain(worker, ANALYZE)
    assert u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()["analysis"] is not None
    monkeypatch.setattr(an, "ANALYZER_VERSION", an.ANALYZER_VERSION + 1)
    assert u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()["analysis"] is None
    assert u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).status_code == 202


def test_analysis_is_owner_only(make_user, anon, worker, built):
    a, b = make_user(), make_user()
    pid = project(a)
    mid = upload(a, pid, built[1]["speech_wav"])
    a.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    jid = analyze.active_job(worker.conn, a.id, mid)["id"]
    drain(worker, ANALYZE)
    # another user: 404 everywhere (no existence leak), cannot queue, read, or see the job
    assert b.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code == 404
    assert b.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).status_code == 404
    assert b.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE).status_code == 404
    assert b.get(f"/api/v2/jobs/{jid}", base_url=BASE).status_code == 404
    assert b.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 404
    # not logged in
    assert anon.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code in (401, 302)
    # CSRF and Origin are required for queueing
    r = a.client.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE)
    assert r.status_code in (400, 403)
    r = a.client.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE,
                      headers={"X-CSRFToken": a.token, "Origin": "http://evil.example"})
    assert r.status_code in (400, 403)
    # the stored row belongs to its owner only
    assert worker.conn.execute("SELECT owner_user_id FROM video_analyses WHERE media_id=?", (mid,)).fetchone()[0] == a.id


def test_images_and_bad_ids_are_refused(make_user, media):
    u = make_user()
    pid = project(u)
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(media["image"])},
               content_type="multipart/form-data")
    mid = r.get_json()["media"]["id"]
    assert u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).status_code == 404
    assert u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code == 404
    assert u.get("/api/v2/media/../../etc/video-analysis", base_url=BASE).status_code == 404
    assert u.post("/api/v2/media/" + "z" * 32 + "/video-analyze", base_url=BASE).status_code == 404


def test_removed_item_can_be_read_but_not_analysed_purged_is_gone(make_user, worker, built):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, built[1]["speech_wav"])
    u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    drain(worker, ANALYZE)
    assert u.delete(f"/api/v2/media/{mid}", base_url=BASE).status_code == 200          # remove (soft)
    assert u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()["analysis"] is not None
    assert u.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE).status_code == 404
    assert u.post(f"/api/v2/media/{mid}/restore", base_url=BASE).status_code == 200
    assert u.delete(f"/api/v2/media/{mid}?permanent=1", base_url=BASE).status_code == 200
    assert u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code == 404
    assert worker.conn.execute("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", (mid,)).fetchone()[0] == 0


def test_purge_cancels_a_queued_analysis_instead_of_blocking(make_user, worker, built):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, built[1]["speech_wav"])
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    r = u.delete(f"/api/v2/media/{mid}?permanent=1", base_url=BASE)
    assert r.status_code == 200, r.get_json()
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "cancelled"
    assert drain(worker, ANALYZE) == []


def test_purge_during_analysis_stores_nothing(make_user, worker, built, monkeypatch):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, built[1]["speech_wav"])
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    real = analyze.JOB.handler

    def handler_then_purge(ctx):
        out = real(ctx)
        c = connect()
        try:
            media_delete.purge_media(c, u.id, mid)
        finally:
            c.close()
        return out
    monkeypatch.setattr(analyze.JOB, "handler", handler_then_purge)
    drain(worker, ANALYZE)
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] in ("cancelled", "failed")
    assert worker.conn.execute("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", (mid,)).fetchone()[0] == 0


def test_commit_refuses_a_purged_file_without_a_cancel_flag(make_user, worker, built, monkeypatch):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, built[1]["speech_wav"])
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    real = analyze.JOB.handler

    def handler_then_mark(ctx):
        out = real(ctx)
        c = connect()
        try:
            c.execute("UPDATE media_assets SET deleted_at='x', purged_at='x' WHERE id=?", (mid,))
        finally:
            c.close()
        return out
    monkeypatch.setattr(analyze.JOB, "handler", handler_then_mark)
    drain(worker, ANALYZE)
    row = worker.conn.execute("SELECT status, error_summary FROM jobs WHERE id=?", (jid,)).fetchone()
    assert row["status"] == "failed" and "deleted" in row["error_summary"]
    assert worker.conn.execute("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", (mid,)).fetchone()[0] == 0


@pytest.fixture(scope="module")
def long_clip(tmp_path_factory):
    d = tmp_path_factory.mktemp("m4long")
    out = d / "long.mp4"
    videolib.ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=120", "-f", "lavfi", "-i", "sine=f=300:d=120",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out))
    return out


def test_cancel_during_analysis_kills_only_its_ffmpeg_and_stores_nothing(make_user, worker, long_clip):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, long_clip)
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    row = repo.claim_next(worker.conn, include_types=ANALYZE)
    t = threading.Thread(target=worker.run_one, args=(row,))
    t.start()
    c = connect()
    try:
        for _ in range(400):
            if procs.active_count(jid) > 0:
                break
            time.sleep(0.02)
        assert procs.active_count(jid) == 1
        assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
        t.join(timeout=60)
        assert c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "cancelled"
        assert procs.active_count(jid) == 0
        assert c.execute("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", (mid,)).fetchone()[0] == 0
    finally:
        c.close()


def test_time_limit_scales_with_duration(make_user, worker, long_clip):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, long_clip)
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    from studio_api.jobs.runner import JobContext
    row = worker.conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    assert analyze.JOB.max_runtime_s(JobContext(worker, row)) == 900 + 240


def test_stream_helper_honours_cancel_of_its_own_job_only():
    """run_ffmpeg_stream: the process is registered under its job; cancelling
    another job id does not touch it; its own cancel stops it."""
    from processors import FFMPEG
    started = threading.Event()
    stop = threading.Event()
    got = []
    err = []

    def run():
        try:
            procs.run_ffmpeg_stream("job-A", FFMPEG, ["-re", "-f", "lavfi", "-i", "sine=d=600", "-f", "s16le", "pipe:1"],
                                    chunk_bytes=4096, on_chunk=lambda b: (got.append(len(b)), started.set()),
                                    is_cancelled=stop.is_set)
        except procs.JobCancelled:
            err.append("cancelled")
    th = threading.Thread(target=run)
    th.start()
    assert started.wait(10)
    procs.kill_job("job-B")                        # someone else's cancel
    time.sleep(0.3)
    assert procs.active_count("job-A") == 1
    stop.set()
    th.join(10)
    assert err == ["cancelled"] and procs.active_count("job-A") == 0


def test_scene_finding_reports_highest_score_not_cut_count():
    """The scenes finding's measured value is the highest scene-change score
    (compared with the score threshold), not the number of cuts; rejected
    high-scoring moments are explained."""
    base = {"duration_s": 20, "has_video": True, "has_audio": False}
    still = _meter_with(np.zeros(200), [0.97] * 200).result()
    pic = {"scenes": [], "black": [], "frozen": [], "letterbox": None, "shake": still,
           "scene_score_max": 14.26, "scene_candidates": 2}
    f = {x.id: x for x in an.findings_for({**base, "picture": pic})}["scenes"]
    assert f.metric["value"] == 14.3 and f.metric["unit"] == "highest scene-change score"
    assert "2 high-scoring moments were camera or subject motion, not a cut" in f.detail
    calm = {x.id: x for x in an.findings_for({**base, "picture": {**pic, "scene_score_max": 3.0,
                                                                   "scene_candidates": 0}})}["scenes"]
    assert calm.metric["value"] == 3.0 and "high-scoring" not in calm.detail
    cut = {x.id: x for x in an.findings_for({**base, "picture": {**pic, "scenes": [(5.0, 40.0)],
                                                                  "scene_score_max": 40.0,
                                                                  "scene_candidates": 1}})}["scenes"]
    assert cut.title == "1 scene change" and cut.metric["value"] == 40.0
