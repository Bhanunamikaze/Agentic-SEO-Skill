import pytest
import ai_crawler_policy_matrix as matrix
import crawl_audit
import indexability_matrix
import robots_checker
import seo_common
import robots_path_tester

RULES = """User-agent: *
Allow: /
User-agent: CCBot
User-agent: BYTESPIDER
Disallow: /
User-agent: ccBot
Allow: /public/
Disallow: /public/hidden
User-agent: GPTBot
Disallow:
User-agent: Googlebot
Disallow: /*?preview=1$
"""


def test_specific_groups_override_wildcard_and_merge_case_insensitively():
    parsed = seo_common.parse_robots_txt(RULES)
    assert seo_common.robots_allowed(parsed, "https://example.com/", "ccbot") == (False, "disallow: /")
    assert seo_common.robots_allowed(parsed, "https://example.com/", "Bytespider") == (False, "disallow: /")
    assert seo_common.robots_allowed(parsed, "https://example.com/public/", "CCBot") == (True, "allow: /public/")
    assert seo_common.robots_allowed(parsed, "https://example.com/public/hidden", "CCBot")[0] is False
    assert seo_common.robots_allowed(parsed, "https://example.com/", "OtherBot") == (True, "allow: /")
    assert seo_common.robots_allowed(parsed, "https://example.com/", "CCBot-Extra") == (True, "allow: /")
    assert seo_common.robots_allowed(parsed, "https://example.com/robots.txt", "CCBot")[0] is True


def test_explicit_group_does_not_inherit_wildcard_and_allow_wins_equivalent_path():
    parsed = seo_common.parse_robots_txt("User-agent:*\nDisallow:/\nUser-agent: GPTBot\nDisallow:\n")
    assert seo_common.robots_allowed(parsed, "https://example.com/", "GPTBot") == (True, "no matching rule")
    parsed = seo_common.parse_robots_txt("User-agent: GPTBot\nDisallow:/\nAllow:/\n")
    assert seo_common.robots_allowed(parsed, "https://example.com/", "GPTBot") == (True, "allow: /")


def test_query_paths_and_case_sensitive_rules():
    parsed = seo_common.parse_robots_txt(RULES)
    assert seo_common.robots_allowed(parsed, "https://example.com/blog?preview=1#header", "Googlebot")[0] is False
    assert seo_common.robots_allowed(parsed, "https://example.com/blog?preview=1&public=1", "Googlebot")[0] is True
    assert seo_common.robots_allowed(parsed, "https://example.com/blog?PREVIEW=1", "Googlebot")[0] is True


def test_same_explicit_policy_for_matrix_and_summary(monkeypatch):
    def fetch(url, **kwargs):
        if url.endswith("/robots.txt"):
            return {"status": 200, "text": RULES, "error": None}
        return {"status": 404, "text": "", "error": None}
    monkeypatch.setattr(seo_common, "fetch_url", fetch)
    monkeypatch.setattr(matrix, "fetch_url", fetch)
    rows = {row["crawler"]: row for row in matrix.matrix("https://example.com")["rows"]}
    assert rows["CCBot"]["paths"]["/"] == {"allowed": False, "rule": "disallow: /"}
    assert rows["Bytespider"]["paths"]["/"]["allowed"] is False
    summary = robots_checker.fetch_robots_txt("https://example.com")
    assert summary["user_agents"]["CCBot"]["allow"] == ["/public/"]
    assert summary["ai_crawler_status"]["Bytespider"] == "fully blocked"
    assert "root blocked" in summary["ai_crawler_status"]["CCBot"]


@pytest.mark.parametrize("status,error,access,allowed", [
    (404, None, "unavailable", True), (403, None, "unavailable", True),
    (429, None, "unreachable", False), (503, None, "unreachable", False),
    (None, "DNS error", "unreachable", False),
])
def test_robots_fetch_failure_is_not_misreported_as_verified_allow(monkeypatch, status, error, access, allowed):
    fake = lambda url, **kwargs: {"status": status, "text": "", "error": error}
    monkeypatch.setattr(seo_common, "fetch_url", fake)
    result = seo_common.fetch_robots("https://example.com")
    assert result["access"] == access
    assert seo_common.robots_allowed(result["parsed"], "https://example.com/", "CCBot")[0] is allowed
    row = robots_path_tester.test_paths("https://example.com", ["/"], ["CCBot"])["rows"][0]
    assert row["decisions"]["CCBot"]["allowed"] is allowed
    summary = robots_checker.fetch_robots_txt("https://example.com")
    assert summary["access"] == access
    assert ("unknown" in summary["ai_crawler_status"]["CCBot"]) is (not allowed)


def test_crawler_does_not_fetch_pages_or_sitemaps_on_unreachable_policy(monkeypatch):
    monkeypatch.setattr(seo_common, "fetch_url", lambda url, **kwargs: {"status": 503, "text": "", "error": None})
    def forbidden(*args, **kwargs):
        pytest.fail("unreachable robots policy must stop crawler requests")
    monkeypatch.setattr(crawl_audit, "sitemap_seeds", forbidden)
    monkeypatch.setattr(crawl_audit, "fetch_url", forbidden)
    result = crawl_audit.crawl("https://example.com")
    assert result["robots_access"] == "unreachable"
    assert result["pages"]["https://example.com/"]["robots_allowed"] is False
    assert "crawl skipped" in result["issues"][0]["message"]


def test_local_relative_html_prefers_existing_file(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "report.html").write_text("<h1>Local report</h1>", encoding="utf-8")
    def forbidden(*args, **kwargs):
        pytest.fail("existing local file unexpectedly fetched from network")
    monkeypatch.setattr(seo_common, "fetch_url", forbidden)
    html, url, meta = seo_common.load_html("report.html")
    assert html == "<h1>Local report</h1>" and url == "" and meta["status"] is None
    with pytest.raises(FileNotFoundError):
        seo_common.load_html("missing.html")


def test_bare_hostname_and_explicit_url_remain_supported(monkeypatch):
    calls = []
    def fake(source, **kwargs):
        calls.append(source)
        return {"status": 200, "text": "remote fixture", "url": seo_common.normalize_url(source), "error": None}
    monkeypatch.setattr(seo_common, "fetch_url", fake)
    assert seo_common.load_html("example.com")[0] == "remote fixture"
    assert seo_common.load_html("https://example.com/report.html")[0] == "remote fixture"
    assert calls == ["example.com", "https://example.com/report.html"]


def test_percent_encoding_and_wildcard_anchor():
    parsed = seo_common.parse_robots_txt("User-agent:*\nDisallow:/caf%C3%A9\nDisallow:/~secret\nDisallow: /*.pdf$\n")
    assert seo_common.robots_allowed(parsed, "https://example.com/café", "*")[0] is False
    assert seo_common.robots_allowed(parsed, "https://example.com/%7esecret", "*")[0] is False
    assert seo_common.robots_allowed(parsed, "https://example.com/ab/file.pdf", "*")[0] is False
    assert seo_common.robots_allowed(parsed, "https://example.com/ab/file.pdf?view=1", "*")[0] is True
