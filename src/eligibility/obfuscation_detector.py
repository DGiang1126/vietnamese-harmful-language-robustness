"""Stage A Obfuscation candidates with independent target scope and MASK policy.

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
    leet_variants, mask_variants, mask_variants_refined, separator_variants,
    validate_symbol_mappings,
)


DEFAULT_LEET_CONFIG = (Path(__file__).resolve().parents[2]
                       / "configs/perturbations/obfuscation_substitution.yaml")
DEFAULT_TARGET_CONFIG = (Path(__file__).resolve().parents[2]
                         / "configs/perturbations/obfuscation_targets_v2.yaml")
RULE_VERSION = "rules/obfuscation/v1"
RULE_IDS = {
    "OBF_SEP": "OBF_SEP_ALL_INTERNAL",
    "OBF_SUB_LEET": "OBF_SUB_LEET_SINGLE_GRAPHEME",
    "OBF_MASK": "OBF_MASK_ASTERISK",
}
REFINED_MASK_RULE_ID = "OBF_MASK_ASTERISK_M9E_REFINED"


@dataclass(frozen=True)
class ObfuscationLeetConfig:
    symbol_mappings: Mapping[str, tuple[str, ...]]
    version: str


@dataclass(frozen=True)
class ObfuscationTargetConfig:
    approved_targets: frozenset[str]
    version: str


class _UniqueKeyConfigLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys in both Obfuscation config resources."""


def _unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_UniqueKeyConfigLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping,
)


def load_obfuscation_leet_config(config_path: str | Path = DEFAULT_LEET_CONFIG) -> ObfuscationLeetConfig:
    """Load reviewed character mappings, independently of lexical MappingRule.

    The frozen v1 strings are supplied by YAML, not hard-coded here. Review
    workbook comments in that file are provenance, not a runtime dependency.
    """
    with Path(config_path).open(encoding="utf-8") as source:
        config = yaml.load(source, Loader=_UniqueKeyConfigLoader)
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


def _target_key(token: str) -> str:
    """NFC/casefold is for lexical lookup only; never replace token surface."""
    return normalize_nfc(normalize_nfc(token).casefold())


def load_obfuscation_target_config(
    config_path: str | Path = DEFAULT_TARGET_CONFIG,
) -> ObfuscationTargetConfig:
    """Load only reviewed exact-token lexical targets for explicit v2 mode."""
    with Path(config_path).open(encoding="utf-8") as source:
        config = yaml.load(source, Loader=_UniqueKeyConfigLoader)
    if (not isinstance(config, dict) or set(config) != {
            "version", "status", "phenomenon", "target_matching", "approved_targets"}):
        raise ValueError("Expected Obfuscation target config v2 fields")
    if (config["version"] != "v2" or config["status"] != "provisional"
            or config["phenomenon"] != "Obfuscation"):
        raise ValueError("Expected provisional Obfuscation target config v2")
    matching = config["target_matching"]
    if (not isinstance(matching, dict) or set(matching) != {
            "unicode_normalization", "case_sensitive", "match_type"}
            or matching["unicode_normalization"] != "NFC"
            or matching["case_sensitive"] is not False
            or matching["match_type"] != "exact_token"):
        raise ValueError("Obfuscation v2 requires NFC, case-insensitive exact-token matching")
    targets = config["approved_targets"]
    if not isinstance(targets, list) or not targets:
        raise ValueError("approved_targets must be a non-empty YAML list")
    keys = []
    for target in targets:
        if not isinstance(target, str) or not target:
            raise ValueError(f"Invalid Obfuscation target: {target!r}")
        normalized = normalize_nfc(target)
        if (list(token_spans(normalized)) != [(0, len(normalized))]
                or len(alphabetic_graphemes(normalized)) < 2):
            raise ValueError(f"Obfuscation target must be one alphabetic lexical token: {target!r}")
        keys.append(_target_key(normalized))
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate Obfuscation target after NFC/casefold")
    return ObfuscationTargetConfig(frozenset(keys), config["version"])


def detect_obfuscation_candidates(
    df: pd.DataFrame, *, config_path: str | Path = DEFAULT_LEET_CONFIG,
    text_col: str = "canonical_draft", source_id_col: str = "source_id",
    label_col: str = "label", mode: str = "v1",
    target_config_path: str | Path | None = None,
    mask_policy: str = "historical",
) -> pd.DataFrame:
    """Emit the common schema for SEP, SUB_LEET and MASK, always candidate.

    Historical MASK proposes every single-mask position, including initial
    and short-token masks, for historical v1/v2 reproduction. Explicit
    m9e_refined MASK requires v2, preserves the initial grapheme and leaves
    at least two visible graphemes; final-grapheme masks remain candidates.
    Inputs still need canonicalization/validation before official generation.
    v1 remains the default; v2 restricts all three subtype proposals to
    approved lexical targets without changing the default historical MASK
    policy or deciding occurrence/variant eligibility. MASK rule IDs identify
    the policy; config_version retains the lexical target resource version.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    if mode not in ("v1", "v2"):
        raise ValueError(f"Unsupported Obfuscation detector mode: {mode!r}")
    if mask_policy not in ("historical", "m9e_refined"):
        raise ValueError(f"Unsupported Obfuscation MASK policy: {mask_policy!r}")
    if mask_policy == "m9e_refined" and mode != "v2":
        raise ValueError("mask_policy='m9e_refined' requires mode='v2'")
    if mode == "v1" and target_config_path is not None:
        raise ValueError("target_config_path requires mode='v2'")
    config = load_obfuscation_leet_config(config_path)
    targets = (load_obfuscation_target_config(
                   DEFAULT_TARGET_CONFIG if target_config_path is None else target_config_path)
               if mode == "v2" else None)
    mask_operator = mask_variants_refined if mask_policy == "m9e_refined" else mask_variants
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
            if targets is not None and _target_key(token) not in targets.approved_targets:
                continue
            if not alphabetic_graphemes(token):
                continue
            families = {
                "OBF_SEP": separator_variants(token),
                "OBF_SUB_LEET": leet_variants(token, config.symbol_mappings),
                "OBF_MASK": mask_operator(token),
            }
            for subtype, variants in families.items():
                if not variants:
                    continue
                note = "Human canonical-input/context validation required; candidate is not eligibility."
                rule_id = RULE_IDS[subtype]
                if subtype == "OBF_MASK":
                    if mask_policy == "m9e_refined":
                        rule_id = REFINED_MASK_RULE_ID
                        note += (" M9E-refined MASK preserves the initial grapheme and at least two visible"
                                 " graphemes; non-initial/final mask recognizability requires human review.")
                    else:
                        note += " Edge/one-grapheme mask recognizability requires human review."
                rows.append(make_candidate_record(
                    source_id=source_id, canonical_text=text, label=label,
                    phenomenon="obfuscation", subtype=subtype,
                    start_char=start, end_char=end, variants=variants,
                    rule_id=rule_id, reason_code=f"AUTOMATIC_{subtype}_TRANSFORM",
                    review_note=note,
                    config_version=(targets.version if targets is not None else
                                    config.version if subtype == "OBF_SUB_LEET" else RULE_VERSION),
                ))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
