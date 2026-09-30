"""Pure Spacing v1 operators; target/span approval belongs to the detector.

Inputs are lexical cores/spans, with sentence punctuation outside their bounds.
These functions never read configs or decide meaning, labels or eligibility.
"""
from __future__ import annotations

import unicodedata

from .keyboard import alphabetic_graphemes


def split_token_variants(token: str) -> list[str]:
    """Enumerate one ASCII space at each internal alphabetic grapheme boundary.

    Each alternative preserves the NFC token and case. Alternatives belong to
    one physical position; this never inserts multiple spaces in one variant.
    Non-alphabetic cores and tokens without an internal boundary return [].
    """
    graphemes = alphabetic_graphemes(token)
    return ["".join(graphemes[:i]) + " " + "".join(graphemes[i:])
            for i in range(1, len(graphemes))]


def merge_span(span: str) -> str | None:
    """Remove internal whitespace only, retaining all NFC non-space characters.

    A caller supplies the exact span to replace, excluding outer whitespace.
    No target list or semantic guard is imposed here. No internal whitespace
    (or an empty/outer-whitespace input) yields no transformation.
    """
    span = unicodedata.normalize("NFC", span)
    if not span or span != span.strip() or not any(c.isspace() for c in span):
        return None
    return "".join(c for c in span if not c.isspace())
