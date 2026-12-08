"""
Audio ↔ transcript ↔ caption timing on real Chinese speech (owner sync
report). Not collected by pytest; tests/test_asr_sync.py uses its functions.

Two references, scored separately for RECOGNITION (correct / missing /
incorrect / extra characters) and TIMING (word and cue start/end errors):

  owner   the owner's own recording (found by SHA-256 among their media; never
          Testing123.mp4) against its burned-in subtitles, read at 0.25 s
          (tests/fixtures/owner_sync_reference.json): beginning, middle, end.
  fleurs  real Mandarin (pinned FLEURS clips) placed at known positions with
          0.8 s pauses, in several conditions (asr_eval.build). Truth: each
          clip's speech onset and offset, measured from its own audio
          (20 ms frames above the clip's peak − 35 dB).

Every transcript goes through the job's own path (asr_eval.transcribe).
Captions are generated with the real generator (captions.cues_from_transcript)
through several clip layouts — one clip; three clips with non-zero in-points,
a gap and speeds 1.25 and 0.8 — and every error is converted back to source
seconds, so the layouts must agree within one frame.

Usage:
  python tests/sync_eval.py owner  --model whisper_large_v3_turbo --decode regions --out owner_turbo.json
  python tests/sync_eval.py fleurs --model whisper_base --decode joined --units 30 --out fleurs_base.json
  (--decode regions = the app since transcriber version 3; joined = version 2)
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import asr_eval as ev  # noqa: E402
import speechlib  # noqa: E402
from studio_api.video import asr, captions as cap  # noqa: E402
from studio_api.video.timeline import new_timeline  # noqa: E402

REF = ROOT / "tests" / "fixtures" / "owner_sync_reference.json"
S = 1_000_000
FPS = (30, 1)
FRAME_S = 1 / 30
DATA = Path(os.environ.get("AIKINZ_DATA_DIR") or (Path.home() / ".aikinz"))


# ── the owner's recording ──────────────────────────────────────────────────

def owner_media(sha: str):
    """Path of the owner's recording with this SHA-256, or None."""
    db = DATA / "studio.db"
    if not db.exists():
        return None
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT storage_relpath, original_filename FROM media_assets WHERE sha256 = ? "
                          "AND purged_at IS NULL LIMIT 1", (sha,)).fetchone()
    finally:
        con.close()
    if not row or "testing123" in row[1].lower():
        return None
    p = DATA / row[0]
    return p if p.exists() else None


def reference():
    return json.loads(REF.read_text(encoding="utf-8"))


# ── statistics ─────────────────────────────────────────────────────────────

def stats(xs):
    """{n, median, p95, max} of |x| (ms) and the signed median (ms)."""
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"n": 0}
    a = sorted(abs(x) for x in xs)
    return {"n": len(a), "median_ms": round(statistics.median(a) * 1000),
            "p95_ms": round(a[min(len(a) - 1, int(0.95 * (len(a) - 1) + 0.5))] * 1000),
            "max_ms": round(a[-1] * 1000), "signed_median_ms": round(statistics.median(xs) * 1000)}


# ── clip layouts (source → timeline) ───────────────────────────────────────

def layouts(duration_s: float, spans):
    """Clip layouts over the source. spans: [(src_from, src_to)] the parts
    that hold the reference; the 'three_clips' layout puts each in its own
    clip with a non-zero in-point, 2 s apart, at speeds 1, 1.25 and 0.8."""
    one = [{"start": 0.0, "in": 0.0, "out": duration_s, "speed": 1.0}]
    three, t = [], 3.0
    for k, (a, b) in enumerate(spans[:3]):
        sp = (1.0, 1.25, 0.8)[k]
        three.append({"start": t, "in": a, "out": b, "speed": sp})
        t += (b - a) / sp + 2.0
    return {"one_clip": one, "three_clips": three}


def to_timeline(clips, src_s):
    """timeline = clip start + (source − in) / speed, for the clip holding it."""
    for c in clips:
        if c["in"] <= src_s < c["out"]:
            return c["start"] + (src_s - c["in"]) / c["speed"]
    return None


def generate(transcript, clips, media_id="m" * 32, lang="zh-Hans"):
    d = new_timeline(fps=FPS)
    d["tracks"][1]["items"] = [{"id": f"c_{k}", "media_id": media_id, "start_us": round(c["start"] * S),
                                "in_us": round(c["in"] * S), "out_us": round(c["out"] * S), "speed": c["speed"]}
                               for k, c in enumerate(clips)]
    d["tracks"][3]["language"] = lang
    return cap.cues_from_transcript(d, "t_a1", "t_c1", media_id, transcript)["cues"]


# ── scoring ────────────────────────────────────────────────────────────────

def _chars(text):
    return ev.tokens_of(text, "zh")


def words_of(transcript):
    return [(w["start"], w["end"], w["word"]) for s in transcript["segments"] for w in s["words"]]


def split_segments(transcript, gap_s=3.0):
    """Segments whose consecutive words lie more than gap_s apart (a word
    placed away from its neighbours)."""
    n = 0
    for s in transcript["segments"]:
        ws = s["words"]
        if any(b["start"] - a["end"] > gap_s for a, b in zip(ws, ws[1:])):
            n += 1
    return n


def score_lines(lines, transcript, windows, clip_sets, margin_s=1.5):
    """lines: [(on, off, text)] in source seconds; each word inside a window
    goes to the nearest line within margin_s (else it is 'extra')."""
    words = [w for w in words_of(transcript) if any(a - margin_s <= (w[0] + w[1]) / 2 <= b + margin_s
                                                     for a, b in windows)]
    owned = {k: [] for k in range(len(lines))}
    extra = []
    for w in words:
        m = (w[0] + w[1]) / 2
        dist = [(max(on - m, m - off, 0.0), k) for k, (on, off, _) in enumerate(lines)]
        d, k = min(dist)
        (owned[k] if d <= margin_s else extra).append(w)
    rows = []
    tot = {"ref": 0, "correct": 0, "missing": 0, "incorrect": 0, "extra_in_lines": 0}
    starts, ends = [], []
    for k, (on, off, text) in enumerate(lines):
        ref = _chars(text)
        hyp, hyp_w = [], []
        for w in owned[k]:
            for c in _chars(w[2]):
                hyp.append(c)
                hyp_w.append(w)
        s, d, i, pairs = speechlib.align_words(ref, hyp)
        row = {"on": on, "off": off, "ref": text, "hyp": "".join(hyp), "correct": len(pairs),
               "incorrect": s, "missing": d, "extra": i}
        if pairs and len(pairs) >= 0.5 * len(ref):
            w0, w1 = hyp_w[pairs[0][1]], hyp_w[pairs[-1][1]]
            row["start_err"] = round(w0[0] - on, 3)
            row["end_err"] = round(w1[1] - off, 3)
            row["first_matched_at"] = pairs[0][0]
            row["last_matched_at"] = pairs[-1][0]
            row["src_first"], row["src_last"] = w0[0], w1[1]
            row["mid_first"], row["mid_last"] = (w0[0] + w0[1]) / 2, (w1[0] + w1[1]) / 2
            starts.append(row["start_err"])
            ends.append(row["end_err"])
        rows.append(row)
        tot["ref"] += len(ref)
        tot["correct"] += len(pairs)
        tot["missing"] += d
        tot["incorrect"] += s
        tot["extra_in_lines"] += i
    out = {"recognition": {**tot, "extra_outside_lines": sum(len(_chars(w[2])) for w in extra),
                           "char_error_rate": round((tot["missing"] + tot["incorrect"] + tot["extra_in_lines"]) /
                                                    max(1, tot["ref"]), 4),
                           "lines": len(lines), "lines_found": sum(1 for r in rows if "start_err" in r)},
           "word_start": stats(starts), "word_end": stats(ends), "split_segments": split_segments(transcript)}
    # captions through each clip layout; errors back in source seconds
    for name, clips in clip_sets.items():
        cues = generate(transcript, clips)
        cs, ce, into_next, early, late = [], [], 0, 0, 0
        for k, r in enumerate(rows):
            if "start_err" not in r:
                continue
            on_t, off_t = to_timeline(clips, r["on"]), to_timeline(clips, r["off"] - 1e-6)
            # the cues are found by the middle of the first and last matched words (a word's edge can
            # share a snapped frame with the neighbouring cue)
            a_t, b_t = to_timeline(clips, r["mid_first"]), to_timeline(clips, r["mid_last"])
            if None in (on_t, off_t, a_t, b_t):
                continue
            sp = next(c["speed"] for c in clips if c["in"] <= r["on"] < c["out"])
            first = next((c for c in cues if c["start_us"] <= a_t * S < c["end_us"]), None)
            last = next((c for c in cues if c["start_us"] <= b_t * S < c["end_us"]), None)
            if first:
                e = (first["start_us"] / S - on_t) * sp
                cs.append(e)
                early += e < -0.5
                late += e > 0.5
            if last:
                ce.append((last["end_us"] / S - off_t) * sp)
                if k + 1 < len(lines):
                    nxt = to_timeline(clips, lines[k + 1][0])
                    if nxt is not None and last["end_us"] / S > nxt + FRAME_S + 0.25:
                        into_next += 1
        out[f"cues_{name}"] = {"cues": len(cues), "cue_start": stats(cs), "cue_end": stats(ce),
                               "starts_over_0_5s_early": early, "starts_over_0_5s_late": late,
                               "ends_into_next_line": into_next}
    out["lines"] = rows
    return out


def run_owner(model, decode, quiet=False):
    ref = reference()
    path = owner_media(ref["media_sha256"])
    if path is None:
        raise SystemExit("the owner's recording is not among the media (by SHA-256)")
    res = ev.transcribe(path, model=model, language="zh", audio_filter=asr.audio_filter(quiet),
                        speech_regions="app" if decode == "regions" else None)
    lines = [tuple(x) for x in ref["lines"]]
    windows = list(ref["windows"].values())
    spans = [tuple(w) for w in windows]
    out = {"model": model, "decode": decode, "quiet": quiet, "wall_s": res["wall_s"], "by_window": {}}
    sets = layouts(ref["media_duration_s"], spans)
    out["all"] = score_lines(lines, res, windows, sets)
    for name, (a, b) in ref["windows"].items():
        sub = [x for x in lines if a <= x[0] < b]
        out["by_window"][name] = {k: v for k, v in score_lines(sub, res, [(a, b)], {"one_clip": sets["one_clip"]}).items()
                                  if k != "lines"}
    out["transcript"] = res["segments"]
    return out


# ── FLEURS at known positions ──────────────────────────────────────────────

def onset_offset(x: np.ndarray, floor_db=35.0, frame=320):
    n = len(x) // frame
    if n == 0:
        return None
    e = np.sqrt((x[: n * frame].reshape(n, frame) ** 2).mean(axis=1) + 1e-12)
    lv = 20 * np.log10(e)
    on = np.nonzero(lv > lv.max() - floor_db)[0]
    return on[0] * frame / ev.SR, (on[-1] + 1) * frame / ev.SR


def run_fleurs(model, decode, units=30, conds=("normal", "mixed_-25dB", "music", "mixed_music")):
    m = ev.fleurs("cmn_hans_cn", units, "zh")
    edges = [onset_offset(u["audio"]) for u in m.units]
    out = {"model": model, "decode": decode, "units": units, "conditions": {}}
    for cond in conds:
        fx = ev.build(m, cond, f"sync_{units}")
        res = ev.transcribe(fx["wav"], model=model, language="zh",
                            speech_regions="app" if decode == "regions" else None)
        lines = [(sp["start"] / 1000 + e[0], sp["start"] / 1000 + e[1], "".join(sp["ref"]))
                 for sp, e in zip(fx["spans"], edges)]
        win = [(0.0, fx["duration_s"])]
        mid = len(lines) // 2
        sets = layouts(fx["duration_s"], [(0.0, lines[mid - 1][1] + 0.4), (lines[mid][0] - 0.4, lines[-1][1] + 0.4)])
        r = score_lines(lines, res, win, sets, margin_s=0.75)
        r["wall_s"] = res["wall_s"]
        r.pop("lines")
        out["conditions"][cond] = r
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("owner", "fleurs"))
    ap.add_argument("--model", default="whisper_base")
    ap.add_argument("--decode", choices=("regions", "joined"), default="regions")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--units", type=int, default=30)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = run_owner(a.model, a.decode, a.quiet) if a.what == "owner" else run_fleurs(a.model, a.decode, a.units)
    Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x)), encoding="utf-8")
    show = r["all"] if a.what == "owner" else r["conditions"]
    print(json.dumps({k: v for k, v in (show.items() if a.what == "fleurs" else
                                         [(k, v) for k, v in show.items() if k != "lines"])},
                     ensure_ascii=False, default=lambda x: x.item() if hasattr(x, "item") else str(x))[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
