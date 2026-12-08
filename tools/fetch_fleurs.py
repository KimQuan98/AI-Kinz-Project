"""
Fetch a small, pinned subset of FLEURS for the real-speech transcription
tests (M6 S4 review, owner decision 2026-12-08: real human speech for
accuracy, synthetic speech for long and quiet fixtures).

FLEURS — Conneau et al., "FLEURS: Few-shot Learning Evaluation of Universal
Representations of Speech" (2022), https://huggingface.co/datasets/google/fleurs
— is licensed CC-BY 4.0 (attribution: Google, the FLEURS authors). Nothing
fetched here is committed: audio goes to AIKINZ_FLEURS_DIR, default
%LOCALAPPDATA%/aikinz-test-data/fleurs/<revision>, with a NOTICE.txt carrying
the attribution.

Only the first N clips of each language's test.tar.gz are read: the archive
is streamed and the download stops after the N-th member, so a few tens of MB
are transferred instead of the whole archive. The dataset revision is pinned
and every file (the transcript TSV and each WAV) is checked against the
SHA-256 in tests/fixtures/fleurs_manifest.json.

    python tools/fetch_fleurs.py                  fetch (or re-verify) and check the manifest
    python tools/fetch_fleurs.py --write-manifest  (maintainers) record the hashes
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tarfile
import urllib.request
from pathlib import Path

DATASET = "google/fleurs"
REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
SPLIT = "test"
# config → number of clips (the first N members of test.tar.gz, in archive order)
SUBSETS = {"cmn_hans_cn": 100, "ms_my": 40}
ATTRIBUTION = ("FLEURS (google/fleurs, revision " + REVISION + "), Google; Conneau et al. 2022, "
               "https://arxiv.org/abs/2205.12446. Licensed CC BY 4.0, "
               "https://creativecommons.org/licenses/by/4.0/. Unmodified clips; used for testing only.")
MANIFEST = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "fleurs_manifest.json"


def default_dir() -> Path:
    env = os.environ.get("AIKINZ_FLEURS_DIR")
    if env:
        return Path(env)
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".cache"))
    return base / "aikinz-test-data" / "fleurs" / REVISION


def _url(path: str) -> str:
    return f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}/data/{path}"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "aikinz-test-fetch"})
    return urllib.request.urlopen(req, timeout=120)


def fetch(dest: Path, manifest: dict | None) -> dict:
    out = {"dataset": DATASET, "revision": REVISION, "split": SPLIT, "licence": "CC-BY-4.0",
           "attribution": ATTRIBUTION, "subsets": {}}
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "NOTICE.txt").write_text(ATTRIBUTION + "\n", encoding="utf-8")
    for cfg, n in SUBSETS.items():
        d = dest / cfg
        d.mkdir(exist_ok=True)
        want = (manifest or {}).get("subsets", {}).get(cfg)
        tsv = d / f"{SPLIT}.tsv"
        if not tsv.exists() or (want and _sha(tsv) != want["tsv_sha256"]):
            with _get(_url(f"{cfg}/{SPLIT}.tsv")) as r:
                tsv.write_bytes(r.read())
        files = {}
        have = want and all((d / f).exists() and _sha(d / f) == h for f, h in want["files"].items())
        if have:
            files = dict(want["files"])
        else:
            with _get(_url(f"{cfg}/audio/{SPLIT}.tar.gz")) as r, tarfile.open(fileobj=r, mode="r|gz") as tar:
                for m in tar:
                    if not (m.isfile() and m.name.endswith(".wav")):
                        continue
                    name = Path(m.name).name
                    data = tar.extractfile(m).read()
                    (d / name).write_bytes(data)
                    files[name] = hashlib.sha256(data).hexdigest()
                    if len(files) >= n:
                        break                    # stop the stream here: nothing more is downloaded
        out["subsets"][cfg] = {"clips": len(files), "tsv_sha256": _sha(tsv), "files": files}
        print(f"{cfg}: {len(files)} clips in {d}")
    return out


def check(got: dict, manifest: dict) -> list:
    errs = []
    if got["revision"] != manifest["revision"]:
        errs.append("revision differs")
    for cfg, m in manifest["subsets"].items():
        g = got["subsets"].get(cfg)
        if not g:
            errs.append(f"{cfg}: missing")
            continue
        if g["tsv_sha256"] != m["tsv_sha256"]:
            errs.append(f"{cfg}: {SPLIT}.tsv SHA-256 differs")
        for f, h in m["files"].items():
            if g["files"].get(f) != h:
                errs.append(f"{cfg}/{f}: SHA-256 differs or missing")
        extra = set(g["files"]) - set(m["files"])
        if extra:
            errs.append(f"{cfg}: unexpected files {sorted(extra)[:3]}")
    return errs


def load(dest: Path | None = None) -> dict:
    """{config: [{"file": Path, "id", "raw", "norm", "samples", "gender"}]} for the
    tests; raises FileNotFoundError when the subset is not fetched."""
    dest = dest or default_dir()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    out = {}
    for cfg, m in manifest["subsets"].items():
        d = dest / cfg
        rows = {}
        for line in (d / f"{SPLIT}.tsv").read_text(encoding="utf-8").splitlines():
            cols = line.split("\t")
            if len(cols) >= 7:
                rows[cols[1]] = {"id": cols[0], "raw": cols[2], "norm": cols[3], "samples": int(cols[5]),
                                 "gender": cols[6]}
        clips = []
        for f in m["files"]:
            p = d / f
            if not p.exists():
                raise FileNotFoundError(p)
            clips.append({"file": p, **rows[f]})
        out[cfg] = clips
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", type=Path, default=None)
    ap.add_argument("--write-manifest", action="store_true")
    a = ap.parse_args()
    dest = a.dest or default_dir()
    manifest = None if a.write_manifest else json.loads(MANIFEST.read_text(encoding="utf-8"))
    got = fetch(dest, manifest)
    if a.write_manifest:
        MANIFEST.write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {MANIFEST}")
        return 0
    errs = check(got, manifest)
    for e in errs:
        print("MISMATCH:", e, file=sys.stderr)
    print("verified against the manifest" if not errs else f"{len(errs)} mismatches")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
