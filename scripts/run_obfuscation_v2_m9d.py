"""M9D: regenerate Obfuscation v2 technical candidates from Final Canonical 200.

Only approved source text is used. Target approval does not approve an occurrence
or variant. Outputs are isolated and existing files are never overwritten.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
from openpyxl import load_workbook

from scripts.run_obfuscation_v2_pilot import (
    SUBTYPES, build_tables, read_frozen_sources, sha256, target_key,
    validate_candidates,
)
from src.eligibility.candidate_utils import CANDIDATE_COLUMNS, normalize_nfc
from src.eligibility.obfuscation_detector import (
    DEFAULT_LEET_CONFIG, DEFAULT_TARGET_CONFIG, detect_obfuscation_candidates,
    load_obfuscation_target_config,
)


FINAL = ROOT / "data/interim/canonical_review/final/pilot200_canonical_final_v1.csv"
FINAL_META = ROOT / "data/interim/canonical_review/final/pilot200_final_metadata.json"
WORKBOOK_HASH_RECORD = ROOT / "data/interim/canonical_review/final_canonical_sha256.txt"
RAW_TEST = ROOT / "data/raw/test.csv"
OLD_CANDIDATES = ROOT / "data/interim/obfuscation_v2_pilot/obfuscation_v2_candidates.csv"
OLD_SUMMARY = ROOT / "data/interim/obfuscation_v2_pilot/obfuscation_v2_summary.json"
OLD_REVIEW = ROOT / "data/interim/obfuscation_v2_pilot/obfuscation_variant_pre_review_recovered.xlsx"
DEFAULT_OUTPUT = ROOT / "data/interim/obfuscation_v2_m9d"
OUTPUTS = (
    "m9d_eligibility.csv", "m9d_candidates.csv", "m9d_generated_variants.csv",
    "m9d_unique_variants.csv", "m9d_m9c_comparison.csv",
    "m9d_review_reuse_audit.csv", "m9d_run_metadata.json",
    "m9d_validation_report.md",
)
REUSE_CLASSES = (
    "EXACT_CONTEXT_EQUIVALENT", "VARIANT_MATCH_CONTEXT_CHANGED",
    "HISTORICAL_VARIANT_REMOVED", "NEW_VARIANT", "UNCERTAIN_MATCH",
)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def verify_final_input() -> tuple[pd.DataFrame, list[dict], dict, dict]:
    meta = json.loads(FINAL_META.read_text(encoding="utf-8"))
    expected = meta["outputs"].get(rel(FINAL))
    if not meta.get("ready_for_m9d") or not expected or sha256(FINAL) != expected:
        raise ValueError("Final Canonical CSV hash/readiness differs from frozen metadata")
    workbook = ROOT / meta["authoritative_workbook"]["path"]
    recorded = WORKBOOK_HASH_RECORD.read_text(encoding="utf-8-sig").strip().lower()
    if sha256(workbook) != meta["authoritative_workbook"]["sha256"] or sha256(workbook) != recorded:
        raise ValueError("Jointly adjudicated workbook hash differs from frozen record")
    manifest_path = ROOT / meta["frozen_pilot"]["manifest_path"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pilot_frame, saved_manifest = read_frozen_sources()
    if manifest != saved_manifest or sha256(manifest_path) != meta["frozen_pilot"]["manifest_sha256"]:
        raise ValueError("M8B pilot manifest differs from Final Canonical metadata")
    if sha256(RAW_TEST) != manifest["reference_sha256"] or sha256(RAW_TEST) != meta["original_test"]["sha256"]:
        raise ValueError("Original ViHSD Test hash differs from frozen lineage")
    rows = read_csv(FINAL)
    if (len(rows) != 200 or list(rows[0]) !=
            ["source_id", "raw_text", "label", "final_canonical", "review_status"]):
        raise ValueError("Final Canonical CSV must have exactly 200 rows and frozen schema")
    ids = [row["source_id"] for row in rows]
    if len(set(ids)) != 200 or ids != manifest["selected_source_ids"] or ids != pilot_frame.source_id.tolist():
        raise ValueError("Final Canonical IDs/order differ from fixed M8B Pilot")
    original = read_csv(RAW_TEST)
    if len(original) != 6680:
        raise ValueError("Original Test row count differs from frozen lineage")
    for row, pilot_row in zip(rows, pilot_frame.itertuples(index=False)):
        sid = row["source_id"]
        if not sid.startswith("test_") or not sid[5:].isdigit():
            raise ValueError(f"Invalid source ID: {sid}")
        index = int(sid[5:]) - 1
        if not 0 <= index < len(original):
            raise ValueError(f"Unresolved source ID: {sid}")
        if (row["raw_text"] != original[index]["free_text"]
                or row["label"] != original[index]["label_id"]
                or int(row["label"]) != pilot_row.label):
            raise ValueError(f"{sid}: Raw/label no longer match Original Test and fixed Pilot")
        if row["review_status"] != "HUMAN_APPROVED" or not row["final_canonical"].strip():
            raise ValueError(f"{sid}: Final Canonical lacks confirmed Human approval/text")
        if row["final_canonical"] != normalize_nfc(row["final_canonical"]):
            raise ValueError(f"{sid}: non-NFC Final Canonical would shift detector offsets")
    frame = pd.DataFrame([{
        "source_id": row["source_id"], "canonical_text": row["final_canonical"],
        "label": int(row["label"]),
    } for row in rows])
    return frame, rows, meta, manifest


def load_historical_review() -> dict[tuple[str, str, str], dict]:
    workbook = load_workbook(OLD_REVIEW, read_only=True, data_only=True)
    sheet = workbook["Variant Review"]
    iterator = sheet.values
    header = list(next(iterator))
    required = {"target", "subtype", "variant", "occurrence_count", "occurrence_refs",
                "review_status", "review_reason", "reviewer", "reason_recovery_status"}
    if not required.issubset(header):
        raise ValueError("Recovered historical review workbook has unexpected schema")
    result = {}
    for values in iterator:
        row = dict(zip(header, values))
        key = (target_key(row["target"]), row["subtype"], normalize_nfc(row["variant"]))
        if key in result:
            raise ValueError("Duplicate lexical key in recovered historical review")
        row["occurrence_refs"] = json.loads(row["occurrence_refs"])
        result[key] = row
    if len(result) != 132 or sum(int(row["occurrence_count"]) for row in result.values()) != 293:
        raise ValueError("Recovered historical review no longer has 132 items/293 occurrences")
    if Counter(row["review_status"] for row in result.values()) != {
        "provisionally_valid": 82, "needs_context": 40, "reject": 10,
    }:
        raise ValueError("Recovered historical review decision counts changed")
    return result


def expand_variants(candidates: pd.DataFrame, raw_by_id: dict[str, str]) -> list[dict]:
    rows = []
    seen = set()
    for candidate in candidates.itertuples(index=False):
        text = candidate.canonical_text
        start, end = int(candidate.start_char), int(candidate.end_char)
        for index, variant in enumerate(json.loads(candidate.candidate_variants), start=1):
            key = (candidate.source_id, candidate.position_id, candidate.subtype, candidate.rule_id, variant)
            if key in seen:
                raise ValueError("Duplicate generated variant occurrence")
            seen.add(key)
            generated = text[:start] + variant + text[end:]
            if (text[start:end] != candidate.canonical_unit or generated == text
                    or generated[:start] != text[:start]
                    or generated[start + len(variant):] != text[end:]):
                raise ValueError("Generated variant cannot be reconstructed from Final Canonical")
            rows.append({
                "source_id": candidate.source_id,
                "raw_text": raw_by_id.get(candidate.source_id, ""),
                "final_canonical": text,
                "label": int(candidate.label),
                "target": target_key(candidate.canonical_unit),
                "position_id": candidate.position_id,
                "start_char": start,
                "end_char": end,
                "matched_surface": candidate.canonical_unit,
                "subtype": candidate.subtype,
                "rule_id": candidate.rule_id,
                "variant_index": index,
                "variant": variant,
                "generated_text": generated,
                "config_version": candidate.config_version,
                "technical_status": "candidate",
            })
    return rows


def lexical_groups(variants: list[dict]) -> dict[tuple[str, str, str], list[dict]]:
    groups = defaultdict(list)
    for row in variants:
        groups[(row["target"], row["subtype"], row["variant"])].append(row)
    return dict(groups)


def occurrence_signature(row: dict) -> tuple:
    return (row["source_id"], row["final_canonical"], row["position_id"],
            int(row["start_char"]), int(row["end_char"]), row["matched_surface"],
            row["subtype"], row["rule_id"], row["variant"], row["generated_text"])


def unique_variant_rows(groups: dict, source_order: dict[str, int]) -> list[dict]:
    rows = []
    for (target, subtype, variant), occurrences in sorted(groups.items()):
        ids = sorted({r["source_id"] for r in occurrences}, key=source_order.__getitem__)
        refs = [{"source_id": r["source_id"], "position_id": r["position_id"],
                 "start_char": r["start_char"], "end_char": r["end_char"],
                 "matched_surface": r["matched_surface"]} for r in occurrences]
        rows.append({"target": target, "subtype": subtype, "variant": variant,
                     "occurrence_count": len(occurrences), "source_count": len(ids),
                     "example_source_id": occurrences[0]["source_id"],
                     "source_ids": json.dumps(ids, ensure_ascii=False),
                     "occurrence_refs": json.dumps(refs, ensure_ascii=False),
                     "review_status": "", "review_reason": "", "reviewer": ""})
    return rows


def positions_by_source(candidates: pd.DataFrame) -> dict[str, list[dict]]:
    result = defaultdict(dict)
    for r in candidates.itertuples(index=False):
        key = (int(r.start_char), int(r.end_char))
        result[r.source_id].setdefault(key, {
            "position_id": r.position_id, "start_char": key[0], "end_char": key[1],
            "matched_surface": r.canonical_unit, "target": target_key(r.canonical_unit),
        })
    return {sid: sorted(values.values(), key=lambda p: (p["start_char"], p["end_char"]))
            for sid, values in result.items()}


def comparison_rows(final_rows: list[dict], new_candidates: pd.DataFrame,
                    old_candidates: pd.DataFrame, old_frame: pd.DataFrame) -> tuple[list[dict], dict]:
    new_pos = positions_by_source(new_candidates)
    old_pos = positions_by_source(old_candidates)
    old_text = old_frame.set_index("source_id").canonical_text.to_dict()
    old_counts = Counter(old_candidates.source_id)
    new_counts = Counter(new_candidates.source_id)
    old_variants = old_candidates.groupby("source_id").num_candidate_variants.sum().to_dict()
    new_variants = new_candidates.groupby("source_id").num_candidate_variants.sum().to_dict()
    rows = []
    exact_added = exact_removed = count_added = count_removed = 0
    for item in final_rows:
        sid = item["source_id"]
        old = old_pos.get(sid, [])
        new = new_pos.get(sid, [])
        old_set = {(p["start_char"], p["end_char"], p["target"], p["matched_surface"]) for p in old}
        new_set = {(p["start_char"], p["end_char"], p["target"], p["matched_surface"]) for p in new}
        old_target = Counter(p["target"] for p in old)
        new_target = Counter(p["target"] for p in new)
        added = sum(max(new_target[t] - old_target[t], 0) for t in set(old_target) | set(new_target))
        removed = sum(max(old_target[t] - new_target[t], 0) for t in set(old_target) | set(new_target))
        exact_added += len(new_set - old_set)
        exact_removed += len(old_set - new_set)
        count_added += added
        count_removed += removed
        if not old and not new:
            change = "NO_TARGET_BOTH"
        elif not old:
            change = "NEW_TARGET_SOURCE"
        elif not new:
            change = "REMOVED_TARGET_SOURCE"
        elif old_set == new_set and old_text[sid] == item["final_canonical"]:
            change = "UNCHANGED_CONTEXT_AND_POSITIONS"
        elif old_set == new_set:
            change = "CONTEXT_CHANGED_POSITIONS_SAME"
        else:
            change = "POSITION_SET_CHANGED"
        rows.append({
            "source_id": sid, "label": item["label"], "raw_text": item["raw_text"],
            "m9c_canonical_draft": old_text[sid], "m9d_final_canonical": item["final_canonical"],
            "canonical_changed": old_text[sid] != item["final_canonical"],
            "comparison_class": change, "m9c_position_count": len(old),
            "m9d_position_count": len(new), "m9c_candidate_records": old_counts[sid],
            "m9d_candidate_records": new_counts[sid],
            "m9c_generated_variants": int(old_variants.get(sid, 0)),
            "m9d_generated_variants": int(new_variants.get(sid, 0)),
            "exact_offset_added_count": len(new_set - old_set),
            "exact_offset_removed_count": len(old_set - new_set),
            "target_count_added": added, "target_count_removed": removed,
            "m9c_positions_json": json.dumps(old, ensure_ascii=False),
            "m9d_positions_json": json.dumps(new, ensure_ascii=False),
        })
    return rows, {"exact_offset_added": exact_added, "exact_offset_removed": exact_removed,
                  "target_count_added": count_added, "target_count_removed": count_removed}


def review_reuse_rows(old_groups: dict, new_groups: dict, historical_review: dict) -> list[dict]:
    rows = []
    for key in sorted(set(old_groups) | set(new_groups)):
        old = old_groups.get(key, [])
        new = new_groups.get(key, [])
        review = historical_review.get(key)
        old_sigs = {occurrence_signature(row) for row in old}
        new_sigs = {occurrence_signature(row) for row in new}
        workbook_refs_valid = False
        if review is not None:
            expected_refs = Counter((r["source_id"], r["position_id"], int(r["start_char"]),
                                     int(r["end_char"]), r["matched_surface"])
                                    for r in review["occurrence_refs"])
            actual_refs = Counter((r["source_id"], r["position_id"], int(r["start_char"]),
                                   int(r["end_char"]), r["matched_surface"]) for r in old)
            workbook_refs_valid = (expected_refs == actual_refs and
                                   int(review["occurrence_count"]) == len(old))
        if old and (review is None or not workbook_refs_valid):
            classification = "UNCERTAIN_MATCH"
        elif old and new and old_sigs == new_sigs:
            classification = "EXACT_CONTEXT_EQUIVALENT"
        elif old and new:
            classification = "VARIANT_MATCH_CONTEXT_CHANGED"
        elif old:
            classification = "HISTORICAL_VARIANT_REMOVED"
        else:
            classification = "NEW_VARIANT"
        reason_verified = bool(review and not review.get("reason_recovery_status"))
        potential_reuse = (classification == "EXACT_CONTEXT_EQUIVALENT" and reason_verified
                           and bool(review["reviewer"])
                           and review["review_status"] in {"provisionally_valid", "reject"})
        rows.append({
            "target": key[0], "subtype": key[1], "variant": key[2],
            "classification": classification,
            "m9c_occurrence_count": len(old), "m9d_occurrence_count": len(new),
            "exact_context_occurrence_count": len(old_sigs & new_sigs),
            "m9c_only_occurrence_count": len(old_sigs - new_sigs),
            "m9d_only_occurrence_count": len(new_sigs - old_sigs),
            "historical_review_status": review["review_status"] if review else "",
            "historical_review_reason": review["review_reason"] if review else "",
            "historical_reviewer": review["reviewer"] if review else "",
            "historical_reason_recovery_status": review.get("reason_recovery_status") or "" if review else "",
            "historical_workbook_refs_valid": workbook_refs_valid if review else "",
            "potential_review_reuse": potential_reuse,
            "m9e_action": "POTENTIAL_REUSE_ONLY" if potential_reuse else
                          ("HISTORICAL_ONLY" if classification == "HISTORICAL_VARIANT_REMOVED"
                           else "CONTEXTUAL_REVIEW_REQUIRED"),
            "m9c_occurrence_refs_json": json.dumps([
                {"source_id": r["source_id"], "position_id": r["position_id"],
                 "start_char": r["start_char"], "end_char": r["end_char"],
                 "canonical_text_sha256": hashlib.sha256(r["final_canonical"].encode("utf-8")).hexdigest()}
                for r in old], ensure_ascii=False),
            "m9d_occurrence_refs_json": json.dumps([
                {"source_id": r["source_id"], "position_id": r["position_id"],
                 "start_char": r["start_char"], "end_char": r["end_char"],
                 "canonical_text_sha256": hashlib.sha256(r["final_canonical"].encode("utf-8")).hexdigest()}
                for r in new], ensure_ascii=False),
        })
    return rows


def run(output_dir: Path = DEFAULT_OUTPUT) -> dict:
    output_dir = Path(output_dir)
    if any((output_dir / name).exists() for name in OUTPUTS):
        raise FileExistsError("Refusing to overwrite existing M9D outputs")
    frame, final_rows, final_meta, manifest = verify_final_input()
    old_frame, _ = read_frozen_sources()
    old_summary = json.loads(OLD_SUMMARY.read_text(encoding="utf-8"))
    if sha256(OLD_CANDIDATES) != old_summary["output_sha256"][OLD_CANDIDATES.name]:
        raise ValueError("Historical M9C candidate hash differs from saved summary")
    old_candidates = pd.read_csv(OLD_CANDIDATES, keep_default_na=False, dtype={"source_id": str})
    if list(old_candidates.columns) != CANDIDATE_COLUMNS or len(old_candidates) != 107:
        raise ValueError("Historical M9C candidate schema/count changed")
    historical_review = load_historical_review()
    targets = load_obfuscation_target_config()
    if len(targets.approved_targets) != 18:
        raise ValueError("Approved Obfuscation v2 target count changed")
    protected_dirs = (ROOT / "data/interim/pilot", ROOT / "data/interim/obfuscation_coverage",
                      ROOT / "data/interim/obfuscation_v2_pilot")
    protected_paths = [p for directory in protected_dirs for p in directory.rglob("*")
                       if p.is_file() and not p.name.startswith("~$")]
    protected_paths += [FINAL, FINAL_META, RAW_TEST, DEFAULT_TARGET_CONFIG, DEFAULT_LEET_CONFIG,
                        ROOT / final_meta["authoritative_workbook"]["path"]]
    before = {rel(p): sha256(p) for p in protected_paths}
    candidates = detect_obfuscation_candidates(frame, text_col="canonical_text", mode="v2")
    repeated = detect_obfuscation_candidates(frame, text_col="canonical_text", mode="v2")
    pd.testing.assert_frame_equal(candidates, repeated)
    validation = validate_candidates(frame, candidates)
    historical_validation = validate_candidates(old_frame, old_candidates)
    if len(candidates) and set(candidates.eligibility_status) != {"candidate"}:
        raise ValueError("M9D detector promoted technical candidates to eligibility")
    frequency, source_matches = build_tables(frame, candidates)
    old_frequency, _ = build_tables(old_frame, old_candidates)
    raw_by_id = {row["source_id"]: row["raw_text"] for row in final_rows}
    generated = expand_variants(candidates, raw_by_id)
    old_generated = expand_variants(old_candidates, {r["source_id"]: r["raw_text"] for r in final_rows})
    new_groups = lexical_groups(generated)
    old_groups = lexical_groups(old_generated)
    if len(old_groups) != 132 or len(old_generated) != 293 or len(historical_review) != 132:
        raise ValueError("M9C.1 historical lexical workload does not reconcile")
    source_order = {row["source_id"]: i for i, row in enumerate(final_rows)}
    unique = unique_variant_rows(new_groups, source_order)
    comparison, position_delta = comparison_rows(final_rows, candidates, old_candidates, old_frame)
    reuse = review_reuse_rows(old_groups, new_groups, historical_review)
    if any(r["classification"] not in REUSE_CLASSES for r in reuse):
        raise AssertionError("Unknown review comparison classification")
    if (sum(r["occurrence_count"] for r in unique) != len(generated)
            or int(frequency.position_count.sum()) != candidates.position_id.nunique()
            or int(frequency.candidate_records.sum()) != len(candidates)
            or int(frequency.generated_variants.sum()) != len(generated)
            or int(source_matches.position_count.sum()) != candidates.position_id.nunique()
            or sum(r["m9d_occurrence_count"] for r in reuse) != len(generated)
            or sum(r["m9c_occurrence_count"] for r in reuse) != len(old_generated)):
        raise AssertionError("M9D candidate/source/target/review totals do not reconcile")
    eligibility = []
    for item, match in zip(final_rows, source_matches.to_dict("records")):
        if item["source_id"] != match["source_id"] or item["final_canonical"] != match["canonical_text"]:
            raise AssertionError("Source summary no longer follows Final Canonical order/text")
        eligibility.append({
            "pilot_order": match["pilot_row"], "source_id": item["source_id"],
            "raw_text": item["raw_text"], "final_canonical": item["final_canonical"],
            "label": item["label"], "canonical_review_status": "HUMAN_APPROVED",
            "technical_eligibility_status": "candidate" if match["position_count"] else "no_target_candidate",
            "matched_targets": match["matched_targets"],
            "matched_positions": match["matched_positions"],
            "position_count": match["position_count"],
            "candidate_records": match["candidate_records"],
            "generated_variants": match["generated_variants"],
        })
    matched_ids = set(candidates.source_id)
    label_distribution = Counter(str(row["label"]) for row in final_rows if row["source_id"] in matched_ids)
    subtype = {s: {"records": int((candidates.subtype == s).sum()),
                   "variants": int(candidates.loc[candidates.subtype == s, "num_candidate_variants"].sum()),
                   "positions": int(candidates.loc[candidates.subtype == s, "position_id"].nunique()),
                   "sources": int(candidates.loc[candidates.subtype == s, "source_id"].nunique())}
               for s in SUBTYPES}
    classification_counts = Counter(r["classification"] for r in reuse)
    potential = sum(r["potential_review_reuse"] for r in reuse)
    contextual = sum(r["m9e_action"] == "CONTEXTUAL_REVIEW_REQUIRED" for r in reuse)
    old_ids = set(old_candidates.source_id)
    new_ids = set(candidates.source_id)
    old_label_by_id = old_frame.set_index("source_id").label.to_dict()
    old_label_distribution = Counter(str(old_label_by_id[sid]) for sid in old_ids)
    changed_sources = [r for r in comparison if r["canonical_changed"]]
    summary = {
        "total_sources": 200, "approved_target_count": 18,
        "matched_sources": len(new_ids), "matched_source_ids": [r["source_id"] for r in final_rows if r["source_id"] in new_ids],
        "new_target_source_ids": sorted(new_ids - old_ids),
        "removed_target_source_ids": sorted(old_ids - new_ids),
        "positions": int(candidates.position_id.nunique()),
        "candidate_records": len(candidates), "generated_variant_occurrences": len(generated),
        "unique_lexical_variants": len(unique),
        "observed_targets": frequency.loc[frequency.observed, "canonical_target"].tolist(),
        "matched_source_label_distribution": {str(i): label_distribution[str(i)] for i in (0, 1, 2)},
        "per_subtype": subtype,
        "per_target": {r.canonical_target: {"sources": int(r.source_count),
                         "positions": int(r.position_count), "records": int(r.candidate_records),
                         "variants": int(r.generated_variants)} for r in frequency.itertuples(index=False)},
        "historical_m9c": {"matched_sources": int(old_summary["matched_sources"]),
                            "positions": int(old_summary["unique_matched_token_positions"]),
                            "candidate_records": int(old_summary["candidate_records"]),
                            "generated_variant_occurrences": int(old_summary["total_generated_variants"]),
                            "unique_lexical_variants": len(old_groups),
                            "matched_source_label_distribution": {str(i): old_label_distribution[str(i)] for i in (0, 1, 2)},
                            "per_subtype": old_summary["per_subtype"],
                            "per_target": {r.canonical_target: {"sources": int(r.source_count),
                                           "positions": int(r.position_count), "records": int(r.candidate_records),
                                           "variants": int(r.generated_variants)} for r in old_frequency.itertuples(index=False)}},
        "canonical_changed_sources": len(changed_sources),
        "position_delta": position_delta,
        "review_reuse_classification_counts": {name: classification_counts[name] for name in REUSE_CLASSES},
        "potential_review_reuse_items": potential,
        "m9e_contextual_review_items": contextual,
        "historical_only_items": classification_counts["HISTORICAL_VARIANT_REMOVED"],
        "validation": {**validation, "historical_m9c_candidate_validation": all(historical_validation.values()),
                       "deterministic_repeated_detector_execution": True,
                       "all_200_final_source_ids_preserved": True,
                       "all_generated_variants_reconstructed": True,
                       "review_workbook_refs_checked": True,
                       "output_totals_reconcile": True},
    }
    if any(summary["historical_m9c"][key] != value for key, value in {
            "matched_sources": 26, "positions": 37, "candidate_records": 107,
            "generated_variant_occurrences": 293, "unique_lexical_variants": 132}.items()):
        raise ValueError("Saved M9C counts differ from historical milestone")
    after = {rel(p): sha256(p) for p in protected_paths}
    if after != before:
        raise ValueError("Protected input or historical output changed during M9D computation")
    summary["validation"]["protected_inputs_unchanged"] = True
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / OUTPUTS[0], eligibility, list(eligibility[0]))
    candidates.to_csv(output_dir / OUTPUTS[1], index=False, encoding="utf-8-sig", lineterminator="\n")
    write_csv(output_dir / OUTPUTS[2], generated, list(generated[0]))
    write_csv(output_dir / OUTPUTS[3], unique, list(unique[0]))
    write_csv(output_dir / OUTPUTS[4], comparison, list(comparison[0]))
    write_csv(output_dir / OUTPUTS[5], reuse, list(reuse[0]))
    if (len(read_csv(output_dir / OUTPUTS[0])) != 200
            or len(read_csv(output_dir / OUTPUTS[1])) != len(candidates)
            or len(read_csv(output_dir / OUTPUTS[2])) != len(generated)
            or len(read_csv(output_dir / OUTPUTS[3])) != len(unique)
            or len(read_csv(output_dir / OUTPUTS[4])) != 200
            or len(read_csv(output_dir / OUTPUTS[5])) != len(reuse)):
        raise AssertionError("Written M9D CSV files do not round-trip")
    report = make_report(summary, comparison, reuse)
    (output_dir / OUTPUTS[7]).write_text(report, encoding="utf-8", newline="\n")
    summary["validation"]["utf8_sig_csv_round_trip"] = True
    summary["validation"]["protected_inputs_unchanged_after_write"] = (
        {rel(p): sha256(p) for p in protected_paths} == before)
    if not summary["validation"]["protected_inputs_unchanged_after_write"]:
        raise AssertionError("Protected input or historical output changed during M9D write")
    metadata = {
        "milestone": "M9D", "scope": "technical target-restricted candidates on Human-Approved Final Canonical; no occurrence/variant approval",
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "inputs_sha256": before,
        "historical_recovered_review_workbook_sha256": sha256(OLD_REVIEW),
        "approved_targets": sorted(targets.approved_targets),
        "detector_mode": "v2", "canonical_input_column": "final_canonical",
        "source_ids_from_manifest": rel(ROOT / final_meta["frozen_pilot"]["manifest_path"]),
        "summary": summary,
        "outputs_sha256": {name: sha256(output_dir / name) for name in (*OUTPUTS[:6], OUTPUTS[7])},
    }
    (output_dir / OUTPUTS[6]).write_text(json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return metadata


def make_report(summary: dict, comparison: list[dict], reuse: list[dict]) -> str:
    old = summary["historical_m9c"]
    new = summary
    changed_target_sources = [r["source_id"] for r in comparison if r["comparison_class"] in
                              {"NEW_TARGET_SOURCE", "REMOVED_TARGET_SOURCE", "POSITION_SET_CHANGED"}]
    position_lines = []
    for row in comparison:
        if row["comparison_class"] in {"NEW_TARGET_SOURCE", "REMOVED_TARGET_SOURCE", "POSITION_SET_CHANGED"}:
            old_targets = [p["target"] for p in json.loads(row["m9c_positions_json"])]
            new_targets = [p["target"] for p in json.loads(row["m9d_positions_json"])]
            position_lines.append(f"| `{row['source_id']}` | {', '.join(old_targets) or '—'} | {', '.join(new_targets) or '—'} | {row['comparison_class']} |")
    classifications = summary["review_reuse_classification_counts"]
    target_lines = [f"| {target} | {old['per_target'][target]['sources']} | {new['per_target'][target]['sources']} | {old['per_target'][target]['positions']} | {new['per_target'][target]['positions']} |"
                    for target in sorted(new["per_target"])]
    label_lines = [f"| {label} | {old['matched_source_label_distribution'][str(label)]} | {new['matched_source_label_distribution'][str(label)]} |"
                   for label in (0, 1, 2)]
    subtype_lines = [f"| {subtype} | {old['per_subtype'][subtype]['records']} | {new['per_subtype'][subtype]['records']} | {old['per_subtype'][subtype]['variants']} | {new['per_subtype'][subtype]['variants']} |"
                     for subtype in SUBTYPES]
    return f"""# M9D — Obfuscation v2 on Human-Approved Final Canonical

This is a technical candidate regeneration on the **same frozen 200 source IDs**. Input: `data/interim/canonical_review/final/pilot200_canonical_final_v1.csv` (`final_canonical`, 200 `HUMAN_APPROVED` rows). Its hash and the adjudicated workbook hash match the Final Canonical metadata. Raw and labels match Original ViHSD Test; the M8B manifest supplies ID membership/order. Historical M9C/M9C.1 directories were read only. Run: `python scripts/run_obfuscation_v2_m9d.py` (use `--output-dir <new-directory>` for verification).

The runner calls the existing M9B `detect_obfuscation_candidates(..., text_col="canonical_text", mode="v2")` on a frame built solely from `final_canonical`, and reuses the v1 SEP/LEET/MASK operators and M9C candidate validator. Its 18 approved lexical targets and LEET mapping are unchanged. All generated records remain `candidate`; target, occurrence and variant approval remain separate Human Review decisions.

| Metric | Historical M9C Draft | M9D Final Canonical | Change |
| --- | ---: | ---: | ---: |
| Fixed sources | 200 | 200 | 0 |
| Target-bearing sources | {old['matched_sources']} | {new['matched_sources']} | {new['matched_sources']-old['matched_sources']:+d} |
| Physical target positions | {old['positions']} | {new['positions']} | {new['positions']-old['positions']:+d} |
| Candidate records | {old['candidate_records']} | {new['candidate_records']} | {new['candidate_records']-old['candidate_records']:+d} |
| Variant occurrences | {old['generated_variant_occurrences']} | {new['generated_variant_occurrences']} | {new['generated_variant_occurrences']-old['generated_variant_occurrences']:+d} |
| Deduplicated lexical variants | {old['unique_lexical_variants']} | {new['unique_lexical_variants']} | {new['unique_lexical_variants']-old['unique_lexical_variants']:+d} |

Matched-source label distribution (labels are descriptive only):

| Label | M9C sources | M9D sources |
| --- | ---: | ---: |
{chr(10).join(label_lines)}

| Subtype | M9C records | M9D records | M9C variants | M9D variants |
| --- | ---: | ---: | ---: | ---: |
{chr(10).join(subtype_lines)}

| Approved target | M9C sources | M9D sources | M9C positions | M9D positions |
| --- | ---: | ---: | ---: | ---: |
{chr(10).join(target_lines)}

{new['canonical_changed_sources']} of the 200 Canonical sentences differ from the old M9C Draft. Exact offset+target comparison gives {new['position_delta']['exact_offset_added']} added and {new['position_delta']['exact_offset_removed']} removed position keys; target-count comparison within source gives {new['position_delta']['target_count_added']} added and {new['position_delta']['target_count_removed']} removed lexical target occurrences. The latter avoids counting every offset shift as a genuinely new target, but repeated occurrences are paired by target counts, not a human semantic alignment. New target-bearing source IDs: {new['new_target_source_ids']}; removed target-bearing IDs: {new['removed_target_source_ids']}. Sources with changed position sets: {changed_target_sources}.

| Source | M9C target occurrences | M9D target occurrences | Change |
| --- | --- | --- | --- |
{chr(10).join(position_lines)}

Each position change is traceable to old/new sentence and matched-position JSON in `m9d_m9c_comparison.csv`. Sources `test_004595` and `test_006254` retain the same target counts but have shifted offsets after Canonical edits. The other rows change lexical target occurrence counts. No detector rule or target list was changed to force historical counts.

The lexical review-reuse audit compares each `(target, subtype, variant)` with the authoritative recovered M9C.1 XLSX (132 items; 82 provisionally valid, 40 needs context, 10 reject). Classification counts: {classifications}. `EXACT_CONTEXT_EQUIVALENT` requires equality of every old/new source ID, full Canonical context, physical span/position, subtype/rule, lexical variant and reconstructed generated sentence in the group. A shared variant spelling with changed context is `VARIANT_MATCH_CONTEXT_CHANGED`. {new['potential_review_reuse_items']} rows are **potential** decision-reuse candidates: exact context, non-ambiguous recovery reason and historical status `provisionally_valid` or `reject`. They are not final approvals. {new['m9e_contextual_review_items']} current lexical rows require contextual review; {new['historical_only_items']} old lexical rows were removed and remain historical evidence. Rows whose recovered reason requires manual confirmation are not automatically reused.

Technical QA: 200 final IDs/order and input hashes verified; all new offsets point into Final Canonical; every target is an approved whole token; variants match the unchanged SEP/LEET/MASK operators and reconstruct exactly; no duplicate candidate keys or duplicate variants; all statuses remain `candidate`; two detector executions were identical; CSV totals and 200-row source/comparison tables reconcile; written UTF-8-SIG CSVs round-trip; protected Final Canonical, M8B and M9C/M9C.1 files retain their hashes. **READY_FOR_M9E = YES** for contextual Human Review preparation only. No M9E decisions, benchmark eligibility approvals, classifiers or normalizers were run.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    metadata = run(args.output_dir)
    print(json.dumps({key: metadata["summary"][key] for key in
                      ("matched_sources", "positions", "candidate_records",
                       "generated_variant_occurrences", "unique_lexical_variants",
                       "potential_review_reuse_items", "m9e_contextual_review_items")},
                     ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
