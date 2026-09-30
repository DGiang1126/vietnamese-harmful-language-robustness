"""Shared Stage A records. Offsets are half-open Python string indices in NFC text.

Empty/missing text yields no candidates; invalid IDs/labels fail before detection.
No utility in this module makes a human eligibility decision.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterator

import pandas as pd


CANDIDATE_COLUMNS = [
    "source_id", "canonical_text", "label", "phenomenon", "subtype",
    "position_id", "start_char", "end_char", "canonical_unit",
    "candidate_variants", "num_candidate_variants", "rule_id",
    "eligibility_status", "reason_code", "review_note", "config_version",
]


def normalize_nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


# Global special-token policy v1 (docs/eligibility.md). The repository has no
# preprocessing placeholder registry; only the explicitly specified markers
# <URL>/<USER> are recognized. Do not infer email/entity exclusions.
_SPECIAL_TOKEN_PATTERN = re.compile(
    r"(?:https?://|www\.)[^\s<>]+"
    r"|<\s*(?:URL|USER)\s*>"
    r"|(?<!\w)[@#][\w\u0300-\u036f]+",
    flags=re.IGNORECASE | re.UNICODE,
)


def excluded_special_token_spans(text: str) -> list[tuple[int, int]]:
    """Half-open spans in the supplied text; callers normalize to NFC first.

    URLs run to whitespace/angle brackets; mention/hashtag bodies use Unicode
    word characters and combining marks. Surrounding punctuation stays intact.
    """
    return [match.span() for match in _SPECIAL_TOKEN_PATTERN.finditer(text)]


def overlaps_excluded_span(start: int, end: int, spans) -> bool:
    """Reject even a partial overlap, including multi-token mapping spans."""
    return any(start < excluded_end and excluded_start < end
               for excluded_start, excluded_end in spans)


def token_spans(text: str) -> Iterator[tuple[int, int]]:
    """Whole Unicode word runs, retaining attached combining marks.

    Digits/underscores remain part of a run so detectors never mistake a
    fragment of a non-alphabetic token for a standalone lexical token.
    """
    start = None
    for offset, char in enumerate(text):
        word_char = char.isalnum() or char == "_"
        attached_mark = start is not None and unicodedata.category(char).startswith("M")
        if word_char or attached_mark:
            if start is None:
                start = offset
        elif start is not None:
            yield start, offset
            start = None
    if start is not None:
        yield start, len(text)


def validate_sources(df, *, text_col, source_id_col, label_col):
    required = {text_col, source_id_col, label_col}
    if not df.columns.is_unique or required.difference(df.columns):
        raise ValueError("Input requires unique columns including " + str(sorted(required)))
    ids = df[source_id_col]
    if any(not isinstance(v, str) or not v.strip() for v in ids):
        raise ValueError("source_id must be a non-empty string")
    if ids.duplicated().any():
        raise ValueError("Duplicate source_id")
    for label in df[label_col]:
        if pd.isna(label) or isinstance(label, bool) or label not in (0, 1, 2, "CLEAN", "OFFENSIVE", "HATE"):
            raise ValueError(f"Invalid ViHSD label: {label!r}")
    for text in df[text_col]:
        if not isinstance(text, str) and not pd.isna(text):
            raise ValueError("Canonical text must be a string or missing")


def is_grapheme_boundary(text: str, offset: int) -> bool:
    """Do not split a Vietnamese base character from residual combining marks.

    This is a Vietnamese lexical boundary guard, not a general emoji segmenter.
    """
    return offset == len(text) or not unicodedata.category(text[offset]).startswith("M")


def make_position_id(source_id, phenomenon, subtype, start, end):
    # Keep the existing signature/empty-subtype IDs compatible. A subtype is
    # record metadata, never part of physical position identity.
    identity = json.dumps([source_id, phenomenon, "", start, end], ensure_ascii=False)
    return "pos_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()


def make_candidate_record(*, source_id, canonical_text, label, phenomenon,
                          start_char, end_char, variants, rule_id,
                          reason_code, subtype="", review_note="", config_version=""):
    if canonical_text != normalize_nfc(canonical_text):
        raise ValueError("Candidate canonical_text must be NFC")
    if not 0 <= start_char < end_char <= len(canonical_text):
        raise ValueError("Invalid candidate offsets")
    if not all(is_grapheme_boundary(canonical_text, i) for i in (start_char, end_char)):
        raise ValueError("Candidate splits a combining sequence")
    variants = list(variants)
    if (not variants or any(not isinstance(v, str) or not v.strip() for v in variants)
            or len(set(variants)) != len(variants)):
        raise ValueError("Candidate variants must be unique non-empty strings")
    return dict(
        source_id=source_id, canonical_text=canonical_text, label=label,
        phenomenon=phenomenon, subtype=subtype,
        position_id=make_position_id(source_id, phenomenon, subtype, start_char, end_char),
        start_char=start_char, end_char=end_char,
        canonical_unit=canonical_text[start_char:end_char],
        candidate_variants=json.dumps(variants, ensure_ascii=False),
        num_candidate_variants=len(variants), rule_id=rule_id,
        eligibility_status="candidate", reason_code=reason_code,
        review_note=review_note, config_version=config_version,
    )
