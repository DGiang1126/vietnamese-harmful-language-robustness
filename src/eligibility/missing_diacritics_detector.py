"""Technical token candidates under docs/rules/missing_diacritics.md v1.

No lexical config or semantic/label-preservation decision is involved. Word
runs follow the existing Unicode word-boundary convention (letters, numbers,
underscore), extended to retain attached combining marks. Punctuation and
whitespace delimit runs. Global special-token exclusion policy v1 applies.
"""
from __future__ import annotations

import pandas as pd

from .candidate_utils import (
    CANDIDATE_COLUMNS,
    make_candidate_record,
    normalize_nfc,
    validate_sources,
    token_spans as _token_spans,
    excluded_special_token_spans,
    overlaps_excluded_span,
)


RULE_VERSION = "rules/missing_diacritics/v1"
RULE_ID = "MD_STRIP_TOKEN"


def _vietnamese_translation() -> dict[int, str]:
    # Only Vietnamese vowel forms/tones, plus barred d. Do not delete arbitrary
    # Unicode combining marks (e.g. emoji selectors or accents in other scripts).
    forms = "aăâeêioôơuưy"
    bases = "aaaeeiooouuy"
    tones = ("", "\u0300", "\u0301", "\u0309", "\u0303", "\u0323")
    replacements = {"đ": "d", "Đ": "D"}
    for form, base in zip(forms, bases):
        for tone in tones:
            char = normalize_nfc(form + tone)
            replacements[char] = base
            replacements[char.upper()] = base.upper()
    return str.maketrans(replacements)


_VIETNAMESE_TRANSLATION = _vietnamese_translation()


def strip_vietnamese_diacritics(token: str) -> str:
    """Fully strip Vietnamese letters; preserve case and all other characters."""
    return normalize_nfc(normalize_nfc(token).translate(_VIETNAMESE_TRANSLATION))


def detect_missing_diacritics_candidates(
    df: pd.DataFrame, *, text_col: str = "canonical_draft",
    source_id_col: str = "source_id", label_col: str = "label",
) -> pd.DataFrame:
    """One changed token occurrence -> one candidate with one stripped variant.

    Offsets refer to the emitted NFC canonical_text, not the original NFD input.
    config_version records the Operational Rule version, not a YAML version.
    Ambiguity and meaning/label preservation must be reviewed in Stage B.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    rows = []
    for source_id, text, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(text) or not text.strip():
            continue
        text = normalize_nfc(text)
        excluded = excluded_special_token_spans(text)
        for start, end in _token_spans(text):
            if overlaps_excluded_span(start, end, excluded):
                continue
            token = text[start:end]
            variant = strip_vietnamese_diacritics(token)
            if variant == token:
                continue
            rows.append(make_candidate_record(
                source_id=source_id, canonical_text=text, label=label,
                phenomenon="missing_diacritics", start_char=start, end_char=end,
                variants=[variant], rule_id=RULE_ID,
                reason_code="VIETNAMESE_DIACRITICS_PRESENT", config_version=RULE_VERSION,
            ))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
