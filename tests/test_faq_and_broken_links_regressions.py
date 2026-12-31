import json
import sys
from types import SimpleNamespace

import broken_links
import parse_html
import rich_results_guard
import validate_schema


FAQ = {
    "@context": "https://schema.org", "@type": "FAQPage",
    "mainEntity": [{"@type": "Question", "name": "When?", "acceptedAnswer": {"@type": "Answer", "text": "Today."}}],
}


def test_faq_eligibility_does_not_create_validation_errors():
    html = '<script type="application/ld+json">' + json.dumps(FAQ) + '</script>'
    assert validate_schema.validate_jsonld(html) == []
    guard = rich_results_guard.guard_rich_results([FAQ])
    assert guard["summary"]["errors"] == guard["summary"]["warnings"] == 0
    assert guard["summary"]["info"] == 1
    assert "2026" in guard["issues"][0]["message"]
    parsed = parse_html.parse_html(html)["schema"][0]
    assert parsed["status"] == "active"
    assert "may remain" in parsed["note"]


def test_multitype_faq_still_valid():
    html = '<script type="application/ld+json">' + json.dumps({**FAQ, "@type": ["WebPage", "FAQPage"]}) + '</script>'
    assert validate_schema.validate_jsonld(html) == []
    parsed = parse_html.parse_html(html)["schema"][0]
    assert parsed["status"] == "active"
    assert "may remain" in parsed["note"]


def test_broken_links_zero_crawlable_links_text_and_json(monkeypatch, capsys):
    html = '<a href="#one">Anchor</a><a href="mailto:hi@example.com">Mail</a>'
    monkeypatch.setattr(broken_links, "safe_get", lambda *a, **k: SimpleNamespace(status_code=200, text=html))
    monkeypatch.setattr(sys, "argv", ["broken_links.py", "https://example.com"])
    broken_links.main()
    output = capsys.readouterr().out
    assert "Total: 0" in output
    assert "No links found" in output
    monkeypatch.setattr(sys, "argv", ["broken_links.py", "https://example.com", "--json"])
    broken_links.main()
    result = json.loads(capsys.readouterr().out)
    assert result["summary"] == {"total": 0, "healthy": 0, "broken": 0, "redirected": 0, "timeout": 0}
    assert result["error"] is None


def test_broken_links_internal_filter_empty(monkeypatch):
    monkeypatch.setattr(broken_links, "safe_get", lambda *a, **k:
                        SimpleNamespace(status_code=200, text='<a href="https://other.example/path">External</a>'))
    result = broken_links.check_broken_links("https://example.com", internal_only=True)
    assert result["summary"]["total"] == 0
    assert result["checked"] == 0
    assert result["issues"]


def test_graph_wrapped_valid_faq_does_not_warn():
    node = {k: v for k, v in FAQ.items() if k != "@context"}
    wrapped = {"@context": "https://schema.org", "@graph": [node]}
    html = '<script type="application/ld+json">' + json.dumps(wrapped) + '</script>'
    assert validate_schema.validate_jsonld(html) == []
