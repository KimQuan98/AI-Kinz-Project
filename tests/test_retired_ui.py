"""M8 S7: the retired UI stays retired, the kept parts work, no desktop app,
no Reels & Shorts or Phase 4 code (PHASE3_M8_PLAN §11.2, §11.3; checklist
D1, D2, E1, K4).

D1  - every rule-method pair of the old web app that c99ef68 removed (34,
      listed below from that commit's diff of web_server.py) answers 404 to a
      signed-in user, and none is in app.url_map;
    - signed out, the old /api/, /files/ and /preview/ paths get the accepted
      login guard's 401 "Login required" (M8 S1, B2) before routing; never 200;
    - the old single-page template (templates/index.html) and the old Python
      app files are gone, and the only templates rendered are the three
      sign-in pages;
    - no served page (the sign-in pages, the Studio shell, i18n.js, the built
      bundle when built) and no frontend source links to an old route: no
      /api/ path outside /api/v2/, no "/files/..." or "/preview/..." link.
D2  - "/" → 302 /studio; signed out, /studio → 302 /login?next=/studio;
      /favicon.ico → 301 /static/favicon.svg, which is served;
    - sign-in, register and forgot password are served with a CSRF token
      (sign-in and register themselves: the make_user fixture; sign-out as a
      POST: test_logout.py);
    - the language switcher: Login offers English, 简体中文 and Español through
      setLang(), and all three sign-in pages load the served i18n.js, which
      defines those three languages and setLang().
E1  - no live code refers to the desktop app: the application and tool files
      (everything except docs/, tests/, built and vendored files and Markdown)
      do not contain "PyQt", "PyInstaller", "_MEIPASS", "sys.frozen",
      "main.py" or a "build/" path; main.py and build/ do not exist. History
      in the docs is allowed (plan §11.3).
K4  - no file or folder is named after Reels & Shorts or Phase 4, and no route
      contains those names. The only mention of "Reels"/"Shorts" in live code
      is the existing vertical preset's label (accepted behaviour, M5).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from conftest import BASE, ORIGIN

ROOT = Path(__file__).resolve().parents[1]

# From `git show c99ef68 -- web_server.py`: the removed @app.route decorators.
OLD_ROUTES = [
    ("POST", "/api/upload"), ("GET", "/api/jobs"), ("POST", "/api/process"), ("POST", "/api/stop"),
    ("DELETE", "/api/remove-job/<jid>"), ("POST", "/api/clear-done"), ("GET", "/api/presets"),
    ("POST", "/api/presets"), ("DELETE", "/api/presets/<name>"), ("POST", "/api/open-output"),
    ("POST", "/api/gen-delete"), ("POST", "/api/open-gen"), ("GET", "/files/output/<filename>"),
    ("GET", "/preview/output/<filename>"), ("GET", "/files/gen/<filename>"), ("GET", "/preview/gen/<filename>"),
    ("POST", "/api/gen-upload"), ("POST", "/api/music-search"), ("POST", "/api/music-analyze"),
    ("GET", "/api/xfade-transitions"), ("GET", "/api/sd-status"), ("GET", "/api/cogvideox-status"),
    ("POST", "/api/gen-cancel"), ("POST", "/api/gen-pause"), ("POST", "/api/gen-resume"),
    ("POST", "/api/generate"), ("POST", "/api/veditor-upload"), ("GET", "/preview/veditor/<path:filename>"),
    ("POST", "/api/veditor-proxy"), ("POST", "/api/veditor-cc"), ("POST", "/api/auto-cut"),
    ("POST", "/api/video-edit-export"), ("POST", "/api/upload-asset"), ("POST", "/api/merge-videos"),
]
SAMPLE = {"<jid>": "job1", "<name>": "preset1", "<filename>": "x.mp4", "<path:filename>": "a/x.mp4"}
OLD_FILES = ["app.py", "main.py", "engine.py", "screenshot_app.py", "preset_manager.py",
             "templates/index.html", "build"]


def concrete(rule: str) -> str:
    for k, v in SAMPLE.items():
        rule = rule.replace(k, v)
    return rule


def call(client, method: str, url: str):
    fn = getattr(client, method.lower())
    return fn(url, base_url=BASE, json={}) if method != "GET" else fn(url, base_url=BASE)


def test_the_list_has_the_34_pairs_c99ef68_removed():
    assert len(OLD_ROUTES) == 34 and len(set(OLD_ROUTES)) == 34


@pytest.mark.parametrize("method,rule", OLD_ROUTES)
def test_old_route_answers_404_signed_in(make_user, method, rule):
    u = make_user()
    r = call(u, method, concrete(rule))
    assert r.status_code == 404, (method, rule, r.status_code)


@pytest.mark.parametrize("method,rule", OLD_ROUTES)
def test_old_route_signed_out_gets_the_login_guard(anon, method, rule):
    # A valid token and the app's own Origin, so that the login guard is what answers
    # (without them the CSRF check answers first; as in test_security.py).
    page = anon.get("/login", base_url=BASE).get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    headers = {"X-CSRFToken": token, **ORIGIN}
    url = concrete(rule)
    r = (anon.get(url, base_url=BASE) if method == "GET"
         else getattr(anon, method.lower())(url, base_url=BASE, json={}, headers=headers))
    assert r.status_code == 401 and r.get_json() == {"ok": False, "error": "Login required"}, \
        (method, rule, r.status_code)


def test_no_old_rule_is_in_the_url_map(app):
    have = {(m, r.rule) for r in app.url_map.iter_rules() for m in r.methods}
    assert not [p for p in OLD_ROUTES if p in have]


def test_old_app_files_and_template_are_gone():
    assert [f for f in OLD_FILES if (ROOT / f).exists()] == []
    assert sorted(p.name for p in (ROOT / "templates").iterdir()) == \
        ["forgot_password.html", "login.html", "register.html"]


def test_only_the_sign_in_templates_are_rendered():
    rendered = set()
    for py in list(ROOT.glob("*.py")) + list((ROOT / "studio_api").rglob("*.py")):
        rendered |= set(re.findall(r"render_template\(\s*[\"']([^\"']+)[\"']", py.read_text(encoding="utf-8")))
    assert rendered == {"login.html", "register.html", "forgot_password.html"}


@pytest.mark.parametrize("url", ["/index.html", "/templates/index.html", "/static/index.html"])
def test_the_old_page_is_not_served(make_user, anon, url):
    assert make_user().get(url, base_url=BASE).status_code == 404
    assert anon.get(url, base_url=BASE).status_code == 404


# "/api/v2" followed by anything but a word character is the current API (also in comments).
OLD_LINK = re.compile(r"/api/(?!v2\b)[A-Za-z]|[\"'`(=]/(?:files|preview)/[A-Za-z]")


def served_texts(make_user, anon):
    u = make_user()
    out = {f"GET {p} (signed out)": anon.get(p, base_url=BASE).get_data(as_text=True)
           for p in ("/login", "/register", "/forgot-password", "/static/js/i18n.js")}
    out["GET /studio (signed in)"] = u.get("/studio", base_url=BASE).get_data(as_text=True)
    built = ROOT / "static" / "studio"
    for f in sorted(built.rglob("*")) if built.is_dir() else []:
        if f.is_file() and f.suffix in (".js", ".html", ".css"):
            out[f"built {f.relative_to(ROOT).as_posix()}"] = f.read_text(encoding="utf-8", errors="replace")
    for f in sorted((ROOT / "frontend" / "src").rglob("*")):
        if f.is_file() and f.suffix in (".ts", ".tsx", ".css", ".html"):
            out[f"source {f.relative_to(ROOT).as_posix()}"] = f.read_text(encoding="utf-8")
    return out


def test_nothing_served_links_to_the_old_app(make_user, anon):
    texts = served_texts(make_user, anon)
    assert any(k.startswith("source ") for k in texts)
    hits = {k: sorted(set(m.group(0) for m in OLD_LINK.finditer(t))) for k, t in texts.items()}
    assert {k: v for k, v in hits.items() if v} == {}


# ── D2: the kept parts ─────────────────────────────────────────────────────

def test_root_and_studio_redirects(anon):
    r = anon.get("/", base_url=BASE)
    assert r.status_code == 302 and r.headers["Location"].endswith("/studio")
    r = anon.get("/studio", base_url=BASE)
    assert r.status_code == 302 and r.headers["Location"].endswith("/login?next=/studio")


def test_favicon_redirect_and_icon(anon):
    r = anon.get("/favicon.ico", base_url=BASE)
    assert r.status_code == 301 and r.headers["Location"].endswith("/static/favicon.svg")
    r = anon.get("/static/favicon.svg", base_url=BASE)
    assert r.status_code == 200 and b"<svg" in r.data


@pytest.mark.parametrize("url", ["/login", "/register", "/forgot-password"])
def test_sign_in_pages_are_served_with_i18n(anon, url):
    r = anon.get(url, base_url=BASE)
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert 'src="/static/js/i18n.js"' in html
    if url != "/forgot-password":
        assert re.search(r'name="csrf[-_]token"\s+(?:content|value)="[^"]+"', html)


def test_language_switcher(anon):
    html = anon.get("/login", base_url=BASE).get_data(as_text=True)
    offered = re.findall(r'class="lang-opt[^"]*" data-lang="([^"]+)" onclick="setLang\(\'([^\']+)\'\)"', html)
    assert [a for a, b in offered if a == b] == ["en", "zh-CN", "es"]
    js = anon.get("/static/js/i18n.js", base_url=BASE)
    text = js.get_data(as_text=True)
    assert js.status_code == 200
    assert "function setLang(code)" in text
    names = re.search(r"const LANG_NAMES = \{(.*?)\};", text, re.S).group(1)
    assert all(k in names for k in ("en:", "'zh-CN':", "es:"))


# ── E1 and K4: repository scans ────────────────────────────────────────────

SKIP_DIRS = {".git", ".venv", "node_modules", "docs", "tests", "__pycache__", ".pytest_cache"}
SKIP_PATHS = ("static/studio/", "static/vendor/", "frontend/dist/")
CODE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".html", ".css", ".ps1", ".bat", ".cmd",
                 ".spec", ".iss", ".toml", ".cfg", ".ini", ".json", ".txt", ".yml", ".yaml"}


def live_files():
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT).as_posix()
        if (not p.is_file() or set(p.relative_to(ROOT).parts) & SKIP_DIRS or rel.startswith(SKIP_PATHS)
                or p.suffix.lower() not in CODE_SUFFIXES or p.name == "package-lock.json"
                or rel.startswith(("data/", "uploads/", "output/", "gen/"))):
            continue
        yield rel, p


DESKTOP = re.compile(r"pyqt|pyinstaller|_meipass|sys\.frozen|\bmain\.py\b|(?<![\w./-])build/", re.I)


def test_no_live_code_refers_to_the_desktop_app():
    files = list(live_files())
    assert any(rel == "processors.py" for rel, _ in files)          # the scan sees the kept engine
    hits = {}
    for rel, p in files:
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if DESKTOP.search(line):
                hits.setdefault(rel, []).append(f"{n}: {line.strip()[:120]}")
    assert hits == {}


NAMES = re.compile(r"reels|shorts|phase[-_ ]?4", re.I)


def test_no_reels_shorts_or_phase4_file_or_route(app):
    paths = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")
             if not set(p.relative_to(ROOT).parts) & {".git", ".venv", "node_modules", "__pycache__"}]
    assert [p for p in paths if NAMES.search(Path(p).name)] == []
    assert [r.rule for r in app.url_map.iter_rules() if NAMES.search(r.rule)] == []


def test_reels_and_shorts_appear_only_in_the_vertical_preset_label():
    hits = []
    for rel, p in live_files():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if re.search(r"\b(reels|shorts)\b", line, re.I):
                hits.append((rel, line.strip()))
    assert [rel for rel, _ in hits] == ["frontend/src/features/video/SequenceList.tsx"]
    assert "Vertical 1080 × 1920 · 30 fps (Shorts, Reels, TikTok)" in hits[0][1]
