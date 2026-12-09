"""
The language check and Include quiet speech with a FAKE engine (S4 review
§2, §3; always run). The real engine is measured in tests/test_asr_real.py
(English SAPI) and tests/test_asr_multilingual.py (FLEURS, synthetic Chinese).

  * a chosen language is always used as given; the child still reports what
    it hears, and the result says match / mismatch / uncertain / not_checked
  * a mismatch needs a confident check (≥ MISMATCH_MIN_P) that gives the
    chosen language almost nothing; closely related pairs (ms/id) and the
    engine's own fallback detection are never a definite mismatch
  * Detect automatically transcribes every block in the checked language
  * the check uses at most 3 windows of 30 s of speech, skips a short tail
  * another spoken language, or Include quiet speech, is a distinct request;
    the quiet preset reaches FFmpeg (filter) and keeps the default VAD
"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from conftest import BASE
from test_transcribe_job import BODY, drain, fake, project, start, tone, upload, worker  # noqa: F401 (fixtures)
from studio_api.video import asr, transcribe as tr

sys.path.insert(0, str(Path(tr.WORKER).parent))
import asr_worker  # noqa: E402


def run(u, w, mid, **kw):
    r = start(u, mid, **kw)
    assert r.status_code == 202, r.get_json()
    drain(w)
    out = u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()
    assert out["job"]["status"] == "completed", out["job"]
    return out["transcript"]["result"]


ZH = {"zh": 0.97, "en": 0.01, "ja": 0.02}


@pytest.mark.parametrize("language, probs, status", [
    ("zh", ZH, "match"),
    ("en", ZH, "mismatch"),                                       # the owner's case
    ("en", {"zh": 0.70, "en": 0.05, "ja": 0.25}, "uncertain"),    # not confident enough
    ("en", {"zh": 0.85, "en": 0.14, "ja": 0.01}, "uncertain"),    # the chosen language is still plausible
    ("ms", {"id": 0.95, "ms": 0.04, "en": 0.01}, "uncertain"),    # a closely related pair
    ("auto", ZH, "auto"),
])
def test_language_check_statuses(make_user, worker, tone, fake, tmp_path, language, probs, status):
    log = tmp_path / "lang.txt"
    fake("ok", detect={"probs": probs}, langlog=str(log))
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    res = run(u, worker, mid, language=language)
    chk = res["language_check"]
    assert chk["status"] == status and chk["requested"] == language and chk["method"] == "check"
    top = max(probs, key=probs.get)
    assert chk["detected"] == top and chk["probability"] == pytest.approx(probs[top])
    used = log.read_text().split()
    if language == "auto":
        assert res["language"] == top and res["language_probability"] == pytest.approx(probs[top])
        assert set(used) == {top}                                  # transcribed in the checked language
        assert chk["requested_probability"] is None
    else:
        # never overridden: the chosen language is what the engine was given
        assert res["language"] == language and set(used) == {language}
        assert chk["requested_probability"] == pytest.approx(probs.get(language, 0.0))


def test_too_little_speech_is_not_checked(make_user, worker, tone, fake):
    fake("ok")                                    # the fake's VAD finds no speech: no check line
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    res = run(u, worker, mid, language="en")
    assert res["language_check"]["status"] == "not_checked" and res["language"] == "en"


def test_engine_fallback_is_never_a_mismatch(make_user, worker, tone, fake):
    """No check (no speech for VAD) and Detect automatically: the engine's own
    language is used, method "engine"; with a chosen language there is no
    engine fallback line at all."""
    fake("ok")
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    res = run(u, worker, mid)
    assert res["language_check"]["status"] == "auto" and res["language_check"]["method"] == "engine"
    r = tr.OutputReader([(0, 1000)])
    r.line('{"type":"ready","versions":{}}')
    r.line('{"type":"block","block":0}')
    r.line('{"type":"language","block":0,"language":"zh","probability":0.99,"requested_probability":null,"method":"engine"}')
    assert tr.language_check("en", r)["status"] == "uncertain"


def test_check_runs_on_the_first_block_with_speech(make_user, worker, tone, fake, monkeypatch, tmp_path):
    monkeypatch.setattr(asr, "BLOCK_STRIDE_S", 10)
    monkeypatch.setattr(asr, "BLOCK_OVERLAP_S", 3)
    log = tmp_path / "lang.txt"
    fake("ok", detect={"probs": ZH, "from_block": 1}, langlog=str(log))
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    res = run(u, worker, mid)
    # block 0 had no speech for the check: transcribed with language=None (the
    # engine's own detection) — and the fake's words there make the engine
    # fallback adopt "en" before block 1 is checked
    assert log.read_text().split()[0] == "None"
    assert res["language_check"]["method"] == "engine" and res["language"] == "en"


class _Stub:
    def __init__(self, speech_s):
        self.n, self.windows = speech_s, []

    def speech(self, audio, req):
        return np.zeros(int(self.n * 16000), dtype=np.float32)

    def language_probs(self, window):
        self.windows.append(len(window) / 16000)
        return {"zh": 0.6, "en": 0.3, "yue": 0.1}


@pytest.mark.parametrize("speech_s, windows", [(0.5, []), (12, [12]), (62, [30, 30]), (66, [30, 30, 6]),
                                               (200, [30, 30, 30])])
def test_check_windows(speech_s, windows):
    st = _Stub(speech_s)
    out = asr_worker.check_language(st, None, {"languages": asr.LANGUAGES})
    assert st.windows == windows
    if windows:
        lang, p, probs = out
        assert lang == "zh" and p == pytest.approx(0.6) and "yue" not in probs   # only accepted codes
    else:
        assert out is None


def test_language_and_quiet_speech_make_distinct_requests(make_user, worker, tone, fake, tmp_path):
    req = tmp_path / "req.json"
    fake("ok", detect={"probs": ZH}, reqfile=str(req))
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    keys = set()
    for kw in ({"language": "en"}, {"language": "zh"}, {"language": "zh", "quiet_speech": True}):
        r = start(u, mid, **kw)
        assert r.status_code == 202 and r.get_json()["cached"] is False
        drain(worker)
        t = u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()["transcript"]
        keys.add(t["request_key"])
        sent = json.loads(req.read_text())
        assert sent["language"] == kw["language"] and sent["languages"] == 99
        assert sent["vad_parameters"] is None                              # Include quiet speech keeps the default VAD
        assert t["result"]["quiet_speech"] is bool(kw.get("quiet_speech"))
    assert len(keys) == 3
    # the same request again is the stored transcript
    r = start(u, mid, language="zh", quiet_speech=True)
    assert r.status_code == 200 and r.get_json()["cached"] is True
    assert u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE,
                  json={**BODY, "quiet_speech": "yes"}).status_code == 400


def test_quiet_preset_reaches_ffmpeg_and_the_original_is_untouched(make_user, worker, tone, fake, monkeypatch):
    import hashlib
    seen = []
    real = tr.decode_args
    monkeypatch.setattr(tr, "decode_args", lambda *a, **k: seen.append(a) or real(*a, **k))
    before = hashlib.sha256(Path(tone["wav"]).read_bytes()).hexdigest()
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    run(u, worker, mid, quiet_speech=True)
    run(u, worker, mid, quiet_speech=False)
    assert seen[0][2] == asr.QUIET_FILTER and seen[1][2] is None
    args = tr.decode_args("in.wav", "out.pcm", asr.QUIET_FILTER)
    af = args[args.index("-af") + 1]
    assert af.endswith(asr.QUIET_FILTER) and "aresample=16000" in af and "channel_layouts=mono" in af
    assert hashlib.sha256(Path(tone["wav"]).read_bytes()).hexdigest() == before


def test_request_key_covers_the_presets(monkeypatch):
    base = {"media_id": "m", "engine": "faster-whisper", "engine_versions": {}, "model": "whisper_base",
            "model_digest": "d", "requested_language": "auto", "beam_size": 5, "vad_filter": True,
            "quiet_speech": True, "vad_parameters": asr.vad_parameters(True), "audio_filter": asr.audio_filter(True),
            "chinese_script": asr.CHINESE_SCRIPT, "word_timestamps": True, "block_stride_s": 600,
            "block_overlap_s": 30, "transcriber_version": 4,
            "speech_regions": dict(asr.SPEECH_REGIONS), "first_word_onset": dict(asr.FIRST_WORD_ONSET)}
    k = tr.request_key(base)
    assert tr.request_key({**base, "vad_parameters": {"threshold": 0.2}}) != k
    assert tr.request_key({**base, "chinese_script": None}) != k          # a changed written form is a new job
    assert tr.request_key({**base, "audio_filter": "volume=2"}) != k
    assert tr.request_key({**base, "requested_language": "zh"}) != k
    assert tr.request_key({**base, "speech_regions": None}) != k          # joined decoding (version 2) is another job
    assert tr.request_key({**base, "first_word_onset": None}) != k        # version 3 timing is another job
    assert asr.TRANSCRIBER_VERSION == 4


def test_chinese_is_written_in_simplified_characters(make_user, worker, tone, fake):
    """Traditional characters from the engine are stored in Simplified when the
    transcript is Chinese — chosen, or detected under Detect automatically —
    with every word's time unchanged; other languages are left as written."""
    fake("traditional", detect={"probs": ZH})
    u = make_user()
    mid = upload(u, project(u), tone["wav"])
    out = {}
    for lang in ("en", "zh", "auto"):
        assert start(u, mid, language=lang).status_code == 202
        drain(worker)
        out[lang] = u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()["transcript"]["result"]
    words = {k: [w for s in r["segments"] for w in s["words"]] for k, r in out.items()}
    assert all("這並不是後來" in w["word"] for w in words["en"]) and out["en"]["script_converted_chars"] == 0
    for k in ("zh", "auto"):
        r = out[k]
        assert r["language"] == "zh" and r["chinese_script"] == "simplified"
        assert all("这并不是后来" in w["word"] for w in words[k])
        assert all("这并不是后来" in s["text"] and "這" not in s["text"] for s in r["segments"])
        assert r["script_converted_chars"] == 4 * len(words[k])              # 這並後來 (不是 are the same in both)
        assert [(w["start"], w["end"]) for w in words[k]] == [(w["start"], w["end"]) for w in words["en"]]
    assert out["en"]["chinese_script"] is None


def test_the_simplified_table():
    from studio_api.video import zh_script
    assert zh_script.to_simplified("這並不是告別，這是一個篇章的結束。後來於是麼爲衆") == "这并不是告别，这是一个篇章的结束。后来于是么为众"
    # characters that are also ordinary Simplified characters stay (著名, 瞭望, 乾坤)
    assert zh_script.to_simplified("著名 瞭望 乾坤") == "著名 瞭望 乾坤"
    assert zh_script.to_simplified("Hello, 你好 123") == "Hello, 你好 123"
    t = json.loads(zh_script.TABLE.read_text(encoding="utf-8"))
    assert len(t) > 2500 and all(len(k) == len(v) == 1 for k, v in t.items())
    assert all(t.get(v, v) == v for v in t.values())                     # one pass is enough: no chains
