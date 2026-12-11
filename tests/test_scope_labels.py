"""
Scope labels and capability metadata (PHASE3_M8_PLAN.md §2.10, S2; K1, K3, K5, K6).

Every id that capabilities.report() returns (what GET /api/v2/capabilities
serves) is classified into one of six groups, with the statuses it may have
on any machine. "Status here" depends on what is installed, so the runtime
groups accept the listed alternatives.

  A. Phase 4 generation (7)          phase == 4, fixed or runtime statuses
  B. Phase 3 video (4)               subtitles matches the libass probe; the
                                     rest available or missing
  C. Engines and runtime (3)
  D. Built Image Studio features (4) available or missing, never
                                     not_implemented or disabled
  E. Image features not built (5)    not_implemented

For every id outside A, phase is not 4. Every `missing` id names what it
needs. The id set must equal exactly these 23, so a new or removed capability
without a classification fails.

That no enabled control offers the not-built items is checked by the Vitest
source scan (frontend/src/features/scopeLabels.test.ts) and the browser scan
(tests/e2e/m8_s2_scope_scan.py).
"""
import re
import subprocess

import pytest

from studio_api import capabilities

RUNTIME = {"available", "missing"}

GROUPS = {
    "A": {
        "sd": RUNTIME, "cogvideox": RUNTIME,
        "ken_burns": {"not_implemented"}, "text_to_video": {"not_implemented"},
        "image_to_image": {"not_implemented"},
        "dalle3": {"disabled"}, "kling": {"disabled"},
    },
    "B": {
        "subtitles": None,              # decided by the libass probe below
        "captions": RUNTIME,
        # transcription: "untested" is the S5 status for an installed engine
        # whose package versions differ from the tested set (asr.report).
        "transcription": RUNTIME | {"untested"},
        "video_analysis": RUNTIME,
    },
    "C": {"ffmpeg": {"available"}, "ffprobe": RUNTIME, "torch": RUNTIME},
    "D": {"bg_removal": RUNTIME, "face_detection": RUNTIME, "upscale": RUNTIME, "image_analysis": RUNTIME},
    "E": {i: {"not_implemented"} for i in
          ("text_detection", "text_removal", "object_removal", "generative_fill", "bg_generation")},
}
ALL_IDS = {i for g in GROUPS.values() for i in g}

# A `missing` detail must name what is needed, not only say it is unavailable.
NEEDS = re.compile(r"\b(needs?|requires?|install|installed|not found|download|requirements[-\w]*\.txt|"
                   r"lacks|model)\b", re.I)


@pytest.fixture(scope="module")
def caps():
    rows = capabilities.report(force=True)["capabilities"]
    assert len(rows) == len({r["id"] for r in rows}), "duplicate capability ids"
    return {r["id"]: r for r in rows}


def libass_present() -> bool:
    """Independent probe: FFmpeg lists the libass `subtitles` filter."""
    from processors import FFMPEG
    out = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout
    return re.search(r"^\s*\S+\s+subtitles\s", out, re.M) is not None


def test_the_id_set_is_exactly_the_classified_23(caps):
    assert len(ALL_IDS) == 23
    assert set(caps) == ALL_IDS, {"unclassified": sorted(set(caps) - ALL_IDS),
                                  "gone": sorted(ALL_IDS - set(caps))}


def test_api_serves_the_same_ids(make_user):
    u = make_user()
    r = u.get("/api/v2/capabilities?refresh=1")
    assert r.status_code == 200
    assert {c["id"] for c in r.get_json()["capabilities"]} == ALL_IDS


@pytest.mark.parametrize("cid", sorted(GROUPS["A"]))
def test_group_a_phase4_generation(caps, cid):
    c = caps[cid]
    assert c["phase"] == 4, f"{cid}: phase {c['phase']!r}"
    assert c["category"] == "generation"
    assert c["status"] in GROUPS["A"][cid], f"{cid}: {c['status']}"


def test_group_b_subtitles_is_current(caps):
    c = caps["subtitles"]
    assert c["phase"] == 3
    assert c["status"] == ("available" if libass_present() else "missing"), c
    assert "arrives in M7" not in c["detail"], c["detail"]
    assert "M7" not in c["detail"] or "arrives" not in c["detail"]


@pytest.mark.parametrize("cid", ["captions", "transcription", "video_analysis"])
def test_group_b_built_video_features(caps, cid):
    assert caps[cid]["status"] in GROUPS["B"][cid], caps[cid]
    assert caps[cid]["status"] != "not_implemented"


@pytest.mark.parametrize("cid", sorted(GROUPS["C"]))
def test_group_c_engines(caps, cid):
    assert caps[cid]["status"] in GROUPS["C"][cid], caps[cid]
    if cid == "ffprobe":
        assert "not required" in caps[cid]["detail"].lower() or caps[cid]["status"] == "available"


@pytest.mark.parametrize("cid", sorted(GROUPS["D"]))
def test_group_d_built_image_features(caps, cid):
    assert caps[cid]["status"] in GROUPS["D"][cid], caps[cid]


@pytest.mark.parametrize("cid", sorted(GROUPS["E"]))
def test_group_e_not_built(caps, cid):
    assert caps[cid]["status"] == "not_implemented", caps[cid]


def test_only_group_a_is_phase4(caps):
    wrong = sorted(i for i, c in caps.items() if c["phase"] == 4 and i not in GROUPS["A"])
    assert wrong == []


def test_every_missing_id_names_what_it_needs(caps):
    vague = {i: c["detail"] for i, c in caps.items()
             if c["status"] == "missing" and not NEEDS.search(c["detail"] or "")}
    assert vague == {}


def test_no_server_route_generates(app):
    """K1: no Studio route can start Phase 4 generation (the Generator page is disabled)."""
    rules = sorted(r.rule for r in app.url_map.iter_rules() if re.search(r"generat", r.rule, re.I))
    assert rules == []
