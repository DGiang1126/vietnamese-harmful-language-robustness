"""Pure final-grapheme +3 operator under docs/rules/elongation.md v1.

No config, sentence, label or eligibility decisions belong in this module.
"""
from __future__ import annotations

import unicodedata

from .keyboard import VIETNAMESE_LETTERS, alphabetic_graphemes


def elongate_final_grapheme(token: str) -> str | None:
    """Keep the NFC lexical core and append exactly three final copies.

    Vietnamese final vowels append the base Latin letter, with its case;
    consonants retain the complete grapheme. Outer punctuation stays in place.
    Non-lexical cores return None. Already-elongated input exclusion belongs
    to candidate detection, not this context-free transformation function.
    """
    token = unicodedata.normalize("NFC", token)
    start, end = 0, len(token)
    while start < end and unicodedata.category(token[start]).startswith("P"):
        start += 1
    while end > start and unicodedata.category(token[end - 1]).startswith("P"):
        end -= 1
    core = token[start:end]
    graphemes = alphabetic_graphemes(core)
    if not graphemes:
        return None
    final = graphemes[-1]
    base = unicodedata.normalize("NFD", final)[0]
    copy = (base if final[0] in VIETNAMESE_LETTERS
            and base.casefold() in "aeiouy" else final)
    return token[:end] + copy * 3 + token[end:]
