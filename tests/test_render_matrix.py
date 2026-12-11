"""M8 S4: render correctness, measured (PHASE3_M8_PLAN §10.1 R1–R5 and §10.2 R8; checklist H1–H5, H8–H10).

Every case renders generated fixtures through the real pipeline (render_job.produce: compiler → segments →
join → audio → mux → the renderer's own output check) with the bundled FFmpeg and reads the result back.
The pass conditions are the plan's (PHASE3_M8_PLAN revision 7):

  R1  three video tracks (opaque bottom, 50 % middle, positioned top): each region equals the alpha-blend of
      the layers within ±3 (8-bit), the layers measured from their own renders;
  R2  track order, a hidden middle track and a muted audio track: the top track wins; a hidden or muted track
      adds nothing;
  R3  each of the 21 timeline.TRANSITIONS, 10 frames: pure A before and pure B after, the frame count
      unchanged; for 16 types between two flat colours, ≥ 8 of 10 frames differ from both and a direction
      measure for wipes and slides; circleopen, circleclose, radial, zoomin (colour bars to flat) and distance
      (flat to a ramp) with the shape-specific checks of plan revision 7 §10.1.1;
  R4  each of the 7 LOOKS on colour bars against processors.color_filter on the same frame, within a tolerance
      set from that reference run (revision 7 §10.1.2: the colorbalance looks and the warm order comparisons
      within the measured neutral colorbalance error + 1); brightness, contrast and saturation at their
      limits; two effects in both orders;
  R5  a marker scaled 0.5 at (0.25, 0.75) of the frame, rotated 90 and 180, cropped: centre within 2 px, size
      within 2 px, orientation correct;
  R8  every output format by kind (§10.2): streams, full decode, frame and sample counts, stream durations,
      size and rate, codec, container layout, metadata and content; one vertical 1080 × 1920 case with a
      landscape source in cover.

320 × 180 (R5: 640 × 360), 10-frame transitions (§10.3). Measured values are kept with renderlib.record; the S4
evidence script (tests/m8_render_evidence.py) runs this file and writes them, with the evidence frames
(saved only when AIKINZ_RENDER_EVIDENCE_DIR names a folder). No real footage: Testing123.mp4 is never read.
"""
from __future__ import annotations

import os
import re
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import renderlib as rl
import test_render_measured as tm
from processors import FFMPEG, VideoProcessor
from studio_api.video import audiograph, compiler, render, timeline
from studio_api.video.timebase import time_of

KA, KB, GRN, BARS, MARK, CT, FBT, MARKV = (c * 32 for c in "12345689")
RAMP = "7" * 32
COL_A, COL_B = (200, 60, 40), (40, 80, 200)
BAR_COLOURS = [(191, 191, 191), (191, 191, 0), (0, 191, 191), (0, 191, 0), (191, 0, 191), (191, 0, 0), (0, 0, 191),
               (64, 64, 64)]
SRC_TAGS = ("SRC_TITLE_TAG", "SRC_COMMENT_TAG")
EVIDENCE_DIR = os.environ.get("AIKINZ_RENDER_EVIDENCE_DIR")


# ── fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def mx(tmp_path_factory):
    d = tmp_path_factory.mktemp("m8s4")
    fx = tm.make_fixtures(d)
    from PIL import Image
    for k, name, c in ((KA, "flat_a", COL_A), (KB, "flat_b", COL_B)):
        p = rl.encode_frames(d / f"{name}.mp4", (np.full((180, 320, 3), c, np.uint8) for _ in range(60)), 320, 180,
                             "30/1", extra_in=rl.BT709)
        fx["paths"][k], fx["src"][k] = p, compiler.Source("video", 320, 180, 2_000_000, fps=30.0)
    Image.new("RGB", (200, 200), (0, 200, 0)).save(d / "green.png")
    fx["paths"][GRN], fx["src"][GRN] = d / "green.png", compiler.Source("image", 200, 200)
    bars = np.zeros((180, 320, 3), np.uint8)
    for i, c in enumerate(BAR_COLOURS):
        bars[:, i * 40:(i + 1) * 40] = c
    fx["paths"][BARS] = rl.encode_frames(d / "bars.mp4", (bars for _ in range(30)), 320, 180, "30/1", extra_in=rl.BT709)
    # Q-R3 proposal: a ramp from A's colour (left) to B's colour (right), so the A-B distance varies across the frame
    ramp = (np.linspace(0, 1, 320)[None, :, None] * (np.array(COL_B) - np.array(COL_A)) + np.array(COL_A))
    ramp = np.broadcast_to(ramp, (180, 320, 3)).round().astype(np.uint8)
    fx["paths"][RAMP] = rl.encode_frames(d / "ramp.mp4", (ramp for _ in range(60)), 320, 180, "30/1", extra_in=rl.BT709)
    fx["src"][RAMP] = compiler.Source("video", 320, 180, 2_000_000, fps=30.0)
    fx["src"][BARS] = compiler.Source("video", 320, 180, 1_000_000, fps=30.0)
    mark = np.zeros((80, 160, 3), np.uint8)
    mark[:, :80] = (220, 30, 30)
    mark[:, 80:] = (30, 200, 30)
    mark[:16, :] = (30, 30, 220)
    Image.fromarray(mark).save(d / "marker.png")
    fx["paths"][MARK], fx["src"][MARK] = d / "marker.png", compiler.Source("image", 160, 80)
    # the same marker as a 4:2:0 video (crop offsets of a subsampled picture)
    fx["paths"][MARKV] = rl.encode_frames(d / "marker.mp4", (mark for _ in range(30)), 160, 80, "30/1", extra_in=rl.BT709)
    fx["src"][MARKV] = compiler.Source("video", 160, 80, 1_000_000, fps=30.0)
    # tagged copies of the pattern and flash-and-beep sources: no source tag may reach an output (§10.2)
    for k, src, dst in ((CT, tm.C, "tag_c.mp4"), (FBT, tm.FB, "tag_fb.mp4")):
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(fx["paths"][src]), "-map", "0", "-c", "copy",
                        "-metadata", f"title={SRC_TAGS[0]}", "-metadata", f"comment={SRC_TAGS[1]}", str(d / dst)],
                       check=True)
        fx["paths"][k], fx["src"][k] = d / dst, fx["src"][src]
    fx["afacts"][FBT] = audiograph.Facts(2, 12_000_000)
    for k, p in fx["paths"].items():
        fx["shas"][k] = render.file_sha256(p)
    return fx


def save_png(name: str, img: np.ndarray) -> None:
    if EVIDENCE_DIR:
        from PIL import Image
        Image.fromarray(img.astype(np.uint8)).save(Path(EVIDENCE_DIR) / name)


def rgb(out, w=320, h=180):
    return rl.read_rgb(out, w, h).astype(np.float64)


def region(f, x0, y0, x1, y1):
    return f[y0:y1, x0:x1].reshape(-1, 3).mean(axis=0)


def flat(mid, start_f, n, **kw):
    """A clip of a flat or image source from its frame 0 (images: in 0)."""
    it = tm.vitem(kw.pop("i", 1), mid, start_f, 0, n, **kw)
    return it


# ── R1 compositing (H1) ────────────────────────────────────────────────────

def test_r1_three_tracks_blend_as_alpha_within_3(mx):
    A = region(rgb(tm.render_doc(mx, tm.mkdoc([[flat(KA, 0, 10)]]), "r1a")[0])[5], 20, 20, 300, 160)
    B = region(rgb(tm.render_doc(mx, tm.mkdoc([[flat(KB, 0, 10)]]), "r1b")[0])[5], 20, 20, 300, 160)
    G = region(rgb(tm.render_doc(mx, tm.mkdoc([[flat(GRN, 0, 10, fit="stretch")]]), "r1g")[0])[5], 20, 20, 300, 160)
    mid = flat(KB, 0, 10, i=2, opacity=0.5, transform={"scale": 1.0, "x": -0.5, "y": 0.0, "rotate": 0})
    # top: the 200² green square, contain 180², scale 0.5 → 90² centred on the frame: x 115–205, y 45–135
    top = flat(GRN, 0, 10, i=3, transform={"scale": 0.5, "x": 0.0, "y": 0.0, "rotate": 0})
    f = rgb(tm.render_doc(mx, tm.mkdoc([[top], [mid], [flat(KA, 0, 10)]]), "r1")[0])[5]
    got = {"bottom_only": region(f, 216, 6, 314, 174), "middle_50_over_bottom": region(f, 6, 6, 104, 174),
           "top_opaque": region(f, 121, 51, 199, 129)}
    want = {"bottom_only": A, "middle_50_over_bottom": 0.5 * A + 0.5 * B, "top_opaque": G}
    # the same, with the top at 50 % over the 50 % middle: 0.5·G + 0.5·(0.5·A + 0.5·B)
    top2 = flat(GRN, 0, 10, i=3, opacity=0.5, transform={"scale": 0.5, "x": -0.25, "y": 0.0, "rotate": 0})
    f2 = rgb(tm.render_doc(mx, tm.mkdoc([[top2], [mid], [flat(KA, 0, 10)]]), "r1b2")[0])[5]
    got["top_50_over_middle_50"] = region(f2, 41, 51, 119, 129)        # centre x 80: 35–125
    want["top_50_over_middle_50"] = 0.5 * G + 0.5 * (0.5 * A + 0.5 * B)
    err = {k: float(np.abs(got[k] - want[k]).max()) for k in got}
    rl.record("R1", "max_channel_error", {k: round(v, 2) for k, v in err.items()})
    rl.record("R1", "layers", {"A": A.round(1).tolist(), "B": B.round(1).tolist(), "G": G.round(1).tolist()})
    save_png("m8-s4-r1-compositing.png", np.concatenate([f, f2], axis=1))
    assert all(v <= 3.0 for v in err.values()), err


# ── R2 track stacking (H2) ─────────────────────────────────────────────────

def test_r2_top_track_wins_and_a_hidden_middle_track_adds_nothing(mx):
    A = region(rgb(tm.render_doc(mx, tm.mkdoc([[flat(KA, 0, 10)]]), "r2a")[0])[5], 0, 0, 320, 180)
    B = region(rgb(tm.render_doc(mx, tm.mkdoc([[flat(KB, 0, 10)]]), "r2b")[0])[5], 0, 0, 320, 180)
    ab = region(rgb(tm.render_doc(mx, tm.mkdoc([[flat(KA, 0, 10)], [flat(KB, 0, 10, i=2)]]), "r2ab")[0])[5],
                0, 0, 320, 180)
    ba = region(rgb(tm.render_doc(mx, tm.mkdoc([[flat(KB, 0, 10)], [flat(KA, 0, 10, i=2)]]), "r2ba")[0])[5],
                0, 0, 320, 180)
    top = flat(GRN, 0, 10, i=3, transform={"scale": 0.5, "x": 0.0, "y": 0.0, "rotate": 0})
    with_hidden = tm.mkdoc([[top], [flat(KB, 0, 10, i=2)], [flat(KA, 0, 10)]])
    with_hidden["tracks"][1]["hidden"] = True
    h = rgb(tm.render_doc(mx, with_hidden, "r2hid")[0])
    without = rgb(tm.render_doc(mx, tm.mkdoc([[top], [flat(KA, 0, 10)]]), "r2without")[0])
    shown = rgb(tm.render_doc(mx, tm.mkdoc([[top], [flat(KB, 0, 10, i=2)], [flat(KA, 0, 10)]]), "r2shown")[0])
    diffs = {"A_on_top": float(np.abs(ab - A).max()), "B_on_top": float(np.abs(ba - B).max()),
             "hidden_vs_absent": float(np.abs(h - without).max()),
             "visible_vs_absent": float(np.abs(shown - without).max())}
    rl.record("R2", "video", diffs)
    assert diffs["A_on_top"] <= 3 and diffs["B_on_top"] <= 3
    assert diffs["hidden_vs_absent"] <= 1, diffs                    # nothing at all
    assert diffs["visible_vs_absent"] > 50                          # the middle track does show when visible


def test_r2_a_muted_audio_track_adds_nothing(mx):
    tone = tm.aitem(1, tm.TONE, 0, 0, 2_000_000)
    beeps = tm.aitem(2, tm.FB, 0, 0, 2_000_000)
    v = [[tm.vitem(1, tm.A, 0, 0, 60)]]
    muted = tm.mkdoc(v, [[tone], [beeps]])
    muted["tracks"][2]["muted"] = True
    x = rl.read_audio(tm.render_doc(mx, muted, "r2mute", {"format": "wav", "captions": "none"})[0])
    y = rl.read_audio(tm.render_doc(mx, tm.mkdoc(v, [[tone]]), "r2one", {"format": "wav", "captions": "none"})[0])
    z = rl.read_audio(tm.render_doc(mx, tm.mkdoc(v, [[tone], [beeps]]), "r2both",
                                    {"format": "wav", "captions": "none"})[0])
    n = min(len(x), len(y))
    d_mute = float(np.abs(x[:n] - y[:n]).max())
    d_heard = float(np.abs(z[:n] - y[:n]).max())
    rl.record("R2", "audio_max_abs_difference", {"muted_vs_absent": d_mute, "heard_vs_absent": d_heard})
    assert len(x) == len(y) and d_mute <= 1 / 32768 * 1.01, d_mute     # identical to the last bit
    assert d_heard > 0.1


# ── R3 every transition (H3) ───────────────────────────────────────────────
# PHASE3_M8_PLAN revision 7, §10.1 and §10.1.1. 16 types keep the revision 6 criteria. circleopen, circleclose,
# radial, zoomin and distance use the shape-specific criteria the owner approved on 2026-12-11 (Q-R3), each
# because of xfade's own definition (see §10.1.1): the circles cannot show 8 mixed frames in 10, a flat colour
# hides zoomin's zoom, and a flat pair makes distance switch the whole frame at once.

DIRECTION = {  # which part of the frame shows B first (xfade's definition of each name)
    "wipeleft": ("right", "left"), "slideleft": ("right", "left"), "smoothleft": ("right", "left"),
    "wiperight": ("left", "right"), "slideright": ("left", "right"), "smoothright": ("left", "right"),
    "wipeup": ("bottom", "top"), "slideup": ("bottom", "top"),
    "wipedown": ("top", "bottom"), "slidedown": ("top", "bottom"),
}
AMENDED = ("circleopen", "circleclose", "radial", "zoomin", "distance")      # §10.1.1
SHARE_TOL = 0.05                                    # the 8-level "differs" tolerance / 160 (B share on the flat pair)


def _parts(share):
    h, w = share.shape
    return {"left": share[:, :w // 2].mean(), "right": share[:, w // 2:].mean(), "top": share[:h // 2].mean(),
            "bottom": share[h // 2:].mean(), "centre": share[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20].mean(),
            "corners": np.mean([share[:20, :20].mean(), share[:20, -20:].mean(), share[-20:, :20].mean(),
                                share[-20:, -20:].mean()])}


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _transition(mx, ttype, a_mid=KA, b_mid=KB, name=None):
    a = tm.vitem(1, a_mid, 0, 0, 20)
    b = tm.vitem(2, b_mid, 20, 20, 20, tr=10)
    b["transition_in"]["type"] = ttype
    out, st = tm.render_doc(mx, tm.mkdoc([[a, b]]), name or f"r3_{ttype}")
    return rgb(out), st


def _half_frame(series):
    """The first frame index at which a share series reaches 0.5 (len(series) if never)."""
    return next((k for k, v in enumerate(series) if v >= 0.5), len(series))


def _monotone(series, tol=SHARE_TOL, rising=True):
    d = np.diff(np.asarray(series, dtype=float))
    return bool((d >= -tol).all()) if rising else bool((d <= tol).all())


def _common(f, st, ref_a, ref_b):
    return {"frame_count": st["frames"] == 40 and len(f) == 40,
            "pure_a_before": all(not rl.differs(f[k], ref_a, tol=3) for k in range(15)),
            "pure_b_after": all(not rl.differs(f[k], ref_b, tol=3) for k in range(25, 40))}


def _xfade_circle_model(ttype, k):
    """xfade's own definition of circleopen / circleclose on the flat A/B pair at transition frame k of 10
    (progress = 1 − k/10): the B share of each pixel."""
    h, w = 180, 320
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    r = np.hypot(x - w / 2, y - h / 2) / np.hypot(w / 2, h / 2)
    prog = 1 - k / 10
    if ttype == "circleopen":
        return 1 - _smoothstep(0, 1, r + (prog - 0.5) * 3)          # mix(A, B, m): B share 1 − m
    return _smoothstep(0, 1, r + (0.5 - prog) * 3)                   # mix(B, A, m): B share m


def _r3_circle(mx, ttype):
    """§10.1.1 circleopen / circleclose (flat pair): ring order per frame, each ring rises, ring half-frames in
    radius order over ≥ 3 frames, every frame equals xfade's definition within 8 levels per 20 px block, and the
    frames that differ from both A and B are exactly those the definition predicts."""
    f, st = _transition(mx, ttype)
    ref_a, ref_b = f[5], f[35]
    span = range(15, 25)
    h, w = 180, 320
    y, x = np.mgrid[0:h, 0:w]
    r = np.hypot(x - w / 2, y - h / 2) / np.hypot(w / 2, h / 2)
    ring = np.minimum((r * 6).astype(int), 5)
    share = [(COL_A[0] - f[k][..., 0]) / (COL_A[0] - COL_B[0]) for k in span]
    rings = [[float(s[ring == i].mean()) for i in range(6)] for s in share]
    outward = ttype == "circleclose"
    per_ring = [[rings[k][i] for k in range(10)] for i in range(6)]
    halves = [_half_frame(pr) for pr in per_ring]
    model = [np.repeat(_xfade_circle_model(ttype, k)[..., None], 3, axis=2) * (np.array(COL_B) - np.array(COL_A))
             + np.array(COL_A) for k in range(10)]
    model_err = [float(np.abs(rl.block_means(f[15 + k]) - rl.block_means(model[k])).max()) for k in range(10)]
    pred = [k for k in range(10) if rl.differs(model[k], ref_a) and rl.differs(model[k], ref_b)]
    got = [k for k in range(10) if rl.differs(f[15 + k], ref_a) and rl.differs(f[15 + k], ref_b)]
    checks = dict(_common(f, st, ref_a, ref_b),
                  ordered_by_radius_each_frame=all(_monotone(rr, rising=outward) for rr in rings),
                  each_ring_rises=all(_monotone(pr) for pr in per_ring),
                  rings_cross_half_in_radius_order=halves == sorted(halves, reverse=outward),
                  edge_spread_ge_3_frames=max(halves) - min(halves) >= 3,
                  matches_xfade_definition_within_8=max(model_err) <= 8.0,
                  differing_frames_as_defined=got == pred)
    save_png(f"m8-s4-qr3-{ttype}.png", np.concatenate([f[k] for k in span], axis=1))
    rec = {"pair": "flat A to flat B", "ring_share_by_frame": [[round(v, 3) for v in rr] for rr in rings],
           "ring_half_frames": halves, "model_block_error_by_frame": [round(e, 2) for e in model_err],
           "frames_differing_from_both": got, "predicted_by_definition": pred}
    return f, rec, checks


def _r3_radial(mx):
    """§10.1.1 radial (flat pair): ≥ 8 of 10 frames differ from both (kept); 8 sectors of 45° about the frame
    centre, clockwise from 12 o'clock (sector 0 = 12:00 to 1:30): every sector rises, in every frame the share does
    not rise from one sector to the next in sweep order (0.05), the sector half-frames are in sweep order over
    ≥ 4 frames."""
    f, st = _transition(mx, "radial")
    ref_a, ref_b = f[5], f[35]
    span = range(15, 25)
    h, w = 180, 320
    y, x = np.mgrid[0:h, 0:w]
    theta = np.mod(np.arctan2(x - w / 2 + 0.5, -(y - h / 2 + 0.5)), 2 * np.pi)       # clockwise from up
    sector = np.minimum((theta / (np.pi / 4)).astype(int), 7)
    share = [(COL_A[0] - f[k][..., 0]) / (COL_A[0] - COL_B[0]) for k in span]
    sec = [[float(s[sector == i].mean()) for i in range(8)] for s in share]
    per_sector = [[sec[k][i] for k in range(10)] for i in range(8)]
    halves = [_half_frame(ps) for ps in per_sector]
    differ_both = [k - 15 for k in span if rl.differs(f[k], ref_a) and rl.differs(f[k], ref_b)]
    checks = dict(_common(f, st, ref_a, ref_b),
                  ge_8_of_10_differ_from_both=len(differ_both) >= 8,
                  each_sector_rises=all(_monotone(ps) for ps in per_sector),
                  sweep_order_each_frame=all(_monotone(ss, rising=False) for ss in sec),
                  sectors_cross_half_in_sweep_order=halves == sorted(halves),
                  sweep_spread_ge_4_frames=max(halves) - min(halves) >= 4)
    save_png("m8-s4-qr3-radial.png", np.concatenate([f[k] for k in span], axis=1))
    rec = {"pair": "flat A to flat B", "sector_share_by_frame": [[round(v, 3) for v in ss] for ss in sec],
           "sector_half_frames": halves, "frames_differing_from_both": differ_both}
    return f, rec, checks


def _progress(f, ref_a, ref_b, span):
    """Normalised progress of each frame: dA / (dA + dB), d = mean absolute difference over the frame."""
    out = []
    for k in span:
        da, db = float(np.abs(f[k] - ref_a).mean()), float(np.abs(f[k] - ref_b).mean())
        out.append(da / (da + db) if da + db > 0 else 0.0)
    return out


def _distance_order(f, ref_a, ref_b, span):
    """§10.1.1 distance, check 4: the spatial order of the switched blocks on the flat-to-ramp pair.

    xfade's distance switches a pixel to B as soon as its A-B colour distance exceeds the remaining progress, and
    shows the rest as a dissolve. Per 20 px block: D = its A-B distance (largest channel difference of the block
    means of A and B; D increases from left to right on this ramp) and, per frame, "pure B" (near B) = the block
    mean is within 8 levels of B's. The far half is the blocks with D >= half the largest D.
    A near-B block by itself does not prove that xfade switched it by the distance threshold: a dissolve also
    brings some far blocks near B late in the transition (the dissolve control measures 0.07 of the far half at
    transition frame 9). The distance transition is identified only by the three checks together.
    Checks: (a) in every frame no far block is pure B while a far block whose distance is larger by more than one
    ramp step (one block column) is not; (b) the far half is fully switched by the last transition frame;
    (c) the switching is a moving front: >= 2 frames show a partial switched set (neither none nor all), each in
    distance order by (a). xfade switches the largest distances first, so the switched front expands from the
    right edge towards the left, from larger to smaller distance. (a) also holds for a fade (no far block near
    B) and for a cut, which (b) and (c) reject; (a) rejects near-B blocks not ordered by distance (a dissolve).
    The controls: test_r3_distance_order_control_rejects_a_dissolve."""
    ba, bb = rl.block_means(ref_a), rl.block_means(ref_b)
    dist = np.abs(bb - ba).max(axis=2)
    far = dist >= dist.max() / 2
    step = (dist.max() - dist.min()) / (dist.shape[1] - 1)
    d_far = dist[far]
    cols = np.nonzero(far)[1]
    pure = [(np.abs(rl.block_means(f[k]) - bb).max(axis=2) <= 8)[far] for k in span]
    share = [float(p.mean()) for p in pure]
    violations = [k for k, p in enumerate(pure)
                  if p.any() and (~p).any() and d_far[~p].max() > d_far[p].min() + step]
    partial = [k for k, v in enumerate(share) if 0.0 < v < 1.0]
    rec = {"far_half_min_distance": round(float(d_far.min()), 1), "largest_distance": round(float(dist.max()), 1),
           "ramp_step": round(float(step), 1), "far_switched_share_by_frame": [round(v, 3) for v in share],
           "far_columns_fully_switched_by_frame": [
               sorted(int(c) for c in set(cols) if p[cols == c].all()) for p in pure],
           "order_violation_frames": violations, "partial_frames": partial}
    checks = {"switched_blocks_in_distance_order": not violations,
              "far_half_switched_by_last_frame": share[-1] == 1.0,
              "moving_front_ge_2_partial_frames": len(partial) >= 2}
    return rec, checks


PAIRS = {"flat": (KA, KB, "flat A to flat B"), "bars_to_flat": (BARS, KB, "colour bars to flat B"),
         "flat_to_ramp": (KA, RAMP, "flat A to a ramp from A's colour (left) to B's (right)")}


def _r3_progress(mx, ttype, fixture):
    """§10.1.1 zoomin (colour bars to flat B) and distance (flat A to the ramp): ≥ 8 of 10 frames differ from both
    (kept); the progress dA / (dA + dB) never falls by more than 0.05 and no step is above 0.35. zoomin: the green
    bar left of the centre widens over frames 0–4 to ≥ 2× its width. distance: the pure-B block share rises in
    ≥ 4 steps, and the switched blocks follow the distance order (_distance_order). On the "flat" pair the same
    measures are the diagnostic of why that pair is unsuitable."""
    a_mid, b_mid, pair = PAIRS[fixture]
    f, st = _transition(mx, ttype, a_mid, b_mid, name=f"qr3_{ttype}_{fixture}")
    ref_a, ref_b = f[5], f[35]
    span = range(15, 25)
    differ_both = [k - 15 for k in span if rl.differs(f[k], ref_a) and rl.differs(f[k], ref_b)]
    prog = _progress(f, ref_a, ref_b, span)
    steps = np.diff([0.0] + prog + [1.0])
    rec = {"pair": pair, "frames_differing_from_both": differ_both, "progress_by_frame": [round(p, 3) for p in prog],
           "largest_step": round(float(steps.max()), 3)}
    checks = dict(_common(f, st, ref_a, ref_b),
                  ge_8_of_10_differ_from_both=len(differ_both) >= 8,
                  progress_never_falls=bool((steps >= -SHARE_TOL).all()),
                  **{"no_step_above_0.35": float(steps.max()) <= 0.35})
    if ttype == "zoomin" and fixture == "bars_to_flat":
        # the zoom: the green bar left of the centre (bar 3, x 120-160 in A) widens about the centre
        row = f[:, 90, :, :]
        green = [int((np.abs(row[k] - np.array(BAR_COLOURS[3])).max(axis=1) <= 40).sum()) for k in range(15, 20)]
        rec["green_bar_width_px_frames_0_to_4"] = green
        checks["zoom_widens_the_centre_bar"] = all(b >= a for a, b in zip(green, green[1:])) and green[-1] >= 2 * green[0]
    if ttype == "distance" and fixture == "flat_to_ramp":
        pure_b = [float((np.abs(rl.block_means(f[k]) - rl.block_means(ref_b)).max(axis=2) <= 8).mean())
                  for k in span]
        rec["pure_b_block_share"] = [round(v, 3) for v in pure_b]
        checks["pure_b_rises_over_ge_4_frames"] = _monotone(pure_b, tol=0.0) and \
            sum(1 for a, b in zip(pure_b, pure_b[1:]) if b > a) >= 4
        order, order_checks = _distance_order(f, ref_a, ref_b, span)
        rec["distance_order"] = order
        checks.update(order_checks)
    save_png(f"m8-s4-qr3-{ttype}-{fixture}.png", np.concatenate([f[k] for k in span], axis=1))
    return f, rec, checks


_SHEET: dict = {}


@pytest.mark.parametrize("ttype", timeline.TRANSITIONS)
def test_r3_every_transition_between_two_flat_colours(mx, ttype):
    """R3 for each of the 21 types (the test id is kept from revision 6). Two flat colours, except zoomin (colour
    bars to flat B) and distance (flat A to a ramp), §10.1.1."""
    if ttype in AMENDED:
        if ttype in ("circleopen", "circleclose"):
            f, rec, checks = _r3_circle(mx, ttype)
        elif ttype == "radial":
            f, rec, checks = _r3_radial(mx)
        else:
            f, rec, checks = _r3_progress(mx, ttype, "bars_to_flat" if ttype == "zoomin" else "flat_to_ramp")
        rec = dict(rec, criteria="PHASE3_M8_PLAN revision 7 §10.1.1", checks=checks)
    else:
        ref_a = rgb(tm.render_doc(mx, tm.mkdoc([[flat(KA, 0, 10)]]), "r3refa")[0])[5]
        ref_b = rgb(tm.render_doc(mx, tm.mkdoc([[flat(KB, 0, 10)]]), "r3refb")[0])[5]
        f, st = _transition(mx, ttype)
        span = range(15, 25)                                         # [C − L, C + R) with C = 20, d = 10
        differ_both = [k for k in span if rl.differs(f[k], ref_a) and rl.differs(f[k], ref_b)]
        share = [(COL_A[0] - f[k][..., 0]) / (COL_A[0] - COL_B[0]) for k in span]
        parts = [{p: round(float(v), 3) for p, v in _parts(s).items()} for s in share]
        checks = dict(_common(f, st, ref_a, ref_b), ge_8_of_10_differ_from_both=len(differ_both) >= 8)
        rec = {"criteria": "PHASE3_M8_PLAN §10.1 (unchanged from revision 6)", "pair": "flat A to flat B",
               "frames_differing_from_both": len(differ_both), "b_share_by_frame": parts}
        if ttype in DIRECTION:
            first, last = DIRECTION[ttype]
            lead = [p[first] - p[last] for p in parts]
            rec["direction"] = {"b_first_in": first, "lead_by_frame": [round(x, 3) for x in lead]}
            checks["direction"] = min(lead) >= -0.05 and max(lead) >= 0.3    # 0.05 = the 8-level tolerance / 160
        rec["checks"] = checks
    rl.record("R3", ttype, rec)
    _SHEET[ttype] = f[19]
    if len(_SHEET) == len(timeline.TRANSITIONS):
        tiles = [_SHEET[t] for t in timeline.TRANSITIONS]
        rows = [np.concatenate(tiles[i:i + 7], axis=1) for i in range(0, 21, 7)]
        save_png("m8-s4-r3-transitions-frame19.png", np.concatenate(rows, axis=0))
    assert all(checks.values()), {"failed": [k for k, v in checks.items() if not v], "rec": rec}


@pytest.mark.parametrize("ttype", ["zoomin", "distance"])
def test_r3_diagnostic_flat_pair_zoomin_and_distance(mx, ttype):
    """Diagnostic, not gated (§10.1.1): zoomin and distance on the original flat pair, measured with the same checks
    to show why that pair is unsuitable (zoomin: the zoom into a flat colour is invisible; distance: every pixel
    has the same distance, so the whole frame switches at once)."""
    f, rec, checks = _r3_progress(mx, ttype, "flat")
    rl.record("R3_diagnostic", f"{ttype}_flat_pair", dict(rec, checks=checks))   # recorded only


@pytest.mark.parametrize("ttype", ["fade", "dissolve"])
def test_r3_distance_order_control_rejects_a_dissolve(mx, ttype):
    """§10.1.1 distance, check 5 (test validity): xfade fade and dissolve on the same flat-to-ramp pair. Their
    aggregate pure-B share also grows (from the low-distance left side), so only check 4 can reject them, and
    each control is asserted per check: dissolve fails (a), the distance order; fade passes (a) and fails (b),
    the final far-half switch, and (c), the moving front."""
    f, st = _transition(mx, ttype, KA, RAMP, name=f"qr3_order_control_{ttype}")
    span = range(15, 25)
    rec, checks = _distance_order(f, f[5], f[35], span)
    pure_b = [float((np.abs(rl.block_means(f[k]) - rl.block_means(f[35])).max(axis=2) <= 8).mean()) for k in span]
    rec.update(checks=checks, pure_b_block_share=[round(v, 3) for v in pure_b])
    rl.record("R3_diagnostic", f"distance_order_control_{ttype}", rec)
    assert pure_b[-1] > pure_b[0], rec                  # the aggregate measure alone does not tell it apart
    assert not all(checks.values()), rec                # check 4 does
    if ttype == "dissolve":
        assert checks["switched_blocks_in_distance_order"] is False, rec
    else:                                               # fade
        assert checks["switched_blocks_in_distance_order"] is True, rec
        assert checks["far_half_switched_by_last_frame"] is False, rec
        assert checks["moving_front_ge_2_partial_frames"] is False, rec


# ── R4 looks and effects (H4) ──────────────────────────────────────────────
# PHASE3_M8_PLAN revision 7, §10.1 and §10.1.2. T_plan (reference noise + render noise + 1) for cinematic, bw,
# vivid, fade, the six limits and the order separation. T_cb (measured neutral colorbalance error + 1) for the
# colorbalance looks (vintage, warm, cool) and the two warm effect-order reference comparisons.

def signature(frame) -> np.ndarray:
    """Mean colour of the inner part of each of the 8 bars (8 × 3)."""
    return np.array([region(frame, i * 40 + 8, 20, i * 40 + 32, 160) for i in range(8)])


def ref_filter(mx, name: str, vf: str) -> np.ndarray:
    """The bars through one -vf chain, encoded exactly as processors.color_filter encodes."""
    out = mx["dir"] / f"ref_{name}.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(mx["paths"][BARS]), "-vf", vf, "-c:v", "libx264",
                    "-preset", "fast", "-crf", "18", "-threads", "0", "-c:a", "copy", str(out)], check=True)
    return signature(rgb(out)[10])


def ref_color_filter(mx, name: str, **kw) -> np.ndarray:
    out = mx["dir"] / f"cf_{name}.mp4"
    assert VideoProcessor.color_filter(str(mx["paths"][BARS]), str(out), **kw)
    return signature(rgb(out)[10])


def rendered(mx, name: str, effects) -> np.ndarray:
    it = tm.vitem(1, BARS, 0, 0, 20, fit="stretch", effects=effects)
    return signature(rgb(tm.render_doc(mx, tm.mkdoc([[it]]), f"r4_{name}")[0])[10])


@pytest.fixture(scope="module")
def r4_tolerance(mx):
    """T_plan, set from the reference run: how far each path moves the untouched bars (its encoding noise)."""
    src = signature(rgb(mx["paths"][BARS])[10])
    ref_noise = float(np.abs(ref_color_filter(mx, "identity") - src).max())     # eq at 0 / 1 / 1
    render_noise = float(np.abs(rendered(mx, "identity", []) - src).max())
    tol = ref_noise + render_noise + 1.0
    rl.record("R4", "tolerance", {"reference_noise": round(ref_noise, 2), "render_noise": round(render_noise, 2),
                                  "tolerance": round(tol, 2), "rule": "reference noise + render noise + 1"})
    return tol


NEUTRAL_CB = "colorbalance=rs=0:gs=0:bs=0"
CB_LOOKS = [k for k in timeline.LOOKS if "colorbalance" in __import__("processors").COLOR_PRESETS[k]]


@pytest.fixture(scope="module")
def r4_cb_tolerance(mx, r4_tolerance):
    """T_cb (§10.1.2): the neutral colorbalance control, run in this session on the same bars and the same two paths.
    A neutral colorbalance (all zero) is put in place of a look in processors.COLOR_PRESETS, which both
    processors.color_filter (the reference) and the renderer read, so the only difference left is each path's own
    conversion around colorbalance. Each colorbalance look with only its colorbalance zeroed is run the same way
    (vintage keeps its eq part). T_cb = the neutral error + 1 level."""
    import processors
    cases = {"neutral": NEUTRAL_CB}
    for look in CB_LOOKS:
        cases[f"{look}_zeroed"] = re.sub(r"colorbalance=[^,]*", NEUTRAL_CB, processors.COLOR_PRESETS[look])
    errors = {}
    with pytest.MonkeyPatch.context() as mp:
        for name, vf in cases.items():
            mp.setitem(processors.COLOR_PRESETS, "warm", vf)
            ref = ref_color_filter(mx, f"qr4_{name}", preset="warm")
            got = rendered(mx, f"qr4_{name}", [{"op": "look", "params": {"preset": "warm"}}])
            errors[name] = round(float(np.abs(got - ref).max()), 2)
    tol = errors["neutral"] + 1.0
    rl.record("R4", "qr4_neutral_colorbalance_control", {
        "criteria": "PHASE3_M8_PLAN revision 7 §10.1.2", "filters": cases, "neutral_errors": errors,
        "colorbalance_looks": CB_LOOKS, "plan_tolerance": round(r4_tolerance, 2),
        "formula": "measured neutral colorbalance error + 1 level", "colorbalance_tolerance": tol})
    return tol


def _look_tolerance(look, r4_tolerance, r4_cb_tolerance):
    return (r4_cb_tolerance, "T_cb") if look in CB_LOOKS else (r4_tolerance, "T_plan")


_LOOK_TILES: dict = {}


@pytest.mark.parametrize("look", timeline.LOOKS)
def test_r4_each_look_matches_color_filter(mx, r4_tolerance, r4_cb_tolerance, look):
    ref = ref_color_filter(mx, look, preset=look)
    got = rendered(mx, look, [{"op": "look", "params": {"preset": look}}])
    err = float(np.abs(got - ref).max())
    tol, which = _look_tolerance(look, r4_tolerance, r4_cb_tolerance)
    rl.record("R4", f"look_{look}", {"max_channel_error": round(err, 2), "tolerance": round(tol, 2),
                                    "tolerance_rule": which, "reference": ref.round(1).tolist(),
                                    "rendered": got.round(1).tolist()})
    _LOOK_TILES[look] = got
    assert err <= tol, (err, tol, which)


LIMITS = [("brightness", -1.0), ("brightness", 1.0), ("contrast", 0.0), ("contrast", 3.0), ("saturation", 0.0),
          ("saturation", 3.0)]


@pytest.mark.parametrize("param,value", LIMITS)
def test_r4_colour_at_its_limits_matches_color_filter(mx, r4_tolerance, param, value):
    p = {"brightness": 0.0, "contrast": 1.0, "saturation": 1.0, param: value}
    ref = ref_color_filter(mx, f"{param}{value}", preset="none", **p)
    got = rendered(mx, f"{param}{value}", [{"op": "color", "params": p}])
    err = float(np.abs(got - ref).max())
    rl.record("R4", f"{param}_{value}", {"max_channel_error": round(err, 2), "tolerance_rule": "T_plan"})
    assert err <= r4_tolerance, (err, r4_tolerance)


def test_r4_two_effects_follow_the_document_order(mx, r4_tolerance, r4_cb_tolerance):
    import processors
    grey = {"op": "color", "params": {"brightness": 0.0, "contrast": 1.0, "saturation": 0.0}}
    warm = {"op": "look", "params": {"preset": "warm"}}
    grey_vf = "eq=brightness=0.00:contrast=1.00:saturation=0.00"
    r1 = ref_filter(mx, "grey_warm", f"{grey_vf},{processors.COLOR_PRESETS['warm']}")
    r2 = ref_filter(mx, "warm_grey", f"{processors.COLOR_PRESETS['warm']},{grey_vf}")
    g1 = rendered(mx, "grey_warm", [grey, warm])
    g2 = rendered(mx, "warm_grey", [warm, grey])
    e1, e2 = float(np.abs(g1 - r1).max()), float(np.abs(g2 - r2).max())
    apart = float(np.abs(g1 - g2).max())
    rl.record("R4", "order", {"grey_then_warm_error": round(e1, 2), "warm_then_grey_error": round(e2, 2),
                              "reference_tolerance": round(r4_cb_tolerance, 2), "reference_tolerance_rule": "T_cb",
                              "orders_differ_by": round(apart, 2), "separation_required": round(3 * r4_tolerance, 2),
                              "separation_rule": "> 3 × T_plan"})
    assert e1 <= r4_cb_tolerance and e2 <= r4_cb_tolerance, (e1, e2, r4_cb_tolerance)
    assert apart > 3 * r4_tolerance, (apart, r4_tolerance)


def test_r4_neutral_colorbalance_control_is_in_the_evidence(mx, r4_tolerance, r4_cb_tolerance):
    """§10.1.2: the neutral control runs in every evidence run and is recorded; T_cb applies to exactly the three
    colorbalance looks."""
    ctl = rl.RESULTS["R4"]["qr4_neutral_colorbalance_control"]
    assert set(CB_LOOKS) == {"vintage", "warm", "cool"}, CB_LOOKS
    assert set(ctl["neutral_errors"]) == {"neutral", "vintage_zeroed", "warm_zeroed", "cool_zeroed"}, ctl
    assert all(np.isfinite(v) for v in ctl["neutral_errors"].values()), ctl
    assert r4_cb_tolerance == ctl["neutral_errors"]["neutral"] + 1.0


# ── R5 transform, crop, position (H5) ──────────────────────────────────────

def _masks(f):
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    return {"any": f.max(axis=2) > 60, "red": (r > 150) & (g < 90) & (b < 90),
            "green": (g > 140) & (r < 90) & (b < 90), "blue": (b > 150) & (r < 90) & (g < 90)}


def _centroid(m):
    ys, xs = np.nonzero(m)
    return (float(xs.mean()), float(ys.mean())) if len(xs) else None


R5_CASES = {
    # name: (transform, crop, expected box x0, y0, x1, y1 in the 640 × 360 frame)
    "scale_0.5": ({"scale": 0.5, "x": -0.25, "y": 0.25, "rotate": 0}, None, (0, 190, 320, 350)),
    "rotate_90": ({"scale": 0.5, "x": -0.25, "y": 0.25, "rotate": 90}, None, (115, 180, 205, 360)),
    "rotate_180": ({"scale": 0.5, "x": -0.25, "y": 0.25, "rotate": 180}, None, (0, 190, 320, 350)),
    "crop_left_half": ({"scale": 0.5, "x": -0.25, "y": 0.25, "rotate": 0}, {"l": 0.5, "t": 0.0, "r": 0.0, "b": 0.0},
                       (70, 180, 250, 360)),
}


def test_r5_video_crop_at_an_odd_pixel_offset_keeps_the_picture_in_place(mx):
    """A 4:2:0 video marker cropped by 9 source pixels on the left (an odd offset), contain, scale 1: the cropped
    picture 151 × 80 fills the width (× 640/151), so the red/green edge (source x 80, cropped x 71) is at
    71 × 640 / 151 = 300.9 px. Measured on luma (where its level crosses halfway from red to green): chroma is
    subsampled, so a colour edge can only be placed to half a chroma sample."""
    it = tm.vitem(1, MARKV, 0, 0, 10, crop={"l": 9 / 160, "t": 0.0, "r": 0.0, "b": 0.0})
    out = tm.render_doc(mx, tm.mkdoc([[it]], w=640, h=360), "r5_odd_crop")[0]
    y = rl.read_gray(out, 640, 360)[5].astype(np.float64)[180]
    mid = (y[200] + y[400]) / 2                                     # inside the red half, inside the green half
    j = int(np.argmax(y > mid))
    edge = j - 1 + (mid - y[j - 1]) / (y[j] - y[j - 1])
    want = 71 * 640 / 151
    plan = compiler.geometry(it, mx["src"][MARKV], 640, 360)
    rl.record("R5", "video_crop_odd_offset", {"edge_px": round(edge, 1), "expected_px": round(want, 1),
                                              "error_px": round(abs(edge - want), 1), "chain": list(plan.chain)})
    assert abs(edge - want) <= 2, (edge, want, plan.chain)


# S4-F2 (owner-approved): every crop compiler.geometry writes is exact, and segments cached with the old
# crop graph are not reused.
F2_CASES = {
    # name: (crop, transform): the source crop, the crop to the visible part, and both
    "source_crop": ({"l": 9 / 160, "t": 3 / 80, "r": 0.0, "b": 0.0}, None),
    "visible_part": (None, {"scale": 1.0, "x": 0.3, "y": -0.2, "rotate": 0}),
    "both": ({"l": 9 / 160, "t": 0.0, "r": 0.0, "b": 5 / 80}, {"scale": 1.5, "x": 0.35, "y": 0.1, "rotate": 90}),
}


@pytest.mark.parametrize("case", list(F2_CASES))
def test_s4f2_every_generated_crop_is_exact(mx, case):
    crop, tf = F2_CASES[case]
    kw = {}
    if crop:
        kw["crop"] = crop
    if tf:
        kw["transform"] = tf
    it = tm.vitem(1, MARKV, 0, 0, 10, **kw)
    chain = list(compiler.geometry(it, mx["src"][MARKV], 640, 360).chain)
    crops = [c for c in chain if c.startswith("crop=")]
    rl.record("R5", f"s4f2_crop_filters_{case}", {"chain": chain})
    assert len(crops) == (2 if case == "both" else 1), chain
    assert all(c.endswith(":exact=1") for c in crops), chain


def test_s4f2_segments_cached_with_the_old_crop_graph_are_rendered_again(mx, monkeypatch):
    """Render with the crop graph as it was before S4-F2 (no exact=1) into the shared cache, then with the current
    graph: no segment may be reused across the change, and the current graph is reused on a second render."""
    real = compiler.geometry

    def legacy(it, src, W, H):
        g = real(it, src, W, H)
        return compiler.Geometry(g.visible, tuple(c.replace(":exact=1", "") for c in g.chain), g.pad)

    it = tm.vitem(1, MARKV, 0, 0, 12, crop={"l": 7 / 160, "t": 0.0, "r": 0.0, "b": 0.0})
    doc = tm.mkdoc([[it]], w=640, h=360)
    monkeypatch.setattr(compiler, "geometry", legacy)
    _, old = tm.render_doc(mx, doc, "f2_cache_old")
    monkeypatch.setattr(compiler, "geometry", real)
    _, new = tm.render_doc(mx, doc, "f2_cache_new")
    _, again = tm.render_doc(mx, doc, "f2_cache_again")
    rl.record("R5", "s4f2_cache", {"old": {k: old[k] for k in ("reused", "rendered", "segment_keys")},
                                   "new": {k: new[k] for k in ("reused", "rendered", "segment_keys")},
                                   "again": {k: again[k] for k in ("reused", "rendered", "segment_keys")}})
    assert new["reused"] == 0 and new["rendered"] >= 1, (old, new)
    assert not set(old["segment_keys"]) & set(new["segment_keys"]), (old["segment_keys"], new["segment_keys"])
    assert again["rendered"] == 0 and again["segment_keys"] == new["segment_keys"]


@pytest.mark.parametrize("case", list(R5_CASES))
def test_r5_marker_position_size_and_orientation(mx, case):
    tf, crop, want = R5_CASES[case]
    it = tm.vitem(1, MARK, 0, 0, 10, transform=tf)
    if crop:
        it["crop"] = crop
    f = rgb(tm.render_doc(mx, tm.mkdoc([[it]], w=640, h=360), f"r5_{case}")[0], 640, 360)[5]
    m = _masks(f)
    box = rl.ink_box(m["any"])
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    wx, wy = (want[0] + want[2]) / 2, (want[1] + want[3]) / 2
    size_err = (abs((box[2] - box[0]) - (want[2] - want[0])), abs((box[3] - box[1]) - (want[3] - want[1])))
    c = {k: _centroid(m[k]) for k in ("red", "green", "blue")}
    if case == "scale_0.5":
        orient = c["red"][0] < c["green"][0] and c["blue"][1] < min(c["red"][1], c["green"][1])
    elif case == "rotate_90":                                      # clockwise: left → top, top → right
        orient = c["red"][1] < c["green"][1] and c["blue"][0] > max(c["red"][0], c["green"][0])
    elif case == "rotate_180":
        orient = c["red"][0] > c["green"][0] and c["blue"][1] > max(c["red"][1], c["green"][1])
    else:                                                          # the left (red) half is cropped away
        orient = c["red"] is None and c["blue"][1] < c["green"][1]
    rec = {"box": box, "expected_box": want, "centre_error_px": [round(abs(cx - wx), 1), round(abs(cy - wy), 1)],
           "size_error_px": size_err, "orientation_ok": orient}
    rl.record("R5", case, rec)
    save_png(f"m8-s4-r5-{case}.png", f)
    assert abs(cx - wx) <= 2 and abs(cy - wy) <= 2, rec
    assert max(size_err) <= 2, rec
    assert orient, rec


# ── R8 output integrity by format kind (H8, H9, H10) ───────────────────────

N, D = tm.NTSC
N_FRAMES = 120                                                      # 4.004 s at 29.97
CODEC_FRAME = {"aac": 1024, "opus": 960, "mp3": 1152, "pcm_s16le": 0}
VIDEO_CODEC = {"h264": "h264", "h265": "hevc", "vp9": "vp9", "prores": "prores"}
AUDIO_CODEC = {"mp4_h264": "aac", "mp4_h265": "aac", "webm_vp9": "opus", "mov_prores": "pcm_s16le", "m4a": "aac",
               "wav": "pcm_s16le", "mp3": "mp3"}
SUB_LANG = "fr"
SUB_LANG_TAGS = {"fr", "fre", "fra"}                               # ISO 639-1, 639-2/B, 639-2/T


def content_doc(captions=True):
    """The pattern source C on V2 (frame-exact content), the flash-and-beep source as a box in the bottom-right
    corner on V1 with its linked sound (A/V sync), and one French caption track (soft subtitles)."""
    v = tm.vitem(1, CT, 0, 0, N_FRAMES, fps=tm.NTSC, src_fps=tm.NTSC)
    box = tm.vitem(2, FBT, 0, 0, N_FRAMES, fps=tm.NTSC, src_fps=tm.NTSC, link="l1",
                   transform={"scale": 0.25, "x": 0.375, "y": 0.375, "rotate": 0})
    a = tm.aitem(1, FBT, 0, 0, time_of(N_FRAMES, N, D), link="l1")
    cue = {"id": "q_1", "start_us": 0, "end_us": 2_000_000, "text": "Bonjour"}
    doc = tm.mkdoc([[box], [v]], [[a]], fps=tm.NTSC, captions=[([cue], tm.style())] if captions else [])
    if captions:
        doc["tracks"][-1]["language"] = SUB_LANG
    return doc


def audio_doc(loudness="off", mid=FBT):
    a = tm.aitem(1, mid, 0, 0, time_of(N_FRAMES, N, D))
    d = tm.mkdoc([], [[a]], fps=tm.NTSC, loudness=loudness)
    return d


def flash_times(f_box):
    lum = f_box.mean(axis=(1, 2, 3)) if f_box.ndim == 4 else f_box.mean(axis=(1, 2))
    return [k * D / N for k in range(len(lum)) if lum[k] > 128 and (k == 0 or lum[k - 1] <= 128)]


def no_source_tags(out) -> bool:
    text = rl.ffmpeg_info(out)
    return not any(t in text for t in SRC_TAGS)


@pytest.mark.parametrize("fmt", [f for f in render.FORMATS if render.FORMATS[f]["video"] and f != "gif"])
def test_r8_video_formats(mx, fmt):
    spec = render.FORMATS[fmt]
    out, st = tm.render_doc(mx, content_doc(), f"r8_{fmt}", {"format": fmt, "captions": "soft"})
    ss = rl.streams(out)
    kinds = [s["kind"] for s in ss]
    v, a = [s for s in ss if s["kind"] == "video"], [s for s in ss if s["kind"] == "audio"]
    subs = [s for s in ss if s["kind"] == "subtitle"]
    rc, msg = rl.full_decode(out)
    g = rl.read_gray(out)
    pk = rl.packets(out)
    vi, ai = v[0]["index"], a[0]["index"]
    v0, v1 = rl.stream_span_s(pk[vi])
    a_pts0 = min(p[1] for p in pk[ai]["packets"])
    priming_s = float(max(0, -a_pts0) * pk[ai]["tb"])
    n_samples, rate, ch = rl.decoded_samples(out)
    dur_s = st["duration_us"] / 1e6
    want_samples = Fraction(st["duration_us"] * rate, 1_000_000)
    frame_s = D / N
    cf = CODEC_FRAME[AUDIO_CODEC[fmt]]
    got = rl.decode_all(out)
    box = rl.read_gray(out, 320, 180)[:, 140:175, 245:315]
    flashes = flash_times(box)
    beeps = rl.onsets(rl.read_audio(out), thresh=0.02)
    sync = [abs(x - y) for x, y in zip(flashes, beeps)]
    if out.suffix in (".mp4", ".mov"):
        atoms = rl.top_atoms(out)
        layout_ok = atoms.index("moov") < atoms.index("mdat")
        layout = atoms
    else:
        children = rl.webm_segment_children(out)
        layout_ok = rl.WEBM_CUES in children
        layout = children
    checks = {
        "streams": kinds.count("video") == 1 and kinds.count("audio") == 1 and len(subs) == 1,
        "full_decode": rc == 0 and msg == "",
        "frame_count": len(g) == N_FRAMES and len(pk[vi]["packets"]) == N_FRAMES,
        "sample_count": abs(n_samples - want_samples) <= cf,
        "stream_durations": abs((v1 - v0) - n_samples / rate) <= frame_s + priming_s,
        "size_and_rate": (v[0]["width"], v[0]["height"]) == (320, 180)
        and abs(len(pk[vi]["packets"]) / (v1 - v0) - N / D) < 0.01 and rate == 48000 and ch == 2,
        "codec": v[0]["codec"] == VIDEO_CODEC[spec["video"]] and a[0]["codec"] == AUDIO_CODEC[fmt],
        "container_layout": layout_ok,
        "no_source_tags": no_source_tags(out),
        "subtitle_language": bool(subs) and (subs[0]["lang"] or "").lower() in SUB_LANG_TAGS,
        "content_frames": got == [(3, k) for k in range(N_FRAMES)],
        "content_av_sync": len(flashes) == len(beeps) >= 4 and max(sync) <= frame_s,
    }
    rl.record("R8", fmt, {"checks": checks, "streams": [s["line"] for s in ss], "decode_output": msg,
                          "frames": len(g), "packets": len(pk[vi]["packets"]), "samples": n_samples,
                          "expected_samples": float(want_samples), "codec_frame": cf, "video_span_s": [v0, v1],
                          "audio_s": n_samples / rate, "priming_s": priming_s, "layout": layout,
                          "subtitle_lang": subs[0]["lang"] if subs else None, "av_offsets_ms":
                          [round((y - x) * 1000, 2) for x, y in zip(flashes, beeps)]})
    assert all(checks.values()), {k: v for k, v in checks.items() if not v}


# S4-F1 (owner-approved with conditions): the soft-subtitle language of every language in the editor's
# Language menu, in every video format with subtitles. The menu is read from the editor's own list
# (frontend captionLanguages.ts), so a language added there must be added to the tables below.
# MP4 stores ISO 639-2/T codes (ISO/IEC 14496-12 mdhd). The bundled FFmpeg writes any 3-letter code there.
# MOV stores QuickTime language codes: FFmpeg 9.0.2 keeps only codes in its QuickTime table (fra, ger, may,
# chi; it drops fre, deu, msa, zho and yue), so MOV has its own column. Neither container records a script
# or region: zh-Hans and zh-Hant give the same tag, and pt-BR gives "por" (documented in the report).
# WebM is unchanged: it keeps the primary subtag as before (render_job._soft_subs).
LANG_TS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "features" / "video" / "captionLanguages.ts"
LANG_MP4 = {"en": "eng", "ms": "msa", "zh-Hans": "zho", "zh-Hant": "zho", "yue": "yue", "ta": "tam", "id": "ind",
            "th": "tha", "vi": "vie", "ja": "jpn", "ko": "kor", "hi": "hin", "ar": "ara", "es": "spa", "fr": "fra",
            "de": "deu", "pt-BR": "por"}
LANG_MOV = dict(LANG_MP4, ms="may", de="ger", yue="chi", **{"zh-Hans": "chi", "zh-Hant": "chi"})


def editor_languages():
    text = LANG_TS.read_text(encoding="utf-8")
    block = text[text.index("export const LANGUAGES"):]
    block = block[block.index("= ["):block.index("\n]")]
    return re.findall(r"code: '([^']+)'", block)


def mdhd_languages(path: Path):
    """Each track's raw mdhd language field, in file order (MOV: a QuickTime code below 0x400)."""
    d = path.read_bytes()
    out, i = [], d.find(b"mdhd")
    while i >= 0:
        o = i + 4 + 4 + (28 if d[i + 4] == 1 else 16)
        out.append(int.from_bytes(d[o:o + 2], "big"))
        i = d.find(b"mdhd", i + 4)
    return out


@pytest.mark.parametrize("fmt", ["mp4_h264", "mp4_h265", "mov_prores", "webm_vp9"])
def test_r8_every_editor_language_keeps_a_subtitle_language_tag(mx, fmt):
    langs = editor_languages()
    v = tm.vitem(1, CT, 0, 0, 10, fps=tm.NTSC, src_fps=tm.NTSC)
    cue = {"id": "q_1", "start_us": 0, "end_us": 300_000, "text": "Hi"}
    doc = tm.mkdoc([[v]], [], fps=tm.NTSC, captions=[([dict(cue)], tm.style()) for _ in langs])
    for t, code in zip([t for t in doc["tracks"] if t["kind"] == "caption"], langs):
        t["language"] = code
    out, _ = tm.render_doc(mx, doc, f"r8_lang_{fmt}", {"format": fmt, "captions": "soft"})
    got = [s["lang"] for s in rl.streams(out) if s["kind"] == "subtitle"]
    if fmt == "webm_vp9":
        want = [re.match(r"[A-Za-z]{2,3}", c).group(0).lower() for c in langs]
    else:
        table = LANG_MOV if fmt == "mov_prores" else LANG_MP4
        want = [table.get(c) for c in langs]
    checks = {
        "menu_has_17_languages": len(langs) == 17 and all(c in LANG_MP4 for c in langs),
        "one_subtitle_stream_per_track": len(got) == len(langs),
        "no_absent_or_und_tag": all(g not in (None, "", "und") for g in got),
        "tags_as_expected": got == want,
    }
    rl.record("R8", f"subtitle_languages_{fmt}", {"checks": checks, "languages": langs, "tags": got,
                                                  "expected": want, "mdhd": mdhd_languages(out)
                                                  if out.suffix in (".mp4", ".mov") else None})
    assert all(checks.values()), {"failed": [k for k, v in checks.items() if not v], "got": got, "want": want}


# Custom codes ("Other…", any tag timeline.valid_language accepts). render.container_language maps the primary
# subtag through the menu table when it is a menu language (so zh-HK, en-GB, es-419, pt-PT, fr-CA and yue-HK are
# mapped like zh, en, es, pt, fr and yue) and otherwise passes the lower-cased primary subtag on unchanged. What each
# container then keeps is FFmpeg 9.0.2's behaviour, measured here; None = no language tag at all (raw mdhd 0x7FFF):
#   MP4: any 3-letter code is written as given (ISO 639-2/B codes such as fre, ger, dut included, although the
#        mdhd field is defined as ISO 639-2/T); a 2-letter code outside the menu gets no tag;
#   MOV: only codes in FFmpeg's QuickTime table are kept (ita, rus, dut, ger); other 3-letter codes (fil, haw, nld,
#        fre) and every 2-letter code outside the menu get no tag;
#   WebM: unchanged, the primary subtag as given (2 or 3 letters); script and region are not kept.
CUSTOM = ["sw", "it", "fil", "haw", "nld", "ita", "rus", "dut", "fre", "ger", "zh-HK", "en-GB", "es-419", "pt-PT",
          "fr-CA", "yue-HK", "sr-Latn-RS"]
CUSTOM_MP4 = {"sw": None, "it": None, "fil": "fil", "haw": "haw", "nld": "nld", "ita": "ita", "rus": "rus",
              "dut": "dut", "fre": "fre", "ger": "ger", "zh-HK": "zho", "en-GB": "eng", "es-419": "spa",
              "pt-PT": "por", "fr-CA": "fra", "yue-HK": "yue", "sr-Latn-RS": None}
CUSTOM_MOV = dict(CUSTOM_MP4, fil=None, haw=None, nld=None, fre=None, **{"zh-HK": "chi", "yue-HK": "chi"})


@pytest.mark.parametrize("fmt", ["mp4_h264", "mp4_h265", "mov_prores", "webm_vp9"])
def test_r8_custom_language_codes_in_each_container(mx, fmt):
    assert all(timeline.valid_language(c) for c in CUSTOM)
    v = tm.vitem(1, CT, 0, 0, 10, fps=tm.NTSC, src_fps=tm.NTSC)
    cue = {"id": "q_1", "start_us": 0, "end_us": 300_000, "text": "Hi"}
    doc = tm.mkdoc([[v]], [], fps=tm.NTSC, captions=[([dict(cue)], tm.style()) for _ in CUSTOM])
    for t, code in zip([t for t in doc["tracks"] if t["kind"] == "caption"], CUSTOM):
        t["language"] = code
    out, _ = tm.render_doc(mx, doc, f"r8_custom_lang_{fmt}", {"format": fmt, "captions": "soft"})
    got = [s["lang"] for s in rl.streams(out) if s["kind"] == "subtitle"]
    if fmt == "webm_vp9":
        want = [c.split("-")[0].lower() for c in CUSTOM]
    else:
        want = [(CUSTOM_MOV if fmt == "mov_prores" else CUSTOM_MP4)[c] for c in CUSTOM]
    raw = mdhd_languages(out)[-len(CUSTOM):] if out.suffix in (".mp4", ".mov") else None
    untagged = [c for c, g in zip(CUSTOM, got) if g in (None, "", "und")]
    rl.record("R8", f"custom_subtitle_languages_{fmt}", {"codes": CUSTOM, "tags": got, "expected": want,
                                                         "mdhd": raw, "untagged": untagged})
    assert len(got) == len(CUSTOM), got
    assert got == want, {"got": dict(zip(CUSTOM, got)), "want": dict(zip(CUSTOM, want))}
    if raw is not None:                                 # untagged = the container's "unspecified" value
        assert all((r == 0x7FFF) == (w is None) for r, w in zip(raw, want)), raw


@pytest.mark.parametrize("fmt", [f for f in render.FORMATS if not render.FORMATS[f]["video"]])
def test_r8_audio_only_formats(mx, fmt):
    out, st = tm.render_doc(mx, audio_doc(), f"r8_{fmt}", {"format": fmt, "captions": "none"})
    ss = rl.streams(out)
    kinds = [s["kind"] for s in ss]
    a = [s for s in ss if s["kind"] == "audio"]
    rc, msg = rl.full_decode(out)
    n_samples, rate, ch = rl.decoded_samples(out)
    dur_s = st["duration_us"] / 1e6
    want_samples = Fraction(st["duration_us"] * rate, 1_000_000)
    cf = CODEC_FRAME[AUDIO_CODEC[fmt]]
    beeps = rl.onsets(rl.read_audio(out), thresh=0.02)
    want_beeps = [int(np.ceil(s * N / D)) * D / N for s in range(4)]      # the source's flash frames
    if fmt == "m4a":
        atoms = rl.top_atoms(out)
        layout_ok, layout = atoms.index("moov") < atoms.index("mdat"), atoms
    elif fmt == "wav":
        layout = rl.wav_header(out)
        layout_ok = layout["riff_ok"] and layout["data_ok"]
    else:
        layout_ok, layout = True, "no check (MP3)"
    loud_out, _ = tm.render_doc(mx, audio_doc("-16", tm.TONE), f"r8_{fmt}_loud", {"format": fmt, "captions": "none"})
    loud = rl.ebur128(loud_out)
    checks = {
        "streams": kinds == ["audio"],
        "full_decode": rc == 0 and msg == "",
        "sample_count": abs(n_samples - want_samples) <= cf,
        "duration": abs(Fraction(n_samples, rate) - Fraction(st["duration_us"], 1_000_000)) <= Fraction(max(cf, 1), rate),
        "rate_and_channels": rate == 48000 and ch == 2,
        "codec": a[0]["codec"] == AUDIO_CODEC[fmt],
        "container_layout": layout_ok,
        "no_source_tags": no_source_tags(out),
        "content_beep_timing": len(beeps) == 4 and max(abs(x - y) for x, y in zip(beeps, want_beeps)) <= D / N,
        "content_loudness": abs(loud["integrated_lufs"] + 16) <= 1.0,
    }
    rl.record("R8", fmt, {"checks": checks, "streams": [s["line"] for s in ss], "decode_output": msg,
                          "samples": n_samples, "expected_samples": float(want_samples), "codec_frame": cf, "layout": layout,
                          "beeps_s": [round(b, 4) for b in beeps], "loudness": loud})
    assert all(checks.values()), {k: v for k, v in checks.items() if not v}


def test_r8_gif(mx):
    doc = content_doc(captions=False)
    out, st = tm.render_doc(mx, doc, "r8_gif", {"format": "gif", "captions": "none"})
    ref, _ = tm.render_doc(mx, doc, "r8_gif_mp4", {"format": "mp4_h264", "captions": "none"})
    ss = rl.streams(out)
    kinds = [s["kind"] for s in ss]
    rc, msg = rl.full_decode(out)
    gif = rl.read_rgb(out, 320, 180).astype(np.float64)
    mp4 = rl.read_rgb(ref, 320, 180).astype(np.float64)
    dur_s = st["duration_us"] / 1e6
    want_frames = round(dur_s * render.GIF_FPS)
    palette = np.unique(gif.reshape(-1, 3), axis=0)
    content = {}
    for name, k in (("first", 0), ("middle", len(gif) // 2), ("last", len(gif) - 1)):
        j = round(k * N / D / render.GIF_FPS)
        sid, idx = rl.decode(gif[k].mean(axis=2))
        cands = [x for x in (j - 1, j, j + 1) if 0 <= x < len(mp4)]
        best = min(cands, key=lambda x: np.abs(rl.block_means(gif[k]) - rl.block_means(mp4[x])).max())
        # The plan names no number for the palette tolerance. The S4 rule for "the same picture" is used: no
        # 20 × 20 block mean differs by more than 8 (rl.differs). Recorded with it: the largest distance from an
        # MP4 pixel to the nearest colour of the GIF's palette (the quantisation alone, before dithering).
        px = mp4[best].reshape(-1, 3)[::7]
        qerr = float(np.min(np.abs(px[:, None, :] - palette[None, :, :]).max(axis=2), axis=1).max())
        err = float(np.abs(rl.block_means(gif[k]) - rl.block_means(mp4[best])).max())
        content[name] = {"gif_frame": k, "mp4_frame": best, "pattern": [sid, idx], "block_error": round(err, 2),
                         "palette_quantisation_error": round(qerr, 2), "tolerance": 8.0,
                         "ok": sid == 3 and idx == best and not rl.differs(gif[k], mp4[best])}
    w, h = ss[0].get("width"), ss[0].get("height")
    checks = {
        "streams": kinds == ["video"],
        "full_decode": rc == 0 and msg == "",
        "frame_count": abs(len(gif) - want_frames) <= 1,
        "size": w is not None and max(w, h) <= render.GIF_MAX_PX and abs(w / h - 320 / 180) < 0.02,
        "duration": dur_s <= render.GIF_MAX_S,
        "codec": ss[0]["codec"] == "gif",
        "content": all(c["ok"] for c in content.values()),
    }
    rl.record("R8", "gif", {"checks": checks, "streams": [s["line"] for s in ss], "frames": len(gif),
                            "expected_frames": want_frames, "content": content})
    assert all(checks.values()), {k: v for k, v in checks.items() if not v}


def test_r8_vertical_preset_with_a_landscape_source_in_cover(mx):
    it = tm.vitem(1, CT, 0, 0, 60, fps=(30, 1), src_fps=tm.NTSC, fit="cover")
    it["in_us"], it["out_us"] = 0, time_of(60, *tm.NTSC)
    out, st = tm.render_doc(mx, tm.mkdoc([[it]], w=1080, h=1920), "r8_vertical", {"format": "mp4_h264",
                                                                                   "captions": "none"})
    v = [s for s in rl.streams(out) if s["kind"] == "video"][0]
    f = rl.read_rgb(out, 1080, 1920)[10].astype(np.float64)
    # cover: 320 × 180 → scale max(1080/320, 1920/180) = 10.667, 3413 px wide, centred: source x 109.3–210.7.
    # The source-id band (rows 5/18 … 1/2) is white for x < 160 (id 3: bits 0, 1) and black after, so the
    # edge falls at (160 − 109.33) × 10.667 = 540 px; the plain bottom half reaches every edge (no bars).
    band = f[620:900].mean(axis=(0, 2))
    edge = int(np.argmax(band < 128))
    bottom = f[1000:1900]
    checks = {"size": (v["width"], v["height"]) == (1080, 1920), "frames": st["output"]["frames"] == 60,
              "cover_edge_at_540": abs(edge - 540) <= 2,
              "no_bars": float(np.abs(bottom - 40).max()) <= 6 and float(f[:, :4].mean()) > 20}
    rl.record("R8", "vertical_cover", {"checks": checks, "edge_px": edge, "stream": v["line"]})
    save_png("m8-s4-r8-vertical-cover.png", f[::4, ::4])
    assert all(checks.values()), checks
