"""Stage A Obfuscation v1 candidates; no harmful-word or semantic filter.

Subtype records at the same token share one physical position ID, exactly as
Keyboard does. Count subtype pools separately; variants never multiply E.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from collections.abc import Mapping

import pandas as pd
import yaml

from .candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, make_candidate_record,
    normalize_nfc, overlaps_excluded_span, token_spans, validate_sources,
)
from src.perturbations.keyboard import alphabetic_graphemes
from src.perturbations.obfuscation import (
    leet_variants, mask_variants, separator_variants, validate_symbol_mappings,
)


DEFAULT_LEET_CONFIG = (Path(__file__).resolve().parents[2]
                       / "configs/perturbations/obfuscation_substitution.yaml")
RULE_VERSION = "rules/obfuscation/v1"
RULE_IDS = {
    "OBF_SEP": "OBF_SEP_ALL_INTERNAL",
    "OBF_SUB_LEET": "OBF_SUB_LEET_SINGLE_GRAPHEME",
    "OBF_MASK": "OBF_MASK_ASTERISK",
}


@dataclass(frozen=True)
class ObfuscationLeetConfig:
    symbol_mappings: Mapping[str, tuple[str, ...]]
    version: str


class _LeetConfigLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys, preserving frozen mapping decisions."""


def _unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_LeetConfigLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping,
)


def load_obfuscation_leet_config(config_path: str | Path = DEFAULT_LEET_CONFIG) -> ObfuscationLeetConfig:
    """Load reviewed character mappings, independently of lexical MappingRule.

    The frozen v1 strings are supplied by YAML, not hard-coded here. Review
    workbook comments in that file are provenance, not a runtime dependency.
    """
    with Path(config_path).open(encoding="utf-8") as source:
        config = yaml.load(source, Loader=_LeetConfigLoader)
    if (not isinstance(config, dict) or config.get("version") != "v1"
            or config.get("status") != "frozen" or config.get("phenomenon") != "Obfuscation"
            or config.get("subtype") != "OBF_SUB_LEET"):
        raise ValueError("Expected frozen Obfuscation OBF_SUB_LEET config v1")
    if any(key in config for key in ("mappings", "lexical_mappings", "targets")):
        raise ValueError("Expected character symbol_mappings, not lexical mappings/targets")
    mappings = config.get("symbol_mappings")
    if not isinstance(mappings, dict) or any(not isinstance(v, list) for v in mappings.values()):
        raise ValueError("Expected symbol_mappings dictionary of YAML lists")
    validated = validate_symbol_mappings(mappings)
    return ObfuscationLeetConfig(MappingProxyType(validated), config["version"])


def detect_obfuscation_candidates(
    df: pd.DataFrame, *, config_path: str | Path = DEFAULT_LEET_CONFIG,
    text_col: str = "canonical_draft", source_id_col: str = "source_id",
    label_col: str = "label",
) -> pd.DataFrame:
    """Emit the common schema for SEP, SUB_LEET and MASK, always candidate.

    All single-mask positions are proposed; edge/one-grapheme recognizability
    belongs to human review, not an invented Stage A min-length constraint.
    Inputs still need canonicalization/validation before official generation.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    config = load_obfuscation_leet_config(config_path)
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
            if not alphabetic_graphemes(token):
                continue
            families = {
                "OBF_SEP": separator_variants(token),
                "OBF_SUB_LEET": leet_variants(token, config.symbol_mappings),
                "OBF_MASK": mask_variants(token),
            }
            for subtype, variants in families.items():
                if not variants:
                    continue
                note = "Human canonical-input/context validation required; candidate is not eligibility."
                if subtype == "OBF_MASK":
                    note += " Edge/one-grapheme mask recognizability requires human review."
                rows.append(make_candidate_record(
                    source_id=source_id, canonical_text=text, label=label,
                    phenomenon="obfuscation", subtype=subtype,
                    start_char=start, end_char=end, variants=variants,
                    rule_id=RULE_IDS[subtype], reason_code=f"AUTOMATIC_{subtype}_TRANSFORM",
                    review_note=note,
                    config_version=config.version if subtype == "OBF_SUB_LEET" else RULE_VERSION,
                ))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
