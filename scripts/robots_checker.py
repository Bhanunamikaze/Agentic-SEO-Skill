#!/usr/bin/env python3
"""
Parse and analyze robots.txt for SEO and AI crawler management.

Usage:
    python robots_checker.py https://example.com
    python robots_checker.py https://example.com --json
"""

import argparse
import json
import sys
from urllib.parse import urljoin, urlparse
from seo_common import fetch_robots, parse_robots_txt, robots_allowed, robots_rules_for_agent

# AI crawlers to check for explicit management
AI_CRAWLERS = [
    "GPTBot",
    "ChatGPT-User",
    "ClaudeBot",
    "PerplexityBot",
    "Google-Extended",
    "Applebot-Extended",
    "Bytespider",
    "CCBot",
    "anthropic-ai",
    "FacebookBot",
    "Amazonbot",
]

# Standard crawlers for reference
STANDARD_CRAWLERS = [
    "Googlebot",
    "Bingbot",
    "Yandex",
    "Baiduspider",
    "DuckDuckBot",
]


def fetch_robots_txt(url: str, timeout: int = 15) -> dict:
    """Fetch and parse robots.txt from a domain."""
    parsed = urlparse(url)
    if not parsed.scheme:
        url = f"https://{url}"
        parsed = urlparse(url)

    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    result = {
        "url": robots_url,
        "status": None,
        "raw": None,
        "user_agents": {},
        "sitemaps": [],
        "crawl_delays": {},
        "ai_crawler_status": {},
        "issues": [],
        "error": None,
    }

    fetched = fetch_robots(url, timeout=timeout)
    result["status"] = fetched["fetch"].get("status")
    result["raw"] = fetched["fetch"].get("text") or None
    result["access"] = fetched["access"]

    if fetched["access"] == "unreachable":
        result["error"] = fetched["fetch"].get("error") or f"HTTP {result['status']}"
        result["issues"].append("⚠️ robots.txt unreachable; do not treat crawler access as verified")
        for crawler in AI_CRAWLERS:
            result["ai_crawler_status"][crawler] = "unknown (robots.txt unreachable)"
    elif fetched["access"] == "unavailable":
        result["issues"].append("⚠️ robots.txt unavailable — no readable policy")
        for crawler in AI_CRAWLERS:
            result["ai_crawler_status"][crawler] = (
                "allowed (no robots.txt)" if result["status"] == 404 else
                "allowed (no readable policy)"
            )
    else:
        _parse_robots(result["raw"] or "", result)

    return result


def _parse_robots(content: str, result: dict):
    """Parse robots.txt content into structured data."""
    parsed = parse_robots_txt(content)
    # Preserve the first observed spelling for report display, while merging
    # every case-insensitively matching group for its actual policy.
    display_names = {}
    for group in parsed["groups"]:
        for name in group.get("agent_names", group["agents"]):
            display_names.setdefault(name.lower(), name)
    result["user_agents"] = {}
    for token, name in display_names.items():
        rules, _ = robots_rules_for_agent(parsed, token)
        result["user_agents"][name] = {
            "allow": [pattern for directive, pattern in rules if directive == "allow" and pattern],
            "disallow": [pattern for directive, pattern in rules if directive == "disallow" and pattern],
        }
    result["sitemaps"] = parsed["sitemaps"]
    result["crawl_delays"] = {display_names.get(token, token): delay for token, delay in parsed["crawl_delays"].items()}

    for crawler in AI_CRAWLERS:
        rules, source = robots_rules_for_agent(parsed, crawler)
        # Use root rather than robots.txt, which RFC 9309 implicitly allows.
        root_url = urljoin(result.get("url", "https://example.com/"), "/")
        allowed_root, _ = robots_allowed(parsed, root_url, crawler)
        disallows = [pattern for directive, pattern in rules if directive == "disallow" and pattern]
        allows = [pattern for directive, pattern in rules if directive == "allow" and pattern]
        if not allowed_root and "/" in disallows and not allows:
            status = "fully blocked" if source == "explicit" else "blocked by wildcard (*)"
        elif disallows:
            status = f"disallow rules configured ({len(disallows)} patterns; root {'allowed' if allowed_root else 'blocked'})"
            if source == "wildcard":
                status += " (inherits * rules)"
        elif source == "explicit":
            status = "explicitly allowed" if allows else "declared but no rules"
        elif source == "wildcard":
            status = "not managed (inherits * rules)"
        else:
            status = "not managed (allowed by default)"
        result["ai_crawler_status"][crawler] = status

    # Generate issues
    unmanaged = [c for c, s in result["ai_crawler_status"].items()
                 if "not managed" in s or "allowed by default" in s]
    if unmanaged:
        result["issues"].append(
            f"⚠️ {len(unmanaged)} AI crawlers not explicitly managed: {', '.join(unmanaged[:5])}"
        )

    if not result["sitemaps"]:
        result["issues"].append("⚠️ No Sitemap directive found in robots.txt")


def main():
    parser = argparse.ArgumentParser(description="Analyze robots.txt for SEO and AI crawlers")
    parser.add_argument("url", help="Website URL or domain")
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")

    args = parser.parse_args()
    result = fetch_robots_txt(args.url)

    if args.json:
        # Exclude raw content from JSON for brevity
        output = {k: v for k, v in result.items() if k != "raw"}
        print(json.dumps(output, indent=2))
        return

    if result["error"]:
        print(f"Error: {result['error']}")
        sys.exit(1)

    print(f"robots.txt Analysis — {result['url']}")
    print("=" * 50)
    print(f"Status: {result['status']}")

    if result["sitemaps"]:
        print(f"\nSitemaps ({len(result['sitemaps'])}):")
        for sm in result["sitemaps"]:
            print(f"  • {sm}")

    print(f"\nUser-Agents ({len(result['user_agents'])}):")
    for agent, rules in result["user_agents"].items():
        allow_count = len(rules["allow"])
        disallow_count = len(rules["disallow"])
        print(f"  {agent}: {disallow_count} disallow, {allow_count} allow")

    if result["crawl_delays"]:
        print(f"\nCrawl Delays:")
        for agent, delay in result["crawl_delays"].items():
            print(f"  {agent}: {delay}s")

    print(f"\nAI Crawler Management:")
    for crawler, status in result["ai_crawler_status"].items():
        icon = "✅" if "blocked" in status else "⚠️" if "not managed" in status else "ℹ️"
        print(f"  {icon} {crawler}: {status}")

    if result["issues"]:
        print(f"\nIssues ({len(result['issues'])}):")
        for issue in result["issues"]:
            print(f"  {issue}")


if __name__ == "__main__":
    main()
