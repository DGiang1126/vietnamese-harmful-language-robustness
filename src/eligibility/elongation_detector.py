"""Stage A lexical proposals from current EL51 or an explicit historical EL20.

Target approval permits proposal only; occurrence eligibility is human review.
The workbook is provenance, never a runtime dependency.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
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
# Ordered NFC identities from frozen EL20 + Stage B's 31 APPROVE rows.
# This binds scope without making review workbooks a runtime dependency.
EL51_TARGETS_SHA256 = "eb985eb27a79896a1255d82676ac75936002642a6c417662082bbd3029876922"
EL51_PROVENANCE_SHA256 = "87378c9a4e84da80ed53761b38ce505d5852c2a6426435f1ab675bfc0326e406"
CONTEXT_POLICY = {
    "version": "EL_CONTEXT_20261023",
    "transformation_validity": "REQUIRED",
    "semantic_preservation": "REQUIRED",
    "label_preservation": "REQUIRED",
    "naturalness": "DIAGNOSTIC_ONLY",
    "occurrence_validation": "HUMAN_REQUIRED",
}


@dataclass(frozen=True)
class ElongationTargets:
    targets: tuple[str, ...]
    version: str
    status: str
    config_sha256: str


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

    V2 is the current candidate resource, with an exact ordered scope digest.
    Explicit archived v1/frozen files retain the legacy twenty-token contract.
    Neither lifecycle grants sentence-level eligibility or release authority.
    """
    raw = Path(config_path).read_bytes()
    config = yaml.load(raw.decode("utf-8"), Loader=_TargetConfigLoader)
    if not isinstance(config, dict) or config.get("phenomenon") != "Elongation":
        raise ValueError("Expected Elongation target config")
    version, status = config.get("version"), config.get("status")
    if (version, status) not in (("v1", "frozen"), ("v2", "candidate")):
        raise ValueError("Expected Elongation v1/frozen or v2/candidate")
    if any(key in config for key in ("mappings", "symbol_mappings", "variants", "observed_variant")):
        raise ValueError("Elongation config must contain canonical targets, not variant mappings")
    targets = config.get("targets")
    count = 20 if version == "v1" else 51
    if not isinstance(targets, list) or len(targets) != count:
        raise ValueError(f"Elongation {version} requires exactly {count} approved targets")
    normalized = []
    for target in targets:
        if not isinstance(target, str) or not target.strip():
            raise ValueError("Elongation targets must be non-empty strings")
        if version == "v2" and target != normalize_nfc(target):
            raise ValueError("Elongation v2 identities must already be NFC")
        target = normalize_nfc(target)
        if not alphabetic_graphemes(target):
            raise ValueError("Elongation targets must be whole alphabetic tokens")
        normalized.append(target.casefold())
    if len(set(normalized)) != len(normalized):
        raise ValueError("Duplicate Elongation target under NFC/casefold lookup")
    if version == "v2":
        provenance = json.dumps(config.get("provenance"), ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf-8")
        if hashlib.sha256(provenance).hexdigest() != EL51_PROVENANCE_SHA256:
            raise ValueError("Elongation v2 provenance binding mismatch")
        identity = json.dumps(targets, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if hashlib.sha256(identity).hexdigest() != EL51_TARGETS_SHA256:
            raise ValueError("Elongation v2 exact ordered identity mismatch")
    return ElongationTargets(tuple(normalized), version, status, hashlib.sha256(raw).hexdigest())


def resource_provenance(config: ElongationTargets) -> dict:
    """Small serializable receipt header; resource and context policy are separate."""
    return {
        "resource_version": config.version, "resource_status": config.status,
        "config_sha256": config.config_sha256, "target_count": len(config.targets),
        "operator_rule_id": RULE_ID, "context_policy": dict(CONTEXT_POLICY),
        "contextual_eligibility": "NOT_ESTABLISHED", "release_authorized": False,
        "official_benchmark_authorized": False,
    }


def detect_elongation_candidates(
    df: pd.DataFrame, *, config_path: str | Path = DEFAULT_TARGET_CONFIG,
    text_col: str = "canonical_draft", source_id_col: str = "source_id",
    label_col: str = "label",
) -> pd.DataFrame:
    """One approved token occurrence -> one deterministic +3 candidate.

    Offsets reference emitted NFC text. Exact whole-token lookup excludes
    already-elongated spellings (e.g. đẹpppp / quáaaa) without stripping a
    repeated tail or inferring elongation from shared vowel bases. No broader
    already-elongated heuristic is defined for tokens outside this target pool.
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
    result = pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
    result.attrs["elongation_provenance"] = resource_provenance(config)
    return result
