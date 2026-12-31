import json
from pathlib import Path

import generate_report


FIXTURES = Path(__file__).parent / "fixtures"


def load_report_data():
    return json.loads((FIXTURES / "report_data.json").read_text(encoding="utf-8"))


def test_scoring_config_loads_weights_from_resource_file():
    config = generate_report.load_scoring_config()
    weights = generate_report.get_scoring_weights(config)

    assert weights["pagespeed"] == 13
    assert sum(weights.values()) == 100


def test_calculate_overall_score_uses_config_weights():
    data = load_report_data()
    scores = generate_report.calculate_overall_score(data)

    assert scores["weights"]["broken_links"] == 10
    assert scores["categories"]["security"] == 75
    assert scores["categories"]["pagespeed"] == 57
    assert 0 <= scores["overall"] <= 100


def test_markdown_report_contains_score_card_and_findings():
    data = load_report_data()
    scores = generate_report.calculate_overall_score(data)

    markdown = generate_report.render_markdown_report(data, scores)

    assert "# Full Audit Report" in markdown
    assert "| Performance and Core Web Vitals | 13 | 57 |" in markdown
    assert "Content-Security-Policy is missing" in markdown
    assert "Score confidence: `High`" in markdown


def test_action_plan_prioritizes_findings_and_pagespeed_opportunities():
    data = load_report_data()
    scores = generate_report.calculate_overall_score(data)

    action_plan = generate_report.render_action_plan(data, scores)

    assert "# Action Plan" in action_plan
    assert "Content-Security-Policy is missing" in action_plan
    assert "Eliminate render-blocking resources" in action_plan


def test_write_text_output_creates_parent_directories(tmp_path):
    output = tmp_path / "nested" / "FULL-AUDIT-REPORT.md"

    written = generate_report.write_text_output(str(output), "# Report\n")

    assert Path(written).is_file()
    assert output.read_text(encoding="utf-8") == "# Report\n"


def test_website_markup_stays_literal_in_report():
    from copy import deepcopy
    from bs4 import BeautifulSoup
    from parse_html import parse_html

    data = load_report_data()
    # Real parser path: decoded HTML entities in title/meta/heading are evidence,
    # not elements to be inserted into the generated dashboard.
    marker = '<report-marker data-proof="yes">'
    evidence = parse_html('''<!doctype html><html><head>
        <title>&lt;report-marker data-proof=&quot;yes&quot;&gt;</title>
        <meta name="description" content="&lt;report-marker data-proof=&quot;yes&quot;&gt;">
        </head><body><h1>&lt;report-marker data-proof=&quot;yes&quot;&gt;</h1></body></html>''')
    data["sections"]["onpage"].update(evidence)
    data["sections"]["onpage"]["canonical"] = marker
    sections = data["sections"]
    sections["social"].update(og_tags={"og:title": marker}, twitter_tags={"twitter:description": marker})
    sections["security"]["headers_present"]["X-Example"] = marker
    sections["robots"]["ai_crawler_status"][marker] = marker
    sections["broken_links"]["broken"] = [{"url": marker, "anchor_text": marker, "error": marker}]
    sections["internal_links"].update(orphan_candidates=[{"url": marker, "incoming_links": 0}],
                                      anchor_texts={"<report-marker>": 1})
    sections["redirects"]["chain"] = [{"step": 1, "status": 301, "url": marker, "redirect_type": marker}]
    sections["llms_txt"]["quality"] = {"suggestions": [marker]}
    sections["article"] = {"target_keyword": marker, "lsi_keywords": [marker], "recommendations": [marker],
                           "issues": [{"severity": "warning", "finding": marker, "fix": marker}]}
    sections["readability"]["sentence_rewrites"] = [{"current": marker, "suggested": marker}]
    data["environment_fixes"][0]["reason"] = marker
    data["domain"] = marker
    before = deepcopy(data)
    report = generate_report.generate_html(data, generate_report.calculate_overall_score(data))
    soup = BeautifulSoup(report, "html.parser")
    assert not soup.find_all("report-marker")
    assert not soup.find_all(attrs={"data-proof": "yes"})
    assert marker in soup.get_text()
    assert soup.select_one('#body-social .badge.pass').get_text() == "✅"
    assert data == before  # Rendering may not mutate the source evidence.


def test_html_dashboard_uses_only_static_hash_authorized_script_and_no_network_resources():
    from bs4 import BeautifulSoup
    import hashlib
    import base64

    data = load_report_data()
    report = generate_report.generate_html(data, generate_report.calculate_overall_score(data))
    soup = BeautifulSoup(report, "html.parser")
    scripts = soup.find_all("script")
    assert len(scripts) == 1
    assert scripts[0].string == generate_report.REPORT_SCRIPT
    script_hash = base64.b64encode(hashlib.sha256(scripts[0].string.encode()).digest()).decode()
    csp = soup.find("meta", attrs={"http-equiv": "Content-Security-Policy"})["content"]
    assert f"script-src 'sha256-{script_hash}'" in csp
    assert "default-src 'none'" in csp
    assert "connect-src 'none'" in csp
    assert "form-action 'none'" in csp
    for element in soup.find_all():
        assert not any(attr.startswith("on") for attr in element.attrs)
        assert "src" not in element.attrs
        assert "href" not in element.attrs
    assert soup.select_one('[data-toggle-section="issues"]')
    assert soup.select_one('[data-scroll-section="security"]')
    assert soup.select_one('[data-toggle-theme]')


def test_markdown_evidence_cannot_create_raw_html_or_image_links():
    data = load_report_data()
    marker = '<report-marker> ![marker](https://example.invalid/marker)'
    data["sections"]["security"]["issues"][0].update(finding=marker, fix=marker, evidence=marker)
    scores = generate_report.calculate_overall_score(data)
    for output in [generate_report.render_markdown_report(data, scores), generate_report.render_action_plan(data, scores)]:
        assert "<report-marker>" not in output
        assert "&lt;report-marker&gt;" in output
        assert "![marker](" not in output


def test_missing_flesch_metrics_not_weighted_or_reported_as_failure():
    data = load_report_data()
    data["sections"]["readability"].update(flesch_reading_ease=None, flesch_kincaid_grade=None, avg_sentence_length=999)
    scores = generate_report.calculate_overall_score(data)
    assert "readability" in scores["unavailable_categories"]
    included = {k: w for k, w in scores["weights"].items() if k not in scores["unavailable_categories"]}
    assert scores["overall"] == round(sum(scores["categories"][k] * w for k, w in included.items()) / sum(included.values()))
    assert "Content readability is difficult" not in [fix["title"] for fix in generate_report.build_environment_fixes(data)]
    assert "| Readability | 8 | N/A |" in generate_report.render_markdown_report(data, scores)
    assert 'Readability <span class="badge info">N/A</span>' in generate_report.generate_html(data, scores)


def test_robots_fetch_failure_is_not_graded_as_verified_policy():
    data = load_report_data()
    data["sections"]["robots"].update(access="unreachable", status=503, error="Temporary failure",
                                     ai_crawler_status={"CCBot": "unknown (robots.txt unreachable)"})
    scores = generate_report.calculate_overall_score(data)
    assert "robots" in scores["unavailable_categories"]
    assert "| Robots and Crawlers | 8 | N/A |" in generate_report.render_markdown_report(data, scores)
    assert "Crawler policy is unknown, not verified allowed" in generate_report.generate_html(data, scores)


def test_robots_unavailable_is_distinct_from_unreachable():
    data = load_report_data()
    data["sections"]["robots"].update(access="unavailable", status=404)
    scores = generate_report.calculate_overall_score(data)
    assert "robots" not in scores["unavailable_categories"]
    assert "no explicit crawler policy was verified" in generate_report.generate_html(data, scores)
