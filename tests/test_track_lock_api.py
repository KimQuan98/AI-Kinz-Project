"""M8 S2 unit inventory U8: a locked track refuses edits through the ordinary timeline save.

PUT /api/v2/sequences/<sid>/timeline saves whole documents. The editor refuses
every clip and cue edit on a locked track and refuses deleting it (commands.ts,
captionCommands.ts); Auto Edit refuses it too (test_auto_edit_api.py). Before
this test the save route accepted any valid document, so a caller could change
a locked track by sending a new document.

The rule, against the stored (previous) revision: a track that is locked there
must still be in the saved document, and if it is still locked, with the same
contents (items, or cues for a caption track). Refused saves answer 422 with
code "track_locked" and write nothing. Kept: unlocking, then editing in a later
save; unlocking and editing in one save (owner decision: the editor's autosave
coalesces an Unlock and the next edit made within 1.5 s into one save, and undo
across a lock or "keep mine" after a conflict send the same kind of document);
renaming or hiding a locked track (the editor allows both); every edit on an
unlocked track; and 409 for a stale base revision, as before.
"""
from __future__ import annotations

import copy

import pytest

from conftest import BASE, file_tuple

S = 1_000_000


@pytest.fixture
def locked_seq(make_user, media):
    """A sequence at a revision where Video 1 and Captions are locked and Dialogue is not."""
    u = make_user()
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "Lock", "kind": "video"}).get_json()["project"]["id"]
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(media["video"])},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    mid = r.get_json()["media"]["id"]
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Main"}).get_json()
    sid, tl = s["sequence"]["id"], s["timeline"]
    for t in tl["tracks"]:
        if t["id"] == "t_v1":
            t["items"] = [{"id": "c_v", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": S}]
            t["locked"] = True
        elif t["id"] == "t_a1":
            t["items"] = [{"id": "c_a", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": S}]
        elif t["id"] == "t_c1":
            t["cues"] = [{"id": "q_1", "start_us": 0, "end_us": S, "text": "Hello"}]
            t["locked"] = True
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": s["sequence"]["revision"], "timeline": tl, "reason": "manual"})
    assert r.status_code == 200, r.get_json()
    return u, sid, mid


def current(u, sid):
    j = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    return j["sequence"]["revision"], j["timeline"]


def track(doc, tid):
    return next(t for t in doc["tracks"] if t["id"] == tid)


def save(u, sid, rev, doc):
    return u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                 json={"base_revision": rev, "timeline": doc, "reason": "manual"})


def _move_clip(d, mid):
    track(d, "t_v1")["items"][0]["start_us"] = S


def _trim_clip(d, mid):
    track(d, "t_v1")["items"][0]["out_us"] = S // 2


def _delete_clip(d, mid):
    track(d, "t_v1")["items"] = []


def _add_clip(d, mid):
    track(d, "t_v1")["items"].append({"id": "c_v2", "media_id": mid, "start_us": S, "in_us": 0, "out_us": S})


def _edit_cue(d, mid):
    track(d, "t_c1")["cues"][0]["text"] = "Changed"


def _delete_cue(d, mid):
    track(d, "t_c1")["cues"] = []


def _remove_track(d, mid):
    d["tracks"] = [t for t in d["tracks"] if t["id"] != "t_v1"]


EDITS = {"move a clip": _move_clip, "trim a clip": _trim_clip, "delete a clip": _delete_clip,
         "add a clip": _add_clip, "edit a cue": _edit_cue, "delete a cue": _delete_cue,
         "remove the locked track": _remove_track}


@pytest.mark.parametrize("edit", list(EDITS))
def test_an_edit_to_a_locked_track_is_refused_and_writes_nothing(locked_seq, edit):
    u, sid, mid = locked_seq
    rev, before = current(u, sid)
    doc = copy.deepcopy(before)
    EDITS[edit](doc, mid)
    r = save(u, sid, rev, doc)
    assert r.status_code == 422, (r.status_code, r.get_json())
    body = r.get_json()
    assert body.get("code") == "track_locked" and "locked" in body["error"], body
    assert current(u, sid) == (rev, before)


def test_unlock_then_edit_in_a_later_save(locked_seq):
    u, sid, mid = locked_seq
    rev, doc = current(u, sid)
    track(doc, "t_v1")["locked"] = False
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    rev, doc = current(u, sid)
    assert track(doc, "t_v1")["locked"] is False
    track(doc, "t_v1")["items"][0]["start_us"] = S
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    assert track(current(u, sid)[1], "t_v1")["items"][0]["start_us"] == S


def test_unlock_and_edit_in_one_save(locked_seq):
    """An explicit unlock in the saved document lets that save change the track (owner decision)."""
    u, sid, mid = locked_seq
    rev, doc = current(u, sid)
    for tid in ("t_v1", "t_c1"):
        track(doc, tid)["locked"] = False
    track(doc, "t_v1")["items"][0]["start_us"] = S
    track(doc, "t_c1")["cues"][0]["text"] = "Changed"
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    after = current(u, sid)[1]
    assert track(after, "t_v1")["items"][0]["start_us"] == S and track(after, "t_c1")["cues"][0]["text"] == "Changed"


def test_edits_to_unlocked_tracks_still_save(locked_seq):
    u, sid, mid = locked_seq
    rev, doc = current(u, sid)
    locked_before = copy.deepcopy([track(doc, "t_v1"), track(doc, "t_c1")])
    track(doc, "t_a1")["items"][0]["start_us"] = S
    track(doc, "t_a2")["items"] = [{"id": "c_m", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": S}]
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    new_rev, after = current(u, sid)
    assert new_rev == rev + 1
    assert track(after, "t_a1")["items"][0]["start_us"] == S and len(track(after, "t_a2")["items"]) == 1
    assert [track(after, "t_v1"), track(after, "t_c1")] == locked_before


def test_resaving_unchanged_and_renaming_or_hiding_a_locked_track_save(locked_seq):
    """What the editor allows on a locked track is allowed here too (renameTrack, setTrackProps)."""
    u, sid, mid = locked_seq
    rev, doc = current(u, sid)
    assert save(u, sid, rev, doc).status_code == 200                   # unchanged autosave
    rev, doc = current(u, sid)
    track(doc, "t_v1")["name"] = "Locked picture"
    track(doc, "t_v1")["hidden"] = True
    track(doc, "t_c1")["hidden"] = True
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    assert track(current(u, sid)[1], "t_v1")["name"] == "Locked picture"


def test_locking_and_editing_in_one_save_is_allowed(locked_seq):
    """Only a track locked in the stored revision is protected."""
    u, sid, mid = locked_seq
    rev, doc = current(u, sid)
    track(doc, "t_a1")["locked"] = True
    track(doc, "t_a1")["items"][0]["start_us"] = S
    assert save(u, sid, rev, doc).status_code == 200


def test_a_stale_base_is_still_a_conflict(locked_seq):
    u, sid, mid = locked_seq
    rev, doc = current(u, sid)
    assert save(u, sid, rev, copy.deepcopy(doc)).status_code == 200      # another tab saves
    _move_clip(doc, mid)
    r = save(u, sid, rev, doc)
    assert r.status_code == 409, r.get_json()
