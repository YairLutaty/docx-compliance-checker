"""Deterministic checks on what the model returns. No LLM is involved here."""
import json
import re
import unicodedata

_EQUIVALENTS = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "‐": "-", "‑": "-", "–": "-", "—": "-", "−": "-",
})

# One complete numeric value: optional sign, digits (possibly grouped by spaces), then any parts
# joined by separators, such as 1.5, 1,500, 10-20, 1/2, 12:30 or 2e-3.
_NUMBER = re.compile(r"""
    (?: (?<!\w)[+\-±]+ )?
    (?: (?<!\w)\. )?
    (?: \d{1,3}(?:[ ]\d{3})+(?!\d) | \d+ )
    (?: [.,':/^\-]+\d+ | [eE][+\-]?\d+ )*
""", re.VERBOSE)

# A sign separated from its number by a space, such as "− 5" or "± 5". Spaced en and em dashes are
# not included, because they are normally punctuation. Matched before dashes are made equivalent.
_SEPARATED_SIGN = re.compile(r"(?<!\w)[+\-±−‐‑]+ \.?\d")

# Text joined to a superscript or subscript, as written by the extractor: m^2, 10^-3, H_{2}O.
_SCRIPT = re.compile(r"(?<![\w^{}])\w*(?:[\^{}][+\-]?\w*)+")


def _tidy(text: str) -> str:
    # NFC, not NFKC: NFKC would turn 10² into 102.
    return " ".join(unicodedata.normalize("NFC", text).split())


def normalize(text: str) -> str:
    """Ignore differences in whitespace and typographic quotes or dashes. Case is kept: 10 MW is not 10 mW."""
    return _tidy(text).translate(_EQUIVALENTS)  # replaces single characters, so positions are unchanged


def quote_in_text(quote: str, text: str) -> bool:
    """True if the quote occurs in the text without splitting a word, a value, or its sign or exponent."""
    needle, haystack = normalize(quote), normalize(text)
    if not needle:
        return False
    indivisible = [match.span() for pattern, source in (
        (_NUMBER, haystack), (_SCRIPT, haystack), (_SEPARATED_SIGN, _tidy(text)))
        for match in pattern.finditer(source)]

    def splits(position: int) -> bool:
        inside_word = 0 < position < len(haystack) and all(
            re.match(r"\w", character) for character in haystack[position - 1:position + 1])
        before_script = position > 0 and haystack[position:position + 1] == "^"
        return inside_word or before_script or any(start < position < end for start, end in indivisible)

    start = haystack.find(needle)
    while start != -1:
        if not splits(start) and not splits(start + len(needle)):
            return True
        start = haystack.find(needle, start + 1)
    return False


def parse_json(text: str):
    """Parse JSON, rejecting repeated keys: the standard parser would silently keep only the last."""
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("repeated key in JSON object")
        return result
    return json.loads(text, object_pairs_hook=unique)
