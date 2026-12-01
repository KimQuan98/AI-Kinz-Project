"""Phase 2 / milestone 3: the plan format is strictly allow-listed, and the
planner turns measured findings into explainable steps."""
import pytest

from conftest import BASE, file_tuple
from imagelib import DEGRADATIONS, photo, save
from studio_api.image import analysis, operations, planner
from studio_api.image.plan import MAX_STEPS, PlanError, validate_plan

MINE = "a" * 32
THEIRS = "b" * 32


def ok_media(mid):
    return mid == MINE


def v(plan, **kw):
    return validate_plan(plan, media_ok=ok_media, **kw)


def P(*steps):
    return {"version": 1, "steps": list(steps)}


def test_valid_plan_is_normalised_with_defaults():
    out = v(P({"op": "white_balance", "params": {"strength": 0.5}},
              {"op": "upscale", "params": {"scale": "4"}, "enabled": False, "reason": "x" * 1000}))
    wb, up = out["steps"]
    assert wb == {"op": "white_balance", "params": {"strength": 0.5, "method": "gray_edge"},
                  "enabled": True, "reason": ""}
    assert up["params"] == {"scale": 4} and up["enabled"] is False and len(up["reason"]) == 300


@pytest.mark.parametrize("plan, msg", [
    ("not a dict", "JSON object"),
    ({"version": 2, "steps": [{"op": "exposure"}]}, "version"),
    ({"version": 1, "steps": [{"op": "exposure"}], "code": "print(1)"}, "Unknown plan field"),
    (P(), "no steps"),
    ({"version": 1, "steps": [{"op": "exposure"}] * (MAX_STEPS + 1)}, "at most"),
    (P({"op": "rm -rf /"}), "unknown operation"),
    (P({"op": "__import__('os')"}), "unknown operation"),
    (P({"op": "exposure", "params": {"ev": 9}}), "between"),
    (P({"op": "exposure", "params": {"ev": True}}), "number"),
    (P({"op": "exposure", "params": {"ev": "1.0"}}), "number"),
    (P({"op": "exposure", "params": {"ev": float("nan")}}), "finite"),
    (P({"op": "exposure", "params": {"ev": 1, "cmd": "ffmpeg -i x"}}), "unknown parameter"),
    (P({"op": "exposure", "shell": "x"}), "unknown field"),
    (P({"op": "auto_crop", "params": {"ratio": "7:3"}}), "one of"),
    (P({"op": "upscale", "params": {"scale": True}}), "one of"),
    (P({"op": "replace_background", "params": {"mode": "color", "color": "red"}}), "colour"),
    (P({"op": "replace_background", "params": {"mode": "image"}}), "choose a background"),
    (P({"op": "replace_background", "params": {"mode": "image", "background_media_id": THEIRS}}), "your images"),
    (P({"op": "replace_background", "params": {"mode": "image", "background_media_id": "../../etc/passwd"}}),
     "your images"),
    (P({"op": "replace_background", "params": {"mode": "image", "background_media_id": "C:\\Windows\\x.png"}}),
     "your images"),
    (P({"op": "exposure", "enabled": "yes"}), "true or false"),
    (P({"op": "exposure", "enabled": False}), "at least one"),
    (P({"op": "exposure", "params": ["ev", 1]}), "params must be an object"),
])
def test_invalid_plans_are_rejected(plan, msg, monkeypatch):
    monkeypatch.setattr(operations, "_u2net", lambda: (True, ""))
    with pytest.raises(PlanError, match=msg):
        v(plan)


def test_unavailable_operations_are_rejected(monkeypatch):
    if operations.available("ai_deblur")[0]:
        pytest.skip("PyTorch is installed here")
    with pytest.raises(PlanError, match="not available"):
        v(P({"op": "ai_deblur"}))


def test_owned_background_media_is_accepted(monkeypatch):
    monkeypatch.setattr(operations, "_u2net", lambda: (True, ""))
    out = v(P({"op": "replace_background", "params": {"mode": "image", "background_media_id": MINE}}))
    assert out["steps"][0]["params"]["background_media_id"] == MINE


# ── planner ────────────────────────────────────────────────────────────────

def plan_for(arr, tmp_path, name="x.png"):
    res = analysis.analyze_path(save(arr, tmp_path / name))
    plan = planner.build_plan(res)
    if plan["steps"]:
        validate_plan(plan, media_ok=ok_media, require_enabled=False)    # planner output is valid
    return {s["op"]: s for s in plan["steps"]}, plan, res


EXPECTED_OPS = {
    "blue_cast": "white_balance", "warm_cast": "white_balance", "green_cast": "white_balance",
    "under": "exposure", "over": "exposure", "flat": "auto_levels", "blur": "sharpen",
    "soft": "sharpen", "noise": "denoise", "muted": "saturation",
}


@pytest.mark.parametrize("deg", list(EXPECTED_OPS))
def test_planner_recommends_matching_step(tmp_path, deg):
    steps, plan, res = plan_for(DEGRADATIONS[deg](photo("astronaut")), tmp_path)
    op = EXPECTED_OPS[deg]
    assert op in steps and steps[op]["enabled"], (deg, list(steps))
    assert steps[op]["reason"] and steps[op]["finding"]
    finding_ids = {f["id"] for f in res["findings"]}
    assert all(s.get("finding") in finding_ids for s in plan["steps"])
    if deg == "under":
        assert steps["exposure"]["params"]["ev"] > 0.5
    if deg == "over":
        assert steps["exposure"]["params"]["ev"] < 0
    if deg == "warm_cast":
        assert steps["white_balance"]["params"]["strength"] < 0.9          # warm may be intentional


def test_planner_on_clean_photo_proposes_nothing_mandatory(tmp_path):
    steps, plan, _ = plan_for(photo("astronaut"), tmp_path)
    assert not [s for s in plan["steps"] if s["enabled"]]
    assert plan["notes"]
    assert steps.get("upscale", {}).get("enabled", False) is False          # optional only


def test_noise_reduces_sharpening_and_comes_first(tmp_path):
    from imagelib import blur, noise
    steps, plan, _ = plan_for(noise(blur(photo("astronaut"), 1.6), 10), tmp_path)
    ops = [s["op"] for s in plan["steps"]]
    assert ops[0] == "denoise"
    if "sharpen" in steps:
        assert steps["sharpen"]["params"]["amount"] < 0.8


def test_planner_never_proposes_unavailable_ops(tmp_path, monkeypatch):
    real = operations.available
    monkeypatch.setattr("studio_api.image.planner.available",
                        lambda op: (False, "test: missing") if op == "denoise" else real(op))
    steps, plan, _ = plan_for(DEGRADATIONS["noise"](photo("astronaut")), tmp_path)
    assert "denoise" not in steps
    assert any("Noise reduction" in n and "not available" in n for n in plan["notes"])


def test_plan_api(make_user, tmp_path):
    a, b = make_user(), make_user()
    pid = a.post("/api/v2/projects", base_url=BASE, json={"name": "P", "kind": "image"}).get_json()["project"]["id"]
    img = save(DEGRADATIONS["under"](photo("coffee")), tmp_path / "dark.jpg", quality=93)
    mid = a.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(img)},
                 content_type="multipart/form-data").get_json()["media"]["id"]
    r = a.post(f"/api/v2/media/{mid}/plan", base_url=BASE)
    assert r.status_code == 200
    body = r.get_json()
    assert body["plan"]["version"] == 1 and body["summary"]["issues"] >= 1
    assert "exposure" in [s["op"] for s in body["plan"]["steps"]]
    assert b.post(f"/api/v2/media/{mid}/plan", base_url=BASE).status_code == 404
    assert a.client.post(f"/api/v2/media/{mid}/plan", base_url=BASE).status_code in (400, 403)
