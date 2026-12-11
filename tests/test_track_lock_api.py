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

Final S2 review: the editor also refuses moving a locked track, moving another
track past it (commands.ts moveTrack), and changing a locked caption track's
style or language (captionCommands.ts setCaptionStyle, setTrackPosition,
setCaptionLanguage), so the save route refuses those too while the track stays
locked. Order is compared among the tracks of the same kind that are in both
documents, so adding a track or deleting an unlocked one is not a move.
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


# --- Final S2 review: track order, caption style and language ---------------------------------------

@pytest.fixture
def stacked_seq(locked_seq):
    """Video tracks t_v0, t_v1 (locked), t_v2: two unlocked video tracks added around the locked one.
    Adding tracks next to a locked one is allowed (no track it shares both documents with moves)."""
    u, sid, mid = locked_seq
    rev, doc = current(u, sid)
    i = next(n for n, t in enumerate(doc["tracks"]) if t["id"] == "t_v1")
    doc["tracks"][i:i + 1] = [{"id": "t_v0", "kind": "video", "name": "Video 0", "items": []},
                              doc["tracks"][i],
                              {"id": "t_v2", "kind": "video", "name": "Video 2", "items": []}]
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    return u, sid, mid


def video_order(doc):
    return [t["id"] for t in doc["tracks"] if t["kind"] == "video"]


def reorder_video(doc, ids):
    """Put the video tracks in the order `ids`, in the slots the video tracks hold."""
    by_id = {t["id"]: t for t in doc["tracks"]}
    slots = [n for n, t in enumerate(doc["tracks"]) if t["kind"] == "video"]
    for n, tid in zip(slots, ids):
        doc["tracks"][n] = by_id[tid]


def _style(d):
    track(d, "t_c1")["style"]["size"] = 60


def _track_position(d):
    track(d, "t_c1")["style"]["pos"] = {"x": 0.5, "y": 0.2}


def _language(d):
    track(d, "t_c1")["language"] = "fr"


ORDER_EDITS = {
    "reorder the locked track": ["t_v1", "t_v0", "t_v2"],                # moveTrack on the locked track
    "move another track across the locked track": ["t_v1", "t_v2", "t_v0"],   # t_v0 to the bottom
    "swap two tracks across the locked track": ["t_v2", "t_v1", "t_v0"],  # its index is unchanged
}
CAPTION_EDITS = {"change the caption style": _style, "change the caption track position": _track_position,
                 "change the caption language": _language}


@pytest.mark.parametrize("edit", list(ORDER_EDITS))
def test_moving_a_locked_track_or_across_it_is_refused(stacked_seq, edit):
    u, sid, mid = stacked_seq
    rev, before = current(u, sid)
    assert video_order(before) == ["t_v0", "t_v1", "t_v2"]
    doc = copy.deepcopy(before)
    reorder_video(doc, ORDER_EDITS[edit])
    r = save(u, sid, rev, doc)
    assert r.status_code == 422, (r.status_code, r.get_json())
    body = r.get_json()
    assert body.get("code") == "track_locked" and "locked" in body["error"], body
    assert current(u, sid) == (rev, before)


@pytest.mark.parametrize("edit", list(CAPTION_EDITS))
def test_changing_a_locked_caption_tracks_style_or_language_is_refused(locked_seq, edit):
    u, sid, mid = locked_seq
    rev, before = current(u, sid)
    doc = copy.deepcopy(before)
    CAPTION_EDITS[edit](doc)
    r = save(u, sid, rev, doc)
    assert r.status_code == 422, (r.status_code, r.get_json())
    body = r.get_json()
    assert body.get("code") == "track_locked" and "locked" in body["error"], body
    assert current(u, sid) == (rev, before)


def test_unlock_and_move_or_restyle_in_one_save(stacked_seq):
    """The same-save unlock rule covers position, style and language too."""
    u, sid, mid = stacked_seq
    rev, doc = current(u, sid)
    track(doc, "t_v1")["locked"] = False
    reorder_video(doc, ["t_v1", "t_v0", "t_v2"])
    track(doc, "t_c1")["locked"] = False
    _style(doc)
    _track_position(doc)
    _language(doc)
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    after = current(u, sid)[1]
    assert video_order(after) == ["t_v1", "t_v0", "t_v2"]
    c = track(after, "t_c1")
    assert (c["style"]["size"], c["style"]["pos"], c["language"]) == (60, {"x": 0.5, "y": 0.2}, "fr")


def test_track_changes_that_do_not_move_a_locked_track_save(stacked_seq):
    """Adding a track, deleting an unlocked one and reordering tracks that do not pass a locked one."""
    u, sid, mid = stacked_seq
    rev, doc = current(u, sid)
    doc["tracks"].insert(0, {"id": "t_v9", "kind": "video", "name": "Video 9", "items": []})   # addTrack (top)
    doc["tracks"] = [t for t in doc["tracks"] if t["id"] != "t_v0"]                          # delete unlocked
    a = [n for n, t in enumerate(doc["tracks"]) if t["kind"] == "audio"]
    doc["tracks"][a[0]], doc["tracks"][a[1]] = doc["tracks"][a[1]], doc["tracks"][a[0]]      # swap audio
    track(doc, "t_c1")["name"] = "Locked captions"                                           # rename
    r = save(u, sid, rev, doc)
    assert r.status_code == 200, r.get_json()
    after = current(u, sid)[1]
    assert video_order(after) == ["t_v9", "t_v1", "t_v2"]
    assert [t["id"] for t in after["tracks"] if t["kind"] == "audio"] == ["t_a2", "t_a1"]
