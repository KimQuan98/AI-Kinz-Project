"""
The render compiler (PHASE3_PLAN.md §4.1, §4.2, §4.4): a validated timeline
in, FFmpeg filter graphs out. Pure: no I/O, no subprocesses, no clock.

    plan(doc, sources, out, rng=None) → Plan
        segments: one video-only graph per segment (§4.4 boundaries)
        frames:   the exact output frame count

Every graph is assembled here from fixed node builders. Numbers are
formatted here (`_f`), filter names come from ALLOWED_FILTERS, labels are
positional. No user text (names, file names, caption text) enters a graph:
inputs are referred to by position (the runner adds `-i <path>`), and each
burned-in caption track is a placeholder {ASS<i>} for a server-written ASS
file whose path the runner escapes with processors._ffmpeg_filter_path.

Frame contract (§4.2.1), on the sequence grid N/D:
  * a clip covers frames [S, E) = item_frames(...); output frame f shows
    source time  in + (T(f) − T(S))·speed  (the nearest source frame:
    `fps=…:start_time=0` after shifting that time to 0);
  * exactly the planned number of frames per piece: tpad (clone) + trim;
  * a transition on the cut C between A and B occupies [C − L, C + R); A runs
    R frames past its out point and B starts L frames before its in point
    (edge frames held when the source has none); xfade keeps the length;
  * gaps are transparent; the background colour is the base of the stack;
  * the first video track in the document is on top (as in Quick preview and
    the timeline), so tracks are overlaid from the last one up.

Geometry (defined here for M7; transform.x as defined in M5):
  source (after FFmpeg's auto-rotation) → crop (fractions of the source
  picture) → rotate (0/90/180/270, clockwise) → fit to the output frame
  (contain / cover / stretch) → transform.scale about the centre → offset
  by (x · output width, y · output height), positive right / down → effects
  (looks, colour) → opacity. Everything is computed in output pixels, so a
  preview or a smaller export is the same picture at another size.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .timebase import frame_of, item_frames, split_transition, time_of

COMPILER_VERSION = 1

ALLOWED_FILTERS = ("color", "trim", "settb", "setpts", "fps", "tpad", "crop", "transpose", "hflip", "vflip",
                   "scale", "setsar", "format", "pad", "eq", "colorbalance", "hue", "colorchannelmixer",
                   "concat", "xfade", "overlay", "subtitles", "zscale", "tonemap", "null")

# The look presets of processors.color_filter (one constant, processors.COLOR_PRESETS; the
# validator's LOOKS lists the same names). Copied here only by reference: see _look().
MAX_INPUTS = 40                 # inputs (clip pieces) per segment graph
FINAL_SEGMENT_S = 60            # §4.4
PREVIEW_SEGMENT_S = 10
MIN_SEGMENT_S = 2               # prefer a cut point at least this far into a segment


class CompileError(ValueError):
    def __init__(self, message: str, code: str = "invalid"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Source:
    """What the compiler needs about one file it reads (from probing that file)."""
    kind: str                         # video | image
    width: int                        # as displayed (after the file's rotation)
    height: int
    duration_us: Optional[int] = None
    hdr: bool = False
    fps: Optional[float] = None       # the file's frame rate (None: unknown, or a still image)


@dataclass(frozen=True)
class Output:
    width: int
    height: int
    segment_s: int = FINAL_SEGMENT_S
    pix_fmt: str = "yuv420p"


@dataclass
class Input:
    media_id: str
    seek_us: int = 0
    dur_us: int = 0
    still: bool = False

    def key(self) -> dict:
        return {"media": self.media_id, "seek_us": self.seek_us, "dur_us": self.dur_us, "still": self.still}


@dataclass
class Segment:
    index: int
    f0: int                           # first timeline frame (inclusive)
    f1: int                           # end frame (exclusive)
    inputs: List[Input] = field(default_factory=list)
    script: str = ""
    ass: List[str] = field(default_factory=list)       # caption track ids burned into this segment

    @property
    def frames(self) -> int:
        return self.f1 - self.f0


@dataclass
class Plan:
    width: int
    height: int
    fps: Tuple[int, int]
    f0: int
    f1: int
    segments: List[Segment]

    @property
    def frames(self) -> int:
        return self.f1 - self.f0


def _f(x: float, nd: int = 6) -> str:
    s = f"{float(x):.{nd}f}"
    return "0" if float(s) == 0 else s


def _even(x: float) -> int:
    """The nearest even number (halves up), at least 2."""
    return max(2, int(math.floor(x / 2.0 + 0.5)) * 2)


# ── timeline facts ─────────────────────────────────────────────────────────

def total_frames(doc: dict) -> int:
    """max(E) over every video and audio item and caption cue, at least 1 frame (§4.2.1), where
    E = F(end) with the contract's rounding (halves up), so items and the length agree exactly."""
    num, den = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    from . import loops
    f = 0
    for tr in doc["tracks"]:
        if tr["kind"] == "caption":
            for c in tr["cues"]:
                f = max(f, frame_of(c["end_us"], num, den))
        else:
            for it in tr["items"]:
                f = max(f, frame_of(loops.item_end_us(it), num, den))
    return max(1, f)


@dataclass
class _Clip:
    it: dict
    S: int
    E: int
    L_in: int = 0                     # frames of the incoming transition before the cut (0 = none)
    R_in: int = 0
    d_in: int = 0
    ttype: Optional[str] = None
    L_out: int = 0                    # of the outgoing transition (the next clip's)
    R_out: int = 0


def video_tracks(doc: dict) -> List[dict]:
    """Visible video tracks, bottom first."""
    return [t for t in reversed(doc["tracks"]) if t["kind"] == "video" and not t["hidden"]]


def _clips(track: dict, num: int, den: int) -> List[_Clip]:
    out: List[_Clip] = []
    for it in track["items"]:
        S, E = item_frames(it["start_us"], it["in_us"], it["out_us"], it["speed"], num, den)
        c = _Clip(it, S, E)
        tr = it.get("transition_in")
        if tr is not None and out and out[-1].E == S:
            d = max(1, frame_of(tr["duration_us"], num, den))
            c.L_in, c.R_in = split_transition(d)
            c.d_in, c.ttype = d, tr["type"]
            out[-1].L_out, out[-1].R_out = c.L_in, c.R_in
        out.append(c)
    return out


def transition_spans(doc: dict) -> List[Tuple[int, int]]:
    """[C − L, C + R) of every video transition on a visible track."""
    num, den = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    spans = []
    for tr in video_tracks(doc):
        for c in _clips(tr, num, den):
            if c.d_in:
                spans.append((c.S - c.L_in, c.S + c.R_in))
    return sorted(spans)


def _inside(b: int, spans) -> Optional[Tuple[int, int]]:
    for a, e in spans:
        if a < b < e:
            return (a, e)
    return None


def _pieces_in(doc: dict, a: int, b: int) -> int:
    """How many clip pieces (graph inputs) the frames [a, b) need."""
    num, den = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    n = 0
    for tr in video_tracks(doc):
        for c in _clips(tr, num, den):
            s, e = c.S - c.L_in, c.E + c.R_out
            if s < b and e > a:
                n += 1
    return n


def segment_bounds(doc: dict, f0: int, f1: int, max_frames: int) -> List[Tuple[int, int]]:
    """§4.4: boundaries never fall strictly inside a transition; a boundary
    prefers a clip edge (so a ripple edit shifts whole segments, whose keys
    use frame numbers relative to the segment and so stay the same)."""
    num, den = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    spans = transition_spans(doc)
    edges = set()
    for tr in video_tracks(doc):
        for c in _clips(tr, num, den):
            edges.update((c.S, c.E))
    edges = sorted(e for e in edges if f0 < e < f1 and not _inside(e, spans))
    min_frames = max(1, min(max_frames // 2, frame_of(MIN_SEGMENT_S * 1_000_000, num, den)))
    out, b = [], f0
    while b < f1:
        limit = min(f1, b + max_frames)
        if limit == f1:
            e = f1
        else:
            cands = [x for x in edges if b + min_frames <= x <= limit]
            e = cands[-1] if cands else limit
            inside = _inside(e, spans)
            if inside:
                e = inside[0] if inside[0] > b else inside[1]
        while _pieces_in(doc, b, e) > MAX_INPUTS and e - b > 1:
            smaller = [x for x in edges if b < x < e]
            nxt = smaller[-1] if smaller else b + (e - b) // 2
            inside = _inside(nxt, spans)
            if inside:
                nxt = inside[0] if inside[0] > b else e
            if nxt >= e:
                break
            e = nxt
        out.append((b, min(e, f1)))
        b = min(e, f1)
    return out


# ── node builders ──────────────────────────────────────────────────────────

def _look(preset: str) -> str:
    import processors
    s = processors.COLOR_PRESETS[preset]
    return s


def _effects(effects: List[dict]) -> List[str]:
    out = []
    for e in effects:
        if e["op"] == "look":
            out.append(_look(e["params"]["preset"]))
        elif e["op"] == "color":
            p = e["params"]
            out.append(f"eq=brightness={_f(p['brightness'], 4)}:contrast={_f(p['contrast'], 4)}"
                       f":saturation={_f(p['saturation'], 4)}")
    return out


TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
           "zscale=t=bt709:m=bt709:r=tv")


@dataclass(frozen=True)
class Geometry:
    visible: bool
    chain: Tuple[str, ...]            # crop / transpose / crop / scale (before effects)
    pad: Optional[str]                # pad to the output frame (after format=yuva420p)


def geometry(it: dict, src: Source, W: int, H: int) -> Geometry:
    """The filters that put one clip's picture into a W × H frame (see the module docstring)."""
    sw0, sh0 = int(src.width), int(src.height)
    if sw0 < 2 or sh0 < 2:
        raise CompileError("a clip's picture size is unknown", code="probe")
    chain: List[str] = []
    cr = it.get("crop") or {"l": 0, "t": 0, "r": 0, "b": 0}
    cx, cy = int(round(sw0 * cr["l"])), int(round(sh0 * cr["t"]))
    cw = max(2, sw0 - cx - int(round(sw0 * cr["r"])))
    ch = max(2, sh0 - cy - int(round(sh0 * cr["b"])))
    if (cw, ch) != (sw0, sh0):
        chain.append(f"crop={cw}:{ch}:{cx}:{cy}:exact=1")
    tf = it.get("transform") or {"scale": 1.0, "x": 0.0, "y": 0.0, "rotate": 0}
    rot = int(tf.get("rotate", 0))
    if rot == 90:
        chain.append("transpose=clock")
    elif rot == 180:
        chain += ["hflip", "vflip"]
    elif rot == 270:
        chain.append("transpose=cclock")
    rw, rh = (ch, cw) if rot in (90, 270) else (cw, ch)
    fit = it.get("fit", "contain")
    if fit == "stretch":
        sx, sy = W / rw, H / rh
    else:
        s = (min if fit == "contain" else max)(W / rw, H / rh)
        sx = sy = s
    k = float(tf.get("scale", 1.0))
    fw, fh = rw * sx * k, rh * sy * k
    X = W / 2 + float(tf.get("x", 0.0)) * W - fw / 2
    Y = H / 2 + float(tf.get("y", 0.0)) * H - fh / 2
    vx0, vy0 = max(0.0, -X), max(0.0, -Y)
    vx1, vy1 = min(fw, W - X), min(fh, H - Y)
    if vx1 - vx0 < 1 or vy1 - vy0 < 1:
        return Geometry(False, tuple(chain), None)
    # the part of the (cropped, rotated) picture that is visible, in its own pixels
    ux, uy = sx * k, sy * k
    rx0, ry0 = int(math.floor(vx0 / ux)), int(math.floor(vy0 / uy))
    rx1, ry1 = min(rw, int(math.ceil(vx1 / ux))), min(rh, int(math.ceil(vy1 / uy)))
    if (rx0, ry0, rx1, ry1) != (0, 0, rw, rh):
        chain.append(f"crop={max(1, rx1 - rx0)}:{max(1, ry1 - ry0)}:{rx0}:{ry0}:exact=1")
    ow, oh = min(W, _even(vx1 - vx0)), min(H, _even(vy1 - vy0))
    px = min(W - ow, max(0, int(round(max(X, 0.0) / 2.0)) * 2))
    py = min(H - oh, max(0, int(round(max(Y, 0.0) / 2.0)) * 2))
    chain.append(f"scale={ow}:{oh}:flags=bicubic")
    chain.append("setsar=1")
    pad = None if (ow, oh) == (W, H) else f"pad={W}:{H}:{px}:{py}:color=black@0"
    return Geometry(True, tuple(chain), pad)


def _norm(N: int, D: int) -> str:
    """One frame = one tick, PTS = frame index (§4.2.1: before every xfade, concat and overlay)."""
    return f"settb=expr={D}/{N},setpts=N"


def _blank(W: int, H: int, N: int, D: int, m: int) -> str:
    return f"color=c=black@0:s={W}x{H}:r={N}/{D},format=yuva420p,trim=end_frame={m},{_norm(N, D)}"


class _Graph:
    def __init__(self, N: int, D: int, W: int, H: int):
        self.N, self.D, self.W, self.H = N, D, W, H
        self.lines: List[str] = []
        self.inputs: List[Input] = []
        self.n = 0

    def label(self, p: str) -> str:
        self.n += 1
        return f"{p}{self.n}"

    def add(self, text: str, out: str) -> str:
        self.lines.append(f"{text}[{out}]")
        return out


def _src_time(c: _Clip, f: int, N: int, D: int) -> float:
    """Source time (µs) shown at timeline frame f (may lie outside the source: handles)."""
    return c.it["in_us"] + (time_of(f, N, D) - time_of(c.S, N, D)) * c.it["speed"]


def _piece(g: _Graph, c: _Clip, p0: int, p1: int, src: Source) -> str:
    """Frames [p0, p1) of one clip (handles included) as a W × H yuva420p stream."""
    N, D, W, H = g.N, g.D, g.W, g.H
    m = p1 - p0
    geo = geometry(c.it, src, W, H)
    if not geo.visible:
        return g.add(_blank(W, H, N, D, m), g.label("v"))
    speed = float(c.it["speed"])
    idx = len(g.inputs)
    f = []
    if src.kind == "image":
        g.inputs.append(Input(c.it["media_id"], 0, time_of(m, N, D) + 1_000_000, still=True))
        f += [f"fps=fps={N}/{D}:start_time=0", f"tpad=stop={m}:stop_mode=clone", f"trim=end_frame={m}"]
    else:
        lead = 0
        while lead < m and _src_time(c, p0 + lead, N, D) < 0:
            lead += 1
        if lead == m:                                  # the whole piece lies before the source: hold frame 0
            first = 0.0
        else:
            first = _src_time(c, p0 + lead, N, D)
        seek = max(0, int(first) - 250_000) if lead < m else 0
        margin = first - seek
        dur = int(margin + (time_of(m - lead, N, D)) * speed) + 500_000
        g.inputs.append(Input(c.it["media_id"], seek, dur))
        # Nearest source frame (§4.2.1): `fps` keeps, for each output frame, the last input frame
        # rounded into it. Shifting by half a source frame and rounding up makes that the last
        # source frame at or before (output time + half a source frame), i.e. the nearest one.
        half = (0.5 / src.fps / speed) if src.fps and src.fps > 0 else 0.0
        f += [f"setpts=(T-{_f(margin / 1e6)})/{_f(speed)}/TB-{_f(half)}/TB",
              f"fps=fps={N}/{D}:start_time=0:round=up"]
        if lead:
            f.append(f"tpad=start={lead}:start_mode=clone")
        f += [f"tpad=stop={m}:stop_mode=clone", f"trim=end_frame={m}"]
        if src.hdr:
            f.append(TONEMAP)
    f += list(geo.chain)
    f += _effects(c.it.get("effects", []))
    f.append("format=yuva420p")
    if geo.pad:
        f.append(geo.pad)
    op = float(c.it.get("opacity", 1.0))
    if op < 1.0:
        f.append(f"colorchannelmixer=aa={_f(op, 4)}")
    f.append(_norm(N, D))
    return g.add(f"[{idx}:v:0]" + ",".join(f), g.label("v"))


def _track(g: _Graph, clips: List[_Clip], f0: int, f1: int, sources: Dict[str, Source]) -> Optional[str]:
    """One track's frames [f0, f1): clips, gaps (transparent) and transitions, as one stream."""
    N, D = g.N, g.D
    parts: List[str] = []
    pos = f0
    i = 0
    any_clip = False
    while i < len(clips):
        c = clips[i]
        # a group: clips joined by transitions that lie inside [f0, f1)
        start = c.S - (c.L_in if c.d_in and c.S - c.L_in >= f0 else 0)
        if c.E + c.R_out <= f0 or start >= f1:
            i += 1
            continue
        grp = [c]
        while i + 1 < len(clips):
            nx = clips[i + 1]
            if nx.d_in and nx.S - nx.L_in >= f0 and nx.S + nx.R_in <= f1:
                grp.append(nx)
                i += 1
            else:
                break
        i += 1
        g0 = max(f0, grp[0].S - (grp[0].L_in if grp[0].d_in and grp[0].S - grp[0].L_in >= f0 else 0))
        if g0 > pos:
            parts.append(g.add(_blank(g.W, g.H, N, D, g0 - pos), g.label("g")))
        acc = None
        end = g0
        for j, cl in enumerate(grp):
            p0 = g0 if j == 0 else cl.S - cl.L_in
            nxt = grp[j + 1] if j + 1 < len(grp) else None
            p1 =(cl.E + cl.R_out) if nxt is not None else min(cl.E, f1)
            if p1 <= p0:
                continue
            lab = _piece(g, cl, p0, p1, sources[cl.it["media_id"]])
            any_clip = True
            if acc is None:
                acc, end = lab, p1
            else:
                off = (cl.S - cl.L_in) - g0
                out = g.label("x")
                g.lines.append(f"[{acc}][{lab}]xfade=transition={cl.ttype}:duration={_f(cl.d_in * D / N)}"
                               f":offset={_f(off * D / N)},{_norm(N, D)}[{out}]")
                acc, end = out, p1
        if acc is not None:
            parts.append(acc)
            pos = end
    if not any_clip:
        return None
    if pos < f1:
        parts.append(g.add(_blank(g.W, g.H, N, D, f1 - pos), g.label("g")))
    if len(parts) == 1:
        return parts[0]
    out = g.label("t")
    g.lines.append(f"{''.join(f'[{p}]' for p in parts)}concat=n={len(parts)}:v=1:a=0,{_norm(N, D)}[{out}]")
    return out


def _colour(hex_rgb: str) -> str:
    return "0x" + hex_rgb[1:].upper()


def segment_graph(doc: dict, sources: Dict[str, Source], out: Output, f0: int, f1: int,
                  captions: List[str]) -> Tuple[str, List[Input]]:
    """The filter script for timeline frames [f0, f1) → [out]. `captions`: caption track ids
    burned into this segment, in drawing order; each is a {ASS<i>} placeholder."""
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    W, H = out.width, out.height
    g = _Graph(N, D, W, H)
    m = f1 - f0
    base = g.add(f"color=c={_colour(doc['settings']['background'])}:s={W}x{H}:r={N}/{D},"
                 f"trim=end_frame={m},format=yuv420p,{_norm(N, D)}", "base")
    cur = base
    for tr in video_tracks(doc):
        lab = _track(g, _clips(tr, N, D), f0, f1, sources)
        if lab is None:
            continue
        nxt = g.label("c")
        g.lines.append(f"[{cur}][{lab}]overlay=eof_action=pass:format=yuv420,{_norm(N, D)}[{nxt}]")
        cur = nxt
    tail = []
    for i, _tid in enumerate(captions):
        tail.append(f"subtitles=filename={{ASS{i}}}:fontsdir={{FONTS}}")
    tail += [f"format={out.pix_fmt}", "setsar=1", _norm(N, D)]
    g.lines.append(f"[{cur}]" + ",".join(tail) + "[out]")
    if len(g.inputs) > MAX_INPUTS * 2:
        raise CompileError("too many clips overlap in one place to render", code="too_complex")
    script = ";\n".join(g.lines)
    bad = [n for n in filters_used(script) if n not in ALLOWED_FILTERS]
    if bad:
        raise CompileError(f"filter not allowed: {bad[0]}")
    return script, g.inputs


def caption_tracks_in(doc: dict, f0: int, f1: int) -> List[dict]:
    """Visible caption tracks with a cue in timeline frames [f0, f1), in document order."""
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    a, b = time_of(f0, N, D), time_of(f1, N, D)
    return [t for t in doc["tracks"] if t["kind"] == "caption" and not t.get("hidden")
            and any(c["start_us"] < b and c["end_us"] > a for c in t["cues"])]


def segment_cues(track: dict, a_us: int, b_us: int) -> dict:
    """A copy of a caption track holding only the cues overlapping [a, b), shifted so a is 0."""
    cues = []
    for c in track["cues"]:
        if c["start_us"] < b_us and c["end_us"] > a_us:
            cues.append({**c, "start_us": max(0, c["start_us"] - a_us), "end_us": min(b_us, c["end_us"]) - a_us})
    return {**track, "cues": cues}


def plan(doc: dict, sources: Dict[str, Source], out: Output, rng: Optional[Tuple[int, int]] = None,
         burn_captions: bool = True) -> Plan:
    """`rng`: timeline frames [f0, f1) (default: the whole sequence)."""
    N, D = doc["settings"]["fps"]["num"], doc["settings"]["fps"]["den"]
    total = total_frames(doc)
    f0, f1 = rng if rng else (0, total)
    if not 0 <= f0 < f1 <= total:
        raise CompileError("the range is outside the sequence", code="range")
    for tr in video_tracks(doc):
        for it in tr["items"]:
            if it["media_id"] not in sources:
                raise CompileError("a clip's file is not available", code="source")
    max_frames = max(1, frame_of(out.segment_s * 1_000_000, N, D))
    segs = []
    for i, (a, b) in enumerate(segment_bounds(doc, f0, f1, max_frames)):
        caps = [t["id"] for t in caption_tracks_in(doc, a, b)] if burn_captions else []
        script, inputs = segment_graph(doc, sources, out, a, b, caps)
        segs.append(Segment(i, a, b, inputs, script, caps))
    return Plan(out.width, out.height, (N, D), f0, f1, segs)


def filters_used(script: str) -> List[str]:
    """Filter and source names in a script (for the allow-list check)."""
    out = []
    for chain in script.split(";"):
        chain = chain.strip()
        while chain.startswith("["):
            chain = chain[chain.index("]") + 1:]
        depth, part, parts = 0, "", []
        for ch in chain:                               # split on commas outside parentheses
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            if ch == "," and depth == 0:
                parts.append(part)
                part = ""
            else:
                part += ch
        parts.append(part)
        for p in parts:
            p = p.strip()
            while p.startswith("["):
                p = p[p.index("]") + 1:]
            if "[" in p:
                p = p[:p.index("[")]
            if p:
                out.append(p.split("=", 1)[0].split("@", 1)[0])
    return out


def output_size(doc: dict, resolution) -> Tuple[int, int]:
    """'sequence', or a short-side height (2160, 1080, 720, 480) keeping the sequence's shape
    (so a vertical or square sequence gets its vertical or square variant)."""
    W, H = doc["settings"]["width"], doc["settings"]["height"]
    if resolution in (None, "sequence"):
        return W, H
    p = int(resolution)
    short = min(W, H)
    w, h = W * p / short, H * p / short
    return _even(w), _even(h)
