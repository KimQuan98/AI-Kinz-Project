"""
requirements-asr.lock.txt (PHASE3_M6_PLAN.md §9.1, §9.4) — offline checks:

  * every line is `name==version --hash=sha256:<64 hex>`; no -r, -e, URL or
    option lines (a standalone file for --require-hashes --no-deps)
  * packages also pinned in requirements.txt (numpy, onnxruntime, regex) have
    the SAME version in both files, and regex equals tools/regex.hash.txt
  * the set equals the resolver's closure recorded by tools/lock_asr.py in
    tests/fixtures/asr_lock_report.json (same versions and hashes)
  * the engine's tested combination (asr.TESTED) is exactly the lock's
  * the language list is Whisper's 99 codes (faster-whisper's list minus
    large-v3's "yue", checked when faster-whisper is installed)
"""
import importlib.util
import json
import re
from pathlib import Path

import pytest

from studio_api.video import asr

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements-asr.lock.txt"
LINE = re.compile(r"^([A-Za-z0-9_.\-]+)==([A-Za-z0-9_.\-+]+) --hash=sha256:([0-9a-f]{64})$")


def canon(n):
    return n.lower().replace("_", "-").replace(".", "-")


def lock_entries():
    out = {}
    for raw in LOCK.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = LINE.match(line)
        assert m, f"not a hash-locked pin: {line!r}"
        out[canon(m.group(1))] = (m.group(2), m.group(3))
    return out


def core_pins():
    out = {}
    for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if "==" in line:
            name, ver = line.split("==", 1)
            out[canon(re.sub(r"\[.*\]", "", name))] = ver.strip()
    return out


def test_every_line_is_a_hash_pin_and_nothing_else():
    text = LOCK.read_text(encoding="utf-8")
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        assert not line.startswith(("-r", "-e", "-c", "--", "http:", "https:", "git+")), line
        assert "://" not in line and " @ " not in line
    assert len(lock_entries()) == 25


def test_shared_pins_match_requirements_txt():
    lock, core = lock_entries(), core_pins()
    shared = set(lock) & set(core)
    assert {"numpy", "onnxruntime", "regex"} <= shared
    for name in shared:
        assert lock[name][0] == core[name], f"{name}: lock {lock[name][0]} != requirements.txt {core[name]}"
    m = re.match(r"^regex==(\S+) --hash=sha256:([0-9a-f]{64})$",
                 (ROOT / "tools" / "regex.hash.txt").read_text(encoding="utf-8").strip())
    assert m and lock["regex"] == (m.group(1), m.group(2))


def test_lock_equals_the_recorded_resolver_closure():
    rep = json.loads((ROOT / "tests" / "fixtures" / "asr_lock_report.json").read_text(encoding="utf-8"))
    closure = {canon(r["name"]): (r["version"], r["sha256"]) for r in rep["closure"]}
    assert closure == lock_entries()
    assert rep["release_cutoff"] == "2026-12-02"
    for r in rep["closure"]:
        assert r["filename"].endswith(".whl")
        assert ("win_amd64" in r["filename"] or "none-any" in r["filename"]), r["filename"]
        if r["new"]:                                   # the 14-day rule for what the lock adds
            assert r["uploaded"] <= "2026-11-18", r


def test_tested_combination_is_the_lock():
    lock = lock_entries()
    for dist, ver in asr.TESTED.items():
        assert lock[canon(dist)][0] == ver
    assert asr.TESTED == {"faster-whisper": "1.2.1", "ctranslate2": "4.9.0", "av": "19.0.2",
                          "tokenizers": "0.23.3", "onnxruntime": "1.32.0", "numpy": "2.5.5"}


def test_language_list():
    assert len(asr.LANGUAGES) == 99 == len(set(asr.LANGUAGES))
    if importlib.util.find_spec("faster_whisper") is None:
        pytest.skip("faster-whisper is not installed")
    from faster_whisper.tokenizer import _LANGUAGE_CODES
    assert set(_LANGUAGE_CODES) - set(asr.LANGUAGES) == {"yue"}
    assert set(asr.LANGUAGES) <= set(_LANGUAGE_CODES)
