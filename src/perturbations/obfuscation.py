"""Pure Obfuscation v1 operators; no context, label or eligibility decisions.

Inputs are lexical token cores. Sentence punctuation is retained by replacing
only the detector's half-open token span. Variants are deterministic, grouped
by token, and never combine subtypes or multiple substitutions/masks.
"""
from __future__ import annotations

from collections.abc import Mapping
import string
import unicodedata

from .keyboard import alphabetic_graphemes


SEPARATORS = (".", "-", "_")
MASK_SYMBOL = "*"


def validate_symbol_mappings(mappings: Mapping) -> dict[str, tuple[str, ...]]:
    """Validate base-letter -> single digit/symbol replacements, without IO.

    Letters, whitespace, ASCII-art strings and reserved SEP/MASK symbols are
    not LEET replacements. Which valid pairs are approved comes from YAML.
    """
    if not isinstance(mappings, Mapping) or not mappings:
        raise ValueError("Expected non-empty base-letter symbol_mappings")
    result = {}
    for base, replacements in mappings.items():
        if not isinstance(base, str) or len(base) != 1 or base not in string.ascii_lowercase:
            raise ValueError("LEET mapping keys must be single lowercase base Latin letters")
        if not isinstance(replacements, (list, tuple)) or not replacements:
            raise ValueError("LEET replacements must be non-empty lists")
        for replacement in replacements:
            if (not isinstance(replacement, str) or len(replacement) != 1
                    or not (replacement.isdigit() or unicodedata.category(replacement)[0] in "PS")
                    or replacement in (*SEPARATORS, MASK_SYMBOL)):
                raise ValueError("LEET requires one digit/non-alphabetic symbol, excluding SEP/MASK")
        if len(set(replacements)) != len(replacements):
            raise ValueError("Duplicate LEET replacement")
        result[base] = tuple(replacements)
    return result


def separator_variants(token: str) -> list[str]:
    """Insert the same approved separator at every internal grapheme boundary."""
    graphemes = alphabetic_graphemes(token)
    if len(graphemes) < 2:
        return []
    return [separator.join(graphemes) for separator in SEPARATORS]


def leet_variants(token: str, mappings: Mapping) -> list[str]:
    """Replace one whole grapheme per variant; base normalization is lookup only."""
    mappings = validate_symbol_mappings(mappings)
    graphemes = alphabetic_graphemes(token)
    variants = []
    for position, grapheme in enumerate(graphemes):
        base = unicodedata.normalize("NFD", grapheme)[0].casefold()
        for replacement in mappings.get(base, ()):
            variants.append("".join(graphemes[:position]) + replacement
                            + "".join(graphemes[position + 1:]))
    return variants


def mask_variants(token: str) -> list[str]:
    """Enumerate all exactly-one-grapheme masks, including edge positions.

    This imposes no recognizability/min-length heuristic and makes no human
    eligibility claim. A one-grapheme token has one technical variant '*'.
    """
    graphemes = alphabetic_graphemes(token)
    return ["".join(graphemes[:position]) + MASK_SYMBOL
            + "".join(graphemes[position + 1:])
            for position in range(len(graphemes))]



def mask_variants_refined(token: str) -> list[str]:
    """M9E-refined MASK operator for future generation.

    Preserve the initial grapheme, mask exactly one non-initial
    grapheme, and leave at least two visible graphemes.
    """
    graphemes = alphabetic_graphemes(token)

    if len(graphemes) < 3:
        return []

    return [
        "".join(graphemes[:position])
        + MASK_SYMBOL
        + "".join(graphemes[position + 1:])
        for position in range(1, len(graphemes))
    ]