"""The sign-in pages load only same-origin assets (M8 S5, criterion A9).

Bootstrap 5.3.3 and Bootstrap Icons 1.11.3 are served from static/vendor/.
Each file must match the SHA-256 recorded here (the npm package bytes, which
are also the bytes jsDelivr served for the same pinned versions)."""
import hashlib
import re
from pathlib import Path

import pytest

from conftest import BASE

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "static" / "vendor"

PAGES = ["/login", "/register", "/forgot-password"]

# Served path under /static/vendor/ -> SHA-256 of the published package file.
EXPECTED = {
    "bootstrap-5.3.3/css/bootstrap.min.css":
        "3c8f27e6009ccfd710a905e6dcf12d0ee3c6f2ac7da05b0572d3e0d12e736fc8",
    "bootstrap-5.3.3/js/bootstrap.bundle.min.js":
        "0833b2e9c3a26c258476c46266e6877fc75218625162e0460be9a3a098a61c6c",
    "bootstrap-icons-1.11.3/font/bootstrap-icons.min.css":
        "f643d6fe7e679f9de3e16311600c5ef5cd6b098f7a3a8828fcc29255d2b33e62",
    "bootstrap-icons-1.11.3/font/fonts/bootstrap-icons.woff2":
        "476adf42b40325098fcfa8b36ab3e769186bb4f6ce6a249753e2e1a9c22bf99e",
    "bootstrap-icons-1.11.3/font/fonts/bootstrap-icons.woff":
        "bb1de989b83970f6f4e54de1cd974c5cba55b73582da5e1b225a6d0edf029483",
}

# Tags whose URL attribute makes the browser fetch something.
_FETCHING = re.compile(
    r"<(?:link|script|img|iframe|source|video|audio)\b[^>]*?\b(?:href|src)\s*=\s*[\"']([^\"']+)",
    re.I)
_CSS_URL = re.compile(r"(?:url\(\s*[\"']?|@import\s+[\"'])((?:https?:)?//[^\"')\s]+)", re.I)


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.mark.parametrize("page", PAGES)
def test_sign_in_pages_fetch_nothing_from_other_hosts(anon, page):
    r = anon.get(page, base_url=BASE)
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    urls = _FETCHING.findall(html)
    foreign = [u for u in urls if re.match(r"(?:https?:)?//", u, re.I)]
    assert foreign == [], f"{page} fetches from other hosts: {foreign}"
    assert _CSS_URL.findall(html) == [], f"{page} has a foreign url() or @import"


@pytest.mark.parametrize("page", PAGES)
def test_sign_in_pages_use_the_vendored_bootstrap(anon, page):
    html = anon.get(page, base_url=BASE).get_data(as_text=True)
    assert "/static/vendor/bootstrap-5.3.3/css/bootstrap.min.css" in html
    assert "/static/vendor/bootstrap-icons-1.11.3/font/bootstrap-icons.min.css" in html


def test_login_keeps_the_bootstrap_bundle(anon):
    # login.html used bootstrap.bundle.min.js before; it must still load it.
    html = anon.get("/login", base_url=BASE).get_data(as_text=True)
    assert "/static/vendor/bootstrap-5.3.3/js/bootstrap.bundle.min.js" in html


@pytest.mark.parametrize("rel,sha", sorted(EXPECTED.items()))
def test_vendored_file_is_served_with_the_recorded_hash(anon, rel, sha):
    assert _sha((VENDOR / rel).read_bytes()) == sha
    r = anon.get(f"/static/vendor/{rel}", base_url=BASE)
    assert r.status_code == 200
    assert _sha(r.get_data()) == sha


def test_sha256sums_file_matches_the_recorded_hashes():
    lines = (VENDOR / "SHA256SUMS").read_text(encoding="utf-8").split("\n")
    listed = {}
    for line in filter(None, (s.strip() for s in lines)):
        h, name = line.split(None, 1)
        listed[name.lstrip("*")] = h
    for rel, sha in EXPECTED.items():
        assert listed.get(rel) == sha, rel


def test_icon_font_urls_resolve_to_vendored_files():
    css_rel = "bootstrap-icons-1.11.3/font/bootstrap-icons.min.css"
    css = (VENDOR / css_rel).read_text(encoding="utf-8")
    refs = re.findall(r'url\("([^"?]+)', css)
    assert refs, "no font url() in the icons CSS"
    for ref in refs:
        assert (VENDOR / css_rel).parent.joinpath(ref).is_file(), ref


@pytest.mark.parametrize("pkg", ["bootstrap-5.3.3", "bootstrap-icons-1.11.3"])
def test_licence_is_included(pkg):
    text = (VENDOR / pkg / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("The MIT License (MIT)")
    assert "The Bootstrap Authors" in text
