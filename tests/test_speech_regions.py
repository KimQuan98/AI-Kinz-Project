"""
Speech regions decoded in place (transcriber version 3, owner sync report).

faster-whisper's own vad_filter joins all speech end to end and maps word
times back by the chunk that holds each word's middle, so a word next to a
join could land in the wrong chunk (measured on the owner's recording: 颜 at
1:58.8 for speech at 2:22) and one segment could span a long pause. The
worker now finds the speech with Silero and decodes each region where it is
(clip_timestamps). These tests need no model: the engine's model and VAD are
replaced by stubs that record what the worker asked for.
"""
import types

import numpy as np
import pytest

from studio_api.video import asr, asr_worker as w, transcribe as tr

SR = 16_000


def chunk(a_s, b_s):
    return {"start": int(a_s * SR), "end": int(b_s * SR)}


def test_plan_regions_merges_close_regions_and_clamps():
    n = 60 * SR
    got = w.plan_regions([chunk(1, 2), chunk(4.5, 6), chunk(10, 12), chunk(58, 61)], 3000, n)
    assert got == [[1 * SR, 6 * SR], [10 * SR, 12 * SR], [58 * SR, n]]
    assert w.plan_regions([], 3000, n) == []
    assert w.plan_regions([chunk(5, 5)], 3000, n) == []                 # empty chunks are dropped
    assert w.plan_regions([chunk(1, 2), chunk(5, 6)], 3000, n) == [[1 * SR, 6 * SR]]   # exactly 3 s apart: joined
    assert w.plan_regions([chunk(1, 2), chunk(5.01, 6)], 3000, n) == [[SR, 2 * SR], [int(5.01 * SR), 6 * SR]]


@pytest.mark.parametrize("bad", [{"pad_ms": 1000}, {"pad_ms": 1000, "merge_ms": 3000, "x": 1},
                                 {"pad_ms": -1, "merge_ms": 0}, {"pad_ms": 1000, "merge_ms": 20_000},
                                 {"pad_ms": 1.5, "merge_ms": 3000}, [1000, 3000]])
def test_bad_speech_regions_stop_the_child(bad):
    with pytest.raises(SystemExit):
        w._speech_regions({"speech_regions": bad})


def test_request_identity_carries_speech_regions(monkeypatch):
    monkeypatch.setattr(asr, "engine_status", lambda e: {"installed": True, "usable": True, "tested_combination": True,
                                                         "versions": {"faster-whisper": "1.2.1"}, "reason": None})
    monkeypatch.setattr(asr, "model_info", lambda e, m: {"digest": "d" * 64, "path": "x"})
    on = tr.request_params("m" * 32, "faster-whisper", "whisper_base", "zh", "standard", True)
    off = tr.request_params("m" * 32, "faster-whisper", "whisper_base", "zh", "standard", False)
    assert on["speech_regions"] == asr.SPEECH_REGIONS == {"pad_ms": 1000, "merge_ms": 3000}
    assert off["speech_regions"] is None
    assert on["transcriber_version"] == asr.TRANSCRIBER_VERSION == 4
    other = dict(on, speech_regions=None)
    assert tr.request_key(on) != tr.request_key(other)
    req, _ = tr.worker_request("p.pcm", 10 * SR, on, "model", 4)
    assert req["speech_regions"] == {"pad_ms": 1000, "merge_ms": 3000}


class _Model:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        return iter(()), types.SimpleNamespace(language="zh", language_probability=0.9)


def _engine(monkeypatch, chunks):
    import faster_whisper.vad as vad
    seen = {}

    def fake_vad(audio, opts):
        seen["opts"] = opts
        return chunks
    monkeypatch.setattr(vad, "get_speech_timestamps", fake_vad)
    e = object.__new__(w.FasterWhisperEngine)
    e.model = _Model()
    return e, seen


def test_regions_are_decoded_in_place_with_the_vad_off(monkeypatch):
    e, seen = _engine(monkeypatch, [chunk(1, 2), chunk(3.5, 4), chunk(30, 31)])
    req = {"vad_filter": True, "beam_size": 5, "vad_parameters": None, "speech_regions": {"pad_ms": 1000, "merge_ms": 3000}}
    e.transcribe(np.zeros(60 * SR, np.float32), "zh", req)
    kw = e.model.calls[0]
    assert kw["vad_filter"] is False
    assert kw["clip_timestamps"] == [1.0, 4.0, 30.0, 31.0]               # 2 → 3.5 is 1.5 s: one region
    assert kw["word_timestamps"] is True and kw["condition_on_previous_text"] is True
    assert seen["opts"].speech_pad_ms == 1000                          # widened by the request's pad


def test_a_chosen_speech_pad_wins_and_no_speech_decodes_nothing(monkeypatch):
    e, seen = _engine(monkeypatch, [])
    req = {"vad_filter": True, "beam_size": 5, "vad_parameters": {"speech_pad_ms": 200},
           "speech_regions": {"pad_ms": 1000, "merge_ms": 3000}}
    segs, info = e.transcribe(np.zeros(10 * SR, np.float32), "zh", req)
    assert list(segs) == [] and e.model.calls == []
    assert seen["opts"].speech_pad_ms == 200


def test_without_speech_regions_the_joined_decoding_is_kept(monkeypatch):
    e, _ = _engine(monkeypatch, [chunk(1, 2)])
    req = {"vad_filter": True, "beam_size": 1, "vad_parameters": None, "speech_regions": None}
    e.transcribe(np.zeros(10 * SR, np.float32), "zh", req)
    kw = e.model.calls[0]
    assert kw["vad_filter"] is True and "clip_timestamps" not in kw


def test_skip_parts_without_speech_off_decodes_everything(monkeypatch):
    e, _ = _engine(monkeypatch, [chunk(1, 2)])
    req = {"vad_filter": False, "beam_size": 5, "vad_parameters": None, "speech_regions": None}
    e.transcribe(np.zeros(10 * SR, np.float32), "zh", req)
    kw = e.model.calls[0]
    assert kw["vad_filter"] is False and "clip_timestamps" not in kw


def test_a_segment_too_short_to_be_speech_is_implausible():
    """The hallucinated credit line at a region end on the owner's recording (word times in ms)."""
    hall = [[148880, 148881, w, 0.9] for w in ("优", "独", "播", "剧", "场", "——", "Yo", "Yo", " Television")]
    assert w.implausible(hall)
    real = [[389010 + 240 * k, 389010 + 240 * (k + 1), c, 0.9] for k, c in enumerate("又不是再来啊")]
    assert not w.implausible(real)
    assert not w.implausible([[0, 1, "a", 0.9], [1, 2, "b", 0.9]])        # fewer than 3 words: kept
    fast = [[k * 90, k * 90 + 70, "x", 0.9] for k in range(6)]               # 70 ms words: fast speech, kept
    assert not w.implausible(fast)
