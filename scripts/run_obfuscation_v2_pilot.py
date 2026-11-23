"""M9C technical-only Obfuscation v2 pilot on the frozen M8B 200-source CSV.

This runner never samples, modifies the frozen input, or assigns eligibility.
It writes a new output directory and refuses to overwrite existing artifacts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from src.eligibility.candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, normalize_nfc,
    overlaps_excluded_span, token_spans, validate_sources,
)
from src.eligibility.obfuscation_detector import (
    DEFAULT_LEET_CONFIG, DEFAULT_TARGET_CONFIG, detect_obfuscation_candidates,
    load_obfuscation_leet_config, load_obfuscation_target_config,
)
from src.perturbations.obfuscation import leet_variants, mask_variants, separator_variants


PILOT = ROOT / "data/interim/pilot/pilot_200_sources.csv"
MANIFEST = ROOT / "data/interim/pilot/pilot_manifest.json"
PRELIM_SUMMARY = ROOT / "data/interim/obfuscation_coverage/summary.json"
PRELIM_MATCHES = ROOT / "data/interim/obfuscation_coverage/source_matches.json"
V1_SUMMARY = ROOT / "data/interim/pilot/pilot_summary.csv"
V1_CANDIDATES = ROOT / "data/interim/pilot/pilot_candidates.csv"
DEFAULT_OUTPUT_DIR = ROOT / "data/interim/obfuscation_v2_pilot"
OUTPUT_NAMES = (
    "obfuscation_v2_candidates.csv", "obfuscation_v2_summary.json",
    "obfuscation_v2_target_frequency.csv", "obfuscation_v2_source_matches.csv",
)
SUBTYPES = ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK")
RECORD_KEY = ("position_id", "subtype", "rule_id")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def target_key(token: str) -> str:
    return normalize_nfc(normalize_nfc(token).casefold())


def read_frozen_sources() -> tuple[pd.DataFrame, dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if sha256(PILOT) != manifest["pilot_sources_sha256"]:
        raise ValueError("Frozen 200-source CSV hash differs from M8B manifest")
    frame = pd.read_csv(PILOT, keep_default_na=False, dtype={"source_id": str})
    if list(frame.columns) != ["source_id", "canonical_text", "label"]:
        raise ValueError("Unexpected frozen pilot source schema")
    if len(frame) != 200 or frame.source_id.nunique() != 200:
        raise ValueError("Frozen pilot must have exactly 200 unique source IDs")
    if (frame.source_id.tolist() != manifest["selected_source_ids"]
            or manifest["selected_source_count"] != 200):
        raise ValueError("Pilot source IDs/order differ from M8B manifest")
    validate_sources(frame, text_col="canonical_text", source_id_col="source_id", label_col="label")
    blank_ids = frame.loc[frame.canonical_text.eq(""), "source_id"].tolist()
    if blank_ids != manifest["pilot_empty_source_ids"]:
        raise ValueError("Frozen blank-text source membership differs from M8B manifest")
    return frame, manifest


def validate_candidates(frame: pd.DataFrame, candidates: pd.DataFrame) -> dict:
    approved = load_obfuscation_target_config().approved_targets
    mappings = load_obfuscation_leet_config().symbol_mappings
    if list(candidates.columns) != CANDIDATE_COLUMNS:
        raise AssertionError("Candidate schema changed")
    if candidates.duplicated(list(RECORD_KEY)).any():
        raise AssertionError("Duplicate physical-position/subtype/rule record")
    if not candidates.empty and set(candidates.eligibility_status) != {"candidate"}:
        raise AssertionError("A technical candidate was automatically marked eligible")
    if not candidates.empty and (set(candidates.phenomenon) != {"obfuscation"}
                                 or set(candidates.config_version) != {"v2"}):
        raise AssertionError("Unexpected phenomenon or version")

    sources = frame.set_index("source_id")
    seen_positions = {}
    reconstructed_variants = 0
    for record in candidates.itertuples(index=False):
        if record.source_id not in sources.index:
            raise AssertionError("Candidate source_id is absent from frozen pilot")
        original = sources.loc[record.source_id]
        text = normalize_nfc(original.canonical_text)
        if record.label != original.label or record.canonical_text != text:
            raise AssertionError("Candidate source text/label lineage mismatch")
        start, end = int(record.start_char), int(record.end_char)
        if not 0 <= start < end <= len(text) or text[start:end] != record.canonical_unit:
            raise AssertionError("Invalid canonical token offsets or surface")
        if (start, end) not in set(token_spans(text)):
            raise AssertionError("Candidate is a substring, not a whole lexical token")
        if overlaps_excluded_span(start, end, excluded_special_token_spans(text)):
            raise AssertionError("Candidate overlaps URL/mention/hashtag/placeholder")
        if target_key(record.canonical_unit) not in approved:
            raise AssertionError("Candidate token is outside approved v2 lexicon")
        variants = json.loads(record.candidate_variants)
        if (not isinstance(variants, list) or not variants
                or len(variants) != len(set(variants))
                or record.num_candidate_variants != len(variants)):
            raise AssertionError("Duplicate/empty variants or wrong variant count")
        expected = {
            "OBF_SEP": separator_variants,
            "OBF_SUB_LEET": lambda token: leet_variants(token, mappings),
            "OBF_MASK": mask_variants,
        }[record.subtype](record.canonical_unit)
        if variants != expected:
            raise AssertionError("Variant family differs from frozen v1 operator")
        for variant in variants:
            reconstructed = text[:start] + variant + text[end:]
            if (variant == record.canonical_unit
                    or reconstructed[:start] != text[:start]
                    or reconstructed[start:start + len(variant)] != variant
                    or reconstructed[start + len(variant):] != text[end:]):
                raise AssertionError("Candidate variant cannot be reconstructed at offset")
            reconstructed_variants += 1
        position = (record.source_id, start, end)
        if position in seen_positions and seen_positions[position] != record.position_id:
            raise AssertionError("Subtype records disagree on physical position ID")
        seen_positions[position] = record.position_id
    return {
        "common_schema": True,
        "source_id_text_label_lineage": True,
        "whole_token_nfc_casefold_matching": True,
        "offsets_and_surfaces": True,
        "candidate_variant_reconstruction": reconstructed_variants,
        "no_duplicate_record_keys_or_variants": True,
        "all_statuses_candidate": True,
        "all_targets_approved": True,
        "subtype_position_identity": True,
    }


def preliminary_comparison(candidates: pd.DataFrame) -> dict:
    summary = json.loads(PRELIM_SUMMARY.read_text(encoding="utf-8"))
    previous = json.loads(PRELIM_MATCHES.read_text(encoding="utf-8"))
    if summary["input_sha256"]["data/interim/pilot/pilot_200_sources.csv"] != sha256(PILOT):
        raise ValueError("Preliminary coverage used a different pilot source CSV")
    previous_positions = {
        (row["source_id"], position["start_char_nfc"],
         position["end_char_nfc_exclusive"], position["canonical_target"])
        for row in previous for position in row["matching_positions"]
    }
    current_positions = {
        (r.source_id, int(r.start_char), int(r.end_char), target_key(r.canonical_unit))
        for r in candidates.itertuples(index=False)
    }
    removed = sorted(previous_positions - current_positions)
    added = sorted(current_positions - previous_positions)
    return {
        "reference_sources": int(summary["pilot_sources_with_target"]),
        "reference_positions": int(summary["matching_positions"]),
        "reference_approved_lexicon_size": int(summary["approved_unique_targets"]),
        "same_frozen_source_sha256": True,
        "position_sets_equal": not removed and not added,
        "reference_only_positions": removed,
        "v2_only_positions": added,
    }


def historical_v1_comparison(candidates: pd.DataFrame, manifest: dict) -> dict:
    expected_hashes = manifest["output_sha256"]
    for path in (V1_SUMMARY, V1_CANDIDATES):
        if sha256(path) != expected_hashes[path.name]:
            raise ValueError(f"Saved M8B artifact hash changed: {path.name}")
    summary = pd.read_csv(V1_SUMMARY)
    total = summary[(summary.phenomenon == "obfuscation")
                    & (summary.summary_level == "phenomenon")]
    if len(total) != 1:
        raise ValueError("Saved M8B Obfuscation rollup missing or ambiguous")
    row = total.iloc[0]
    v1 = pd.read_csv(V1_CANDIDATES, dtype={"source_id": str})
    v1 = v1[v1.phenomenon == "obfuscation"]
    if (len(v1) != int(row.records)
            or v1.position_id.nunique() != int(row.unique_positions)
            or int(v1.num_candidate_variants.sum()) != int(row.variants)
            or v1.source_id.nunique() != int(row.unique_sources)):
        raise AssertionError("Saved M8B Obfuscation candidates disagree with summary")
    keys = ["source_id", "position_id", "subtype", "rule_id"]
    v1_rows = v1.set_index(keys, verify_integrity=True)
    for record in candidates.itertuples(index=False):
        key = (record.source_id, record.position_id, record.subtype, record.rule_id)
        if key not in v1_rows.index:
            raise AssertionError("v2 candidate absent from saved M8B v1 candidates")
        old = v1_rows.loc[key]
        for field in ("canonical_text", "label", "start_char", "end_char",
                      "canonical_unit", "candidate_variants", "num_candidate_variants"):
            if getattr(record, field) != old[field]:
                raise AssertionError(f"v2 candidate differs from saved v1: {field}")
    return {
        "source": "saved M8B pilot_summary.csv and pilot_candidates.csv; v1 detector not rerun",
        "sources": int(row.unique_sources),
        "positions": int(row.unique_positions),
        "records": int(row.records),
        "variants": int(row.variants),
        "v2_records_exact_subset_of_saved_v1_except_config_version": True,
    }


def build_tables(frame: pd.DataFrame, candidates: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    approved = sorted(load_obfuscation_target_config().approved_targets)
    positions_by_source = defaultdict(dict)
    records_by_source = Counter()
    variants_by_source = Counter()
    sources_by_target = defaultdict(set)
    positions_by_target = Counter()
    records_by_target = Counter()
    variants_by_target = Counter()

    for record in candidates.itertuples(index=False):
        source_id = record.source_id
        target = target_key(record.canonical_unit)
        key = (int(record.start_char), int(record.end_char))
        record_position = positions_by_source[source_id].setdefault(key, {
            "canonical_target": target,
            "matched_surface": record.canonical_unit,
            "start_char": key[0],
            "end_char": key[1],
            "subtypes": [],
        })
        if record_position["canonical_target"] != target:
            raise AssertionError("Subtype records disagree on target")
        record_position["subtypes"].append(record.subtype)
        records_by_source[source_id] += 1
        variants_by_source[source_id] += int(record.num_candidate_variants)
        sources_by_target[target].add(source_id)
        records_by_target[target] += 1
        variants_by_target[target] += int(record.num_candidate_variants)

    for source_id, positions in positions_by_source.items():
        for position in positions.values():
            positions_by_target[position["canonical_target"]] += 1

    frequency = pd.DataFrame([{
        "canonical_target": target,
        "observed": positions_by_target[target] > 0,
        "source_count": len(sources_by_target[target]),
        "position_count": positions_by_target[target],
        "candidate_records": records_by_target[target],
        "generated_variants": variants_by_target[target],
        "source_ids": json.dumps(
            [sid for sid in frame.source_id if sid in sources_by_target[target]],
            ensure_ascii=False,
        ),
    } for target in approved])

    source_matches = pd.DataFrame([{
        "pilot_row": index,
        "source_id": source.source_id,
        "canonical_text": source.canonical_text,
        "label": source.label,
        "blank_text": source.canonical_text == "",
        "matched_targets": json.dumps(sorted({
            item["canonical_target"] for item in positions_by_source[source.source_id].values()
        }), ensure_ascii=False),
        "matched_positions": json.dumps(
            list(positions_by_source[source.source_id].values()), ensure_ascii=False,
        ),
        "position_count": len(positions_by_source[source.source_id]),
        "candidate_records": records_by_source[source.source_id],
        "generated_variants": variants_by_source[source.source_id],
    } for index, source in enumerate(frame.itertuples(index=False), start=1)])
    return frequency, source_matches


def run(output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict:
    output_dir = Path(output_dir)
    existing = [name for name in OUTPUT_NAMES if (output_dir / name).exists()]
    if existing:
        raise FileExistsError(f"Refusing to overwrite existing pilot outputs: {existing}")

    frame, manifest = read_frozen_sources()
    before = frame.copy(deep=True)
    input_hashes = {
        "pilot_200_sources.csv": sha256(PILOT),
        "pilot_manifest.json": sha256(MANIFEST),
        "obfuscation_targets_v2.yaml": sha256(DEFAULT_TARGET_CONFIG),
        "obfuscation_substitution.yaml": sha256(DEFAULT_LEET_CONFIG),
        "preliminary_summary.json": sha256(PRELIM_SUMMARY),
        "preliminary_source_matches.json": sha256(PRELIM_MATCHES),
        "saved_v1_pilot_summary.csv": sha256(V1_SUMMARY),
        "saved_v1_pilot_candidates.csv": sha256(V1_CANDIDATES),
    }
    candidates = detect_obfuscation_candidates(frame, text_col="canonical_text", mode="v2")
    repeated = detect_obfuscation_candidates(frame, text_col="canonical_text", mode="v2")
    pd.testing.assert_frame_equal(candidates, repeated)
    pd.testing.assert_frame_equal(frame, before)
    validation = validate_candidates(frame, candidates)
    validation["deterministic_repeated_detector_execution"] = True
    validation["frozen_input_frame_unmodified"] = True
    preliminary = preliminary_comparison(candidates)
    historical_v1 = historical_v1_comparison(candidates, manifest)
    frequency, source_matches = build_tables(frame, candidates)

    matched_ids = set(candidates.source_id)
    matched_labels = Counter(int(row.label) for row in frame.itertuples(index=False)
                             if row.source_id in matched_ids)
    by_subtype = {}
    for subtype in SUBTYPES:
        subset = candidates[candidates.subtype == subtype]
        by_subtype[subtype] = {
            "sources": int(subset.source_id.nunique()),
            "positions": int(subset.position_id.nunique()),
            "records": len(subset),
            "variants": int(subset.num_candidate_variants.sum()),
        }
    observed_targets = frequency.loc[frequency.observed, "canonical_target"].tolist()
    summary = {
        "scope": "M9C technical candidates on unvalidated AI Canonical Draft; not official occurrence eligibility",
        "detector_mode": "v2",
        "input_lineage": {
            "frozen_pilot_csv": "data/interim/pilot/pilot_200_sources.csv",
            "m8b_manifest": "data/interim/pilot/pilot_manifest.json",
            "sampling": "M8B source-row sample n=200, seed=42; no M9C resampling",
            "text_column": "canonical_text",
            "id_column": "source_id",
            "label_column": "label",
            "blank_source_ids": frame.loc[frame.canonical_text.eq(""), "source_id"].tolist(),
            "input_sha256": input_hashes,
        },
        "total_sources": len(frame),
        "blank_text_sources": int(frame.canonical_text.eq("").sum()),
        "matched_sources": len(matched_ids),
        "coverage_percentage": round(len(matched_ids) / len(frame) * 100, 6),
        "approved_target_count": len(frequency),
        "unique_approved_targets_observed": len(observed_targets),
        "observed_targets": observed_targets,
        "unique_matched_token_positions": int(candidates.position_id.nunique()),
        "candidate_records": len(candidates),
        "total_generated_variants": int(candidates.num_candidate_variants.sum()),
        "per_subtype": by_subtype,
        "matched_source_label_distribution": {
            str(label): matched_labels.get(label, 0) for label in (0, 1, 2)
        },
        "matched_source_ids": [sid for sid in frame.source_id if sid in matched_ids],
        "preliminary_lexical_coverage_comparison": preliminary,
        "saved_m8b_v1_comparison": historical_v1,
        "validation": validation,
    }
    if (source_matches.source_id.tolist() != frame.source_id.tolist()
            or source_matches.label.tolist() != frame.label.tolist()
            or source_matches.canonical_text.tolist() != frame.canonical_text.tolist()
            or int(source_matches.position_count.sum()) != summary["unique_matched_token_positions"]
            or int(frequency.position_count.sum()) != summary["unique_matched_token_positions"]
            or int(frequency.candidate_records.sum()) != summary["candidate_records"]
            or int(frequency.generated_variants.sum()) != summary["total_generated_variants"]
            or sum(item["records"] for item in by_subtype.values()) != summary["candidate_records"]
            or sum(item["variants"] for item in by_subtype.values()) != summary["total_generated_variants"]):
        raise AssertionError("M9C output tables do not reconcile")
    summary["validation"]["source_and_target_tables_reconcile"] = True

    for name, expected_hash in input_hashes.items():
        paths = {
            "pilot_200_sources.csv": PILOT, "pilot_manifest.json": MANIFEST,
            "obfuscation_targets_v2.yaml": DEFAULT_TARGET_CONFIG,
            "obfuscation_substitution.yaml": DEFAULT_LEET_CONFIG,
            "preliminary_summary.json": PRELIM_SUMMARY,
            "preliminary_source_matches.json": PRELIM_MATCHES,
            "saved_v1_pilot_summary.csv": V1_SUMMARY,
            "saved_v1_pilot_candidates.csv": V1_CANDIDATES,
        }
        if sha256(paths[name]) != expected_hash:
            raise AssertionError(f"Protected input changed during M9C run: {name}")
    summary["validation"]["all_input_hashes_unchanged"] = True

    output_dir.mkdir(parents=True, exist_ok=True)
    candidates.to_csv(output_dir / OUTPUT_NAMES[0], index=False, encoding="utf-8-sig", lineterminator="\n")
    frequency.to_csv(output_dir / OUTPUT_NAMES[2], index=False, encoding="utf-8-sig", lineterminator="\n")
    source_matches.to_csv(output_dir / OUTPUT_NAMES[3], index=False, encoding="utf-8-sig", lineterminator="\n")
    summary["output_sha256"] = {
        name: sha256(output_dir / name)
        for name in (OUTPUT_NAMES[0], OUTPUT_NAMES[2], OUTPUT_NAMES[3])
    }
    (output_dir / OUTPUT_NAMES[1]).write_text(
        json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    summary = run(args.output_dir)
    print(json.dumps({
        "output_dir": str(args.output_dir),
        "total_sources": summary["total_sources"],
        "matched_sources": summary["matched_sources"],
        "unique_approved_targets_observed": summary["unique_approved_targets_observed"],
        "unique_matched_token_positions": summary["unique_matched_token_positions"],
        "candidate_records": summary["candidate_records"],
        "total_generated_variants": summary["total_generated_variants"],
        "per_subtype": summary["per_subtype"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
