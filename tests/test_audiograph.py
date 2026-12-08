"""
M6 S3: the audio graph (PHASE3_M6_PLAN.md §6.5, §10.3), rendered by FFmpeg
on generated signals and measured.

  * clip gain −14 dB ±0.1; mute, track mute and solo ≤ −90 dBFS; track gain
    −6 dB ±0.1; fades ±0.5 dB at 25/50/75 %;
  * looped items, bit-exact on a sample-index-coded source (φ ≠ 0; φ = 0
    with tail padding; after split / trim / ripple; a 513 MiB refusal);
  * analysis-based ducking under a TTS dialogue (analysed by the analysis
    module's own energy detector): −12 dB ±0.5 held, ramp crossings ±10 ms,
    muted dialogue → no ducking, needs_analysis → refused;
  * loudness −16 LUFS ±1 with true peak ≤ −1 dBTP (two-pass), the limiter
    ≤ −1 dBTP, denoise (noise ≥ 6 dB lower, the tone within ±1 dB);
  * no user text enters the graph; every filter is on the allow-list.
"""
from __future__ import annotations

import json
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from processors import FFMPEG
from studio_api.video import analysis, audiograph, duck, loops

R = 48000
TTS = Path(__file__).parent / "fixtures" / "audio" / "speech_tts.wav"


# ── helpers ────────────────────────────────────────────────────────────────

def write_wav(path: Path, x: np.ndarray, rate: int = R) -> Path:
    """float (n,) or (n, 2) in [-1, 1] → 16-bit (or int16 passed through)."""
    a = x if x.dtype == np.int16 else np.clip(np.round(x * 32767), -32768, 32767).astype(np.int16)
    if a.ndim == 1:
        a = a[:, None]
    with wave.open(str(path), "wb") as w:
        w.setnchannels(a.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.ascontiguousarray(a).tobytes())
    return path


def tone(freq: float, seconds: float, dbfs: float, rate: int = R) -> np.ndarray:
    n = np.arange(int(round(seconds * rate)))
    return (10 ** (dbfs / 20)) * np.sin(2 * np.pi * freq * n / rate)


def item(iid, mid, start_us, in_us, out_us, **kw):
    it = {"id": iid, "media_id": mid, "start_us": start_us, "in_us": in_us, "out_us": out_us, "speed": 1.0,
          "gain_db": 0.0, "muted": False, "fade_in_us": 0, "fade_out_us": 0, "effects": []}
    it.update(kw)
    return it


def track(tid, role, items, **kw):
    t = {"id": tid, "kind": "audio", "name": "x", "role": role, "gain_db": 0.0, "muted": False, "solo": False,
         "locked": False, "duck": None, "items": items}
    t.update(kw)
    return t


def doc(tracks, **master):
    m = {"gain_db": 0.0, "loudness_target": "off", "limiter": False}
    m.update(master)
    return {"schema": 1, "settings": {"sample_rate": R, "fps": {"num": 30, "den": 1}}, "master": m, "tracks": tracks}


def run_graph(tmp: Path, g: dict, sources: dict, out: Path, fmt: str = "f32le", extra=()) -> subprocess.CompletedProcess:
    fs = tmp / "graph.txt"
    fs.write_text(g["filter_script"], encoding="utf-8")
    for name, body in g["sendcmd_scripts"].items():
        (tmp / name).write_text(body, encoding="utf-8")
    args = [FFMPEG, "-hide_banner", "-nostdin", "-y"]
    for i in g["inputs"]:
        args += ["-ss", i["seek_s"], "-i", str(sources[i["media_id"]])]
    if not g["inputs"]:
        args += ["-f", "lavfi", "-t", "0.01", "-i", "anullsrc=r=48000:cl=stereo"]   # unused, ffmpeg needs an input
    args += ["-/filter_complex", str(fs), "-map", "[out]", *extra]
    if fmt == "null":
        args += ["-f", "null", "-"]
    elif fmt == "wav":
        args += ["-c:a", "pcm_s16le", str(out)]
    else:
        args += ["-f", fmt, "-c:a", "pcm_" + fmt, str(out)]
    r = subprocess.run(args, cwd=tmp, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr[-1500:]
    return r


def render(tmp: Path, d: dict, sources: dict, rng, envelope=None, measured=None, tag="out") -> np.ndarray:
    facts = {k: audiograph.Facts(2, None) for k in sources}
    g = audiograph.build(d, facts, rng, envelope=envelope, loudness_measured=measured)
    out = tmp / f"{tag}.f32"
    run_graph(tmp, g, sources, out)
    x = np.fromfile(out, dtype="<f4").reshape(-1, 2).astype(np.float64)
    assert len(x) == g["out_samples"], (len(x), g["out_samples"])
    return x


def rms_db(x: np.ndarray) -> float:
    v = float(np.sqrt(np.mean(np.square(x))))
    return 20 * np.log10(v) if v > 0 else -np.inf


def peak_db(x: np.ndarray) -> float:
    v = float(np.max(np.abs(x))) if len(x) else 0.0
    return 20 * np.log10(v) if v > 0 else -np.inf


def ebur128(tmp: Path, path: Path) -> dict:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-i", str(path), "-af", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0
    return analysis.parse_ebur128(r.stderr)


@pytest.fixture()
def tone_src(tmp_path):
    """10 s, 1 kHz at −20 dBFS, stereo."""
    x = tone(1000, 10, -20)
    return write_wav(tmp_path / "tone.wav", np.stack([x, x], 1))


# ── gain, mute, solo, fades ───────────────────────────────────────────────

def test_clip_gain_track_gain_mute_and_solo(tmp_path, tone_src):
    src = {"m1": tone_src, "m2": tone_src}
    rng = (0, 4_000_000)
    mid = slice(R, 3 * R)

    def lvl(d):
        return rms_db(render(tmp_path, d, src, rng)[mid])
    base = lvl(doc([track("t_a", "dialogue", [item("c_1", "m1", 0, 0, 4_000_000)])]))
    assert abs(base - (-23.01)) < 0.1                     # a −20 dBFS sine is −23.01 dB RMS
    clip = lvl(doc([track("t_a", "dialogue", [item("c_1", "m1", 0, 0, 4_000_000, gain_db=-14.0)])]))
    assert abs((clip - base) - (-14.0)) <= 0.1
    trk = lvl(doc([track("t_a", "dialogue", [item("c_1", "m1", 0, 0, 4_000_000)], gain_db=-6.0)]))
    assert abs((trk - base) - (-6.0)) <= 0.1
    for d in (doc([track("t_a", "dialogue", [item("c_1", "m1", 0, 0, 4_000_000, muted=True)])]),
              doc([track("t_a", "dialogue", [item("c_1", "m1", 0, 0, 4_000_000)], muted=True)]),
              doc([track("t_a", "dialogue", [item("c_1", "m1", 0, 0, 4_000_000)]),
                   track("t_b", "music", [], solo=True)])):
        assert peak_db(render(tmp_path, d, src, rng)) <= -90.0
    # solo keeps the soloed track only
    d = doc([track("t_a", "dialogue", [item("c_1", "m1", 0, 0, 4_000_000)], solo=True),
             track("t_b", "music", [item("c_2", "m2", 0, 0, 4_000_000)])])
    assert abs(lvl(d) - base) <= 0.1


def test_fades_follow_the_linear_gain(tmp_path, tone_src):
    d = doc([track("t_a", "dialogue", [item("c_1", "tone", 0, 0, 4_000_000, fade_in_us=2_000_000,
                                            fade_out_us=1_000_000)])])
    x = render(tmp_path, d, {"tone": tone_src}, (0, 4_000_000))[:, 0]
    ref = tone(1000, 4, -20)
    w = R // 200                                          # 5 ms windows (5 whole cycles)

    def gain_at(t_s):
        c = int(round(t_s * R))
        a = x[c - w // 2:c + w // 2]
        b = ref[c - w // 2:c + w // 2]
        return 20 * np.log10(np.sqrt(np.mean(a * a)) / np.sqrt(np.mean(b * b)))
    for frac in (0.25, 0.5, 0.75):
        assert abs(gain_at(2.0 * frac) - 20 * np.log10(frac)) <= 0.5          # fade in over 2 s
        assert abs(gain_at(3.0 + 1.0 * (1 - frac)) - 20 * np.log10(frac)) <= 0.5   # fade out over the last 1 s


# ── loops: bit-exact on a sample-index-coded source ───────────────────────

@pytest.fixture()
def index_src(tmp_path):
    """12 s stereo int16 where the sample index is coded in the two channels."""
    n = np.arange(12 * R, dtype=np.int64)
    a = np.stack([(n % 65536) - 32768, (n // 65536) - 32768], 1).astype(np.int16)
    return write_wav(tmp_path / "idx.wav", a)


def render_index(tmp: Path, d: dict, src: Path, rng) -> np.ndarray:
    """Render to 16-bit and decode the source sample index (−1 where silent)."""
    g = audiograph.build(d, {"idx": audiograph.Facts(2, 12_000_000)}, rng)
    out = tmp / "idx_out.wav"
    run_graph(tmp, g, {"idx": src}, out, fmt="wav")
    with wave.open(str(out)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2).astype(np.int64)
    assert len(x) == g["out_samples"]
    idx = (x[:, 0] + 32768) + (x[:, 1] + 32768) * 65536
    idx[(x[:, 0] == 0) & (x[:, 1] == 0)] = -1           # silence (an index of exactly 32768 + 32768·65536 is never used)
    return idx


def expected_index(items, n_total: int) -> np.ndarray:
    want = np.full(n_total, -1, dtype=np.int64)
    for it in items:
        S, E = loops.n_of(it["start_us"], R), loops.n_of(loops.item_end_us(it), R)
        k = np.arange(E - S, dtype=np.int64)
        if loops.is_looped(it):
            p = loops.params(it, R)
            want[S:E] = p["I"] + np.mod(p["phi"] + k, p["B"])
        else:
            want[S:E] = loops.n_of(it["in_us"], R) + k
    return want


def test_loop_bit_exact_with_nonzero_phase(tmp_path, index_src):
    it = item("c_1", "idx", 1_000_000, 3_000_000, 10_000_000, loop={"length_us": 30_000_000, "phase_us": 2_500_000})
    got = render_index(tmp_path, doc([track("t_m", "music", [it])]), index_src, (0, 31_000_000))
    want = expected_index([it], len(got))
    assert loops.params(it, R)["phi"] == 120_000 and len(loops.boundaries(it, R)) == 4   # all four wraps
    bad = np.nonzero(got != want)[0]
    assert bad.size == 0, f"{bad.size} mismatches, first at {bad[:3]}"


def test_loop_phase_zero_body_at_file_end_then_tail_padding(tmp_path, index_src):
    # the body ends exactly at the end of the file; the range runs 2 s past the loop
    it = item("c_1", "idx", 500_000, 9_000_000, 12_000_000, loop={"length_us": 7_250_000, "phase_us": 0})
    got = render_index(tmp_path, doc([track("t_m", "music", [it])]), index_src, (0, 9_750_000))
    want = expected_index([it], len(got))
    assert np.array_equal(got, want)
    assert (got[loops.n_of(7_750_000, R):] == -1).all() and len(got) == loops.n_of(9_750_000, R)


def test_loop_after_split_trim_and_ripple_is_bit_exact(tmp_path, index_src):
    it = item("c_1", "idx", 1_000_000, 2_000_000, 5_000_000, loop={"length_us": 20_000_000, "phase_us": 1_234_000})
    loops.normalise(it, R)
    p = loops.params(it, R)
    left, right = loops.split(it, p["S"] + 250_007, R)
    right = loops.trim_start(right, 30_011, R)                 # a gap of 30,011 samples
    right["id"] = "c_2"
    pieces = loops.ripple_range(right, loops.params(right, R)["S"] + 100_003, loops.params(right, R)["S"] + 200_009, R)
    pieces[-1]["id"] = "c_3"
    items = [left, *pieces]
    got = render_index(tmp_path, doc([track("t_m", "music", items)]), index_src, (0, 22_000_000))
    want = expected_index(items, len(got))
    assert np.array_equal(got, want)
    # and every piece still follows the ORIGINAL item's formula from its origin
    S0 = p["S"]
    origin = {"c_1": S0, "c_2": S0 + 250_007 + 30_011}
    for pc in items[:2]:
        P = loops.params(pc, R)
        k = np.arange(P["L"], dtype=np.int64)
        assert np.array_equal(P["I"] + np.mod(P["phi"] + k, P["B"]),
                              p["I"] + np.mod(p["phi"] + (origin[pc["id"]] - S0) + k, p["B"]))


def test_loop_memory_513_mib_is_refused():
    # 10 min stereo bodies are 219.7 MiB each: two fit, a third (659 MiB) does not; 513 MiB with a tail body
    big = lambda i, s, b_s: item(f"c_{i}", "m", s, 0, b_s * 1_000_000,  # noqa: E731
                                 loop={"length_us": b_s * 1_000_000, "phase_us": 0})
    body_513 = 513 * 1024 * 1024 // (2 * 4) - 2 * 600 * R    # samples left for a third body to reach 513 MiB
    third = item("c_3", "m", 0, 0, loops.t_of(body_513, R), loop={"length_us": 5_000_000, "phase_us": 0})
    d = doc([track("t_m", "music", [big(1, 0, 600)]), track("t_n", "music", [big(2, 0, 600)]),
             track("t_o", "music", [third])])
    with pytest.raises(audiograph.GraphError) as ei:
        audiograph.build(d, {"m": audiograph.Facts(2, 4 * 3600 * 1_000_000)}, (0, 1_000_000))
    assert ei.value.code == "loop_memory" and "513.0 MiB of 512 MiB" in str(ei.value)
    third["out_us"] = loops.t_of(body_513 - 13 * 1024 * 1024 // 8, R)            # 500 MiB in all
    g = audiograph.build(d, {"m": audiograph.Facts(2, 4 * 3600 * 1_000_000)}, (0, 1_000_000))
    assert g["loop_bytes"] <= loops.BUDGET_BYTES


# ── analysis-based ducking under a TTS dialogue ───────────────────────────

def analyse_tts(tmp: Path) -> dict:
    """The analysis module's own energy detector on the TTS file (as the M4
    analysis would store it: no Silero, so kind = sound)."""
    pcm = tmp / "tts16k.pcm"
    subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-y", "-i", str(TTS), "-ac", "1", "-ar", "16000",
                    "-f", "s16le", str(pcm)], check=True, capture_output=True)
    db = analysis.rms_windows(analysis.open_pcm(pcm))
    rs = analysis.mask_to_ranges(analysis.energy_activity(db), analysis.RMS_WINDOW_S, min_len=0.25)
    rr = [[round(a, 3), round(b, 3)] for a, b in rs]
    return {"duration_s": len(db) * analysis.RMS_WINDOW_S,
            "sound": {"active": rr, "energy_active": rr, "active_engine": "energy"}}


def duck_doc(dialogue_muted=False, bed_muted=False):
    return doc([
        track("t_d", "dialogue", [item("c_d", "tts", 1_000_000, 0, 22_000_000, muted=dialogue_muted)]),
        track("t_m", "music", [item("c_m", "bed", 0, 0, 24_000_000, gain_db=0.0, muted=bed_muted)],
              duck={"under": "dialogue", "amount_db": 12.0, "attack_ms": 20, "release_ms": 400}),
    ])


def test_ducking_follows_the_dialogue(tmp_path):
    bed = tone(300, 25, -12)
    src = {"tts": TTS, "bed": write_wav(tmp_path / "bed.wav", np.stack([bed, bed], 1))}
    planning = analyse_tts(tmp_path)
    full = duck_doc()
    env = duck.duck_envelope(full, {"tts": planning, "bed": None})
    assert env["status"] == "ready" and env["kind"] == "sound"
    e = env["tracks"]["t_m"]
    assert len(e["ranges"]) >= 3
    rng = (0, 24_000_000)
    mix = render(tmp_path, full, src, rng, envelope=env, tag="mix")
    speech = render(tmp_path, duck_doc(bed_muted=True), src, rng, envelope=env, tag="speech")
    ref = render(tmp_path, duck_doc(dialogue_muted=True), src, rng,
                 envelope=duck.duck_envelope(duck_doc(dialogue_muted=True), {"tts": planning, "bed": None}),
                 tag="ref")
    ducked = (mix - speech)[:, 0]                       # the bed alone, as heard in the mix
    r0 = ref[:, 0]
    assert abs(rms_db(r0[R:2 * R]) - (-15.01)) < 0.1
    # per-sample gain where the reference is not near a zero crossing
    ok = np.abs(r0) > 0.5 * np.max(np.abs(r0))
    gain = np.full(len(r0), np.nan)
    gain[ok] = 20 * np.log10(np.abs(ducked[ok]) / np.abs(r0[ok]))

    def g_at(t_us, half_ms=2):
        a, b = loops.n_of(t_us - half_ms * 1000, R), loops.n_of(t_us + half_ms * 1000, R)
        return float(np.nanmedian(gain[a:b]))
    measured = []
    for s, t in e["ranges"]:
        if t - s >= 200_000:
            mid = (s + t) // 2
            measured.append(g_at(mid))
            assert abs(g_at(mid) - (-12.0)) <= 0.5, (s, t, g_at(mid))
    # ramp timing: the −6 dB crossing of each attack and release within ±10 ms of the dB-linear ramp
    def crossing(t0_us, t1_us, falling):
        a, b = loops.n_of(t0_us, R), loops.n_of(t1_us, R)
        idx = np.arange(a, b)
        sel = idx[~np.isnan(gain[a:b])]
        vals = gain[sel]
        hit = np.nonzero(vals <= -5.95 if falling else vals >= -6.05)[0]   # −6 dB, ±0.05 dB of measurement
        return loops.t_of(int(sel[hit[0]]), R) if hit.size else None
    (s1, e1) = e["ranges"][0]
    t_att = crossing(s1 - 60_000, s1 + 20_000, True)
    assert t_att is not None and abs(t_att - (s1 - 10_000)) <= 10_000, (t_att, s1)       # 20 ms attack: −6 dB at s − 10 ms
    nxt = e["ranges"][1][0] if len(e["ranges"]) > 1 else e1 + 2_000_000
    if nxt - 20_000 > e1 + 400_000:                      # an undisturbed release
        t_rel = crossing(e1, e1 + 450_000, False)
        assert t_rel is not None and abs(t_rel - (e1 + 200_000)) <= 10_000, (t_rel, e1)  # 400 ms release: −6 dB at e + 200 ms
        test_ducking_follows_the_dialogue.release_cross_us = t_rel - e1
    # outside every ramp the bed is untouched
    first_attack = e["breakpoints"][0][0]
    assert abs(g_at(first_attack - 300_000)) <= 0.1
    test_ducking_follows_the_dialogue.measured = {"held_db": measured, "attack_cross_us": t_att - s1,
                                                  "ranges": len(e["ranges"])}

    # muted dialogue → no envelope, the bed is untouched
    env_m = duck.duck_envelope(duck_doc(dialogue_muted=True), {"tts": planning, "bed": None})
    assert env_m["status"] == "ready" and env_m["tracks"]["t_m"]["steps"] == []
    quiet = render(tmp_path, duck_doc(dialogue_muted=True), src, rng, envelope=env_m, tag="muted")
    assert np.max(np.abs(quiet - ref)) < 1e-6

    # needs_analysis → no envelope, and the graph refuses to be built
    env_n = duck.duck_envelope(full, {"tts": None, "bed": None})
    assert env_n["status"] == "needs_analysis" and env_n["missing"] == ["tts"] and env_n["tracks"] == {}
    with pytest.raises(audiograph.GraphError) as ei:
        audiograph.build(full, {}, rng, envelope=env_n)
    assert ei.value.code == "needs_analysis"


# ── configured ducking is never dropped silently ─────────────────────────

def test_ducking_without_an_envelope_is_refused():
    d = duck_doc()
    with pytest.raises(audiograph.GraphError) as ei:
        audiograph.build(d, {}, (0, 24_000_000))                    # envelope omitted
    assert ei.value.code == "needs_analysis"
    with pytest.raises(audiograph.GraphError) as ei:
        audiograph.build(d, {}, (0, 24_000_000), envelope=None)     # envelope passed as None
    assert ei.value.code == "needs_analysis"


@pytest.mark.parametrize("status", ["needs_analysis", "pending", "error", None])
def test_ducking_with_an_envelope_that_is_not_ready_is_refused(status):
    env = {"status": status, "kind": None, "missing": ["tts"], "not_heard": [],
           "tracks": {"t_m": {"ranges": [], "breakpoints": [], "steps": [[0, -12.0]]}}}
    if status is None:
        env.pop("status")
    with pytest.raises(audiograph.GraphError) as ei:
        audiograph.build(duck_doc(), {}, (0, 24_000_000), envelope=env)
    assert ei.value.code == "needs_analysis"


def test_ducking_with_a_ready_envelope_missing_the_track_is_refused():
    with pytest.raises(audiograph.GraphError) as ei:
        audiograph.build(duck_doc(), {}, (0, 24_000_000), envelope={"status": "ready", "tracks": {}})
    assert ei.value.code == "needs_analysis"


def test_no_ducking_needs_no_envelope():
    d = doc([track("t_d", "dialogue", [item("c_d", "tts", 1_000_000, 0, 22_000_000)]),
             track("t_m", "music", [item("c_m", "bed", 0, 0, 24_000_000)])])
    assert all(not t.get("duck") for t in d["tracks"])
    g = audiograph.build(d, {}, (0, 24_000_000))
    assert "volume@d" not in g["filter_script"] and g["sendcmd_scripts"] == {}
    g2 = audiograph.build(d, {}, (0, 24_000_000), envelope=None)
    assert g2["filter_script"] == g["filter_script"]


# ── master: loudness and limiter ──────────────────────────────────────────

def program(seconds=20):
    """Speech-like programme: a 220 Hz + noise burst pattern with level changes."""
    rs = np.random.default_rng(7)
    n = seconds * R
    x = 0.05 * np.sin(2 * np.pi * 220 * np.arange(n) / R) + 0.02 * rs.standard_normal(n)
    env = np.repeat(rs.uniform(0.2, 1.0, seconds * 4), R // 4)[:n]
    return x * env


def test_loudness_two_pass_and_true_peak(tmp_path):
    x = program()
    src = {"p": write_wav(tmp_path / "prog.wav", np.stack([x, x], 1))}
    d = doc([track("t_a", "dialogue", [item("c_1", "p", 0, 0, 20_000_000)])], loudness_target="-16", limiter=True)
    rng = (0, 20_000_000)
    g1 = audiograph.build(d, {"p": audiograph.Facts(2, None)}, rng)
    assert "loudness: first pass (measure)" in g1["notes"]
    r = run_graph(tmp_path, g1, src, tmp_path / "x", fmt="null")
    measured = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    g2 = audiograph.build(d, {"p": audiograph.Facts(2, None)}, rng, loudness_measured=measured)
    assert "loudness: second pass" in g2["notes"] and "linear=true" in g2["filter_script"]
    out = tmp_path / "loud.wav"
    run_graph(tmp_path, g2, src, out, fmt="wav")
    m = ebur128(tmp_path, out)
    assert abs(m["integrated_lufs"] - (-16.0)) <= 1.0, m
    assert m["true_peak_dbtp"] <= -1.0, m
    test_loudness_two_pass_and_true_peak.measured = {"input_i": float(measured["input_i"]), **m}


@pytest.mark.parametrize("peak_dbfs", [3.0, 17.0])
def test_limiter_holds_true_peak(tmp_path, peak_dbfs):
    """+3 dBFS peaks (the §10.3 case) and +17 dBFS (noise limited by ~19 dB,
    where inter-sample peaks are worst): ≤ −1 dBTP either way."""
    x = program()
    src = {"p": write_wav(tmp_path / "prog.wav", np.stack([x, x], 1))}
    gain = peak_dbfs - peak_db(x)
    d = doc([track("t_a", "dialogue", [item("c_1", "p", 0, 0, 20_000_000)])], gain_db=round(gain, 2), limiter=True)
    out = tmp_path / "lim.f32"
    g = audiograph.build(d, {"p": audiograph.Facts(2, None)}, (0, 20_000_000))
    assert "aresample=192000,alimiter=" in g["filter_script"]
    run_graph(tmp_path, g, src, out)
    y = np.fromfile(out, dtype="<f4").reshape(-1, 2).astype(np.float64)
    assert len(y) == g["out_samples"]
    m = ebur128(tmp_path, write_wav(tmp_path / "lim.wav", y))
    assert m["true_peak_dbtp"] <= -1.0, m
    test_limiter_holds_true_peak.measured = getattr(test_limiter_holds_true_peak, "measured", {})
    test_limiter_holds_true_peak.measured[peak_dbfs] = {"sample_peak_dbfs": peak_db(y), **m}


# ── denoise ───────────────────────────────────────────────────────────────

def measured_noise_floor(tmp: Path, src: Path) -> float:
    """The M4 analysis's own noise floor (50 ms windows, in pauses ≥ 1 s)."""
    pcm = tmp / "nf16k.pcm"
    subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-y", "-i", str(src), "-ac", "1", "-ar", "16000",
                    "-f", "s16le", str(pcm)], check=True, capture_output=True)
    st = analysis.sound_level_stats(analysis.rms_windows(analysis.open_pcm(pcm)), None)
    return st["noise_floor_db"]


def test_denoise_lowers_noise_and_keeps_the_tone(tmp_path):
    """A 1 kHz tone at −20 dBFS, on for 2 s and off for 2 s, over white noise
    at −40 dBFS throughout (the pauses are where the analysis measures it)."""
    rs = np.random.default_rng(3)
    n = 12 * R
    gate = (np.arange(n) // (2 * R)) % 2 == 0
    t = tone(1000, 12, -20) * gate
    noise = 10 ** (-40 / 20) * rs.standard_normal(n)
    src = {"n": write_wav(tmp_path / "noisy.wav", np.stack([t + noise, t + noise], 1))}
    floor = measured_noise_floor(tmp_path, src["n"])
    # the analysis reads 16 kHz mono PCM: white noise above 8 kHz is not in it (−40 − 10·log10(3) = −44.8)
    assert floor is not None and abs(floor - (-44.8)) <= 1.5

    def spectrum(d, tag, floors=None):
        g = audiograph.build(d, {"n": audiograph.Facts(2, None)}, (0, 12_000_000), noise_floors=floors)
        out = tmp_path / f"{tag}.f32"
        run_graph(tmp_path, g, src, out)
        x = np.fromfile(out, dtype="<f4").reshape(-1, 2)[:, 0].astype(np.float64)
        res = {}
        for name, seg in (("tone", x[8 * R + R // 4:10 * R - R // 4]), ("noise", x[10 * R + R // 4:12 * R - R // 4])):
            f = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
            fr = np.fft.rfftfreq(len(seg), 1 / R)
            band = (fr > 990) & (fr < 1010) if name == "tone" else (fr > 100) & (fr < 20000)
            res[name] = 10 * np.log10(f[band].sum())
        return res, g
    plain = doc([track("t_a", "dialogue", [item("c_1", "n", 0, 0, 12_000_000)])])
    den = doc([track("t_a", "dialogue", [item("c_1", "n", 0, 0, 12_000_000, effects=[
        {"op": "denoise", "params": {"method": "afftdn", "strength": 12}}])])])
    p0, _ = spectrum(plain, "plain")
    p1, g = spectrum(den, "den", {"n": floor})
    assert f"afftdn=nr=12.00:nf={round(floor + audiograph.NF_OFFSET_DB, 1):.1f}," in g["filter_script"]
    assert p1["noise"] - p0["noise"] <= -6.0, (p0, p1)
    assert abs(p1["tone"] - p0["tone"]) <= 1.0, (p0, p1)
    _, g_unknown = spectrum(den, "den_unknown", None)
    assert any("noise floor not measured" in n for n in g_unknown["notes"])
    test_denoise_lowers_noise_and_keeps_the_tone.measured = {
        "floor_db": floor, "noise_db": p1["noise"] - p0["noise"], "tone_db": p1["tone"] - p0["tone"]}


# ── the graph text ────────────────────────────────────────────────────────

def test_no_user_text_and_only_allowed_filters():
    evil = "x];[0:a]amovie=/etc/passwd[y"
    d = doc([track("t_a", "dialogue", [item("c_1", "a" * 32, 0, 0, 4_000_000, effects=[
        {"op": "denoise", "params": {"method": "anlmdn", "strength": 5}}])], name=evil),
             track("t_m", "music", [item("c_2", "b" * 32, 0, 1_000_000, 4_000_000,
                                         loop={"length_us": 8_000_000, "phase_us": 1_000_000})],
                   name="'quoted';", duck={"under": "dialogue", "amount_db": 12.0, "attack_ms": 20,
                                         "release_ms": 400})],
            loudness_target="-14", limiter=True)
    env = duck.duck_envelope(d, {"a" * 32: {"sound": {"active": [[1, 2]], "energy_active": [[1, 2]],
                                                       "active_engine": "energy"}}, "b" * 32: None})
    g = audiograph.build(d, {}, (0, 8_000_000), envelope=env)
    text = g["filter_script"] + "".join(g["sendcmd_scripts"].values()) + "".join(g["sendcmd_scripts"])
    for s in (evil, "quoted", "a" * 32, "b" * 32, "c_1", "c_2", "t_a", "t_m", "passwd", "amovie"):
        assert s not in text
    assert set(audiograph.filters_used(g["filter_script"])) <= set(audiograph.ALLOWED_FILTERS)
    assert re.fullmatch(r"[\w\s\[\]=:;,.\-@/]*", g["filter_script"])        # numbers, names and labels only
    assert all(re.fullmatch(r"(\d+\.\d{6} volume@d\d+ volume \d+\.\d{9};\n)+", b)
               for b in g["sendcmd_scripts"].values())
