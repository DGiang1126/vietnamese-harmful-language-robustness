from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd
import yaml

from .candidate_utils import (
    CANDIDATE_COLUMNS, is_grapheme_boundary, make_candidate_record,
    normalize_nfc, validate_sources,
    excluded_special_token_spans, overlaps_excluded_span,
)


@dataclass(frozen=True)
class MappingRule:
    phenomenon: str
    canonical: str
    variants: tuple[str, ...]
    rule_id: str
    config_version: str = ""
    config_status: str = ""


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
    return re.compile(rf"(?=(?<!\w)({body})(?!\w))", flags=re.IGNORECASE | re.UNICODE)


class _UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys instead of silently losing reviewed mappings."""


def _unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping
)


def _lexical_form(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Lexical mappings require non-empty strings")
    return " ".join(normalize_nfc(value).split())


def _validate_rules(rules):
    seen_units, seen_ids = set(), set()
    for rule in rules:
        if rule.phenomenon not in {"teencode", "abbreviation"}:
            raise ValueError("Only Teencode/Abbreviation lexical rules are supported")
        if rule.config_status and rule.config_status != "frozen":
            raise ValueError("Mapping config must be frozen")
        key = (rule.phenomenon, _lexical_form(rule.canonical).casefold())
        if key in seen_units or not rule.rule_id or rule.rule_id in seen_ids:
            raise ValueError("Duplicate mapping/rule identity")
        seen_units.add(key)
        seen_ids.add(rule.rule_id)
        if not isinstance(rule.variants, (tuple, list)) or not rule.variants:
            raise ValueError("Variants must be a non-empty sequence")
        variants = [_lexical_form(v).casefold() for v in rule.variants]
        if len(set(variants)) != len(variants) or key[1] in variants:
            raise ValueError("Duplicate or identity variant")


def load_mapping_rules(config_path: str | Path) -> list[MappingRule]:
    with Path(config_path).open("r", encoding="utf-8") as f:
        cfg = yaml.load(f, Loader=_UniqueKeyLoader)
    if not isinstance(cfg, dict):
        raise ValueError("Expected a lexical mapping config")
    if cfg.get("phenomenon") not in {"teencode", "abbreviation"} or "symbol_mappings" in cfg:
        raise ValueError("Expected Teencode/Abbreviation lexical config, not character config")
    if cfg.get("status") != "frozen":
        raise ValueError("Mapping config must have status=frozen")
    version = cfg.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"v[1-9][0-9]*", version):
        raise ValueError("Mapping config requires version vN")
    mappings = cfg.get("mappings")
    if not isinstance(mappings, dict) or not mappings:
        raise ValueError("Expected non-empty mappings dictionary")
    rules = []
    phenomenon = cfg["phenomenon"]
    for canonical, variants in mappings.items():
        canonical = _lexical_form(canonical)
        if not isinstance(variants, list) or not variants:
            raise ValueError("Mapping variants must be a non-empty YAML list")
        rules.append(MappingRule(
            phenomenon, canonical, tuple(_lexical_form(v) for v in variants),
            f"{phenomenon.upper()}_{_slug(canonical).upper()}", version, cfg["status"],
        ))
    _validate_rules(rules)
    return sorted(rules, key=lambda r: (r.phenomenon, r.canonical.casefold()))


def detect_mapping_candidates(
    df: pd.DataFrame, rules: Iterable[MappingRule], *,
    text_col: str = "canonical_draft", source_id_col: str = "source_id",
    label_col: str = "label",
) -> pd.DataFrame:
    """Stage A only: retain all occurrences and overlapping spans as candidates.

    Variants of one rule share a record. Different phenomena at the same span
    remain separate positions. Overlap resolution belongs to subsequent review.
    Text is NFC only; spacing/case/punctuation and labels remain unchanged.
    All candidates obey the global special-token exclusion policy v1.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    rules = list(rules)
    _validate_rules(rules)
    compiled = [(r, _compile_unit_pattern(_lexical_form(r.canonical)))
                for r in sorted(rules, key=lambda r: (r.phenomenon, r.canonical.casefold()))]
    rows = []
    for source_id, text, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(text) or not text.strip():
            continue
        text = normalize_nfc(text)
        excluded = excluded_special_token_spans(text)
        for rule, pattern in compiled:
            for match in pattern.finditer(text):
                start, end = match.span(1)
                if overlaps_excluded_span(start, end, excluded):
                    continue
                if not all(is_grapheme_boundary(text, i) for i in (start, end)):
                    continue
                variants = [_apply_case(match.group(1), _lexical_form(v)) for v in rule.variants]
                rows.append(make_candidate_record(
                    source_id=source_id, canonical_text=text, label=label,
                    phenomenon=rule.phenomenon, start_char=start, end_char=end,
                    variants=variants, rule_id=rule.rule_id,
                    reason_code="AUTOMATIC_MAPPING_MATCH", config_version=rule.config_version,
                ))
    # Preserve input source order; within a source use text position, then phenomenon.
    source_order = {sid: i for i, sid in enumerate(df[source_id_col])}
    rows.sort(key=lambda r: (source_order[r["source_id"]], r["start_char"], r["end_char"], r["phenomenon"]))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)


def build_candidate_counts(candidates: pd.DataFrame, *, by_subtype: bool = False) -> pd.DataFrame:
    """
    Summarize candidate audit without over-counting alternative variants.

    unique_sources = number of source sentences with >= 1 candidate position.
    unique_positions = number of detected source positions.
    by_subtype optionally reports separate subtype pools; their counts must
    not be summed to obtain phenomenon-level physical position counts.
    """
    groups = ["phenomenon"] + (["subtype"] if by_subtype else []) + ["label"]
    if candidates.empty:
        return pd.DataFrame(
            columns=[
                *groups,
                "unique_sources",
                "unique_positions",
            ]
        )

    return (
        candidates.groupby(groups, dropna=False)
        .agg(
            unique_sources=("source_id", "nunique"),
            unique_positions=("position_id", "nunique"),
        )
        .reset_index()
        .sort_values(groups)
        .reset_index(drop=True)
    )
