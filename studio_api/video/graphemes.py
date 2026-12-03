"""
Character counting for the caption reading rules (PHASE3_M6_PLAN.md §3.1).

A "character" is one extended grapheme cluster (Unicode UAX #29), found with
the `regex` module's \\X. `regex` is a pinned core dependency (requirements.txt,
installed hash-checked from tools/regex.hash.txt), so captions never need the
optional speech-to-text install. Nothing here imports an ASR package.

The browser counts the same way with Intl.Segmenter (graphemes.ts); both are
checked against tests/fixtures/captions/grapheme_corpus.json.
"""
from __future__ import annotations

import regex

_CLUSTER = regex.compile(r"\X")


def clusters(text: str) -> list[str]:
    """The grapheme clusters of `text`, in order (a line break is one cluster)."""
    return _CLUSTER.findall(text)


def count(text: str) -> int:
    """Clusters in `text`, not counting line breaks."""
    return sum(1 for c in _CLUSTER.findall(text) if c not in ("\n", "\r\n", "\r"))


def line_counts(text: str) -> list[int]:
    """Clusters per line."""
    return [count(line) for line in text.split("\n")]


def split_points(text: str) -> list[int]:
    """Every code-point offset where a cluster starts or ends (0 … len(text)).
    Text may only be split at these offsets."""
    out, i = [0], 0
    for c in _CLUSTER.findall(text):
        i += len(c)
        out.append(i)
    return out
