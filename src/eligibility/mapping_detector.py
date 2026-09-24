from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd
import yaml


@dataclass(frozen=True)
class MappingRule:
    phenomenon: str
    canonical: str
    variants: tuple[str, ...]
    rule_id: str


def _slug(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"\s+", "_", text)
    text = re.sub(r"[^\w]+", "_", text, flags=re.UNICODE)
    return text.strip("_")


def _apply_case(source: str, variant: str) -> str:
    """Preserve simple capitalization patterns for generated variants."""
    if source.isupper():
        return variant.upper()
    if source[:1].isupper() and source[1:].islower():
        return variant[:1].upper() + variant[1:]
    return variant


def _compile_unit_pattern(canonical: str) -> re.Pattern[str]:
    """
    Match a canonical token/span without matching inside a larger word.

    Spaces inside a multi-token mapping are allowed to match one or more
    whitespace characters in the sentence.
    """
    pieces = [re.escape(p) for p in canonical.split()]
    body = r"\s+".join(pieces)
    return re.compile(rf"(?<!\w)({body})(?!\w)", flags=re.IGNORECASE | re.UNICODE)


def load_mapping_rules(config_path: str | Path) -> list[MappingRule]:
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    phenomenon = str(cfg["phenomenon"]).strip()
    mappings = cfg.get("mappings", {})
    rules: list[MappingRule] = []

    for canonical, variants in mappings.items():
        canonical = str(canonical).strip()
        clean_variants = tuple(str(v).strip() for v in variants if str(v).strip())
        if not canonical or not clean_variants:
            continue
        rules.append(
            MappingRule(
                phenomenon=phenomenon,
                canonical=canonical,
                variants=clean_variants,
                rule_id=f"{phenomenon.upper()}_{_slug(canonical).upper()}",
            )
        )
    return rules


def detect_mapping_candidates(
    df: pd.DataFrame,
    rules: Iterable[MappingRule],
    *,
    text_col: str = "canonical_draft",
    source_id_col: str = "source_id",
    label_col: str = "label",
) -> pd.DataFrame:
    """
    Detect mapping-based candidate positions.

    Important:
    - This function performs Candidate Detection only.
    - It does NOT decide final eligibility.
    - One output row represents one source position, not one alternative variant.
      Alternative variants are stored as JSON in candidate_variants.
    """
    required = {text_col, source_id_col, label_col}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    rows: list[dict] = []

    compiled = [(rule, _compile_unit_pattern(rule.canonical)) for rule in rules]

    for record in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        source_id, text, label = record
        if pd.isna(text):
            continue

        text = str(text)

        for rule, pattern in compiled:
            for match_index, match in enumerate(pattern.finditer(text), start=1):
                matched_unit = match.group(1)
                variants = [_apply_case(matched_unit, v) for v in rule.variants]

                rows.append(
                    {
                        "source_id": source_id,
                        "canonical_text": text,
                        "label": label,
                        "phenomenon": rule.phenomenon,
                        "subtype": "",
                        "position_id": (
                            f"{source_id}:"
                            f"{rule.phenomenon}:"
                            f"{match.start(1)}-{match.end(1)}:"
                            f"{match_index}"
                        ),
                        "start_char": match.start(1),
                        "end_char": match.end(1),
                        "canonical_unit": matched_unit,
                        "candidate_variants": json.dumps(
                            variants, ensure_ascii=False
                        ),
                        "num_candidate_variants": len(variants),
                        "rule_id": rule.rule_id,
                        "eligibility_status": "candidate",
                        "reason_code": "AUTOMATIC_MAPPING_MATCH",
                        "review_note": "",
                    }
                )

    columns = [
        "source_id",
        "canonical_text",
        "label",
        "phenomenon",
        "subtype",
        "position_id",
        "start_char",
        "end_char",
        "canonical_unit",
        "candidate_variants",
        "num_candidate_variants",
        "rule_id",
        "eligibility_status",
        "reason_code",
        "review_note",
    ]
    return pd.DataFrame(rows, columns=columns)


def build_candidate_counts(candidates: pd.DataFrame) -> pd.DataFrame:
    """
    Summarize candidate audit without over-counting alternative variants.

    unique_sources = number of source sentences with >= 1 candidate position.
    unique_positions = number of detected source positions.
    """
    if candidates.empty:
        return pd.DataFrame(
            columns=[
                "phenomenon",
                "label",
                "unique_sources",
                "unique_positions",
            ]
        )

    return (
        candidates.groupby(["phenomenon", "label"], dropna=False)
        .agg(
            unique_sources=("source_id", "nunique"),
            unique_positions=("position_id", "nunique"),
        )
        .reset_index()
        .sort_values(["phenomenon", "label"])
        .reset_index(drop=True)
    )
