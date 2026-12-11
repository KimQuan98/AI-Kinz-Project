"""M8 S1 finding F1: revision numbers beyond SQLite's 64-bit range give a controlled 4xx.

Found by the security sweep at 0aa66ae: GET /api/v2/sequences/<sid>/revisions/
18446744073709551616 raised OverflowError inside sqlite3 and answered 500.
A revision number reaches SQLite from the URL (<int:rev>) and from JSON bodies
(restore, timeline save, render/preview, plan apply). Every one of these must
answer 4xx, and normal revision lookup must still work.
"""
from __future__ import annotations

import pytest

from conftest import BASE

HUGE = [2 ** 63, 2 ** 64, 10 ** 30]   # 2**63 is the first value outside SQLite INTEGER


def send(u, method, url, body=None):
    """Like the sweep: an exception that escapes the app counts as a 500."""
    try:
        return getattr(u, method)(url, base_url=BASE, json=body).status_code \
            if body is not None else getattr(u, method)(url, base_url=BASE).status_code
    except Exception:  # noqa: BLE001 - TESTING propagates exceptions
        return 500


@pytest.fixture
def seq(make_user):
    u = make_user()
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "V", "kind": "video"}).get_json()["project"]["id"]
    r = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Main"})
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    s = r.get_json()
    return u, s["sequence"]["id"], s["sequence"]["revision"], s["timeline"]


def test_normal_revision_lookup_still_works(seq):
    u, sid, rev, _ = seq
    r = u.get(f"/api/v2/sequences/{sid}/revisions/{rev}", base_url=BASE)
    assert r.status_code == 200
    assert r.get_json()["revision"] == rev
    assert u.get(f"/api/v2/sequences/{sid}/revisions/{rev + 1}", base_url=BASE).status_code == 404


@pytest.mark.parametrize("n", HUGE)
def test_huge_revision_in_the_url_is_404(seq, n):
    u, sid, _, _ = seq
    assert send(u, "get", f"/api/v2/sequences/{sid}/revisions/{n}") == 404


@pytest.mark.parametrize("n", HUGE)
def test_huge_revision_in_bodies_is_refused(seq, n):
    u, sid, rev, t = seq
    cases = {
        "restore revision": ("post", f"/api/v2/sequences/{sid}/restore", {"revision": n, "base_revision": rev}),
        "restore base": ("post", f"/api/v2/sequences/{sid}/restore", {"revision": rev, "base_revision": n}),
        "timeline base": ("put", f"/api/v2/sequences/{sid}/timeline", {"base_revision": n, "timeline": t}),
        "render revision": ("post", f"/api/v2/sequences/{sid}/render", {"revision": n, "settings": {}}),
        "preview revision": ("post", f"/api/v2/sequences/{sid}/preview", {"revision": n}),
        "captions query": ("get", f"/api/v2/sequences/{sid}/captions/x.srt?revision={n}", None),
    }
    got = {name: send(u, m, url, body) for name, (m, url, body) in cases.items()}
    wrong = {k: v for k, v in got.items() if not 400 <= v < 500}
    assert wrong == {}, got
    # nothing was saved: the sequence is still at its first revision
    assert u.get(f"/api/v2/sequences/{sid}/revisions", base_url=BASE).get_json()["current"] == rev
