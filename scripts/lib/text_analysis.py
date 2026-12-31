"""Small, deterministic language-aware text helpers for SEO evidence collectors.

Token counts are not linguistic segmentation for scripts without word boundaries.
Flesch and the bundled syllable/rewrite heuristics are English-only.
"""
import re
import unicodedata

_ENGLISH_HINTS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "has", "have", "he", "how", "in", "is", "it", "of", "on", "or",
    "our", "that", "the", "their", "these", "they", "this", "to",
    "was", "we", "what", "when", "which", "will", "with", "you", "your",
}
_JOINERS = {"'", "’", "-", "‐", "‑"}
_UNSEGMENTED = ("CJK", "HIRAGANA", "KATAKANA", "THAI", "LAO", "KHMER", "MYANMAR")


def unicode_words(text: str) -> list[str]:
    """Count Unicode letter sequences, retaining combining marks and joiners."""
    words = []
    current = []
    text = unicodedata.normalize("NFC", text or "")
    for i, char in enumerate(text):
        category = unicodedata.category(char)
        if category.startswith("L") or (current and category.startswith("M")):
            current.append(char)
        elif current and char in _JOINERS and i + 1 < len(text) and unicodedata.category(text[i+1]).startswith("L"):
            current.append(char)
        else:
            if current:
                words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


def segmented_word_count_reliable(text: str) -> bool:
    """Don't use token counts for thin-content thresholds on unsegmented scripts."""
    return not any(any(script in unicodedata.name(char, "") for script in _UNSEGMENTED)
                   for char in text or "" if unicodedata.category(char).startswith("L"))


def sentence_tokens(text: str) -> list[str]:
    """Best-effort multilingual sentence boundaries; omit punctuation-only items."""
    return [chunk.strip() for chunk in re.split(r"(?<=[.!?…])\s+|(?<=[。！？؟।॥])\s*", (text or "").strip())
            if unicode_words(chunk)]


def english_metrics_available(words: list[str], language: str | None = None) -> bool:
    """Use declared English or cautiously infer it from unlabelled Latin text."""
    if not words:
        return False
    letters = [char for word in words for char in word if unicodedata.category(char).startswith("L")]
    if not letters or any("LATIN" not in unicodedata.name(char, "") for char in letters):
        return False
    language = (language or "").strip().lower().split("-", 1)[0].split("_", 1)[0]
    if language and language != "und":
        return language == "en"
    tokens = [word.casefold() for word in words]
    hits = [word for word in tokens if word in _ENGLISH_HINTS]
    return len(set(hits)) >= 2 and len(hits) / len(tokens) >= 0.1


def html_language(soup) -> str | None:
    """Read the document language when declared by the source."""
    document = soup.find("html")
    if document:
        value = document.get("lang") or document.get("xml:lang")
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    return None
