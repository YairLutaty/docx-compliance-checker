"""Deterministic checks on what the model claims. No LLM is involved here."""
import re
import unicodedata

_EQUIVALENTS = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "‐": "-", "‑": "-", "–": "-", "—": "-", "−": "-",
})


def normalize(text: str) -> str:
    """Ignore differences in case, whitespace, and typographic quotes or dashes."""
    text = unicodedata.normalize("NFKC", text).translate(_EQUIVALENTS)
    return " ".join(text.split()).casefold()


def quote_in_text(quote: str, text: str) -> bool:
    """True if the quote occurs in the text as whole words, so "5 km" does not match "15 km"."""
    needle, haystack = normalize(quote), normalize(text)
    if not needle:
        return False
    start = r"(?<!\w)" if needle[0].isalnum() else ""
    end = r"(?!\w)" if needle[-1].isalnum() else ""
    return re.search(start + re.escape(needle) + end, haystack) is not None
