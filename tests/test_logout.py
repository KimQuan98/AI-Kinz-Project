"""M8 S1: /logout is a CSRF-protected POST (PHASE3_M8_PLAN §4 S1, §6.2, checklist B).

Written failing first: at 96352a0 /logout is a GET link, so a cross-site page
can sign the user out with a top-level navigation (SameSite=Lax sends the
cookie on that GET).

  * GET /logout → 405, the session is unchanged;
  * POST /logout without a CSRF token → 400, the session is unchanged;
  * POST /logout from a foreign Origin (even with a token) → 403, unchanged;
  * POST /logout with the token, same origin → signed out, 302 to /login;
  * the route takes POST only (89 rules / 91 pairs are kept, §6.1);
  * no sign-out control in the Studio frontend is a GET link to /logout.
"""
from __future__ import annotations

import re
from pathlib import Path

from conftest import BASE, ORIGIN

FRONTEND_SRC = Path(__file__).resolve().parents[1] / "frontend" / "src"
EVIL = "https://evil.example"


def signed_in(u) -> bool:
    return u.get("/api/v2/me", base_url=BASE).status_code == 200


def test_logout_route_takes_post_only(app):
    rules = [r for r in app.url_map.iter_rules() if r.rule == "/logout"]
    assert len(rules) == 1
    assert set(rules[0].methods) - {"HEAD", "OPTIONS"} == {"POST"}


def test_get_logout_does_not_sign_out(make_user):
    u = make_user()
    r = u.get("/logout", base_url=BASE)
    assert r.status_code == 405
    assert signed_in(u)


def test_post_logout_without_token_is_refused(make_user):
    u = make_user()
    r = u.client.post("/logout", base_url=BASE, headers=ORIGIN)
    assert r.status_code == 400
    assert signed_in(u)


def test_cross_site_post_logout_is_refused(make_user):
    u = make_user()
    r = u.client.post("/logout", base_url=BASE, headers={"Origin": EVIL, "X-CSRFToken": u.token})
    assert r.status_code == 403
    r = u.client.post("/logout", base_url=BASE, headers={"Referer": EVIL + "/page", "X-CSRFToken": u.token})
    assert r.status_code == 403
    assert signed_in(u)


def test_post_logout_with_token_signs_out(make_user):
    u = make_user()
    r = u.post("/logout", base_url=BASE)
    assert r.status_code == 302
    assert r.headers["Location"] in ("/login", f"{BASE}/login")
    assert not signed_in(u)
    assert u.get("/api/v2/me", base_url=BASE).status_code == 401


def test_post_logout_with_the_form_field_token_signs_out(make_user):
    """The sign-out control may be a plain form: the token as the csrf_token field works too."""
    u = make_user()
    r = u.client.post("/logout", base_url=BASE, headers=ORIGIN, data={"csrf_token": u.token})
    assert r.status_code == 302
    assert not signed_in(u)


def test_no_frontend_control_signs_out_by_get():
    hits = []
    for p in FRONTEND_SRC.rglob("*.ts*"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"""href\s*=\s*[{"'`]*\s*["'`]/logout""", text):
            hits.append(str(p.relative_to(FRONTEND_SRC)))
    assert hits == [], f"GET sign-out links remain: {hits}"
