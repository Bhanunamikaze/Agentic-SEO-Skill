#!/usr/bin/env python3
"""Safe HTTP helpers shared by network-facing SEO scripts."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse, urlunparse

try:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.connection import HTTPConnection, HTTPSConnection
    from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
    from urllib3.exceptions import NewConnectionError
except ImportError as exc:  # pragma: no cover - import-time environment guard
    raise SystemExit("Error: requests library required. Install with: pip install requests") from exc


AGENTIC_SEO_USER_AGENT = (
    "Mozilla/5.0 (compatible; AgenticSEOSkill/1.0; "
    "+https://github.com/Bhanunamikaze/Agentic-SEO-Skill)"
)
DEFAULT_TIMEOUT = 15
DEFAULT_MAX_REDIRECTS = 5
DEFAULT_MAX_RESPONSE_BYTES = 5 * 1024 * 1024

DEFAULT_HEADERS = {
    "User-Agent": AGENTIC_SEO_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}


class SafeHTTPError(requests.exceptions.RequestException):
    """Raised when a request is blocked by safe HTTP policy."""


def default_headers(extra: dict | None = None) -> dict:
    """Return request headers with the shared Agentic SEO User-Agent."""
    headers = dict(DEFAULT_HEADERS)
    if extra:
        headers.update(extra)
    headers["User-Agent"] = AGENTIC_SEO_USER_AGENT
    return headers


def normalize_url(url: str, default_scheme: str = "https") -> str:
    """Normalize HTTP(S) URLs, rejecting ambiguous hosts and embedded credentials."""
    if not isinstance(url, str) or not url:
        raise SafeHTTPError("URL is required")
    url = url.strip()
    if not url or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch == "\\" for ch in url):
        raise SafeHTTPError("Blocked: malformed URL")
    try:
        if url.startswith("//"):
            url = f"{default_scheme}:{url}"
        elif "://" not in url and not url.lower().startswith(("http:", "https:")):
            url = f"{default_scheme}://{url}"
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise SafeHTTPError("Invalid URL scheme")
        if not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise SafeHTTPError("Blocked: URL requires a hostname and must not contain credentials")
        _port_for(parsed)
        return urlunparse(parsed)
    except (ValueError, UnicodeError) as exc:
        raise SafeHTTPError("Blocked: malformed URL") from exc


def _port_for(parsed) -> int:
    port = parsed.port
    if port is not None:
        if not port:
            raise SafeHTTPError("Blocked: invalid port")
        return port
    return 443 if parsed.scheme == "https" else 80


def _is_blocked_ip(ip_text: str) -> bool:
    ip = ipaddress.ip_address(ip_text)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return _is_blocked_ip(str(ip.ipv4_mapped))
        # Transitional addresses can encode another address; do not accept them.
        if ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96") or ip in ipaddress.ip_network("64:ff9b:1::/48"):
            return True
    return not ip.is_global or ip.is_multicast or ip.is_reserved


def resolve_public_addresses(hostname: str, port: int):
    """Return vetted numeric socket addresses; reject an entire mixed/private answer."""
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None and _is_blocked_ip(str(literal)):
        raise SafeHTTPError("Blocked: URL resolves to private/internal IP")
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError, ValueError) as exc:
        raise SafeHTTPError("Blocked: unable to resolve URL hostname") from exc
    if not infos:
        raise SafeHTTPError("Blocked: hostname has no usable addresses")
    result = []
    for family, socktype, proto, _, sockaddr in infos:
        try:
            if family not in (socket.AF_INET, socket.AF_INET6) or _is_blocked_ip(sockaddr[0]):
                raise SafeHTTPError("Blocked: URL resolves to private/internal IP")
        except (ValueError, TypeError, IndexError) as exc:
            raise SafeHTTPError("Blocked: could not validate resolved IP") from exc
        result.append((family, socktype, proto, sockaddr))
    return result


def assert_safe_url(url: str) -> str:
    """Validate every DNS answer, rejecting unresolved and private/internal hosts."""
    normalized = normalize_url(url)
    parsed = urlparse(normalized)
    resolve_public_addresses(parsed.hostname, _port_for(parsed))
    return normalized


def connect_public(hostname, port, timeout=None, source_address=None, socket_options=None):
    """Resolve and connect to an approved numeric address, without a second DNS lookup."""
    addresses = resolve_public_addresses(hostname, port)
    last_error = None
    for family, socktype, proto, sockaddr in addresses:
        sock = None
        try:
            sock = socket.socket(family, socktype, proto)
            if timeout is None or isinstance(timeout, (int, float)):
                sock.settimeout(timeout)
            for option in socket_options or ():
                sock.setsockopt(*option)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            # Recheck the actual peer as a safeguard; TLS still verifies the original hostname.
            if _is_blocked_ip(sock.getpeername()[0]):
                raise SafeHTTPError("Blocked: connected to non-public IP")
            return sock
        except OSError as exc:
            last_error = exc
            if sock:
                sock.close()
    if last_error:
        raise last_error
    raise SafeHTTPError("Blocked: no usable public address")


class _PublicConnectMixin:
    def _new_conn(self):
        try:
            return connect_public(self._dns_host, self.port, self.timeout,
                                  self.source_address, self.socket_options)
        except OSError as exc:
            raise NewConnectionError(self, "Public network connection failed") from exc


class _PublicHTTPConnection(_PublicConnectMixin, HTTPConnection):
    pass


class _PublicHTTPSConnection(_PublicConnectMixin, HTTPSConnection):
    pass


class _PublicHTTPPool(HTTPConnectionPool):
    ConnectionCls = _PublicHTTPConnection


class _PublicHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection


class _PublicAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _PublicHTTPPool, "https": _PublicHTTPSPool,
        }

    def proxy_manager_for(self, *args, **kwargs):
        raise SafeHTTPError("Blocked: proxies bypass the public-address connection guard")


def _guard_session(session):
    # No proxy, netrc or ambient auth configuration; keep explicitly supplied auth
    # only for its intended origin. A caller-supplied real Session gets the same
    # transport guard; test doubles need not provide requests internals.
    if isinstance(session, requests.Session):
        session.trust_env = False
        session.proxies.clear()
        for adapter in session.adapters.values():
            adapter.close()
        session.adapters.clear()
        session.mount("http://", _PublicAdapter())
        session.mount("https://", _PublicAdapter())
    return session


def _origin(url):
    parsed = urlparse(url)
    return (parsed.scheme.lower(), parsed.hostname.lower(), _port_for(parsed))


_PUBLIC_REDIRECT_HEADERS = {
    "user-agent", "accept", "accept-language", "accept-encoding", "connection",
    "cache-control", "pragma", "range", "if-none-match", "if-modified-since",
}


def _has_sensitive_request(response, current, request_headers, kwargs, requester):
    # PreparedRequest reflects session/default auth, cookies, and caller hooks.
    prepared = getattr(response, "request", None)
    actual = getattr(prepared, "headers", None) or request_headers
    if any(str(name).lower() not in _PUBLIC_REDIRECT_HEADERS for name in actual):
        return True
    if urlparse(getattr(prepared, "url", None) or current).query:
        return True
    if any(kwargs.get(key) is not None for key in ("auth", "cookies", "params", "data", "json", "files", "cert")):
        return True
    return bool(getattr(requester, "auth", None) or getattr(requester, "cert", None))


def _consume_capped(response, max_response_bytes: int | None):
    if max_response_bytes is None:
        response._content = response.content
        return response

    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > max_response_bytes:
            response.close()
            raise SafeHTTPError(f"Response exceeded {max_response_bytes} byte safety limit")
        chunks.append(chunk)
    response._content = b"".join(chunks)
    response._content_consumed = True
    return response


def safe_request(
    method: str,
    url: str,
    *,
    headers: dict | None = None,
    timeout: int | float = DEFAULT_TIMEOUT,
    allow_redirects: bool = True,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    max_response_bytes: int | None = DEFAULT_MAX_RESPONSE_BYTES,
    stream: bool = False,
    session=None,
    **kwargs,
):
    """
    Execute an HTTP request with SSRF guards, redirect checks, TLS verification,
    timeouts, and a response-size cap.
    """
    current = assert_safe_url(url)
    request_headers = default_headers(headers)
    if kwargs.get("proxies"):
        raise SafeHTTPError("Blocked: proxies bypass the public-address connection guard")
    requester = _guard_session(session if session is not None else requests.Session())
    history = []
    method = method.upper()
    kwargs["verify"] = True

    for _ in range(max_redirects + 1):
        response = requester.request(
            method,
            current,
            headers=request_headers,
            timeout=timeout,
            allow_redirects=False,
            stream=True,
            **kwargs,
        )

        if not (allow_redirects and response.is_redirect):
            response.history = history
            if method == "HEAD":
                response.close()
                return response
            if stream:
                return response
            return _consume_capped(response, max_response_bytes)

        location = response.headers.get("Location")
        if not location:
            response.history = history
            if method == "HEAD":
                response.close()
                return response
            if stream:
                return response
            return _consume_capped(response, max_response_bytes)

        response.close()
        history.append(response)
        if len(history) > max_redirects:
            raise requests.exceptions.TooManyRedirects(f"Too many redirects (max {max_redirects})")

        try:
            next_url = normalize_url(urljoin(current, location))
        except (ValueError, UnicodeError) as exc:
            raise SafeHTTPError("Blocked: malformed redirect") from exc
        if urlparse(current).scheme == "https" and urlparse(next_url).scheme != "https":
            raise SafeHTTPError("Blocked: HTTPS redirect would downgrade to HTTP")
        if _origin(current) != _origin(next_url):
            if method not in ("GET", "HEAD") or _has_sensitive_request(response, current, request_headers, kwargs, requester):
                raise SafeHTTPError("Blocked: cross-origin redirect of credentials or request data")
            # Fresh cookies from the redirecting site must not leak across origins,
            # including redirects between subdomains. Do not follow with an
            # externally supplied session's cookies.
            cookiejar = getattr(requester, "cookies", None)
            if cookiejar:
                if session is not None:
                    raise SafeHTTPError("Blocked: cross-origin redirect with session cookies")
                cookiejar.clear()
        next_url = assert_safe_url(next_url)
        # Location defines the next query; do not replay original params.
        kwargs.pop("params", None)
        if response.status_code == 303 and method not in ("GET", "HEAD"):
            method = "GET"
            kwargs.pop("data", None)
            kwargs.pop("json", None)
        current = next_url

    raise requests.exceptions.TooManyRedirects(f"Too many redirects (max {max_redirects})")


def safe_get(url: str, **kwargs):
    return safe_request("GET", url, **kwargs)


def safe_head(url: str, **kwargs):
    return safe_request("HEAD", url, **kwargs)


def safe_post(url: str, **kwargs):
    return safe_request("POST", url, **kwargs)
