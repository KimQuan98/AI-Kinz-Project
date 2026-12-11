"""
The audio graph builder (PHASE3_M6_PLAN.md §6.5). Pure: a saved timeline in,
an FFmpeg filter script out. In M6 it is run only by the tests (on generated
signals, tests/test_audiograph.py); M7's render job will call it. It is not
wired to any route.

    build(doc, media_facts, rng, envelope, loudness_measured, noise_floors)
        → {inputs, filter_script, sendcmd_scripts, notes, out_samples, loop_bytes}

  * numbers are formatted here; filter names come from the allow-list below;
    labels are positional (c0, t1); no user text (names, file names, captions)
    ever enters the graph or the command scripts;
  * mute and solo are resolved at build time (an unheard clip is left out);
  * looped items: the body is made exactly B samples (apad), looped with
    aloop size=B start=0, then cut at [φ, φ + L): output sample k is
    body[(φ + k) mod B], the §5.3 formula;
  * analysis-based ducking: the envelope steps drive a `volume` filter on the
    track through `asendcmd` (one command per step; numbers only). The stream
    is cut into 1 ms frames first so each step lands within 1 ms;
  * the total of every looped body's aloop buffer is limited to 512 MiB, as in
    the validator;
  * crossfades (M7, PHASE3_PLAN §4.2.1 "Audio"): an audio item's
    `transition_in` of type crossfade on the cut C (sample grid) occupies
    [C − L, C + R): the clip before runs R samples past its out point and
    fades out over those d = L + R samples, the clip after starts L samples
    early and fades in over them (both `afade curve=tri`, so the two gains
    sum to 1, as acrossfade's default). Source material missing beyond either
    edge is silence. A looped clip has no transition (validator);
  * groups (M7, PHASE3_PLAN §4.3 item 5): with more than GROUP_MAX (32) heard
    clips, each track's clips are summed in groups of at most 32 into
    intermediate float WAVs (`groups`, in dependency order; an input
    {"group": k} is group k's WAV), and the final graph mixes those. Every
    stage after a clip's own chain is linear (amix normalize=0 is a plain sum,
    then the track's gain and ducking volume), so the mix is the same up to
    float rounding. Groups never cross tracks; a track keeps at most
    GROUP_MAX // (tracks heard) inputs (grouping again if needed), so the
    final graph has at most 32 inputs. A group WAV holds only the render
    range [out_a, out_b), exactly out_b − out_a samples (`samples`); in the
    final graph it is delayed back to out_a, so track ducking and the master
    see timeline times as before. With 32 clips or fewer `groups` is empty and
    the graph is exactly the M6 one.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import loops

ALLOWED_FILTERS = ("aresample", "aformat", "asetpts", "atrim", "apad", "aloop", "atempo", "afftdn", "anlmdn",
                   "volume", "afade", "adelay", "amix", "anull", "asetnsamples", "asendcmd", "loudnorm",
                   "alimiter", "anullsrc")
LIMIT_DB = -2.0              # limiter ceiling, applied at 4× oversampling (a true-peak limiter): ≤ −1 dBTP after
LIMIT_OVERSAMPLE = 4         # resampling back, also on heavily limited noise (−1.0 dBTP at −1.5; see test_audiograph)
LOUDNORM_TP = -1.5
NF_OFFSET_DB = 5.0           # analysis noise floor (16 kHz) → afftdn's full-band nf (denoise_filter)
LOUDNORM_LRA = 11
GROUP_MAX = 32               # §4.3 item 5: most inputs in one graph (clips, or group WAVs)


class GraphError(ValueError):
    def __init__(self, message: str, code: str = "invalid"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Facts:
    channels: Optional[int]
    duration_us: Optional[int]


def _f(x: float, nd: int = 6) -> str:
    """A plain decimal number (never exponent notation, never user text)."""
    s = f"{float(x):.{nd}f}"
    return "0" if s in ("-0", "-" + "0." + "0" * nd) else s


def _lin(db: float) -> str:
    return _f(10 ** (db / 20.0), 9)


def denoise_filter(effect, noise_floor_db: Optional[float] = None) -> Optional[str]:
    """afftdn: nr = strength (dB). afftdn only reduces what lies under its
    noise-floor estimate (default −50 dB), so the file's measured noise floor
    (the M4 analysis, in pauses) sets nf. The analysis reads 16 kHz PCM, so
    broadband noise above 8 kHz is missing from it (white noise reads 4.8 dB
    low); afftdn's estimate is full-band, hence nf = floor + NF_OFFSET_DB.
    Noise tracking (tn) is off: on speech-like material with pauses it
    undid the reduction (test_audiograph). When the floor is unknown FFmpeg's
    default stands, and build() notes it."""
    if effect.get("op") != "denoise":
        return None
    p = effect["params"]
    strength = int(p.get("strength", 10))
    if p.get("method", "afftdn") == "anlmdn":
        s = min(10.0, max(1.0, 1 + (strength - 1) * 0.3))
        return f"anlmdn=s={_f(s, 3)}:p=0.002:r=0.002:m=15"
    out = f"afftdn=nr={_f(strength, 2)}"
    if noise_floor_db is not None and math.isfinite(noise_floor_db):
        out += f":nf={_f(min(-20.0, max(-80.0, round(float(noise_floor_db) + NF_OFFSET_DB, 1))), 1)}"
    return out


def _atempo_chain(speed: float) -> List[str]:
    out, s = [], float(speed)
    while s > 2.0:
        out.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 1e-9:
        out.append(f"atempo={_f(s, 6)}")
    return out


def _crossfades(items, rate: int) -> dict:
    """{item id: (samples before its start, samples after its end)} plus ("in"|"out", id): d, for every
    crossfade on a track (the validator checked the cut, the lengths and the type)."""
    from .timebase import frame_of, split_transition
    out: dict = {}
    prev = None
    for it in items:
        tr = it.get("transition_in")
        if tr is not None and prev is not None and not loops.is_looped(prev) and not loops.is_looped(it):
            if loops.n_of(loops.item_end_us(prev), rate) == loops.n_of(it["start_us"], rate):
                d = max(1, frame_of(tr["duration_us"], rate, 1))
                left, right = split_transition(d)
                b0, _a0 = out.get(prev["id"], (0, 0))
                out[prev["id"]] = (b0, right)
                _b1, a1 = out.get(it["id"], (0, 0))
                out[it["id"]] = (left, a1)
                out[("out", prev["id"])] = d
                out[("in", it["id"])] = d
        prev = it
    return out


def _heard(track, item, solo: bool) -> bool:
    return not item["muted"] and not track["muted"] and (not solo or track["solo"])


def build(doc: dict, media_facts: Dict[str, Facts], rng: Tuple[int, int], envelope: Optional[dict] = None,
          loudness_measured: Optional[dict] = None, noise_floors: Optional[Dict[str, Optional[float]]] = None,
          pre_gain_db: float = 0.0) -> dict:
    rate = doc["settings"]["sample_rate"]
    a_us, b_us = rng
    out_a, out_b = loops.n_of(a_us, rate), loops.n_of(b_us, rate)
    if out_b <= out_a:
        raise GraphError("empty range")
    audio = [t for t in doc["tracks"] if t["kind"] == "audio"]
    solo = any(t["solo"] for t in audio)
    # configured ducking is never dropped silently: every ducked track needs its
    # entry in a ready envelope (duck.duck_envelope), or the graph is refused
    ducked = [t["id"] for t in audio if t.get("duck")]
    if ducked:
        if envelope is None or envelope.get("status") != "ready":
            raise GraphError("ducking needs the analysis of the dialogue it follows", code="needs_analysis")
        if any(tid not in (envelope.get("tracks") or {}) for tid in ducked):
            raise GraphError("the ducking envelope does not cover every ducked track", code="needs_analysis")
    # memory: every looped body is buffered whole by aloop
    total = sum(loops.cost_bytes(it, (media_facts.get(it["media_id"]) or Facts(None, None)).channels, rate)
                for t in audio for it in t["items"] if loops.is_looped(it))
    if total > loops.BUDGET_BYTES:
        raise GraphError(loops.budget_message(total), code="loop_memory")

    sendcmd: Dict[str, str] = {}
    notes: List[str] = []
    # (ti, [(input, clip filters, timeline start sample S)], track filters); the delay to S is added when
    # the chain is placed: adelay=S in the final graph, or shifted to the range in a group
    heard: List[Tuple[int, List[Tuple[dict, List[str], int]], List[str]]] = []
    n_clips = 0
    for ti, tr in enumerate(audio):
        recs: List[Tuple[dict, List[str], int]] = []
        ext = _crossfades(tr["items"], rate)
        for it in tr["items"]:
            if not _heard(tr, it, solo):
                continue
            xb, xa = ext.get(it["id"], (0, 0))             # crossfade samples before the start / after the end
            S = loops.n_of(it["start_us"], rate) - xb
            E = loops.n_of(loops.item_end_us(it), rate) + xa
            if E <= out_a or S >= out_b:
                continue
            idx = n_clips
            n_clips += 1
            i_n = loops.n_of(it["in_us"], rate) - int(round(xb * it["speed"]))
            seek_n = max(0, (i_n - 2 * rate) // rate) * rate          # whole seconds: an exact input seek
            inp = {"media_id": it["media_id"], "seek_s": _f(seek_n / rate, 6)}
            f = [f"aresample={rate}", "aformat=sample_fmts=flt", "asetpts=PTS-STARTPTS"]
            off = i_n - seek_n
            lead = 0
            if off < 0:                                   # no source before the start: silence there
                lead = int(math.ceil(-off / it["speed"]))
                off = 0
            if loops.is_looped(it):
                p = loops.params(it, rate)
                B, L, phi = p["B"], p["L"], p["phi"]
                f += [f"atrim=start_sample={off}:end_sample={off + B}", "asetpts=PTS-STARTPTS",
                      f"apad=whole_len={B}", f"aloop=loop=-1:size={B}:start=0",
                      f"atrim=start_sample={phi}:end_sample={phi + L}", "asetpts=PTS-STARTPTS"]
                length = L
            else:
                length = E - S
                src_len = int(round((length - lead) * it["speed"]))
                f += [f"atrim=start_sample={off}:end_sample={off + src_len}", "asetpts=PTS-STARTPTS"]
                f += _atempo_chain(it["speed"])
            f.append("aformat=sample_fmts=flt:channel_layouts=stereo")
            for e in it.get("effects", []):
                floor = (noise_floors or {}).get(it["media_id"])
                d = denoise_filter(e, floor)
                if d:
                    f.append(d)
                    if d.startswith("afftdn") and ":nf=" not in d:
                        notes.append(f"clip {idx}: noise floor not measured; denoise uses FFmpeg's default estimate")
            f.append(f"volume={_lin(it['gain_db'])}:precision=float")
            if lead:
                f.append(f"adelay=delays={lead}S:all=1")
            fi, fo = loops.n_of(it["fade_in_us"], rate), loops.n_of(it["fade_out_us"], rate)
            body = length - xb - xa                       # the clip's own length (without crossfade handles)
            if fi > 0:
                f.append(f"afade=t=in:ss={xb}:ns={fi}:curve=tri")
            if fo > 0:
                f.append(f"afade=t=out:ss={max(0, xb + body - fo)}:ns={fo}:curve=tri")
            dxi = ext.get(("in", it["id"]))
            if dxi:                                       # crossfade in over [0, d)
                f.append(f"afade=t=in:ss=0:ns={dxi}:curve=tri")
            dxo = ext.get(("out", it["id"]))
            if dxo:                                       # crossfade out over the last d samples
                f.append(f"afade=t=out:ss={max(0, length - dxo)}:ns={dxo}:curve=tri")
            if S < 0:                                     # only when a crossfade starts before 0 (cannot: C − L ≥ 0)
                raise GraphError("a crossfade starts before the sequence")
            recs.append((inp, f, S))
        if not recs:
            continue
        f = [f"volume={_lin(tr['gain_db'])}:precision=float"]
        env = (envelope or {}).get("tracks", {}).get(tr["id"]) if tr.get("duck") else None
        if env and env.get("steps"):
            name = f"duck{ti}.txt"
            lines = [f"{_f(t / 1_000_000, 6)} volume@d{ti} volume {_lin(db)};" for t, db in env["steps"]]
            sendcmd[name] = "\n".join(lines) + "\n"
            f += ["asetnsamples=n=48:p=0", f"asendcmd=f={name}", f"volume@d{ti}=volume=1:precision=float"]
            notes.append(f"track {ti}: analysis-based ducking, {len(env['steps'])} steps")
        heard.append((ti, recs, f))

    groups: List[dict] = []
    if n_clips > GROUP_MAX:
        cap = max(1, GROUP_MAX // len(heard))
        regrouped = []
        for ti, recs, tf in heard:
            while len(recs) > cap:
                nxt = []
                for c0 in range(0, len(recs), GROUP_MAX):
                    groups.append(_group_graph(recs[c0:c0 + GROUP_MAX], rate, out_a, out_b))
                    # a group WAV holds exactly [out_a, out_b): it starts at timeline sample out_a
                    nxt.append(({"group": len(groups) - 1, "seek_s": _f(0, 6)}, [_GROUP_IN], out_a))
                recs = nxt
            regrouped.append((ti, recs, tf))
        heard = regrouped
        notes.append(f"{n_clips} clips: mixed in {len(groups)} group(s) of at most {GROUP_MAX} first")

    inputs: List[dict] = []
    chains: List[str] = []
    track_labels: List[str] = []
    for ti, recs, f in heard:
        clip_labels = []
        for inp, cf, start in recs:
            idx = len(inputs)
            inputs.append(inp)
            lab = f"c{idx}"
            if start > 0:
                cf = cf + [f"adelay=delays={start}S:all=1"]
            chains.append(f"[{idx}:a:0]{','.join(cf)}[{lab}]")
            clip_labels.append(lab)
        tl = f"t{ti}"
        mix = (f"{''.join(f'[{c}]' for c in clip_labels)}amix=inputs={len(clip_labels)}:normalize=0:duration=longest"
               if len(clip_labels) > 1 else f"[{clip_labels[0]}]anull")
        chains.append(f"{mix},{','.join(f)}[{tl}]")
        track_labels.append(tl)

    n_out = out_b
    if track_labels:
        mix = (f"{''.join(f'[{t}]' for t in track_labels)}amix=inputs={len(track_labels)}:normalize=0:duration=longest"
               if len(track_labels) > 1 else f"[{track_labels[0]}]anull")
    else:
        mix = f"anullsrc=r={rate}:cl=stereo"
        notes.append("nothing is heard in this range")
    m = [f"volume={_lin(doc['master']['gain_db'])}:precision=float",
         f"apad=whole_len={n_out}", f"atrim=start_sample={out_a}:end_sample={n_out}", "asetpts=PTS-STARTPTS"]
    target = doc["master"].get("loudness_target", "off")
    if target != "off":
        if pre_gain_db:
            # S4-F3: headroom before loudnorm for a mix that measures above loudnorm's range (render_audio
            # measures again with this gain in place). Float, so no clipping; absent when 0 (graph unchanged).
            m.append(f"volume={_lin(pre_gain_db)}:precision=float")
            notes.append(f"loudness: headroom gain {_f(pre_gain_db, 2)} dB")
        ln = f"loudnorm=I={target}:TP={_f(LOUDNORM_TP, 1)}:LRA={LOUDNORM_LRA}"
        if loudness_measured:
            q = loudness_measured
            ln += (f":measured_I={_f(q['input_i'], 2)}:measured_TP={_f(q['input_tp'], 2)}"
                   f":measured_LRA={_f(q['input_lra'], 2)}:measured_thresh={_f(q['input_thresh'], 2)}"
                   f":offset={_f(q['target_offset'], 2)}:linear=true")
            notes.append("loudness: second pass")
        else:
            notes.append("loudness: first pass (measure)")
        m += [ln + ":print_format=json", f"aresample={rate}"]
    if doc["master"].get("limiter", False):
        m += [f"aresample={rate * LIMIT_OVERSAMPLE}",
              f"alimiter=limit={_lin(LIMIT_DB)}:level=false:attack=5:release=50", f"aresample={rate}"]
    m.append(f"aformat=sample_fmts=flt:sample_rates={rate}:channel_layouts=stereo")
    chains.append(f"{mix},{','.join(m)}[out]")
    script = ";\n".join(chains)
    bad = [n for g in [script, *(g["filter_script"] for g in groups)] for n in filters_used(g)
           if n not in ALLOWED_FILTERS]
    if bad:
        raise GraphError(f"filter not allowed: {bad[0]}")
    return {"inputs": inputs, "filter_script": script, "sendcmd_scripts": sendcmd, "notes": notes,
            "out_samples": out_b - out_a, "loop_bytes": total, "groups": groups}


# A group's WAV as an input of the next stage: already float stereo at the sequence rate.
_GROUP_IN = "aformat=sample_fmts=flt:channel_layouts=stereo"


def _group_graph(recs: List[Tuple[dict, List[str], int]], rate: int, out_a: int, out_b: int) -> dict:
    """One group (§4.3 item 5): the plain sum (amix normalize=0) of at most GROUP_MAX sources of one
    track (clips with their own chains, or earlier groups), as float stereo, holding only the render
    range: sample 0 of the WAV is timeline sample out_a and it has exactly out_b − out_a samples.
    A source starting at S ≥ out_a is delayed by S − out_a; one starting earlier loses its first
    out_a − S samples after its own fades, so every sample keeps its timeline position."""
    n = out_b - out_a
    chains = []
    for i, (_, cf, start) in enumerate(recs):
        shift = start - out_a
        if shift > 0:
            cf = cf + [f"adelay=delays={shift}S:all=1"]
        elif shift < 0:
            cf = cf + [f"atrim=start_sample={-shift}", "asetpts=PTS-STARTPTS"]
        chains.append(f"[{i}:a:0]{','.join(cf)}[c{i}]")
    labels = "".join(f"[c{i}]" for i in range(len(recs)))
    mix = (f"{labels}amix=inputs={len(recs)}:normalize=0:duration=longest" if len(recs) > 1 else f"{labels}anull")
    chains.append(f"{mix},apad=whole_len={n},atrim=end_sample={n},asetpts=PTS-STARTPTS,"
                  f"aformat=sample_fmts=flt:sample_rates={rate}:channel_layouts=stereo[out]")
    return {"inputs": [inp for inp, _, _ in recs], "filter_script": ";\n".join(chains), "samples": n}


def filters_used(script: str) -> List[str]:
    """Filter names in a script (for the allow-list test)."""
    out = []
    for chain in script.split(";"):
        chain = chain.strip()
        while chain.startswith("["):
            chain = chain[chain.index("]") + 1:]
        for part in chain.split(","):
            part = part.strip()
            while part.startswith("["):
                part = part[part.index("]") + 1:]
            if "[" in part:
                part = part[:part.index("[")]
            if part:
                out.append(part.split("=", 1)[0].split("@", 1)[0])
    return out


def db(x: float) -> float:
    return 20 * math.log10(x) if x > 0 else -math.inf
