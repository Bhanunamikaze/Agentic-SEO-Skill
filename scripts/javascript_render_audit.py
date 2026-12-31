#!/usr/bin/env python3
"""Compare raw HTML against rendered DOM SEO elements when Playwright is available."""

from __future__ import annotations

import argparse
import json
import os
from urllib.parse import urlsplit, urlunsplit

import requests
from seo_common import fetch_url, load_html, parse_html
from lib.browser_guard import guarded_browser, guarded_context, successful_http_fetch
from lib.safe_http import SafeHTTPError, assert_safe_url, safe_get, safe_post


def summarize(html: str, url: str) -> dict:
    parsed = parse_html(html, url)
    return {
        "title": parsed["title"],
        "meta_description": parsed["meta_description"],
        "canonical": parsed["canonical"],
        "h1_count": len(parsed["headings"]["h1"]),
        "internal_link_count": len([l for l in parsed["links"] if url and l["href"].startswith(url.split("/", 3)[0] + "//" + url.split("/")[2])]) if url.startswith("http") else len(parsed["links"]),
        "schema_count": len(parsed["schema"]),
        "word_count": parsed["word_count"],
    }


def render_with_playwright(url: str, timeout_ms: int) -> tuple[str | None, str | None]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None, "playwright not installed"
    try:
        url = assert_safe_url(url)
        with sync_playwright() as p, guarded_browser(p) as browser:
            page = guarded_context(browser).new_page()
            page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            html = page.content()
            return html, None
    except Exception as exc:  # noqa: BLE001 - CLI should report environment/browser errors
        return None, str(exc)



# The cloud renderer is a separate, explicitly authorized evidence source.
# rawHtml can come from a browser OR a plain HTTP engine, so it must not
# populate the verified local-render fields.
FIRECRAWL_URL = "https://api.firecrawl.dev/v2/scrape"
FIRECRAWL_RESPONSE_LIMIT = 5 * 1024 * 1024
FIRECRAWL_RAW_LIMIT = 2_000_000
# These domains are documented as potentially served by licensed data
# providers instead of the live page. Do not submit them to this renderer.
_PROVIDER_DOMAINS = ("linkedin.com", "instagram.com", "tiktok.com", "x.com", "twitter.com")
_RETENTION_NOTICE = (
    "The full public URL is sent to Firecrawl Cloud. Cache storage is disabled; "
    "standard Firecrawl requests and results may still be retained in activity logs. "
    "The vendor controls remote DNS, redirects and subresources. Do not submit "
    "private, sensitive, credential-bearing or non-public pages."
)


def _canonical_public_url(url: str) -> str:
    """Strict syntactic URL check; no DNS or external requests here."""
    if (
        not isinstance(url, str)
        or not url
        or len(url) > 2048
        or "?" in url
        or "#" in url
        or "\\" in url
        or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)
    ):
        raise ValueError("a plain public URL without query, fragment or whitespace is required")
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise ValueError("invalid URL") from None
    if (
        parsed.scheme not in ("http", "https")
        or not host
        or not host.isascii()
        or "%" in parsed.netloc
        or "@" in parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 80 if parsed.scheme == "http" else 443)
    ):
        raise ValueError("public http(s) URL without credentials or custom port required")
    host = host.lower()
    if host.endswith("."):
        raise ValueError("trailing-dot hostnames are not supported")
    if "." not in host and ":" not in host:
        raise ValueError("public hostname required")
    if any(host == domain or host.endswith("." + domain) for domain in _PROVIDER_DOMAINS):
        raise ValueError("provider-routed domains are excluded")
    netloc = "[" + host + "]" if ":" in host else host
    return urlunsplit((parsed.scheme, netloc, parsed.path or "/", "", ""))


def _require_public_dns(url: str) -> None:
    # Share the core's fail-closed DNS checks, including mapped/transitional
    # IPv6 handling. The public HTTP transport also pins the checked address.
    try:
        assert_safe_url(url)
    except (SafeHTTPError, ValueError):
        raise ValueError("public DNS could not be verified exclusively") from None


def _same_public_url(actual: object, expected: str) -> bool:
    if not isinstance(actual, str):
        return False
    try:
        return _canonical_public_url(actual) == expected
    except ValueError:
        return False


def _html_content_type(value: object) -> bool:
    return isinstance(value, str) and value.split(";", 1)[0].strip().lower() in (
        "text/html", "application/xhtml+xml"
    )


def _parse_firecrawl_result(response, target: str) -> str:
    """Reject incomplete, provider-routed, redirected, or non-HTML results."""
    if response.status_code != 200:
        raise ValueError("Firecrawl API request failed (HTTP %d)" % response.status_code)
    try:
        body = response.json()
    except (ValueError, TypeError):
        raise ValueError("Firecrawl response was not valid JSON") from None
    if not isinstance(body, dict) or body.get("success") is not True:
        raise ValueError("Firecrawl reported an unsuccessful response")
    data = body.get("data")
    if not isinstance(data, dict):
        raise ValueError("Firecrawl response lacked a valid data object")
    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("Firecrawl response lacked target metadata")
    status = metadata.get("statusCode")
    if type(status) is not int or status != 200:
        raise ValueError("Firecrawl target status was not successful")
    if not _html_content_type(metadata.get("contentType")):
        raise ValueError("Firecrawl target was not HTML")
    if (
        not _same_public_url(metadata.get("sourceURL"), target)
        or not _same_public_url(metadata.get("url"), target)
    ):
        raise ValueError("Firecrawl target URL changed or final URL was unverified")
    if metadata.get("provider") is not None:
        raise ValueError("Firecrawl returned a third-party data-provider result")
    if (
        body.get("warning") or body.get("error") or data.get("warning")
        or metadata.get("warning") or metadata.get("error")
        or metadata.get("partial") or metadata.get("timedOutFormats")
        or metadata.get("cacheState") == "hit"
        or metadata.get("proxyUsed", "basic") != "basic"
    ):
        raise ValueError("Firecrawl returned a partial, cached, or warned result")
    html = data.get("rawHtml")
    if not isinstance(html, str) or not html.strip():
        raise ValueError("Firecrawl response lacked nonempty raw HTML")
    try:
        within_limit = len(html.encode("utf-8")) <= FIRECRAWL_RESPONSE_LIMIT
    except UnicodeError:
        within_limit = False
    if not within_limit:
        raise ValueError("Firecrawl raw HTML exceeded the response safety limit")
    return html


def _audit_firecrawl(
    source: str, timeout: int, render_timeout: int,
    approved_url: str | None, zero_data_retention: bool,
) -> dict:
    result = {
        "url": None, "raw": None, "rendered": None, "diffs": [],
        "render_error": None, "fetch_error": None, "renderer": "firecrawl",
        "render_verified": False, "remote_summary": None, "remote_diffs": [],
        "remote_evidence": "unverified JavaScript execution; not a rendered DOM comparison",
        "external_data_notice": _RETENTION_NOTICE,
        "zero_data_retention_requested": zero_data_retention,
    }
    # Possession of an API key or selection of a renderer alone never authorizes
    # a transfer. The exact original URL must be separately approved for this run.
    if approved_url != source:
        result["render_error"] = "explicit approval for this exact public URL is required"
        return result
    try:
        target = _canonical_public_url(source)
        _require_public_dns(target)
    except ValueError as exc:
        result["render_error"] = str(exc)
        return result
    result["url"] = target
    # Only an explicitly exported dedicated key, not a project-controlled .env.
    api_key = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if not api_key:
        result["render_error"] = "FIRECRAWL_API_KEY is not set in the process environment"
        return result
    # No target redirects: the consent covers a single URL, not an arbitrary
    # redirect destination. Compare only a successful HTML GET.
    try:
        response = safe_get(
            target, timeout=timeout, allow_redirects=False,
            max_response_bytes=FIRECRAWL_RAW_LIMIT,
        )
    except (requests.exceptions.RequestException, ValueError):
        result["fetch_error"] = "local HTML fetch failed or was blocked"
        result["render_error"] = "remote request skipped after failed local fetch"
        return result
    if (
        response.status_code != 200
        or not _html_content_type(response.headers.get("Content-Type"))
        or not _same_public_url(response.url, target)
        or not isinstance(response.text, str)
        or not response.text.strip()
    ):
        result["fetch_error"] = "local target was not a successful same-URL HTML response"
        result["render_error"] = "remote request skipped after failed local fetch"
        return result
    try:
        result["raw"] = summarize(response.text, target)
    except (ValueError, TypeError, AttributeError):
        result["fetch_error"] = "local HTML could not be parsed"
        result["render_error"] = "remote request skipped after failed local parsing"
        return result
    try:
        _require_public_dns(target)
    except ValueError as exc:
        result["render_error"] = str(exc)
        return result
    timeout_ms = min(max(render_timeout, 1000), 300000)
    payload = {
        "url": target, "formats": ["rawHtml"], "maxAge": 0,
        "storeInCache": False, "timeout": timeout_ms,
        "timeoutBehavior": "fail", "proxy": "basic", "includeFrames": False,
    }
    if zero_data_retention:
        payload["zeroDataRetention"] = True
    # One request only: no retries that might incur duplicate credit charges.
    # The fixed HTTPS API endpoint receives only the dedicated API key and this
    # explicit payload. No target cookies, headers or local HTML are sent.
    try:
        remote = safe_post(
            FIRECRAWL_URL,
            headers={"Authorization": "Bearer " + api_key, "Accept": "application/json"},
            json=payload, timeout=timeout_ms / 1000 + 15,
            allow_redirects=False, max_response_bytes=FIRECRAWL_RESPONSE_LIMIT,
        )
        html = _parse_firecrawl_result(remote, target)
    except requests.exceptions.RequestException:
        # Never echo request/response exception text: it can contain secrets,
        # attacker-controlled content, or instructions.
        result["render_error"] = "Firecrawl API transport failed or response was blocked"
        return result
    except ValueError as exc:
        result["render_error"] = str(exc)
        return result
    if api_key in html:
        result["render_error"] = "Firecrawl response contained credential material"
        return result
    try:
        remote_summary = summarize(html, target)
    except (ValueError, TypeError, AttributeError):
        result["render_error"] = "Firecrawl HTML could not be parsed"
        return result
    result["remote_summary"] = remote_summary
    result["remote_diffs"] = [
        {"field": key, "raw": value, "remote": remote_summary.get(key)}
        for key, value in result["raw"].items()
        if value != remote_summary.get(key)
    ]
    return result


def audit(
    source: str, timeout: int = 15, render_timeout: int = 30000,
    renderer: str = "auto", approved_url: str | None = None,
    zero_data_retention: bool = False,
) -> dict:
    if renderer == "firecrawl":
        return _audit_firecrawl(source, timeout, render_timeout, approved_url, zero_data_retention)
    if renderer not in ("auto", "playwright") or approved_url is not None or zero_data_retention:
        raise ValueError("cloud options require the explicit Firecrawl renderer")
    raw_html, final_url, fetched = load_html(source, timeout=timeout)
    raw = summarize(raw_html, final_url or source)
    rendered_html = None
    render_error = None
    if final_url.startswith("http") and successful_http_fetch(fetched):
        rendered_html, render_error = render_with_playwright(final_url, render_timeout)
    elif final_url.startswith("http"):
        render_error = "rendering skipped after failed or blocked raw HTTP fetch"
    else:
        render_error = "rendering requires an http(s) URL"
    rendered = summarize(rendered_html, final_url) if rendered_html else None
    diffs = []
    if rendered:
        for key in raw:
            if raw.get(key) != rendered.get(key):
                diffs.append({"field": key, "raw": raw.get(key), "rendered": rendered.get(key)})
    return {"url": final_url or source, "raw": raw, "rendered": rendered, "diffs": diffs, "render_error": render_error, "fetch_error": fetched.get("error")}


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare raw HTML and rendered DOM SEO signals")
    parser.add_argument("source", help="URL or local HTML file")
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--render-timeout", type=int, default=30000)
    parser.add_argument("--renderer", choices=["auto", "playwright", "firecrawl"], default="auto",
                        help="auto/playwright stay local; firecrawl explicitly sends a public URL to its cloud API")
    parser.add_argument("--allow-external-render-url",
                        help="exact public URL separately authorized for transfer to Firecrawl Cloud (see README)")
    parser.add_argument("--firecrawl-zero-data-retention", action="store_true",
                        help="request Enterprise Zero Data Retention; no fallback if unavailable")
    parser.add_argument("--json", "-j", action="store_true")
    args = parser.parse_args()
    if args.renderer != "firecrawl" and (args.allow_external_render_url is not None or args.firecrawl_zero_data_retention):
        parser.error("external-render options require --renderer firecrawl")
    result = audit(args.source, args.timeout, args.render_timeout, args.renderer,
                   args.allow_external_render_url, args.firecrawl_zero_data_retention)
    if args.renderer == "firecrawl":
        print(json.dumps(result, indent=2) if args.json else
              f"Remote differences (unverified render): {len(result['remote_diffs'])}; "
              f"render_error={result['render_error']}\n{result['external_data_notice']}")
        if result["render_error"]:
            raise SystemExit(1)
        return
    print(json.dumps(result, indent=2) if args.json else f"Diffs: {len(result['diffs'])}; render_error={result['render_error']}")


if __name__ == "__main__":
    main()
