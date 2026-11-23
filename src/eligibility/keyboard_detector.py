"""Stage A Keyboard candidates under docs/rules/keyboard_error.md v1.

One physical token can emit two subtype records sharing one position ID.
No meaning, naturalness or label-preservation decision is made here.
"""
from __future__ import annotations

import pandas as pd

from .candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, make_candidate_record,
    normalize_nfc, overlaps_excluded_span, token_spans, validate_sources,
)
from src.perturbations.keyboard import (
    duplicate_final_grapheme, has_final_repetition,
    has_ambiguous_final_base_repetition,
    is_encodable_vietnamese_token, vietnamese_to_telex_raw,
)


RULE_VERSION = "rules/keyboard_error/v1"
RULE_IDS = {
    "KEY_DUP": "KEY_DUP_FINAL_ONCE",
    "KEY_IME": "KEY_IME_TELEX_CANONICAL_RAW",
}


def detect_keyboard_candidates(
    df: pd.DataFrame, *, text_col: str = "canonical_draft",
    source_id_col: str = "source_id", label_col: str = "label",
) -> pd.DataFrame:
    """Emit common 16-column schema with offsets in the output NFC text."""
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    rows = []
    for source_id, text, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(text) or not text.strip():
            continue
        text = normalize_nfc(text)
        excluded = excluded_special_token_spans(text)
        for start, end in token_spans(text):
            if overlaps_excluded_span(start, end, excluded):
                continue
            token = text[start:end]
            variants = {}
            duplicate = duplicate_final_grapheme(token)
            if duplicate is not None and not has_final_repetition(token):
                variants["KEY_DUP"] = duplicate
            if is_encodable_vietnamese_token(token):
                raw = vietnamese_to_telex_raw(token)
                if raw and raw != token:
                    variants["KEY_IME"] = raw
            for subtype, variant in variants.items():
                review_note = ""
                if subtype == "KEY_DUP" and has_ambiguous_final_base_repetition(token):
                    review_note = (
                        "FINAL_BASE_REPEAT_AMBIGUOUS: distinct final graphemes share a base; "
                        "human review must confirm canonical input before official generation."
                    )
                rows.append(make_candidate_record(
                    source_id=source_id, canonical_text=text, label=label,
                    phenomenon="keyboard_error", subtype=subtype,
                    start_char=start, end_char=end, variants=[variant],
                    rule_id=RULE_IDS[subtype], reason_code=f"AUTOMATIC_{subtype}_TRANSFORM",
                    config_version=RULE_VERSION,
                    review_note=review_note,
                ))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
