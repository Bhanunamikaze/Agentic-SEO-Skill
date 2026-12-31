"""A public-network-only proxy and isolated browser contexts for SEO collectors.

Chromium routes through a loopback proxy that validates each destination and connects
to its vetted numeric address. HTTPS is tunneled (no TLS interception), preserving
Chromium's normal certificate checks. It cannot access private/internal resources.
This is defense in depth, not an OS network sandbox: run hostile pages in a
disposable network-isolated environment without credentials or sensitive files.
"""

from __future__ import annotations

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import select
import socket
import threading
from urllib.parse import urlsplit

from .safe_http import SafeHTTPError, assert_safe_url, connect_public, normalize_url, safe_request


# Limit open tunnels, response size and idle time. No ambient credentials.
_MAX_CONNECTIONS = 32
_IDLE_SECONDS = 20
_PROXY_MAX_RESPONSE = 16 * 1024 * 1024
_REQUEST_HEADERS = {
    "accept", "accept-language", "cache-control", "pragma", "range",
    "if-none-match", "if-modified-since", "origin",
}
_HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "content-length",
    "content-encoding", "set-cookie",
}


def _connect_authority(authority):
    # CONNECT expects a host:port authority, not a URL/path or credentials.
    if not isinstance(authority, str):
        raise SafeHTTPError("Blocked: invalid CONNECT authority")
    normalized = normalize_url("https://" + authority)
    parsed = urlsplit(normalized)
    if parsed.path or parsed.query or parsed.fragment or parsed.port is None:
        raise SafeHTTPError("Blocked: invalid CONNECT authority")
    return parsed.hostname, parsed.port


class _PublicProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        # Don't log audited URLs or potentially sensitive query strings.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(_IDLE_SECONDS)

    def do_CONNECT(self):
        try:
            host, port = _connect_authority(self.path)
            upstream = connect_public(host, port, timeout=_IDLE_SECONDS)
        except (OSError, ValueError):
            self.send_error(403, "Browser destination not permitted or unavailable")
            return
        try:
            self.send_response_only(200, "Connection established")
            self.end_headers()
            sockets = [self.connection, upstream]
            while True:
                readable, _, exceptional = select.select(sockets, [], sockets, _IDLE_SECONDS)
                if not readable or exceptional:
                    break
                for source in readable:
                    chunk = source.recv(65536)
                    if not chunk:
                        return
                    dest = upstream if source is self.connection else self.connection
                    dest.sendall(chunk)
        except OSError:
            pass
        finally:
            upstream.close()
            self.close_connection = True

    def _public_get(self, method):
        response = None
        try:
            # Forward only explicit HTTP proxy requests; never resolve relative
            # paths or derive destinations from the untrusted Host header.
            if not self.path.startswith("http://"):
                raise SafeHTTPError("Blocked: expected an HTTP proxy URL")
            url = normalize_url(self.path)
            headers = {k: v for k, v in self.headers.items() if k.lower() in _REQUEST_HEADERS}
            response = safe_request(method, url, headers=headers, allow_redirects=False,
                                    timeout=_IDLE_SECONDS, max_response_bytes=_PROXY_MAX_RESPONSE)
            body = response.content if method == "GET" else b""
        except (OSError, ValueError):
            if response is not None:
                response.close()
            self.send_error(403, "Browser destination not permitted or unavailable")
            return
        try:
            self.send_response_only(response.status_code)
            for key, value in response.headers.items():
                if key.lower() not in _HOP_HEADERS and "\r" not in value and "\n" not in value:
                    self.send_header(key, value)
            if method == "GET":
                self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if body:
                self.wfile.write(body)
        except OSError:
            pass
        finally:
            response.close()
            self.close_connection = True

    def do_GET(self):
        self._public_get("GET")

    def do_HEAD(self):
        self._public_get("HEAD")

    def _deny(self):
        self.send_error(405, "Read-only browser proxy")

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_TRACE = _deny


class _BoundedProxy(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self):
        self.slots = threading.BoundedSemaphore(_MAX_CONNECTIONS)
        super().__init__(("127.0.0.1", 0), _PublicProxyHandler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


@contextmanager
def public_browser_proxy():
    server = _BoundedProxy()
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def browser_flags(proxy_url):
    # Explicitly remove Chromium's implicit loopback bypass. Disable direct
    # QUIC/WebRTC UDP; proxy hostname is a literal loopback address.
    return [
        f"--proxy-server={proxy_url}",
        "--proxy-bypass-list=<-loopback>",
        "--disable-quic",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--disable-background-networking",
        "--disable-sync",
    ]


@contextmanager
def guarded_browser(playwright):
    with public_browser_proxy() as proxy_url:
        browser = playwright.chromium.launch(
            headless=True, chromium_sandbox=True,
            args=[*browser_flags(proxy_url), "--host-resolver-rules=MAP * ~NOTFOUND"],
        )
        try:
            yield browser
        finally:
            browser.close()


def guarded_context(browser, **kwargs):
    context = browser.new_context(
        service_workers="block", accept_downloads=False,
        ignore_https_errors=False, **kwargs,
    )

    def guard(route):
        request = route.request
        # Fresh context, no login/credentials. Route interception is best effort;
        # the public-only proxy is the independent redirect/subresource boundary.
        # WebSocket upgrades, uploads and active mutations are not needed for SEO.
        try:
            if request.method not in ("GET", "HEAD") or urlsplit(request.url).scheme not in ("http", "https"):
                route.abort("blockedbyclient")
                return
            assert_safe_url(request.url)
        except (OSError, ValueError):
            route.abort("blockedbyclient")
            return
        route.continue_()

    context.route("**/*", guard)
    if hasattr(context, "route_web_socket"):
        context.route_web_socket("**/*", lambda websocket: websocket.close())
    return context


def successful_http_fetch(fetched):
    """A failed/blocked/error raw fetch must never be retried via a browser."""
    status = fetched.get("status")
    return isinstance(status, int) and 200 <= status < 300 and not fetched.get("error")
