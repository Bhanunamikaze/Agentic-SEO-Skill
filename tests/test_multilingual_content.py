import article_seo
import readability
from bs4 import BeautifulSoup


def test_elementor_heading_outside_article_body_and_short_paragraphs():
    html = """<html lang="he"><head><title>כתבה</title></head><body>
      <header><h1>טיפולי שיניים</h1></header>
      <nav><h1>ניווט</h1></nav><main><article><div class="entry-content">
      <p>טיפולי שיניים במרפאה מתקדמת.</p><p>אנחנו כאן כדי לעזור.</p>
      </div></article></main><footer><h1>כותרת תחתונה</h1></footer></body></html>"""
    result = article_seo.extract_content(BeautifulSoup(html, "html.parser"), "wordpress")
    assert result["h1"] == ["טיפולי שיניים"]
    assert result["h1_scope"] == "page_fallback"
    assert result["language"] == "he"
    assert len(result["paragraphs"]) == 2
    features = article_seo.compute_readability(" ".join(result["paragraphs"]), result["language"])
    assert features["word_count"] == 8
    assert features["flesch_reading_ease"] is None
    assert features["fkgl"] is None
    assert not any("No H1" in i["finding"] for i in article_seo.detect_seo_issues(result, [], features))


def test_hebrew_combining_marks_and_multilingual_counts():
    text = "שָׁלוֹם עוֹלָם. אנחנו כאן היום."
    counts = readability.analyze_readability(text, "he")
    assert counts["word_count"] == 5
    assert counts["sentence_count"] == 2
    assert counts["flesch_reading_ease"] is None
    assert counts["flesch_kincaid_grade"] is None
    assert counts["complex_word_pct"] is None and not counts["sentence_rewrites"]
    assert article_seo.compute_readability(text)["word_count"] == 5


def test_non_english_latin_language_and_english_score():
    spanish = "Esta oración contiene las palabras necesarias para comprender el mensaje."
    assert readability.analyze_readability(spanish, "es")["flesch_reading_ease"] is None
    english = "This is an example of the guide. It is written for the reader."
    assert isinstance(readability.analyze_readability(english)["flesch_reading_ease"], float)
    assert isinstance(article_seo.compute_readability(english, "en-US")["fkgl"], float)


def test_approximate_cjk_count_never_claims_thin_content():
    text = "这是一个中文句子。这里还有另一个句子。"
    features = article_seo.compute_readability(text, "zh-CN")
    assert features["word_count"] > 0 and features["word_count_reliable"] is False
    issues = article_seo.detect_seo_issues({"title": "Example", "h1": ["Example"]}, [], features)
    assert not any("thin" in i["finding"].lower() for i in issues)
    assert features["fkgl"] is None


def test_empty_or_punctuation_only_counts_do_not_invent_words():
    for text in ["", " ...  ?"]:
        assert readability.analyze_readability(text)["word_count"] == 0
        assert article_seo.compute_readability(text)["word_count"] == 0
        assert article_seo.compute_readability(text)["fkgl"] is None


def test_unicode_keyword_extraction():
    assert any("שיניים" in candidate.split() for candidate in article_seo.extract_keywords_frequency("טיפולי שיניים במרפאה " * 5))
