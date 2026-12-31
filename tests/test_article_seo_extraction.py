import importlib.util
import pathlib
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

spec = importlib.util.spec_from_file_location("article_seo", SCRIPTS / "article_seo.py")
article_seo = importlib.util.module_from_spec(spec)
sys.modules["article_seo"] = article_seo
spec.loader.exec_module(article_seo)

from bs4 import BeautifulSoup  # noqa: E402


# No class~=author, no span[itemprop=author], no a[rel=author]. Author and date are
# carried only by meta tags, <time> and JSON-LD — the shape a Next.js/Astro site emits.
META_ONLY = """<!doctype html>
<html lang="en">
<head>
  <title>Procedural puzzle generation</title>
  <meta name="author" content="Ada Analyst">
  <meta property="article:published_time" content="2026-08-10T00:00:00.000Z">
  <script type="application/ld+json">
  {"@context":"https://schema.org","@type":"BlogPosting",
   "author":{"@type":"Person","name":"Ada Analyst"},
   "datePublished":"2026-08-10T00:00:00.000Z"}
  </script>
</head>
<body><main><h1>Procedural puzzle generation</h1><p>Body copy.</p></main></body>
</html>"""

# Author and date reachable only through JSON-LD, and nested under @graph.
JSONLD_GRAPH_ONLY = """<!doctype html>
<html lang="en">
<head>
  <title>Graph only</title>
  <script type="application/ld+json">
  {"@context":"https://schema.org","@graph":[
    {"@type":"WebSite","name":"Example"},
    {"@type":"BlogPosting","author":{"@type":"Person","name":"Grace Graph"},
     "datePublished":"2026-07-01"}
  ]}
  </script>
</head>
<body><main><h1>Graph only</h1><p>Body copy.</p></main></body>
</html>"""

TIME_ELEMENT_ONLY = """<!doctype html>
<html lang="en">
<head><title>Time only</title></head>
<body><main><h1>Time only</h1><time datetime="2026-06-15">15 June 2026</time></main></body>
</html>"""


def _extract(html):
    soup = BeautifulSoup(html, "html.parser")
    return article_seo.extract_content(soup, article_seo.detect_cms(soup, ""))


def test_author_from_meta_tag():
    assert _extract(META_ONLY)["author"] == "Ada Analyst"


def test_publish_date_from_opengraph_property_attribute():
    # Regression: the selector used {"name": "article:published_time"}, but OpenGraph
    # emits property=, so this returned "" on every standards-compliant page.
    assert _extract(META_ONLY)["publish_date"].startswith("2026-08-10")


def test_author_and_date_from_jsonld_graph():
    result = _extract(JSONLD_GRAPH_ONLY)
    assert result["author"] == "Grace Graph"
    assert result["publish_date"].startswith("2026-07-01")


def test_publish_date_from_time_element():
    assert _extract(TIME_ELEMENT_ONLY)["publish_date"].startswith("2026-06-15")


def test_visible_byline_still_wins_over_jsonld_absence():
    html = """<html><head><title>T</title></head><body><main>
    <p class="byline">By Classic Byline</p><h1>T</h1></main></body></html>"""
    assert _extract(html)["author"] == "By Classic Byline"


def test_empty_metadata_falls_back_to_article_and_multiple_authors():
    html = """<html><head><meta name="author" content=" ">
    <link rel="canonical" href="https://example.com/story">
    <script type="application/ld+json">[
      {"@type":"Person","@id":"#person", "name":"Alex"},
      {"@type":"WebSite","author":"Not the article author","datePublished":"1999-01-01"},
      {"@type":["WebPage","NewsArticle"],"url":"https://example.com/story",
       "author":[{"@id":"#person"},{"name":"Morgan"}],"datePublished":"2026-12-01"}
    ]</script></head><body><main><h1>Story</h1></main></body></html>"""
    result = _extract(html)
    assert result["author"] == "Alex, Morgan"
    assert result["author_source"] == "jsonld"
    assert result["publish_date"] == "2026-12-01"
    assert result["publish_date_source"] == "jsonld"
    assert result["visible_author"] == ""
    assert result["visible_publish_date"] == ""


def test_unrelated_nodes_and_comment_time_do_not_supply_article_metadata():
    html = """<html><head>
    <script type="application/ld+json">{"@graph":[
      {"@type":"WebSite","author":"Not the author","datePublished":"1999-01-01"},
      {"@type":"Comment","author":"Commenter","datePublished":"2026-12-25"},
      {"@type":"Article","url":"https://example.com/another-article",
       "author":"Other Author","datePublished":"2026-12-02"}]}
    </script></head><body><main><h1>Story</h1><section id="comments">
    <p class="byline">Commenter</p><time datetime="2026-12-25">Yesterday</time>
    </section></main></body></html>"""
    soup = BeautifulSoup(html, "html.parser")
    result = article_seo.extract_content(soup, "generic", "https://example.com/story")
    assert result["author"] == result["publish_date"] == ""


def test_visible_byline_preferred_and_metadata_source_recorded():
    html = """<html><head><meta name="author" content="Site Editor">
    <meta property="article:published_time" content="2026-08-10"></head>
    <body><aside><p class="author">Sidebar author</p></aside><main><article>
    <p class="byline">Article Writer</p><h1>Story</h1></article></main></body></html>"""
    result = _extract(html)
    assert result["author"] == result["visible_author"] == "Article Writer"
    assert result["author_source"] == "visible"
    assert result["publish_date_source"] == "meta"
    assert result["visible_publish_date"] == ""


def test_structured_data_array_and_multitype_and_cli(monkeypatch, capsys):
    import json

    html = """<html><head><script type="application/ld+json">[
      {"@context":"https://schema.org","@type":["NewsArticle","WebPage"],
       "author":{"name":"Reporter"},"datePublished":"2026-12-01"},
      {"@context":"https://schema.org","@graph":[{"@type":["WebPage","FAQPage"]}]}
    ]</script></head><body><main><h1>Story</h1></main></body></html>"""
    monkeypatch.setattr(article_seo, "fetch_html", lambda url: html)
    monkeypatch.setattr(sys, "argv", ["article_seo.py", "https://example.com/story", "--json", "--no-autocomplete"])
    article_seo.main()
    result = json.loads(capsys.readouterr().out)
    assert result["author"] == "Reporter"
    assert result["author_source"] == "jsonld"
    assert result["structured_data"][0]["@types"] == ["NewsArticle", "WebPage"]
    faq = result["structured_data"][1]
    assert faq["status"] == "active"
    assert "FAQPage" in faq["@types"] and "may remain" in faq["note"]
    assert faq["has_context"]
    assert not any("FAQPage" in issue["finding"] for issue in result["seo_issues"])
    assert any("no visible article byline" in issue["finding"] for issue in result["seo_issues"])


def test_ambiguous_articles_do_not_claim_metadata():
    html = """<html><head><script type="application/ld+json">[
      {"@type":"BlogPosting","author":"One"},
      {"@type":"BlogPosting","author":"Two"}
      ]</script></head><body><main><h1>Index</h1></main></body></html>"""
    assert _extract(html)["author"] == ""


def test_time_candidate_skips_modified_and_is_not_confirmed_publish_date():
    html = '<main><h1>Story</h1><time datetime="2026-01-02" itemprop="dateModified">Updated</time></main>'
    assert _extract(html)["publish_date"] == ""
    result = _extract(TIME_ELEMENT_ONLY)
    assert result["publish_date_source"] == "time_candidate"


def test_invalid_canonical_falls_back_to_supplied_url_and_ignores_unrelated_article():
    html = """<html><head><link rel="canonical" href="https://[invalid">
    <script type="application/ld+json">[
      {"@type":"Article","headline":"Story","url":"https://example.com/other",
       "author":"Unrelated","datePublished":"2026-01-01"},
      {"@type":"Article","url":"/story","author":"Correct","datePublished":"2026-12-31"}
    ]</script></head><body><main><h1>Story</h1></main></body></html>"""
    soup = BeautifulSoup(html, "html.parser")
    result = article_seo.extract_content(soup, "generic", "https://example.com/story")
    assert result["author"] == "Correct"
    assert result["publish_date"] == "2026-12-31"


def test_malformed_jsonld_urls_do_not_crash_or_claim_unrelated_article():
    import json

    for field, bad in [("url", "https://[invalid"), ("mainEntityOfPage", "http://"),
                       ("@id", "https://example.com:invalid/story"), ("url", "mailto:writer@example.com"),
                       ("url", "https://example.com/other")]:
        node = {"@type": "Article", "headline": "Story", field: bad, "author": "Unrelated"}
        html = ('<link rel="canonical" href="https://[invalid">'
                '<script type="application/ld+json">' + json.dumps(node)
                + '</script><main><h1>Story</h1></main>')
        result = article_seo.extract_content(BeautifulSoup(html, "html.parser"), "generic",
                                             "https://example.com/story")
        assert result["author"] == "", field


def test_malformed_article_identity_does_not_crash_cli(monkeypatch, capsys):
    import json

    html = """<link rel="canonical" href="https://[invalid">
    <script type="application/ld+json">[
      {"@type":"Article","url":"https://[invalid","author":"Unrelated"},
      {"@type":"Article","@id":"https://example.com:broken/story","author":"Unrelated"}
    ]</script><main><h1>Story</h1></main>"""
    monkeypatch.setattr(article_seo, "fetch_html", lambda _: html)
    monkeypatch.setattr(sys, "argv", ["article_seo.py", "https://example.com/story", "--json", "--no-autocomplete"])
    article_seo.main()
    result = json.loads(capsys.readouterr().out)
    assert result["author"] == ""
    assert len(result["structured_data"]) == 2


def test_article_url_normalization_has_no_external_resolution():
    normalize = article_seo._normalize_article_url
    base = "https://example.com/story"
    assert normalize("https://EXAMPLE.com:443/story/#headline") == base
    assert normalize("#article", base) == base
    assert normalize("/story?source=foo", base) == base + "?source=foo"
    for bad in ("http://", "https://[broken", "//", "https://example.com:99999",
                "https://user:secret@example.com", "https://exa mple.com", "javascript:alert(1)"):
        assert normalize(bad, base) == ""
