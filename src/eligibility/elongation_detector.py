"""Stage A candidates restricted to the frozen Elongation v1 target pool.

Target approval permits proposal only; occurrence eligibility is human review.
The workbook is provenance, never a runtime dependency.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml

from .candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, make_candidate_record,
    normalize_nfc, overlaps_excluded_span, token_spans, validate_sources,
)
from src.perturbations.elongation import elongate_final_grapheme
from src.perturbations.keyboard import alphabetic_graphemes


DEFAULT_TARGET_CONFIG = (Path(__file__).resolve().parents[2]
                         / "configs/perturbations/elongation_targets.yaml")
RULE_ID = "ELONG_FINAL_PLUS3"


@dataclass(frozen=True)
class ElongationTargets:
    targets: tuple[str, ...]
    version: str


class _TargetConfigLoader(yaml.SafeLoader):
    """Reject duplicate keys rather than overwrite frozen review decisions."""


def _unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_TargetConfigLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping,
)


def load_elongation_targets(config_path: str | Path = DEFAULT_TARGET_CONFIG) -> ElongationTargets:
    """Validate the dedicated canonical-target config, not a MappingRule file.

    NFC/casefold lookup keys must be unique alphabetic tokens. The twenty
    approved strings are supplied by the frozen YAML, not hard-coded here.
    """
    with Path(config_path).open(encoding="utf-8") as source:
        config = yaml.load(source, Loader=_TargetConfigLoader)
    if (not isinstance(config, dict) or config.get("version") != "v1"
            or config.get("status") != "frozen" or config.get("phenomenon") != "Elongation"):
        raise ValueError("Expected frozen Elongation target config v1")
    if any(key in config for key in ("mappings", "symbol_mappings", "variants", "observed_variant")):
        raise ValueError("Elongation config must contain canonical targets, not variant mappings")
    targets = config.get("targets")
    if not isinstance(targets, list) or len(targets) != 20:
        raise ValueError("Elongation v1 requires exactly 20 approved targets")
    normalized = []
    for target in targets:
        if not isinstance(target, str) or not target.strip():
            raise ValueError("Elongation targets must be non-empty strings")
        target = normalize_nfc(target)
        if not alphabetic_graphemes(target):
            raise ValueError("Elongation targets must be whole alphabetic tokens")
        normalized.append(target.casefold())
    if len(set(normalized)) != len(normalized):
        raise ValueError("Duplicate Elongation target under NFC/casefold lookup")
    return ElongationTargets(tuple(normalized), config["version"])


def detect_elongation_candidates(
    df: pd.DataFrame, *, config_path: str | Path = DEFAULT_TARGET_CONFIG,
    text_col: str = "canonical_draft", source_id_col: str = "source_id",
    label_col: str = "label",
) -> pd.DataFrame:
    """One approved token occurrence -> one deterministic +3 candidate.

    Offsets reference emitted NFC text. Exact whole-token lookup excludes
    already-elongated spellings (e.g. đẹpppp / quáaaa) without stripping a
    repeated tail or inferring elongation from shared vowel bases. No broader
    already-elongated heuristic is defined for tokens outside this v1 pool.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    config = load_elongation_targets(config_path)
    targets = frozenset(config.targets)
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
            if token.casefold() not in targets:
                continue
            variant = elongate_final_grapheme(token)
            if variant is None or variant == token:
                continue
            rows.append(make_candidate_record(
                source_id=source_id, canonical_text=text, label=label,
                phenomenon="elongation", start_char=start, end_char=end,
                variants=[variant], rule_id=RULE_ID,
                reason_code="AUTOMATIC_APPROVED_TARGET_PLUS3", config_version=config.version,
                review_note="Target approval only; human sentence/context validation required.",
            ))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
