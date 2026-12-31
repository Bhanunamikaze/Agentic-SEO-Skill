"""Offline regressions for HTTP, browser and GitHub network boundaries."""

from contextlib import contextmanager
from types import SimpleNamespace
import pathlib
import socket
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from lib import safe_http as http
from lib import browser_guard as browser
import github_api
import javascript_render_audit as render
import mobile_render_checker as mobile
import lighthouse_runner as lighthouse


class Response:
    def __init__(self, location=None, status=302):
        self.is_redirect = location is not None
        self.status_code = status if location else 200
        self.headers = {"Location": location} if location else {}
        self.closed = False

    def close(self):
        self.closed = True

    def iter_content(self, **kwargs):
        return [b"ok"]


class Session:
    """Recording test double; never makes a connection."""
    def __init__(self, location, *, prepared_extra=None):
        self.responses = [Response(location), Response()]
        self.calls = []
        self.prepared_extra = prepared_extra or {}

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        response = self.responses[len(self.calls) - 1]
        response.request = SimpleNamespace(url=url, headers={
            **kwargs["headers"], **self.prepared_extra,
        })
        return response


@pytest.fixture
def no_resolution(monkeypatch):
    """Test redirect logic separately from DNS."""
    monkeypatch.setattr(http, "assert_safe_url", http.normalize_url)


def test_public_redirect_and_same_origin_credentialed_redirect(no_resolution):
    session = Session("https://second.example/")
    http.safe_get("https://first.example/", session=session)
    assert [call[1] for call in session.calls] == ["https://first.example/", "https://second.example/"]
    session = Session("/next")
    http.safe_get("https://first.example/", session=session,
                  headers={"Authorization": "Bearer fixture"})
    assert session.calls[1][2]["headers"]["Authorization"] == "Bearer fixture"


@pytest.mark.parametrize("headers,kwargs,prepared", [
    ({"Authorization": "Bearer fixture"}, {}, None),
    ({"x-Custom-Key": "fixture"}, {}, None),
    ({}, {"params": {"key": "fixture"}}, None),
    ({}, {"auth": ("username", "fixture")}, None),
    ({}, {"cookies": {"session": "fixture"}}, None),
    ({}, {}, {"Cookie": "session=fixture"}),
    ({}, {}, {"Authorization": "Bearer fixture"}),
])
def test_sensitive_cross_origin_redirect_never_sends_second_request(no_resolution, headers, kwargs, prepared):
    session = Session("https://second.example/", prepared_extra=prepared)
    with pytest.raises(http.SafeHTTPError, match="cross-origin"):
        http.safe_get("https://first.example/", session=session, headers=headers, **kwargs)
    assert len(session.calls) == 1


def test_cross_origin_query_body_and_https_downgrade_blocked(no_resolution):
    for method, url, destination, kwargs in [
        ("GET", "https://first.example/?key=fixture", "https://second.example/", {}),
        ("POST", "https://first.example/", "https://second.example/", {"json": {"value": "fixture"}}),
        ("GET", "https://first.example/", "http://first.example/", {}),
    ]:
        session = Session(destination)
        with pytest.raises(http.SafeHTTPError):
            http.safe_request(method, url, session=session, **kwargs)
        assert len(session.calls) == 1


def test_same_origin_redirect_does_not_replay_query_parameters(no_resolution):
    session = Session("/next")
    http.safe_get("https://first.example/", session=session, params={"key": "fixture"})
    assert session.calls[0][2]["params"] == {"key": "fixture"}
    assert "params" not in session.calls[1][2]


def _answer(ip):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    address = (ip, 443, 0, 0) if family == socket.AF_INET6 else (ip, 443)
    return family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", address


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "100.64.0.1", "::1",
                                 "::ffff:127.0.0.1", "64:ff9b::7f00:1"])
def test_mixed_public_and_nonpublic_dns_answers_fail_closed(monkeypatch, ip):
    monkeypatch.setattr(http.socket, "getaddrinfo",
                        lambda *a, **k: [_answer("8.8.8.8"), _answer(ip)])
    with pytest.raises(http.SafeHTTPError, match="private/internal"):
        http.assert_safe_url("https://example.com/")


def test_dns_error_and_empty_result_fail_closed(monkeypatch):
    def fail(*a, **k):
        raise socket.gaierror("fixture")
    monkeypatch.setattr(http.socket, "getaddrinfo", fail)
    with pytest.raises(http.SafeHTTPError, match="resolve"):
        http.assert_safe_url("https://example.invalid/")
    monkeypatch.setattr(http.socket, "getaddrinfo", lambda *a, **k: [])
    with pytest.raises(http.SafeHTTPError, match="no usable"):
        http.assert_safe_url("https://example.invalid/")


@pytest.mark.parametrize("value", ["file:///tmp/example", "https://user:secret@example.com/",
                                   "https://[broken", "https://example.com:0/", "https://example.com:99999/"])
def test_malformed_and_credential_urls_rejected(value):
    with pytest.raises(http.SafeHTTPError):
        http.normalize_url(value)


def test_numeric_connection_uses_only_vetted_address(monkeypatch):
    resolutions = []
    connections = []

    def resolve(host, port, **kwargs):
        resolutions.append((host, port))
        return [_answer("8.8.8.8")]

    class Socket:
        def settimeout(self, timeout): pass
        def connect(self, address): connections.append(address)
        def getpeername(self): return ("8.8.8.8", 443)

    monkeypatch.setattr(http.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(http.socket, "socket", lambda *a, **k: Socket())
    assert http.connect_public("example.com", 443, timeout=1)
    assert resolutions == [("example.com", 443)]
    assert connections == [("8.8.8.8", 443)]


def test_real_session_defaults_to_guarded_transport():
    session = http._guard_session(http.requests.Session())
    try:
        assert not session.trust_env
        assert session.get_adapter("https://example.com").poolmanager.pool_classes_by_scheme["https"].ConnectionCls is http._PublicHTTPSConnection
        assert session.get_adapter("http://example.com").poolmanager.pool_classes_by_scheme["http"].ConnectionCls is http._PublicHTTPConnection
    finally:
        session.close()


def test_github_api_authority_is_fixed(monkeypatch):
    def unexpected(*a, **k):
        pytest.fail("Invalid GitHub URL must never create a request")
    monkeypatch.setattr(github_api, "safe_request", unexpected)
    for value in ("https://other.example/api", "http://api.github.com/repos",
                  "https://api.github.com@other.example/", "//other.example/",
                  "https://api.github.com:444/repos"):
        with pytest.raises(github_api.GitHubAPIError):
            github_api.rest_json(value, token="fixture", retries=0)
        with pytest.raises(github_api.GitHubAPIError):
            github_api.gh_api_json(value)
    assert github_api._build_url("/repos/a/b") == "https://api.github.com/repos/a/b"


def test_browser_context_uses_route_and_disables_service_workers(monkeypatch):
    calls = []
    callback = {}
    def url_guard(url):
        if "blocked.example" in url:
            raise http.SafeHTTPError("Blocked")
        return url
    monkeypatch.setattr(browser, "assert_safe_url", url_guard)

    class Context:
        def route(self, pattern, guard): callback["guard"] = guard
        def route_web_socket(self, pattern, guard): callback["ws"] = guard

    class Browser:
        def new_context(self, **kw):
            calls.append(kw)
            return Context()

    browser.guarded_context(Browser())
    assert calls[0]["service_workers"] == "block"
    assert not calls[0]["accept_downloads"]
    assert not calls[0]["ignore_https_errors"]
    for method, url, expected in [
        ("GET", "https://example.com/", "continue"),
        ("GET", "https://blocked.example/", "abort"),
        ("POST", "https://example.com/", "abort"),
        ("GET", "file:///tmp/example", "abort"),
    ]:
        events = []
        route = SimpleNamespace(request=SimpleNamespace(method=method, url=url),
                                continue_=lambda: events.append("continue"),
                                abort=lambda _: events.append("abort"))
        callback["guard"](route)
        assert events == [expected]
    websocket = SimpleNamespace(close=lambda: calls.append("websocket_closed"))
    callback["ws"](websocket)
    assert calls[-1] == "websocket_closed"


def test_connect_proxy_rejects_invalid_and_nonpublic_destinations(monkeypatch):
    assert browser._connect_authority("example.com:443") == ("example.com", 443)
    for value in ["example.com", "example.com:443/path", "user@example.com:443"]:
        with pytest.raises(http.SafeHTTPError):
            browser._connect_authority(value)
    connected = []
    errors = []
    def blocked(host, port, **kwargs):
        connected.append((host, port))
        raise http.SafeHTTPError("Blocked")
    monkeypatch.setattr(browser, "connect_public", blocked)
    handler = SimpleNamespace(path="127.0.0.1:443",
                              send_error=lambda code, _: errors.append(code))
    browser._PublicProxyHandler.do_CONNECT(handler)
    assert connected == [("127.0.0.1", 443)]
    assert errors == [403]


def test_browser_proxy_flags_remove_loopback_bypass():
    flags = browser.browser_flags("http://127.0.0.1:12345")
    assert "--proxy-server=http://127.0.0.1:12345" in flags
    assert "--proxy-bypass-list=<-loopback>" in flags
    assert "--disable-quic" in flags


def test_render_skips_failed_raw_fetch_and_renders_success(monkeypatch):
    monkeypatch.setattr(render, "summarize", lambda html, url: {"word_count": len(html)})
    calls = []
    monkeypatch.setattr(render, "render_with_playwright", lambda *a: (calls.append(a) or "rendered", None))
    source = "https://example.com/"
    monkeypatch.setattr(render, "load_html", lambda *a, **k: ("", source, {"status": None, "error": "Blocked"}))
    assert "skipped" in render.audit(source)["render_error"]
    assert calls == []
    monkeypatch.setattr(render, "load_html", lambda *a, **k: ("raw", source, {"status": 200, "error": None}))
    assert render.audit(source)["rendered"] == {"word_count": 8}
    assert len(calls) == 1


def test_mobile_skips_render_on_failed_fetch(monkeypatch):
    source = "https://example.com/"
    monkeypatch.setattr(mobile, "_static_checks", lambda *a, **k: {
        "url": source, "fetch": {"status": None, "error": "Blocked"}, "issues": [],
    })
    monkeypatch.setattr(mobile, "_rendered_checks", lambda *a: pytest.fail("render must not run"))
    assert not mobile.check_mobile_render(source, render=True)["rendered"]["available"]


def test_lighthouse_requires_guard_and_passes_proxy_flags(monkeypatch):
    def fail(*args):
        raise http.SafeHTTPError("Blocked")
    monkeypatch.setattr(lighthouse, "assert_safe_url", fail)
    monkeypatch.setattr(lighthouse, "_find_lighthouse_command", lambda: pytest.fail("not run"))
    assert "Blocked" in lighthouse.run_lighthouse("https://example.invalid")["error"]

    monkeypatch.setattr(lighthouse, "assert_safe_url", lambda url: url)
    monkeypatch.setattr(lighthouse, "_find_lighthouse_command", lambda: (["fixture-lighthouse"], None))
    @contextmanager
    def fake_proxy():
        yield "http://127.0.0.1:9999"
    monkeypatch.setattr(lighthouse, "public_browser_proxy", fake_proxy)
    def run(args, **kwargs):
        assert any("--proxy-server=http://127.0.0.1:9999" in arg for arg in args)
        assert any("--proxy-bypass-list=<-loopback>" in arg for arg in args)
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")
    monkeypatch.setattr(lighthouse.subprocess, "run", run)
    assert lighthouse.run_lighthouse("https://example.com/")["error"] is None

def test_github_cli_explicit_host_and_end_of_options(monkeypatch):
    monkeypatch.setattr(github_api, "gh_available", lambda: True)
    def run(args, **kwargs):
        assert args == ["gh", "api", "--hostname", "github.com", "--method", "GET", "--", "repos/a/b"]
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")
    monkeypatch.setattr(github_api.subprocess, "run", run)
    assert github_api.gh_api_json("/repos/a/b") == {}


def test_http_proxy_forwards_only_public_get_and_does_not_follow_redirect(monkeypatch):
    calls = []
    response = SimpleNamespace(status_code=302, headers={"Location": "http://other.example/",
                               "Set-Cookie": "session=fixture"}, content=b"", close=lambda: None)
    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return response
    monkeypatch.setattr(browser, "safe_request", request)
    headers = {}
    handler = SimpleNamespace(path="http://example.com/", headers={"Cookie": "fixture",
                              "Authorization": "fixture", "Accept": "text/html"},
                              send_response_only=lambda status: calls.append(status),
                              send_header=lambda key, value: headers.update({key: value}),
                              end_headers=lambda: None, wfile=SimpleNamespace(write=lambda x: None))
    browser._PublicProxyHandler._public_get(handler, "GET")
    assert calls[0][2]["headers"] == {"Accept": "text/html"}
    assert calls[0][2]["allow_redirects"] is False
    assert headers["Location"] == "http://other.example/"
    assert "Set-Cookie" not in headers


def test_guarded_browser_launches_sandbox_with_proxy_and_closes(monkeypatch):
    @contextmanager
    def fake_proxy():
        yield "http://127.0.0.1:9999"
    monkeypatch.setattr(browser, "public_browser_proxy", fake_proxy)
    calls = []
    fake_browser = SimpleNamespace(close=lambda: calls.append("closed"))
    def launch(**kwargs):
        assert kwargs["chromium_sandbox"] is True
        assert "--proxy-server=http://127.0.0.1:9999" in kwargs["args"]
        assert "--proxy-bypass-list=<-loopback>" in kwargs["args"]
        return fake_browser
    playwright = SimpleNamespace(chromium=SimpleNamespace(launch=launch))
    with browser.guarded_browser(playwright) as result:
        assert result is fake_browser
    assert calls == ["closed"]
