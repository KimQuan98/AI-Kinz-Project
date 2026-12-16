"""
Sharing the studio through a tunnel (for example a Cloudflare quick tunnel): AIKINZ_PUBLIC_ORIGINS.

The browser of someone using the tunnel sends Host: abc.trycloudflare.com and Origin: https://abc.trycloudflare.com.
AIKINZ_ALLOWED_HOSTS can add the host, but allowed_origins() makes "http://" origins only, so every state-changing
request through the tunnel was refused (403). AIKINZ_PUBLIC_ORIGINS lists exact public origins
("https://name.example", comma-separated). Each adds its host to the Host allow-list and itself, exactly, to the
Origin allow-list. Nothing else changes: with the variable unset the lists are what they were, a malformed entry
adds nothing (no wildcard, path, user name, other scheme or "null"), and every other host and origin stays refused.
The login requirement and the CSRF token are unchanged.
"""
import pytest

PUBLIC = "https://quiet-river-1234.trycloudflare.com"
HOST = "quiet-river-1234.trycloudflare.com"
NEW_PROJECT = {"name": "Shared", "kind": "image"}


@pytest.fixture
def default_binding(monkeypatch):
    from studio_api import config
    monkeypatch.setattr(config, "HOST", "127.0.0.1")
    monkeypatch.setattr(config, "PORT", 5000)
    monkeypatch.delenv("AIKINZ_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("AIKINZ_PUBLIC_ORIGINS", raising=False)
    return config


def test_unset_leaves_the_lists_unchanged(default_binding):
    config = default_binding
    assert config.allowed_hosts() == {"127.0.0.1:5000", "localhost:5000"}
    assert config.allowed_origins() == ["http://127.0.0.1:5000", "http://localhost:5000"]


def test_a_public_origin_adds_its_host_and_exactly_itself(default_binding, monkeypatch):
    config = default_binding
    monkeypatch.setenv("AIKINZ_PUBLIC_ORIGINS", f" {PUBLIC.upper()}/ , https://studio.example:8443")
    assert config.allowed_hosts() == {"127.0.0.1:5000", "localhost:5000", HOST, "studio.example:8443"}
    origins = config.allowed_origins()
    assert PUBLIC in origins and "https://studio.example:8443" in origins
    assert f"http://{HOST}" not in origins                       # only the scheme given
    assert len(origins) == 4


@pytest.mark.parametrize("bad", [
    "quiet-river.trycloudflare.com", "https://*.trycloudflare.com", "https://a.example/studio", "https://a.example?x=1",
    "https://user@a.example", "ftp://a.example", "null", "https://", "https://a b.example", "http://0.0.0.0",
    "https://a.example#f", "javascript:alert(1)",
])
def test_a_malformed_entry_adds_nothing(default_binding, monkeypatch, bad):
    config = default_binding
    monkeypatch.setenv("AIKINZ_PUBLIC_ORIGINS", bad)
    assert config.allowed_hosts() == {"127.0.0.1:5000", "localhost:5000"}
    assert config.allowed_origins() == ["http://127.0.0.1:5000", "http://localhost:5000"]


def _token(c, base):
    import re
    page = c.get("/login", base_url=base).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)


def test_requests_through_the_public_origin(app, default_binding, monkeypatch):
    monkeypatch.setenv("AIKINZ_PUBLIC_ORIGINS", PUBLIC)
    c = app.test_client()
    assert c.get("/login", base_url=PUBLIC).status_code == 200                       # Host accepted
    t = _token(c, PUBLIC)
    r = c.post("/api/v2/projects", base_url=PUBLIC, json=NEW_PROJECT, headers={"X-CSRFToken": t, "Origin": PUBLIC})
    assert r.status_code == 401                                                       # Origin passes; login still required
    # Another tunnel name, the http form of the same name, and another host stay refused.
    for origin in ("https://other-name-9.trycloudflare.com", f"http://{HOST}"):
        r = c.post("/api/v2/projects", base_url=PUBLIC, json=NEW_PROJECT, headers={"X-CSRFToken": t, "Origin": origin})
        assert r.status_code == 403, origin
    assert c.get("/login", base_url="https://other-name-9.trycloudflare.com").status_code == 400


# Review of 148-153: "https://a.example:" (an empty explicit port) was accepted, and so were ports a browser
# never writes in an Origin (leading zero, non-ASCII digits). The port must be 1-65535 in plain ASCII digits
# without a leading zero, so that an accepted entry is exactly the origin a browser sends.
@pytest.mark.parametrize("bad", [
    "https://a.example:", "https://a.example:/", "https://[::1]:", "https://a.example:0", "https://a.example:00",
    "https://a.example:080", "https://a.example:65536", "https://a.example:99999999", "https://a.example:+80",
    "https://a.example:-1", "https://a.example:8o", "https://a.example:\u0668\u0660", "https://a.example::8080",
    "https://a.example:80:80",
])
def test_a_malformed_port_adds_nothing(default_binding, monkeypatch, bad):
    config = default_binding
    monkeypatch.setenv("AIKINZ_PUBLIC_ORIGINS", bad)
    assert config.public_origins() == []
    assert config.allowed_hosts() == {"127.0.0.1:5000", "localhost:5000"}
    assert config.allowed_origins() == ["http://127.0.0.1:5000", "http://localhost:5000"]


@pytest.mark.parametrize("good, netloc", [
    ("https://a.example:8443", "a.example:8443"), ("https://a.example:1", "a.example:1"),
    ("https://a.example:65535", "a.example:65535"), ("http://[::1]:8080", "[::1]:8080"),
])
def test_a_valid_explicit_port_is_kept_exactly(default_binding, monkeypatch, good, netloc):
    config = default_binding
    monkeypatch.setenv("AIKINZ_PUBLIC_ORIGINS", good)
    assert config.public_origins() == [(good, netloc)]
    assert good in config.allowed_origins()
