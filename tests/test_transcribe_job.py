"""
video.transcribe with a FAKE engine (PHASE3_M6_PLAN.md §10.2; always run):
the real job, the real child process (asr_worker.py, started with -I and a
minimal environment), real FFmpeg decoding and the real merge — only the
speech engine inside the child is replaced (AIKINZ_ASR_FAKE_ENGINE).

  * availability: no package → engine_unavailable; package but no model →
    model_not_installed; other versions → untested_combination, unless
    AIKINZ_ASR_ALLOW_UNTESTED=1 (then it runs and is labelled)
  * request key: same request → same job / stored transcript; a changed
    parameter → new; a changed bundle digest → new
  * real progress (monotonic, 100 only on commit); cancel during decoding and
    during transcription (the child is gone, nothing stored, another user's
    job untouched); the time limit kills the child; a native crash fails
    only that job
  * bad child output: malformed, NaN, backwards, over-long text → failed,
    nothing stored
  * purge during the job; purge and project delete remove transcripts
  * clear versus commit, both orders
  * block offsets, the merge summary through the API, and owner checks
"""
import ctypes
import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

from conftest import BASE, ORIGIN, file_tuple
from studio_api import models
from studio_api.db import connect
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker
from studio_api.video import asr, transcribe as tr

TYPE = [tr.TYPE]

FAKE = r'''
import json, os, sys, time
from pathlib import Path
CTRL = json.loads((Path(__file__).with_name("fake_control.json")).read_text())
VERSIONS = {"fake": "1"}

def _raw(obj_text):
    sys.stdout.write(obj_text + "\n"); sys.stdout.flush()

def speech(audio, req, block):
    # language check hook: CTRL["detect"] = {"probs": {...}, "from_block": k}
    if CTRL.get("reqfile"):
        Path(CTRL["reqfile"]).write_text(json.dumps({"vad_parameters": req.get("vad_parameters"),
                                                     "language": req["language"],
                                                     "languages": len(req.get("languages") or [])}))
    d = CTRL.get("detect")
    if not d or block < d.get("from_block", 0):
        return audio[:0]
    return audio

def language_probs(window, block):
    return CTRL["detect"]["probs"]

def transcribe(audio, language, req, block, block_start_s):
    mode = CTRL.get("mode", "ok")
    Path(CTRL["pidfile"]).write_text(str(os.getpid()))
    if CTRL.get("langlog"):
        with open(CTRL["langlog"], "a") as fh:
            fh.write(str(language) + chr(10))
    dur = len(audio) / 16000.0
    if mode == "hang":
        time.sleep(600)
    if mode == "crash":
        import ctypes
        ctypes.string_at(0)              # access violation: a native crash
    if mode == "malformed" and block == 0:
        _raw("this is not json")
    if mode == "nan" and block == 0:
        _raw('{"type":"segment","block":0,"start":0,"end":500,"text":"x","avg_logprob":NaN,"no_speech_prob":0.1,"words":[[0,500," x",0.9]]}')
    if mode == "backwards" and block == 0:
        _raw('{"type":"segment","block":0,"start":2000,"end":2500,"text":"a","avg_logprob":-0.1,"no_speech_prob":0.1,"words":[[2000,2500," a",0.9]]}')
        _raw('{"type":"segment","block":0,"start":1000,"end":1500,"text":"b","avg_logprob":-0.1,"no_speech_prob":0.1,"words":[[1000,1500," b",0.9]]}')
    segs = []
    t = 0.2
    words = []
    while t + 0.3 < dur:
        T = block_start_s + t                          # absolute time, encoded in the word
        name = "w%d" % int(round(T * 10))
        if mode == "disagree" and block == 1 and T < CTRL.get("overlap_end", 0):
            name = "z" + name
        if mode == "unicode":
            name += "你好♪😀"          # 你好♪😀: none of these is in cp1252
        if mode == "traditional":
            name += "這並不是後來"      # Traditional characters, as Whisper often writes Mandarin
        words.append((t, t + 0.3, " " + name, 0.9))
        if len(words) == 5:
            text = "".join(w[2] for w in words)
            if mode == "long_text":
                text = "x" * 2001
            segs.append({"text": text, "avg_logprob": -0.2, "no_speech_prob": 0.02, "words": words})
            words = []
        t += 0.5
    if words:
        segs.append({"text": "".join(w[2] for w in words), "avg_logprob": -0.2, "no_speech_prob": 0.02, "words": words})

    def gen():
        for s in segs:
            if mode == "slow":
                time.sleep(0.4)
            yield s
    return gen(), {"language": "en", "probability": 0.98}
'''


# ── fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def fake(tmp_path, monkeypatch):
    d = tmp_path / "fake_asr"
    d.mkdir()
    (d / "fake_engine.py").write_text(FAKE, encoding="utf-8")
    ctrl = {"mode": "ok", "pidfile": str(d / "pid.txt")}

    def set_mode(mode, **kw):
        ctrl.update(mode=mode, **kw)
        (d / "fake_control.json").write_text(json.dumps(ctrl), encoding="utf-8")
    set_mode("ok")
    monkeypatch.setenv("AIKINZ_ASR_FAKE_ENGINE", str(d / "fake_engine.py"))
    monkeypatch.setattr(asr, "_version", lambda dist: asr.TESTED.get(dist))
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    monkeypatch.setattr(asr, "model_info", lambda engine, model: (
        {"path": str(model_dir), "digest": models.bundle_digest(models.BUNDLES[model])}
        if model in models.BUNDLES else None))
    set_mode.dir = d
    set_mode.pidfile = d / "pid.txt"
    return set_mode


@pytest.fixture(scope="module")
def tone(tmp_path_factory):
    from processors import FFMPEG
    d = tmp_path_factory.mktemp("asrsrc")
    out = d / "speechlike.wav"
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=330:d=25",
                    "-ar", "48000", "-ac", "2", str(out)], check=True)
    silent = d / "picture_only.mp4"
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:d=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)], check=True)
    return {"wav": out, "silent": silent}


@pytest.fixture
def worker():
    w = Worker()
    yield w
    drain(w)
    w.conn.close()


def drain(w):
    while (row := repo.claim_next(w.conn, include_types=TYPE)) is not None:
        w.run_one(row)


def project(u):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": "ASR", "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]["id"]


BODY = {"engine": "faster-whisper", "model": "whisper_base", "language": "auto", "quality": "standard",
        "vad_filter": True}


def start(u, mid, **kw):
    return u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json={**BODY, **kw})


def stored(mid):
    c = connect()
    n = c.execute("SELECT COUNT(*) FROM transcripts WHERE media_id=?", (mid,)).fetchone()[0]
    c.close()
    return n


def job(w, jid):
    return w.conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()


def alive(pid: int) -> bool:
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000 | 0x00100000, False, pid)       # QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    if not h:
        return False
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return code.value == 259                                  # STILL_ACTIVE


# ── availability ───────────────────────────────────────────────────────────

def test_no_package_is_unavailable(make_user, tone, monkeypatch):
    monkeypatch.setattr(asr, "_version", lambda dist: None)
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    st = u.get("/api/v2/video/transcription", base_url=BASE).get_json()
    assert st["status"] == "unavailable" and "not installed" in st["reason"]
    assert len(st["languages"]) == 99
    r = start(u, mid)
    assert r.status_code == 422 and r.get_json()["code"] == "engine_unavailable"


def test_package_but_no_model(make_user, tone, monkeypatch):
    monkeypatch.setattr(asr, "_version", lambda dist: asr.TESTED.get(dist))
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    st = u.get("/api/v2/video/transcription", base_url=BASE).get_json()
    assert st["status"] == "unavailable" and "no Whisper model" in st["reason"]
    assert {m["name"] for m in st["models"]} == {"whisper_tiny", "whisper_base", "whisper_small", "whisper_large_v3_turbo"}
    r = start(u, mid)
    assert r.status_code == 422 and r.get_json()["code"] == "model_not_installed"


def test_other_versions_refused_unless_allowed_then_labelled(make_user, worker, tone, fake, monkeypatch):
    monkeypatch.setattr(asr, "_version", lambda dist: "4.9.1" if dist == "ctranslate2" else asr.TESTED.get(dist))
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    r = start(u, mid)
    assert r.status_code == 422 and r.get_json()["code"] == "untested_combination"
    assert "ctranslate2 4.9.1 ≠ 4.9.0" in r.get_json()["error"]
    monkeypatch.setenv("AIKINZ_ASR_ALLOW_UNTESTED", "1")
    st = u.get("/api/v2/video/transcription", base_url=BASE).get_json()
    assert st["status"] == "untested" and st["reason"].startswith("Untested combination")
    assert start(u, mid).status_code == 202
    drain(worker)
    t = u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()["transcript"]
    assert t["result"]["untested_combination"] is True


def test_no_audio_is_422(make_user, tone, fake):
    u = make_user()
    mid = upload(u, project(u), tone["silent"])
    r = start(u, mid)
    assert r.status_code == 422 and r.get_json()["code"] == "no_audio"


# ── request key ────────────────────────────────────────────────────────────

def test_same_request_same_job_then_stored_transcript(make_user, worker, tone, fake):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    a = start(u, mid)
    b = start(u, mid)
    assert a.status_code == b.status_code == 202 and a.get_json()["job_id"] == b.get_json()["job_id"]
    drain(worker)
    c = start(u, mid)
    assert c.status_code == 200 and c.get_json()["cached"] is True
    t = c.get_json()["transcript"]
    assert t["model_digest"] == models.bundle_digest(models.BUNDLES["whisper_base"])
    assert t["result"]["model_digest"] == t["model_digest"]
    assert t["result"]["word_timestamps"] is True


def test_text_outside_the_ansi_code_page_survives_the_child(make_user, worker, tone, fake):
    """Owner report (S4): a real recording failed with "UnicodeEncodeError:
    'charmap' codec can't encode characters" because the child (-I ignores
    PYTHONIOENCODING) wrote its pipe in cp1252. The real child process now
    writes UTF-8 whatever the words are."""
    fake("unicode")
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    drain(worker)
    assert job(worker, jid)["status"] == "completed", job(worker, jid)
    t = u.get(f"/api/v2/media/{mid}/transcript").get_json()["transcript"]
    words = [w for s in t["result"]["segments"] for w in s["words"]]
    assert words and all("你好♪😀" in w["word"] for w in words)


def test_a_changed_parameter_is_a_new_job(make_user, worker, tone, fake):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    a = start(u, mid).get_json()["job_id"]
    b = start(u, mid, quality="fast").get_json()["job_id"]
    c = start(u, mid, language="en").get_json()["job_id"]
    assert len({a, b, c}) == 3
    drain(worker)
    assert stored(mid) == 3


def test_a_changed_bundle_digest_is_a_new_key(make_user, worker, tone, fake, monkeypatch):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    k1 = tr.request_key(tr.request_params(mid, "faster-whisper", "whisper_base", "auto", "standard", True))
    assert start(u, mid).status_code == 202
    drain(worker)
    assert start(u, mid).status_code == 200
    b = models.BUNDLES["whisper_base"]
    files = tuple(models.ModelFile(f.name, f.size, ("0" * 64 if f.name == "model.bin" else f.sha256)) for f in b.files)
    monkeypatch.setitem(models.BUNDLES, "whisper_base", models.ModelBundle(**{**b.__dict__, "files": files}))
    k2 = tr.request_key(tr.request_params(mid, "faster-whisper", "whisper_base", "auto", "standard", True))
    assert k1 != k2
    r = start(u, mid)
    assert r.status_code == 202                               # not the stored transcript
    drain(worker)
    assert stored(mid) == 2


def test_engine_versions_are_part_of_the_key(make_user, tone, fake, monkeypatch):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    k1 = tr.request_key(tr.request_params(mid, "faster-whisper", "whisper_base", "auto", "standard", True))
    monkeypatch.setenv("AIKINZ_ASR_ALLOW_UNTESTED", "1")
    monkeypatch.setattr(asr, "_version", lambda dist: "1.2.2" if dist == "faster-whisper" else asr.TESTED.get(dist))
    k2 = tr.request_key(tr.request_params(mid, "faster-whisper", "whisper_base", "auto", "standard", True))
    assert k1 != k2


def test_engine_changed_after_queueing_fails_the_job(make_user, worker, tone, fake, monkeypatch):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    monkeypatch.setenv("AIKINZ_ASR_ALLOW_UNTESTED", "1")
    monkeypatch.setattr(asr, "_version", lambda dist: "1.2.2" if dist == "faster-whisper" else asr.TESTED.get(dist))
    drain(worker)
    assert job(worker, jid)["status"] == "failed" and "versions changed" in job(worker, jid)["error_summary"]
    assert stored(mid) == 0


# ── the result ─────────────────────────────────────────────────────────────

def test_progress_is_monotonic_and_100_only_on_commit(make_user, worker, tone, fake):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    seen = []
    real = repo.set_progress

    def spy(conn, job_id, pct, step=None):
        if job_id == jid:
            seen.append(pct)
        return real(conn, job_id, pct, step)
    import studio_api.jobs.runner as runner
    runner.repo.set_progress = spy
    try:
        drain(worker)
    finally:
        runner.repo.set_progress = real
    assert seen == sorted(seen) and len(seen) >= 5
    assert max(seen) < 100
    assert job(worker, jid)["status"] == "completed" and job(worker, jid)["progress"] == 100


def test_block_offsets_and_merge_with_small_blocks(make_user, worker, tone, fake, monkeypatch):
    monkeypatch.setattr(asr, "BLOCK_STRIDE_S", 10)
    monkeypatch.setattr(asr, "BLOCK_OVERLAP_S", 3)
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    assert start(u, mid).status_code == 202
    drain(worker)
    res = u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()["transcript"]["result"]
    assert len(res["blocks"]) == 3
    words = [w for s in res["segments"] for w in s["words"]]
    names = [w["word"].strip() for w in words]
    assert len(names) == len(set(names))                       # no duplicate
    for w in words:                                            # each word's time equals what its name encodes
        assert abs(w["start"] - int(w["word"].strip()[1:]) / 10) <= 0.001 or w.get("clamped")
        assert w["end"] > w["start"]
    expected = {f"w{int(round((0.2 + 0.5 * k) * 10))}" for k in range(60) if 0.2 + 0.5 * k + 0.3 < 25}
    assert set(names) == expected                              # no loss
    assert res["stats"]["boundary_flags"] == 0 and all(b["reliable"] for b in res["blocks"])
    assert res["language"] == "en" and res["language_probability"] == pytest.approx(0.98)
    for s in res["segments"]:
        assert s["text"] == "".join(w["word"] for w in s["words"]).strip()


def test_uncertain_boundary_is_reported_through_the_api(make_user, worker, tone, fake, monkeypatch):
    monkeypatch.setattr(asr, "BLOCK_STRIDE_S", 10)
    monkeypatch.setattr(asr, "BLOCK_OVERLAP_S", 3)
    fake("disagree", overlap_end=13.0)
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    assert start(u, mid).status_code == 202
    drain(worker)
    res = u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()["transcript"]["result"]
    b = res["blocks"][0]
    # the fake's words have gaps, so a joint-gap cut is found, but every
    # candidate drops words only one block heard: flagged, never reliable
    assert b["cut_method"].endswith("_uncertain") and b["reliable"] is False and b["uncertain_words"]
    assert res["stats"]["boundary_flags"] >= 1
    sm = res["summary"]
    assert sm["uncertain_boundaries"] == res["stats"]["boundary_flags"]
    assert sm["boundaries"][0]["message"].startswith("Uncertain join near 0:1")
    assert sum(sm["totals"].values()) == sum(len(x["uncertain_words"]) for x in res["blocks"])
    # the cue made over that time carries an "uncertain join" warning
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "C"}).get_json()
    sid, tl = s["sequence"]["id"], s["timeline"]
    tl["tracks"][1]["items"] = [{"id": "c_a1", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": 25_000_000}]
    rev = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                json={"base_revision": 1, "timeline": tl, "reason": "manual"}).get_json()["revision"]
    r = u.post(f"/api/v2/sequences/{sid}/captions/from-transcript", base_url=BASE,
               json={"base_revision": rev, "audio_track_id": "t_a1", "caption_track_id": "t_c1", "media_id": mid,
                     "rules": None})
    assert r.status_code == 200
    assert any(x["code"] == "uncertain_join" for x in r.get_json()["report"])


# ── cancel, time limit, crash, bad output ──────────────────────────────────

def test_cancel_during_transcription_kills_the_child_and_spares_others(make_user, worker, tone, fake):
    fake("slow")
    u, v = make_user(), make_user()
    mid = upload(u, project(u), tone["wav"])
    other = upload(v, project(v), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    ojid = start(v, other).get_json()["job_id"]
    box = {}

    def cancel_when_running():
        for _ in range(300):
            if fake.pidfile.exists():
                box["pid"] = int(fake.pidfile.read_text())
                break
            time.sleep(0.05)
        time.sleep(0.3)
        box["status"] = u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code
    t = threading.Thread(target=cancel_when_running)
    t.start()
    row = repo.claim_next(worker.conn, include_types=TYPE)
    assert row["id"] == jid
    worker.run_one(row)
    t.join(10)
    assert box["status"] == 200
    assert job(worker, jid)["status"] == "cancelled" and stored(mid) == 0
    time.sleep(0.3)
    assert not alive(box["pid"])
    fake("ok")
    drain(worker)                                             # the other user's job still runs to completion
    assert job(worker, ojid)["status"] == "completed" and stored(other) == 1


def test_cancel_during_decoding_never_starts_the_child(make_user, worker, tone, fake, monkeypatch):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    from studio_api.jobs import procs
    real = procs.run_ffmpeg

    def cancel_then_decode(job_id, *a, **kw):
        assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
        return real(job_id, *a, **kw)
    monkeypatch.setattr(procs, "run_ffmpeg", cancel_then_decode)
    drain(worker)
    assert job(worker, jid)["status"] == "cancelled" and stored(mid) == 0
    assert not fake.pidfile.exists()


def test_time_limit_kills_the_child(make_user, worker, tone, fake, monkeypatch):
    fake("hang")
    monkeypatch.setattr(asr, "time_limit_s", lambda model, d: 6)
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    t0 = time.monotonic()
    drain(worker)
    assert time.monotonic() - t0 < 30
    j = job(worker, jid)
    assert j["status"] == "failed" and "time limit" in j["error_summary"]
    assert stored(mid) == 0
    time.sleep(0.3)
    assert not alive(int(fake.pidfile.read_text()))


@pytest.mark.parametrize("mode,msg", [("malformed", "malformed"), ("nan", "non-finite"), ("backwards", "backwards"),
                                      ("long_text", "longer than"), ("crash", "failed (exit")])
def test_bad_child_output_fails_the_job_and_stores_nothing(make_user, worker, tone, fake, mode, msg):
    fake(mode)
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    drain(worker)
    j = job(worker, jid)
    assert j["status"] == "failed" and msg in j["error_summary"], j["error_summary"]
    assert stored(mid) == 0
    if fake.pidfile.exists():
        time.sleep(0.3)
        assert not alive(int(fake.pidfile.read_text()))


# ── output validation (unit) ───────────────────────────────────────────────

def _reader():
    r = tr.OutputReader([(0, 10_000), (8_000, 15_000)])
    r.line('{"type":"ready","versions":{"x":"1"}}')
    r.line('{"type":"block","block":0}')
    return r


@pytest.mark.parametrize("line", [
    '{"type":"segment","block":0,"start":100,"end":100,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[100,100," a",0.5]]}',
    '{"type":"segment","block":0,"start":100,"end":300,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[200,150," a",0.5]]}',
    '{"type":"segment","block":0,"start":100,"end":11000,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[100,11000," a",0.5]]}',
    '{"type":"segment","block":0,"start":100,"end":300,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[100,300," a",0.5]],"extra":1}',
    '{"type":"segment","block":0,"start":100.5,"end":300,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[100,300," a",0.5]]}',
    '{"type":"segment","block":0,"start":100,"end":300,"text":"a","avg_logprob":Infinity,"no_speech_prob":0,"words":[[100,300," a",0.5]]}',
    '{"type":"segment","block":0,"start":100,"end":300,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[]}',
    '{"type":"segment","block":0,"start":100,"end":300,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[100,300," a",1.5]]}',
    '{"type":"segment","block":0,"start":100,"end":300,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[100,300," a",true]]}',
    '{"type":"segment","block":1,"start":100,"end":300,"text":"a","avg_logprob":-1,"no_speech_prob":0,"words":[[100,300," a",0.5]]}',
    '{"type":"language","block":0,"language":"klingon","probability":0.5,"requested_probability":null,"method":"check"}',
    '{"type":"language","block":0,"language":"en","probability":0.5}',
    '{"type":"language","block":0,"language":"en","probability":0.5,"requested_probability":null,"method":"guess"}',
    '{"type":"language","block":0,"language":"en","probability":0.5,"requested_probability":2,"method":"check"}',
    '{"type":"done","stats":{}}',
    '{"type":"block","block":5}',
    '[1,2,3]',
])
def test_output_reader_rejects(line):
    with pytest.raises(tr.BadOutput):
        _reader().line(line)


def test_output_reader_accepts_a_good_stream():
    r = _reader()
    r.line('{"type":"segment","block":0,"start":100,"end":300,"text":" a","avg_logprob":-1,"no_speech_prob":0.1,"words":[[100,300," a",0.5]]}')
    r.line('{"type":"language","block":0,"language":"en","probability":0.9,"requested_probability":0.9,"method":"check"}')
    r.line('{"type":"block_done","block":0}')
    r.line('{"type":"block","block":1}')
    r.line('{"type":"block_done","block":1}')
    r.line('{"type":"done","stats":{"wall_s":1}}')
    assert r.language == "en" and len(r.blocks[0]["segments"]) == 1 and r.stats == {"wall_s": 1.0}
    assert r.requested_probability == 0.9 and r.language_method == "check"
    with pytest.raises(tr.BadOutput):
        r.line('{"type":"block","block":2}')


# ── purge, project delete, clear ───────────────────────────────────────────

def test_purge_during_the_job_stores_nothing(make_user, worker, tone, fake, monkeypatch):
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    real = tr.JOB.handler

    def handler_then_purge(ctx):
        out = real(ctx)
        assert u.delete(f"/api/v2/media/{mid}?permanent=1", base_url=BASE).status_code == 200
        return out
    monkeypatch.setattr(tr.JOB, "handler", handler_then_purge)
    drain(worker)
    assert job(worker, jid)["status"] == "cancelled" and stored(mid) == 0


def test_purge_and_project_delete_remove_transcripts(make_user, worker, tone, fake):
    u = make_user()
    pid = project(u)
    a, b = upload(u, pid, tone["wav"]), upload(u, pid, tone["wav"])
    start(u, a), start(u, b)
    drain(worker)
    assert stored(a) == stored(b) == 1
    assert u.delete(f"/api/v2/media/{a}?permanent=1", base_url=BASE).status_code == 200
    assert stored(a) == 0 and stored(b) == 1
    assert u.delete(f"/api/v2/projects/{pid}?permanent=1", base_url=BASE).status_code == 200
    assert stored(b) == 0


def test_clear_first_then_commit_stores_nothing(make_user, worker, tone, fake, monkeypatch):
    """(a) The clear arrives just before on_commit: the commit finds the cancel
    flag under the write lock and stores nothing."""
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    real = tr.JOB.handler

    def handler_then_clear(ctx):
        out = real(ctx)
        r = u.delete(f"/api/v2/media/{mid}/transcript", base_url=BASE)
        assert r.status_code == 200 and r.get_json()["cancelled_jobs"][0]["id"] == jid
        return out
    monkeypatch.setattr(tr.JOB, "handler", handler_then_clear)
    drain(worker)
    assert job(worker, jid)["status"] == "cancelled" and stored(mid) == 0
    assert u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()["transcript"] is None


def test_commit_first_then_clear_deletes_the_row(make_user, worker, tone, fake, monkeypatch):
    """(b) The clear arrives while the commit holds the write lock: it waits
    and then deletes what was committed."""
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    jid = start(u, mid).get_json()["job_id"]
    real_commit = tr.JOB.on_commit
    box = {}

    def clear_other_connection():
        c = connect()
        try:
            box["out"] = tr.clear(c, u.id, mid)
        finally:
            c.close()

    def commit_while_a_clear_waits(conn, row, result):
        t = threading.Thread(target=clear_other_connection)
        t.start()
        box["t"] = t
        time.sleep(0.4)
        box["waiting"] = t.is_alive()
        return real_commit(conn, row, result)
    monkeypatch.setattr(tr.JOB, "on_commit", commit_while_a_clear_waits)
    drain(worker)
    box["t"].join(10)
    assert box["waiting"] is True
    assert job(worker, jid)["status"] == "completed"
    assert box["out"]["cleared"] == 1 and stored(mid) == 0


# ── API security ───────────────────────────────────────────────────────────

def test_owner_csrf_origin_and_closed_bodies(make_user, anon, worker, tone, fake, app):
    u, v = make_user(), make_user()
    mid = upload(u, project(u), tone["wav"])
    assert start(v, mid).status_code == 404
    assert v.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).status_code == 404
    assert v.delete(f"/api/v2/media/{mid}/transcript", base_url=BASE).status_code == 404
    assert anon.get("/api/v2/video/transcription", base_url=BASE).status_code in (401, 302)
    assert anon.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=BODY).status_code in (401, 302, 400, 403)
    for bad in ({**BODY, "extra": 1}, {k: v_ for k, v_ in BODY.items() if k != "model"}, {**BODY, "vad_filter": 1},
                {**BODY, "language": "xx"}, {**BODY, "quality": "best"}, {**BODY, "engine": "other"}):
        assert u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=bad).status_code == 400
    # CSRF and Origin are required on state-changing requests
    no_token = u.client.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=BODY, headers=ORIGIN)
    assert no_token.status_code in (400, 403)
    bad_origin = u.client.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=BODY,
                               headers={"X-CSRFToken": u.token, "Origin": "https://evil.example"})
    assert bad_origin.status_code in (400, 403)
    no_token = u.client.delete(f"/api/v2/media/{mid}/transcript", base_url=BASE, headers=ORIGIN)
    assert no_token.status_code in (400, 403)


def test_from_transcript_route_rules(make_user, worker, tone, fake):
    u, v = make_user(), make_user()
    pid = project(u)
    mid = upload(u, pid, tone["wav"])
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "C"}).get_json()
    sid, tl = s["sequence"]["id"], s["timeline"]
    tl["tracks"][1]["items"] = [{"id": "c_a1", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": 25_000_000}]
    rev = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                json={"base_revision": 1, "timeline": tl, "reason": "manual"}).get_json()["revision"]
    body = {"base_revision": rev, "audio_track_id": "t_a1", "caption_track_id": "t_c1", "media_id": mid, "rules": None}
    url = f"/api/v2/sequences/{sid}/captions/from-transcript"
    r = u.post(url, base_url=BASE, json=body)
    assert r.status_code == 422 and r.get_json()["code"] == "no_transcript"
    start(u, mid)
    drain(worker)
    r = u.post(url, base_url=BASE, json=body)
    assert r.status_code == 200
    out = r.get_json()
    assert out["cues"] and out["revision"] == rev
    assert all(0 <= c["start_us"] < c["end_us"] <= 25_000_000 for c in out["cues"])
    # nothing was written
    assert u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["sequence"]["revision"] == rev
    assert u.post(url, base_url=BASE, json={**body, "base_revision": rev - 1}).status_code == 409
    assert u.post(url, base_url=BASE, json={**body, "audio_track_id": "t_c1"}).status_code == 422
    assert u.post(url, base_url=BASE, json={**body, "caption_track_id": "t_a2"}).status_code == 422
    assert u.post(url, base_url=BASE, json={**body, "rules": {"max_cps": 99}}).status_code == 422
    assert u.post(url, base_url=BASE, json={**body, "extra": 1}).status_code == 400
    assert u.post(url, base_url=BASE, json={**body, "range": [5, 1]}).status_code == 400
    r = u.post(url, base_url=BASE, json={**body, "range": [0, 5_000_000]})
    assert r.status_code == 200 and all(c["end_us"] <= 5_000_000 for c in r.get_json()["cues"])
    assert v.post(url, base_url=BASE, json=body).status_code == 404          # another user's sequence
    vpid = project(v)
    vmid = upload(v, vpid, tone["wav"])
    assert u.post(url, base_url=BASE, json={**body, "media_id": vmid}).status_code == 404
