#!/usr/bin/env python3
"""Small shared helpers for standalone SEO CLI scripts."""

from __future__ import annotations

import gzip
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Iterable
from urllib.parse import parse_qs, quote, urljoin, urlparse, urlunparse

try:
    import requests
except ImportError:  # pragma: no cover - exercised by users without deps
    requests = None

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover - exercised by users without deps
    BeautifulSoup = None

try:
    from lib.safe_http import AGENTIC_SEO_USER_AGENT, safe_request
except ImportError:
    from scripts.lib.safe_http import AGENTIC_SEO_USER_AGENT, safe_request


USER_AGENT = AGENTIC_SEO_USER_AGENT
HTML_CTYPES = ("text/html", "application/xhtml+xml")
XML_CTYPES = ("xml", "text/plain", "application/octet-stream")


def require_requests() -> None:
    if requests is None:
        print("Error: requests library required. Install with: pip install requests", file=sys.stderr)
        sys.exit(1)


def require_bs4() -> None:
    if BeautifulSoup is None:
        print("Error: beautifulsoup4 required. Install with: pip install beautifulsoup4", file=sys.stderr)
        sys.exit(1)


def normalize_url(url: str, base: str | None = None, default_scheme: str = "https") -> str:
    url = (url or "").strip()
    if base:
        url = urljoin(base, url)
    parsed = urlparse(url)
    if not parsed.scheme and not base:
        url = f"{default_scheme}://{url}"
        parsed = urlparse(url)
    if parsed.scheme in ("http", "https"):
        path = parsed.path or "/"
        parsed = parsed._replace(fragment="", path=path)
        return urlunparse(parsed)
    return url


def is_responsive_fill_image(img) -> bool:
    if img.get("data-nimg") == "fill":
        return True
    style = re.sub(r"\s+", "", (img.get("style") or "").lower())
    return "position:absolute" in style and "width:100%" in style and "height:100%" in style


def origin(url: str) -> str:
    parsed = urlparse(normalize_url(url))
    return f"{parsed.scheme}://{parsed.netloc}"


def clean_url(url: str) -> str:
    parsed = urlparse(normalize_url(url))
    return urlunparse(parsed._replace(fragment=""))


def same_host(a: str, b: str, include_www_variant: bool = True) -> bool:
    host_a = urlparse(normalize_url(a)).netloc.lower()
    host_b = urlparse(normalize_url(b)).netloc.lower()
    if include_www_variant:
        host_a = host_a[4:] if host_a.startswith("www.") else host_a
        host_b = host_b[4:] if host_b.startswith("www.") else host_b
    return host_a == host_b


def fetch_url(
    url: str,
    method: str = "GET",
    timeout: int = 15,
    allow_redirects: bool = True,
    max_bytes: int = 2_000_000,
    extra_headers: dict | None = None,
) -> dict:
    require_requests()
    url = normalize_url(url)
    parsed = urlparse(url)
    result = {
        "input_url": url,
        "url": url,
        "status": None,
        "headers": {},
        "text": "",
        "bytes": 0,
        "redirect_chain": [],
        "error": None,
    }
    if parsed.scheme not in ("http", "https"):
        result["error"] = f"Unsupported URL scheme: {parsed.scheme}"
        return result

    headers = {"Accept": "text/html,application/xhtml+xml,application/xml,text/xml;q=0.9,*/*;q=0.8"}
    if extra_headers:
        headers.update(extra_headers)

    try:
        response = safe_request(
            method,
            url,
            headers=headers,
            timeout=timeout,
            allow_redirects=allow_redirects,
            max_response_bytes=max_bytes,
        )
        result["url"] = response.url
        result["status"] = response.status_code
        result["headers"] = {str(k).lower(): v for k, v in response.headers.items()}
        result["redirect_chain"] = [r.url for r in response.history]

        if method.upper() != "HEAD":
            result["bytes"] = len(response.content)
            result["text"] = response.text
    except requests.exceptions.RequestException as exc:
        result["error"] = str(exc)
    return result


def read_urls(values: list[str] | None = None, file_path: str | None = None) -> list[str]:
    urls: list[str] = []
    for value in values or []:
        if value:
            urls.append(value.strip())
    if file_path:
        with open(file_path, "r", encoding="utf-8") as fh:
            urls.extend(line.strip() for line in fh if line.strip() and not line.lstrip().startswith("#"))
    seen = set()
    normalized = []
    for url in urls:
        nurl = normalize_url(url)
        if nurl not in seen:
            seen.add(nurl)
            normalized.append(nurl)
    return normalized


def load_html(source: str, timeout: int = 15) -> tuple[str, str, dict]:
    # A relative file like report.html is ambiguous with a bare hostname;
    # prefer an existing local file. Explicit HTTP(S) remains unambiguous.
    explicit_url = bool(re.match(r"^https?://", source, re.I))
    if explicit_url or (not os.path.isfile(source) and "." in source and "/" not in source
                        and not source.lower().endswith((".html", ".htm", ".xhtml", ".xml", ".json"))):
        fetched = fetch_url(source, timeout=timeout)
        return fetched.get("text") or "", fetched.get("url") or normalize_url(source), fetched
    with open(source, "r", encoding="utf-8") as fh:
        html = fh.read()
    return html, "", {"url": source, "status": None, "headers": {}, "error": None}


def parse_html(html: str, base_url: str = "") -> dict:
    require_bs4()
    soup = BeautifulSoup(html or "", "lxml" if "lxml" in sys.modules else "html.parser")

    def text_or_none(tag):
        return tag.get_text(" ", strip=True) if tag else None

    title = text_or_none(soup.find("title"))
    meta = {}
    for tag in soup.find_all("meta"):
        key = (tag.get("name") or tag.get("property") or tag.get("http-equiv") or "").strip().lower()
        if key:
            meta[key] = tag.get("content", "")

    canonical_tag = soup.find("link", rel=lambda value: value and "canonical" in value)
    canonical = canonical_tag.get("href") if canonical_tag else None
    if canonical and base_url:
        canonical = normalize_url(canonical, base_url)

    links = []
    for tag in soup.find_all("a", href=True):
        href = tag.get("href", "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        abs_url = normalize_url(href, base_url) if base_url else href
        links.append({
            "href": abs_url,
            "text": tag.get_text(" ", strip=True)[:160],
            "rel": tag.get("rel") or [],
        })

    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or ""
        if src and base_url:
            src = normalize_url(src, base_url)
        is_responsive_fill = is_responsive_fill_image(img)
        images.append({
            "src": src,
            "alt": img.get("alt"),
            "width": img.get("width"),
            "height": img.get("height"),
            "is_responsive_fill": is_responsive_fill,
            "loading": img.get("loading"),
            "srcset": img.get("srcset"),
            "sizes": img.get("sizes"),
            "fetchpriority": img.get("fetchpriority"),
            "decoding": img.get("decoding"),
        })

    schema = []
    for script in soup.find_all("script", type=lambda v: v and "ld+json" in v):
        raw = script.string or script.get_text() or ""
        try:
            data = json.loads(raw)
            schema.append(data)
        except json.JSONDecodeError:
            schema.append({"error": "invalid_json", "snippet": raw[:160]})

    for element in soup(["script", "style", "noscript", "template"]):
        element.decompose()
    body_text = soup.get_text(" ", strip=True)
    words = re.findall(r"\b[\w'-]+\b", body_text)

    return {
        "title": title,
        "meta_description": meta.get("description"),
        "meta_robots": meta.get("robots"),
        "viewport": meta.get("viewport"),
        "canonical": canonical,
        "lang": (soup.html.get("lang") if soup.html else None),
        "headings": {f"h{i}": [h.get_text(" ", strip=True) for h in soup.find_all(f"h{i}") if h.get_text(strip=True)] for i in range(1, 7)},
        "links": links,
        "images": images,
        "schema": schema,
        "word_count": len(words),
        "body_text": body_text,
        "forms": len(soup.find_all("form")),
        "landmarks": {
            "main": len(soup.find_all("main")),
            "nav": len(soup.find_all("nav")),
            "header": len(soup.find_all("header")),
            "footer": len(soup.find_all("footer")),
        },
        "labels": len(soup.find_all("label")),
        "inputs": len(soup.find_all(["input", "select", "textarea"])),
        "buttons": len(soup.find_all(["button"])) + len(soup.find_all("a", role="button")),
        "soup": soup,
    }


def issue(severity: str, message: str, url: str | None = None, evidence: str | None = None) -> dict:
    return {"severity": severity, "message": message, "url": url, "evidence": evidence}


def parse_robots_txt(content: str) -> dict:
    groups: list[dict] = []
    current: dict | None = None
    sitemaps: list[str] = []
    crawl_delays: dict[str, float] = {}
    for raw_line in (content or "").lstrip("\ufeff").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        name, value = line.split(":", 1)
        name = name.strip().lower()
        value = value.strip()
        if name == "user-agent":
            if current is None or current.get("rules"):
                current = {"agents": [], "agent_names": [], "rules": []}
                groups.append(current)
            if value:
                current["agents"].append(value.lower())
                current["agent_names"].append(value)
        elif name in ("allow", "disallow") and current is not None:
            current["rules"].append((name, value))
        elif name == "sitemap":
            sitemaps.append(value)
        elif name == "crawl-delay" and current is not None:
            try:
                delay = float(value)
            except ValueError:
                continue
            for agent in current["agents"]:
                crawl_delays[agent] = delay
    return {"groups": groups, "sitemaps": sitemaps, "crawl_delays": crawl_delays}


def _normalize_robots_path(value: str) -> str:
    """Compare percent encodings of unreserved and non-ASCII path octets."""
    unreserved = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~"
    def percent(match):
        char = chr(int(match.group(1), 16))
        return char if char in unreserved else match.group(0).upper()
    value = re.sub(r"%([0-9a-fA-F]{2})", percent, value)
    return quote(value, safe="/:?#[]@!$&'()*+,;=-._~%")


def _robots_pattern_matches(pattern: str, path: str) -> bool:
    """Anchored robots wildcard matching without regex backtracking."""
    terminal = pattern.endswith("$")
    if terminal:
        pattern = pattern[:-1]
    # A segment after a star may match any later location, but choosing the
    # earliest match permits every subsequent segment that can match.
    parts = pattern.split("*")
    if len(parts) == 1:
        return path == pattern if terminal else path.startswith(pattern)
    if not path.startswith(parts[0]):
        return False
    pos = len(parts[0])
    suffix = parts[-1] if terminal else ""
    end = len(path) - len(suffix)
    if terminal and (not path.endswith(suffix) or end < pos):
        return False
    for part in parts[1:-1] if terminal else parts[1:]:
        if not part:
            continue
        index = path.find(part, pos, end)
        if index < 0:
            return False
        pos = index + len(part)
    return pos <= end


def robots_rules_for_agent(parsed_robots: dict, user_agent: str) -> tuple[list, str]:
    """Combine all exact product-token groups, falling back to wildcard only."""
    ua = user_agent.strip().lower()
    groups = parsed_robots.get("groups", [])
    explicit = [g for g in groups if ua != "*" and ua in g.get("agents", [])]
    selected = explicit or [g for g in groups if "*" in g.get("agents", [])]
    source = "explicit" if explicit else "wildcard" if selected else "none"
    return list(dict.fromkeys(tuple(rule) for g in selected for rule in g.get("rules", []))), source


def robots_allowed(parsed_robots: dict | None, url: str, user_agent: str = "*") -> tuple[bool, str]:
    if parsed_robots is None:
        return True, "no robots.txt"
    access = parsed_robots.get("access", "parsed")
    if access == "unreachable":
        return False, "robots.txt unreachable; assume disallow"
    if access == "unavailable":
        return True, "robots.txt unavailable; no readable policy"
    parsed_url = urlparse(normalize_url(url))
    path = parsed_url.path or "/"
    if parsed_url.params:
        path += ";" + parsed_url.params
    if parsed_url.query:
        path += "?" + parsed_url.query
    if path == "/robots.txt":
        return True, "robots.txt implicitly allowed"
    path = _normalize_robots_path(path)
    rules, _ = robots_rules_for_agent(parsed_robots, user_agent)
    matches: list[tuple[int, str, str]] = []
    for directive, pattern in rules:
        if not pattern:
            continue
        normalized = _normalize_robots_path(pattern)
        if _robots_pattern_matches(normalized, path):
            # Compare normalized octets so percent-encoded unreserved
            # characters don't receive priority over an equivalent raw rule.
            matches.append((len(normalized), directive, pattern))
    if not matches:
        return True, "no matching rule"
    matches.sort(key=lambda item: (item[0], item[1] == "allow"), reverse=True)
    _, directive, pattern = matches[0]
    return directive == "allow", f"{directive}: {pattern}"


def fetch_robots(site_url: str, timeout: int = 15) -> dict:
    robots_url = origin(site_url) + "/robots.txt"
    fetched = fetch_url(robots_url, timeout=timeout, max_bytes=512_000)
    status = fetched.get("status")
    if status == 200 and not fetched.get("error"):
        parsed = parse_robots_txt(fetched.get("text") or "")
        access = "parsed"
    elif isinstance(status, int) and 400 <= status < 500 and status != 429 and not fetched.get("error"):
        # RFC 9309 permits access if a policy is unavailable (4xx);
        # treat 429 as temporarily unreachable rather than increasing load.
        parsed = parse_robots_txt("")
        access = "unavailable"
    else:
        # A server/network/transport failure is not evidence of permission.
        parsed = parse_robots_txt("")
        access = "unreachable"
    parsed["access"] = access
    return {"url": robots_url, "fetch": fetched, "parsed": parsed, "access": access}


def discover_sitemap_urls(site_url: str, timeout: int = 15) -> list[str]:
    base = origin(site_url)
    candidates = []
    robots = fetch_robots(site_url, timeout=timeout)
    if robots.get("parsed"):
        candidates.extend(robots["parsed"].get("sitemaps", []))
    candidates.extend([base + "/sitemap.xml", base + "/sitemap_index.xml", base + "/sitemap-index.xml"])
    seen = set()
    output = []
    for candidate in candidates:
        url = normalize_url(candidate, base)
        if url not in seen:
            seen.add(url)
            output.append(url)
    return output


def parse_sitemap_xml(xml_text: str, sitemap_url: str = "") -> dict:
    text = xml_text or ""
    if text[:2] == "\x1f\x8b":
        text = gzip.decompress(text.encode("latin1")).decode("utf-8", errors="replace")
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as exc:
        return {"type": "invalid", "urls": [], "sitemaps": [], "error": str(exc)}

    def local(tag: str) -> str:
        return tag.split("}", 1)[-1]

    urls = []
    children = list(root)
    if local(root.tag) == "sitemapindex":
        for sm in root:
            loc = sm.findtext("{*}loc") or sm.findtext("loc")
            if loc:
                urls.append({"loc": normalize_url(loc, sitemap_url), "lastmod": sm.findtext("{*}lastmod") or sm.findtext("lastmod")})
        return {"type": "sitemapindex", "urls": [], "sitemaps": urls, "error": None}

    if local(root.tag) == "urlset" or any(local(child.tag) == "url" for child in children):
        for node in root.findall("{*}url") or root.findall("url"):
            loc = node.findtext("{*}loc") or node.findtext("loc")
            if not loc:
                continue
            urls.append({
                "loc": normalize_url(loc, sitemap_url),
                "lastmod": node.findtext("{*}lastmod") or node.findtext("lastmod"),
                "changefreq": node.findtext("{*}changefreq") or node.findtext("changefreq"),
                "priority": node.findtext("{*}priority") or node.findtext("priority"),
            })
        return {"type": "urlset", "urls": urls, "sitemaps": [], "error": None}

    return {"type": "unknown", "urls": [], "sitemaps": [], "error": f"Unknown root element: {root.tag}"}


def extract_directives(value: str | None) -> set[str]:
    if not value:
        return set()
    cleaned = value.lower().replace(";", ",")
    return {part.strip() for part in cleaned.split(",") if part.strip()}


def print_json_or_text(result: dict, as_json: bool, text_lines: Iterable[str]) -> None:
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=False))
    else:
        for line in text_lines:
            print(line)
