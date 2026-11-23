"""Stage A Spacing candidates from both frozen canonical-unit configs v1.

Target/span approval permits proposal only, never occurrence eligibility.
Workbooks are provenance, not runtime inputs. Overlaps remain individual
positions; resolving them for Severity belongs to later human validation.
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
from src.perturbations.keyboard import alphabetic_graphemes
from src.perturbations.spacing import merge_span, split_token_variants


_CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs/perturbations"
DEFAULT_SPLIT_CONFIG = _CONFIG_DIR / "spacing_split_targets.yaml"
DEFAULT_MERGE_CONFIG = _CONFIG_DIR / "spacing_merge.yaml"
PHENOMENON = "spacing_manipulation"
RULE_IDS = {"SPLIT": "SPC_SPLIT_TOKEN", "MERGE": "SPC_MERGE_SPAN"}


@dataclass(frozen=True)
class SpacingConfig:
    split_targets: tuple[str, ...]
    merge_spans: tuple[tuple[str, ...], ...]
    split_version: str
    merge_version: str


class _SpacingConfigLoader(yaml.SafeLoader):
    """Reject duplicate keys instead of overwriting frozen review decisions."""


def _unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_SpacingConfigLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping,
)


def _load_units(path: str | Path, subtype: str) -> tuple[tuple[str, ...], str]:
    with Path(path).open(encoding="utf-8") as source:
        config = yaml.load(source, Loader=_SpacingConfigLoader)
    if (not isinstance(config, dict) or config.get("version") != "v1"
            or config.get("status") != "frozen"
            or config.get("phenomenon") != "Spacing Manipulation"
            or config.get("subtype") != subtype):
        raise ValueError(f"Expected frozen Spacing Manipulation {subtype} config v1")
    key = "targets" if subtype == "SPLIT" else "spans"
    if any(k in config for k in ("mappings", "symbol_mappings", "variants",
                                 "observed_variant", "spans" if key == "targets" else "targets")):
        raise ValueError("Spacing requires canonical units, not variant mappings")
    units = config.get(key)
    if not isinstance(units, list) or not units:
        raise ValueError(f"Expected a non-empty canonical {key} list")
    normalized = []
    for unit in units:
        if not isinstance(unit, str) or not unit.strip():
            raise ValueError("Spacing canonical units must be non-empty strings")
        unit = normalize_nfc(unit)
        if subtype == "SPLIT":
            if len(alphabetic_graphemes(unit)) < 2:
                raise ValueError("SPLIT targets require an alphabetic token with an internal boundary")
        else:
            # Canonical config keys have one ASCII space between whole tokens.
            # Digits are valid components (e.g. the reviewed numeric-time span).
            pieces = unit.split(" ")
            if len(pieces) < 2 or any(not p or list(token_spans(p)) != [(0, len(p))]
                                      for p in pieces):
                raise ValueError("MERGE spans require whole tokens separated by single spaces")
        normalized.append(unit.casefold())
    if len(set(normalized)) != len(normalized):
        raise ValueError(f"Duplicate Spacing {subtype} unit under NFC/casefold lookup")
    return tuple(normalized), config["version"]


def load_spacing_configs(
    split_config_path: str | Path = DEFAULT_SPLIT_CONFIG,
    merge_config_path: str | Path = DEFAULT_MERGE_CONFIG,
) -> SpacingConfig:
    """Load both dedicated canonical-unit YAMLs, independently of MappingRule."""
    split, split_version = _load_units(split_config_path, "SPLIT")
    merge, merge_version = _load_units(merge_config_path, "MERGE")
    return SpacingConfig(split, tuple(tuple(s.split(" ")) for s in merge),
                         split_version, merge_version)


def detect_spacing_candidates(
    df: pd.DataFrame, *, split_config_path: str | Path = DEFAULT_SPLIT_CONFIG,
    merge_config_path: str | Path = DEFAULT_MERGE_CONFIG,
    text_col: str = "canonical_draft", source_id_col: str = "source_id",
    label_col: str = "label",
) -> pd.DataFrame:
    """Match approved whole tokens/spans and emit the common candidate schema.

    MERGE permits non-empty whitespace-only gaps, like existing lexical span
    matching, retaining the actual gaps in canonical_unit/offsets. Punctuation,
    emoji, larger word runs and excluded-span overlap prevent a span match.
    No normalization of sentence spacing or multi-position combination occurs.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    config = load_spacing_configs(split_config_path, merge_config_path)
    targets = frozenset(config.split_targets)
    merges_by_first = {}
    for span in config.merge_spans:
        merges_by_first.setdefault(span[0], []).append(span)
    rows = []
    for source_id, text, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(text) or not text.strip():
            continue
        text = normalize_nfc(text)
        excluded = excluded_special_token_spans(text)
        tokens = list(token_spans(text))
        keys = [text[start:end].casefold() for start, end in tokens]
        occurrences = []
        for i, (start, end) in enumerate(tokens):
            if keys[i] in targets and not overlaps_excluded_span(start, end, excluded):
                occurrences.append((start, end, "SPLIT", split_token_variants(text[start:end])))
            # Only enumerate spans supplied by the config; retain future overlaps.
            for approved in merges_by_first.get(keys[i], ()):
                stop = i + len(approved)
                if tuple(keys[i:stop]) != approved:
                    continue
                if not all(text[tokens[j][1]:tokens[j + 1][0]].isspace()
                           for j in range(i, stop - 1)):
                    continue
                span_end = tokens[stop - 1][1]
                if overlaps_excluded_span(start, span_end, excluded):
                    continue
                variant = merge_span(text[start:span_end])
                if variant is not None:
                    occurrences.append((start, span_end, "MERGE", [variant]))
        for start, end, subtype, variants in sorted(occurrences, key=lambda o: o[:3]):
            if not variants:
                continue
            rows.append(make_candidate_record(
                source_id=source_id, canonical_text=text, label=label,
                phenomenon=PHENOMENON, subtype=subtype, start_char=start, end_char=end,
                variants=variants, rule_id=RULE_IDS[subtype],
                reason_code=f"AUTOMATIC_APPROVED_{subtype}_TRANSFORM",
                config_version=config.split_version if subtype == "SPLIT" else config.merge_version,
                review_note=("Target/span approval only; human sentence/context and variant "
                             "readability/meaning/label validation required."),
            ))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
