"""
Merging overlapping transcription blocks (PHASE3_M6_PLAN.md §2.4, revision 4).
Pure: no I/O, no engine.

A long recording is transcribed in blocks [k·S, min(D, (k+1)·S + O)); each
consecutive pair shares O seconds. Each overlap [s1, e0) is merged at ONE cut:
block 0's words before the cut are kept, block 1's words from the cut on.

All times are integer MILLISECONDS here, so clamping and rounding can never
make a word's end equal its start (the output invariant `end > start` holds
exactly, and is asserted after every boundary).

The steps (§2.4):
  1. Overlap words: midpoint in [s1, e0). Normalised (NFKC, lower case,
     punctuation and spaces stripped). A word that normalises to nothing stays
     attached to its neighbour (the previous word of its block, else the next)
     and follows its fate; it is never aligned on its own.
     Inner overlap [s1 + m, e0 − m] with m = O/6 (5 s at the production
     O = 30 s; 1.67 s at the tests' O = 10 s, where a fixed 5 s would leave
     no inner overlap at all); block 0 is authoritative before it, block 1
     after it.
  2. One deterministic monotone alignment of the whole overlap: a pair needs
     equal normalised text and |Δstart| ≤ 0.5 s; most pairs, then the
     smallest total |Δstart| (ms), then the lexicographically earliest pairs.
  3. Candidate cuts, each classifying EVERY overlap word and every discarded
     word with the outcome table:
       gap     centre of every joint gap (no word of either block) inside the
               inner overlap: block 0 keeps words ending ≤ p, block 1 words
               starting ≥ p
       anchor  a matched pair inside the inner overlap with matched neighbours
               on both sides and no self-repetition: p = block 1's start of
               the anchor word; block 0 keeps the words before it, then every
               kept block 0 word starting ≥ p is reclassified as discarded
               (counted: a loss with a partner, a possible loss without) and
               the remaining ones ending after p are clamped to p
     risk = possible losses + duplicates + losses.
  4. Lowest risk wins; ties: gap before anchor; widest gap; longest run of
     agreeing words; nearest the overlap centre; earliest.
  5. Risk 0 → reliable ("joint_gap" / "aligned"); otherwise
     "joint_gap_uncertain" / "aligned_uncertain" with every word at risk in
     uncertain_words. No candidate → the midpoint fallback: p = overlap centre,
     each word kept by its midpoint, clamped, the SAME outcome table for every
     overlap word (matched pairs included), every kept unmatched overlap word
     listed as `single_pass`, and ALWAYS reliable: false.
  6. Final check: the last three kept words of block 0 equal the first three
     of block 1 → unreliable "possible repeat", even at risk 0.

The transcript text is never silently altered: the chosen cut stands, and
every word at risk is listed.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

EDGE_DIV = 6                 # inner overlap margin = overlap / 6 (5 s at 30 s)
MATCH_TOL_MS = 500           # a pair's |Δstart| limit
REPEAT_CHECK = 3             # step 6


class MergeError(RuntimeError):
    """A merge invariant failed: a bug. The job fails and nothing is stored."""


@dataclass
class Word:
    block: int
    seg: int                 # segment index in its block
    start: int               # ms
    end: int                 # ms
    text: str
    p: float
    norm: str = ""
    clamped: bool = False
    clamped_from: Optional[Tuple[int, int]] = None

    @property
    def mid2(self) -> int:   # 2 × midpoint, exact
        return self.start + self.end


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    return "".join(ch for ch in t if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


# ── step 2: alignment ───────────────────────────────────────────────────────

def align(a: List[Word], b: List[Word]) -> List[Tuple[int, int]]:
    """The monotone matching of a and b (indices), deterministic: most pairs,
    then the smallest total |Δstart| (ms), then the lexicographically
    earliest list of (i, j)."""
    n, m = len(a), len(b)
    # best[i][j] = (pairs, cost, pair-tuple) for a[i:], b[j:]
    best: List[List[Optional[tuple]]] = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(n, -1, -1):
        for j in range(m, -1, -1):
            if i == n or j == m:
                best[i][j] = (0, 0, ())
                continue
            opts = [best[i + 1][j], best[i][j + 1]]
            d = abs(a[i].start - b[j].start)
            if a[i].norm == b[j].norm and d <= MATCH_TOL_MS:
                c, cost, pairs = best[i + 1][j + 1]
                opts.append((c + 1, cost + d, ((i, j),) + pairs))
            best[i][j] = min(opts, key=lambda o: (-o[0], o[1], o[2]))
    return list(best[0][0][2])


# ── one boundary ────────────────────────────────────────────────────────────

@dataclass
class Candidate:
    kind: str                       # gap | anchor | midpoint
    p: int                          # cut, ms
    width: int = 0                  # gap width (ms)
    run: int = 0                    # anchor run length
    anchor: Optional[Tuple[int, int]] = None
    keep0: List[bool] = field(default_factory=list)
    keep1: List[bool] = field(default_factory=list)
    late: List[int] = field(default_factory=list)       # block-0 word indices reclassified (anchor)
    risk: int = 0
    uncertain: List[dict] = field(default_factory=list)
    edge_dropped: List[dict] = field(default_factory=list)


def _host(words: List[Word]) -> List[int]:
    """Index of the word each word follows: itself when it has text, else the
    previous word with text, else the next one (or itself if none has text)."""
    host = list(range(len(words)))
    last = None
    for i, w in enumerate(words):
        if w.norm:
            last = i
        elif last is not None:
            host[i] = last
    nxt = None
    for i in range(len(words) - 1, -1, -1):
        if words[i].norm:
            nxt = i
        elif host[i] == i and nxt is not None:
            host[i] = nxt
    return host


def _ref(w: Word) -> dict:
    return {"block": w.block, "text": w.text, "start": w.start / 1000, "end": w.end / 1000}


class Boundary:
    """The merge of block `left` (already-kept words of block k−1) and block
    `right` (block k) over the overlap [s1, e0)."""

    def __init__(self, left: List[Word], right: List[Word], s1: int, e0: int, k: int):
        self.left, self.right, self.s1, self.e0, self.k = left, right, s1, e0, k
        m = (e0 - s1) // EDGE_DIV
        self.lo, self.hi = s1 + m, e0 - m
        self.h0, self.h1 = _host(left), _host(right)
        ov = lambda w: 2 * s1 <= w.mid2 < 2 * e0
        self.u0 = [i for i, w in enumerate(left) if w.norm and ov(w)]
        self.u1 = [j for j, w in enumerate(right) if w.norm and ov(w)]
        pairs = align([left[i] for i in self.u0], [right[j] for j in self.u1])
        self.pairs = pairs                                   # unit indices
        self.partner0 = {self.u0[i]: self.u1[j] for i, j in pairs}
        self.partner1 = {self.u1[j]: self.u0[i] for i, j in pairs}
        self.ov0 = {i for i, w in enumerate(left) if ov(w)}
        self.ov1 = {j for j, w in enumerate(right) if ov(w)}

    def inner(self, w: Word) -> bool:
        return 2 * self.lo <= w.mid2 <= 2 * self.hi

    # step 3 ─────────────────────────────────────────────────────────────
    def gap_candidates(self) -> List[Candidate]:
        if self.hi <= self.lo:
            return []
        spans = sorted((w.start, w.end) for w in self.left + self.right
                       if w.end > self.lo and w.start < self.hi)
        out, cur = [], self.lo
        for s, e in spans:
            if s > cur:
                out.append((cur, min(s, self.hi)))
            cur = max(cur, e)
            if cur >= self.hi:
                break
        if cur < self.hi:
            out.append((cur, self.hi))
        cands = []
        for a, b in out:
            if b > a:
                p = (a + b) // 2
                cands.append(Candidate("gap", p, width=b - a,
                                       keep0=[w.end <= p for w in self.left],
                                       keep1=[w.start >= p for w in self.right]))
        return cands

    def anchor_candidates(self) -> List[Candidate]:
        pairset = set(self.pairs)
        runs: Dict[Tuple[int, int], int] = {}
        for i, j in self.pairs:                       # maximal diagonal runs
            if (i - 1, j - 1) in pairset:
                continue
            t = 0
            while (i + t, j + t) in pairset:
                t += 1
            for q in range(t):
                runs[(i + q, j + q)] = t
        cands = []
        for i, j in self.pairs:
            if (i - 1, j - 1) not in pairset or (i + 1, j + 1) not in pairset:
                continue
            a, b = self.u0[i], self.u1[j]
            wa, wb = self.left[a], self.right[b]
            if not (self.inner(wa) and self.inner(wb)):
                continue
            rep0 = wa.norm in (self.left[self.u0[i - 1]].norm, self.left[self.u0[i + 1]].norm)
            rep1 = wb.norm in (self.right[self.u1[j - 1]].norm, self.right[self.u1[j + 1]].norm)
            if rep0 or rep1:
                continue
            p = wb.start
            keep0 = [idx < a for idx in range(len(self.left))]
            keep1 = [idx >= b for idx in range(len(self.right))]
            cands.append(Candidate("anchor", p, run=runs[(i, j)], anchor=(a, b), keep0=keep0, keep1=keep1))
        return cands

    def midpoint(self) -> Candidate:
        p = (self.s1 + self.e0) // 2
        return Candidate("midpoint", p, keep0=[w.mid2 < 2 * p for w in self.left],
                         keep1=[w.mid2 >= 2 * p for w in self.right])

    def evaluate(self, c: Candidate) -> Candidate:
        # punctuation-only words follow their host
        c.keep0 = [c.keep0[self.h0[i]] for i in range(len(self.left))]
        c.keep1 = [c.keep1[self.h1[j]] for j in range(len(self.right))]
        # anchor: late starts are reclassified as discarded (revision 4)
        if c.kind == "anchor":
            for i, w in enumerate(self.left):
                if c.keep0[i] and w.start >= c.p:
                    c.keep0[i] = False
                    if w.norm:
                        c.late.append(i)
        late = set(c.late)
        unc, edge, risk = [], [], 0
        for a, b in sorted(self.partner0.items()):
            ka, kb = c.keep0[a], c.keep1[b]
            if ka and kb:
                outcome = "duplicate"
            elif not ka and not kb:
                outcome = "loss"
            else:
                continue
            risk += 1
            unc.append({"outcome": outcome, "text": self.left[a].text, "start": self.left[a].start / 1000,
                        "end": self.left[a].end / 1000,
                        "copies": [_ref(self.left[a]), _ref(self.right[b])],
                        **({"late_start": True} if a in late else {})})
        for side, words, keep, partner, ovs in ((0, self.left, c.keep0, self.partner0, self.ov0),
                                                (1, self.right, c.keep1, self.partner1, self.ov1)):
            for i, w in enumerate(words):
                if i in partner:
                    continue
                if not w.norm:                 # punctuation only: followed its host; still listed
                    if not keep[i]:
                        edge.append({**_ref(w), "reason": "punctuation"})
                    continue
                if keep[i]:
                    if c.kind == "midpoint" and i in ovs:
                        unc.append({"outcome": "single_pass", **_ref(w), "copies": [_ref(w)]})
                    continue
                if side == 0 and i in late:
                    out = "possible_loss"
                elif self.inner(w):
                    out = "possible_loss"
                else:
                    near_start = w.mid2 < 2 * self.lo          # block 1 unreliable here
                    unreliable_side = 1 if near_start else 0
                    out = "edge" if side == unreliable_side else "possible_loss"
                if out == "edge":
                    edge.append({**_ref(w), "reason": "edge"})
                else:
                    risk += 1
                    unc.append({"outcome": out, **_ref(w), "copies": [_ref(w)],
                                **({"late_start": True} if side == 0 and i in late else {})})
        unc.sort(key=lambda u: (u["start"], u["copies"][0]["block"], u["outcome"]))
        c.risk, c.uncertain, c.edge_dropped = risk, unc, edge
        return c

    def choose(self) -> Candidate:
        cands = [self.evaluate(c) for c in self.gap_candidates() + self.anchor_candidates()]
        if not cands:
            return self.evaluate(self.midpoint())
        centre2 = self.s1 + self.e0
        return min(cands, key=lambda c: (c.risk, 0 if c.kind == "gap" else 1,
                                         -c.width if c.kind == "gap" else -c.run,
                                         abs(2 * c.p - centre2), c.p))

    def apply(self, c: Candidate) -> Tuple[List[Word], List[Word], dict]:
        kept0 = [w for i, w in enumerate(self.left) if c.keep0[i]]
        kept1 = [w for j, w in enumerate(self.right) if c.keep1[j]]
        for w in kept0:
            if w.end > c.p:
                if w.start >= c.p:
                    raise MergeError(f"boundary {self.k}: a kept block-0 word starts at or after the cut")
                w.clamped_from = w.clamped_from or (w.start, w.end)
                w.end, w.clamped = c.p, True
        for w in kept1:
            if w.start < c.p:
                if w.end <= c.p:
                    raise MergeError(f"boundary {self.k}: a kept block-1 word ends at or before the cut")
                w.clamped_from = w.clamped_from or (w.start, w.end)
                w.start, w.clamped = c.p, True
        for w in kept0 + kept1:
            if w.end <= w.start:
                raise MergeError(f"boundary {self.k}: a word with end <= start would be emitted")
        reliable = c.risk == 0 and c.kind != "midpoint"
        method = {"gap": "joint_gap", "anchor": "aligned", "midpoint": "midpoint"}[c.kind]
        if not reliable and c.kind != "midpoint":
            method += "_uncertain"
        # step 6: possible repeat across the cut
        t0 = [w.norm for w in kept0 if w.norm][-REPEAT_CHECK:]
        t1 = [w.norm for w in kept1 if w.norm][:REPEAT_CHECK]
        repeat = len(t0) == REPEAT_CHECK and t0 == t1
        unc = list(c.uncertain)
        if repeat:
            last0 = [w for w in kept0 if w.norm][-REPEAT_CHECK:]
            first1 = [w for w in kept1 if w.norm][:REPEAT_CHECK]
            for x, y in zip(last0, first1):
                unc.append({"outcome": "possible_repeat", **_ref(x), "copies": [_ref(x), _ref(y)]})
            if reliable:
                reliable = False
                method += "_uncertain"
        counts: Dict[str, int] = {}
        for u in unc:
            counts[u["outcome"]] = counts.get(u["outcome"], 0) + 1
        info = {"cut_after": c.p / 1000, "cut_method": method, "reliable": reliable, "risk": c.risk,
                "possible_repeat": repeat, "uncertain_words": unc, "edge_dropped": c.edge_dropped,
                "counts": counts, "candidates": None}
        return kept0, kept1, info


# ── whole transcript ────────────────────────────────────────────────────────

def plan_blocks(duration_ms: int, stride_ms: int, overlap_ms: int) -> List[Tuple[int, int]]:
    """[(start, end)] in ms. Block k covers [k·S, min(D, (k+1)·S + O)); a block
    is made only when the audio goes past the previous block's end, so every
    consecutive pair shares exactly O."""
    if duration_ms <= 0:
        return []
    blocks, k = [], 0
    while True:
        s = k * stride_ms
        e = min(duration_ms, (k + 1) * stride_ms + overlap_ms)
        blocks.append((s, e))
        if e >= duration_ms:
            return blocks
        k += 1


def merge_blocks(blocks: List[dict]) -> dict:
    """blocks: [{"start": ms, "end": ms, "segments": [{"start", "end", "text",
    "avg_logprob", "no_speech_prob", "words": [{"start", "end", "word", "p"}]}]}]
    with every time in integer ms (validated by the caller: end > start,
    in order, inside the block).

    Returns {"segments": [...], "blocks": [...], "boundary_flags": n,
    "words": total} with times in SECONDS (3 decimals)."""
    words_by_block: List[List[Word]] = []
    segs_by_block: List[List[dict]] = []
    for k, b in enumerate(blocks):
        ws = []
        for si, s in enumerate(b["segments"]):
            for w in s["words"]:
                ws.append(Word(k, si, int(w["start"]), int(w["end"]), w["word"], float(w["p"]),
                               normalise(w["word"])))
        words_by_block.append(ws)
        segs_by_block.append(b["segments"])
    out_blocks = []
    kept: List[Word] = list(words_by_block[0]) if blocks else []
    flags = 0
    for k in range(1, len(blocks)):
        s1, e0 = blocks[k]["start"], blocks[k - 1]["end"]
        left = [w for w in kept if w.block == k - 1]
        before = [w for w in kept if w.block != k - 1]
        bd = Boundary(left, list(words_by_block[k]), s1, e0, k)
        cand = bd.choose()
        kept0, kept1, info = bd.apply(cand)
        if not info["reliable"]:
            flags += 1
        out_blocks.append({"start": blocks[k - 1]["start"] / 1000, "end": e0 / 1000, **info})
        kept = before + kept0 + kept1
    if blocks:
        out_blocks.append({"start": blocks[-1]["start"] / 1000, "end": blocks[-1]["end"] / 1000,
                           "cut_after": None, "cut_method": None, "reliable": True, "risk": 0,
                           "possible_repeat": False, "uncertain_words": [], "edge_dropped": [], "counts": {},
                           "candidates": None})
    for b in out_blocks:
        b.pop("candidates", None)
    for w in kept:
        if w.end <= w.start:
            raise MergeError("a word with end <= start would be emitted")
    for a, b in zip(kept, kept[1:]):
        if b.start < a.start:
            raise MergeError("merged words are out of order")
    segments = rebuild_segments(kept, segs_by_block)
    return {"segments": segments, "blocks": out_blocks, "boundary_flags": flags, "words": len(kept)}


def rebuild_segments(kept: List[Word], segs_by_block: List[List[dict]]) -> List[dict]:
    """Consecutive kept words of one source segment form one segment; its text
    is the concatenation of its kept words, and `trimmed` marks a segment that
    lost or clamped a word at a cut. Segments are in time order and never
    overlap (a segment end overlapping the next start is pulled back to it; if
    that would leave no length, the two are joined)."""
    groups: List[Tuple[Tuple[int, int], List[Word]]] = []
    for w in kept:
        key = (w.block, w.seg)
        if groups and groups[-1][0] == key:
            groups[-1][1].append(w)
        else:
            groups.append((key, [w]))
    out = []
    for (blk, si), ws in groups:
        src = segs_by_block[blk][si]
        trimmed = len(ws) != len(src["words"]) or any(w.clamped for w in ws)
        out.append({"start": ws[0].start, "end": max(w.end for w in ws),
                    "words": ws, "avg_logprob": src.get("avg_logprob"),
                    "no_speech_prob": src.get("no_speech_prob"), "trimmed": trimmed})
    i = 0
    while i + 1 < len(out):
        a, b = out[i], out[i + 1]
        if a["end"] > b["start"]:
            if b["start"] > a["start"]:
                a["end"] = b["start"]
            else:                                # no room: join the two
                a["words"] = a["words"] + b["words"]
                a["end"] = max(a["end"], b["end"])
                a["trimmed"] = a["trimmed"] or b["trimmed"]
                del out[i + 1]
                continue
        i += 1
    res = []
    for s in out:
        res.append({"start": s["start"] / 1000, "end": s["end"] / 1000,
                    "text": "".join(w.text for w in s["words"]).strip(),
                    "avg_logprob": s["avg_logprob"], "no_speech_prob": s["no_speech_prob"],
                    "trimmed": s["trimmed"],
                    "words": [{"start": w.start / 1000, "end": w.end / 1000, "word": w.text, "p": w.p,
                               **({"clamped": True} if w.clamped else {})} for w in s["words"]]})
    return res


def summary(blocks: List[dict]) -> dict:
    """Totals of every unreliable boundary for the transcript summary and the
    panel: counts by outcome, and one line each."""
    lines, totals = [], {}
    for b in blocks:
        if b.get("cut_after") is None or b["reliable"]:
            continue
        c = b["counts"]
        for k, v in c.items():
            totals[k] = totals.get(k, 0) + v
        lines.append({"at": b["cut_after"], "cut_method": b["cut_method"], "counts": dict(c),
                      "message": boundary_message(b)})
    return {"uncertain_boundaries": len(lines), "totals": totals, "boundaries": lines}


def _clock(s: float) -> str:
    s = int(s)
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def boundary_message(b: dict) -> str:
    c = b["counts"]
    parts = []
    lost = c.get("loss", 0) + c.get("possible_loss", 0)
    if lost:
        parts.append(f"{lost} word{'s' if lost != 1 else ''} may be lost")
    if c.get("duplicate"):
        n = c["duplicate"]
        parts.append(f"{n} may be repeated")
    if c.get("possible_repeat"):
        parts.append(f"{c['possible_repeat']} possibly repeated across the cut")
    if c.get("single_pass"):
        n = c["single_pass"]
        parts.append(f"{n} heard by only one pass")
    why = " (no reliable cut found)" if b["cut_method"] == "midpoint" else ""
    return f"Uncertain join near {_clock(b['cut_after'])}{why}: " + (", ".join(parts) if parts else "no words at risk")
