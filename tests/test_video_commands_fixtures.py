"""Phase 3 / M3: every editing command result written by the TypeScript
tests (frontend/src/features/video/commands.test.ts) must pass the server's
validator unchanged — same normalised document, same duration. This is how
the browser editor and the server are kept in agreement (plan §12 D5)."""
import json
from pathlib import Path

import pytest

from studio_api.video.timeline import MediaFacts, validate_timeline

CMD = Path(__file__).parent / "fixtures" / "timeline" / "commands"
FILES = sorted(p for p in CMD.glob("*.json") if p.name != "base.json")


def lookup_for(media):
    facts = {mid: MediaFacts(m["media_type"], m["duration_us"], m["has_video"] and m["media_type"] == "video",
                             m["has_audio"]) for mid, m in media.items()}
    return facts.get


def test_command_fixtures_exist():
    assert len(FILES) >= 7


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_command_result_is_accepted_unchanged(path):
    fx = json.loads(path.read_text(encoding="utf-8"))
    doc, duration, warnings = validate_timeline(fx["after"], lookup_for(fx["media"]))
    assert doc == fx["after"], "the server normalised the browser's document differently"
    assert duration == fx["duration_us"]
    assert warnings == []
