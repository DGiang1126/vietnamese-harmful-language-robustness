"""Validate M9D outputs and prepare read-only M9E workbook rows.

The JSON produced here is a temporary build input. Human decision columns are
always blank; M9C.1 decisions appear only in explicitly historical columns.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
M9D = ROOT / "data/interim/obfuscation_v2_m9d"
META = M9D / "m9d_run_metadata.json"
HISTORICAL = ROOT / "data/interim/obfuscation_v2_pilot/obfuscation_variant_pre_review_recovered.xlsx"
DEFAULT_JSON = ROOT / "tmp/m9e_review_build_input.json"
NAMES = (
    "m9d_eligibility.csv", "m9d_candidates.csv", "m9d_generated_variants.csv",
    "m9d_unique_variants.csv", "m9d_review_reuse_audit.csv", "m9d_m9c_comparison.csv",
)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def lexical_tuple(row: dict) -> tuple[str, str, str]:
    return row["target"], row["subtype"], row["variant"]


def load_historical() -> dict[tuple[str, str, str], dict]:
    workbook = load_workbook(HISTORICAL, read_only=True, data_only=True)
    iterator = workbook["Variant Review"].values
    columns = list(next(iterator))
    rows = [dict(zip(columns, values)) for values in iterator]
    result = {(row["target"], row["subtype"], row["variant"]): row for row in rows}
    if len(rows) != 132 or len(result) != 132:
        raise ValueError("Historical M9C.1 review workbook must have 132 unique items")
    return result


def prepare() -> dict:
    metadata = json.loads(META.read_text(encoding="utf-8"))
    expected = metadata["outputs_sha256"]
    input_hashes = {}
    data = {}
    for name in NAMES:
        path = M9D / name
        digest = sha256(path)
        if digest != expected.get(name):
            raise ValueError(f"M9D output SHA-256 mismatch: {name}")
        input_hashes[f"data/interim/obfuscation_v2_m9d/{name}"] = digest
        data[name] = read_csv(path)
    if sha256(HISTORICAL) != metadata["historical_recovered_review_workbook_sha256"]:
        raise ValueError("Historical recovered workbook SHA-256 mismatch")
    input_hashes["data/interim/obfuscation_v2_pilot/obfuscation_variant_pre_review_recovered.xlsx"] = sha256(HISTORICAL)
    input_hashes["data/interim/obfuscation_v2_m9d/m9d_run_metadata.json"] = sha256(META)

    eligibility, candidates, generated, unique, reuse, comparison = (data[name] for name in NAMES)
    summary = metadata["summary"]
    if (len(eligibility) != 200 or len(candidates) != 121 or len(generated) != 330
            or len(unique) != 124 or len(reuse) != 146 or len(comparison) != 200):
        raise ValueError("M9D source row counts differ from frozen run")
    if (summary["matched_sources"] != 27 or summary["positions"] != 42
            or summary["candidate_records"] != 121
            or summary["generated_variant_occurrences"] != 330
            or summary["unique_lexical_variants"] != 124
            or summary["potential_review_reuse_items"] != 8):
        raise ValueError("M9D metadata rollup differs from review-preparation inputs")

    eligible_by_id = {row["source_id"]: row for row in eligibility}
    if len(eligible_by_id) != 200 or len({row["source_id"] for row in comparison}) != 200:
        raise ValueError("M9D fixed-source lineage is incomplete")
    candidate_by_key = {(row["source_id"], row["position_id"], row["subtype"], row["rule_id"]): row
                        for row in candidates}
    if len(candidate_by_key) != 121:
        raise ValueError("M9D candidate keys are not unique")
    unique_by_key = {lexical_tuple(row): row for row in unique}
    current_reuse = {lexical_tuple(row): row for row in reuse if int(row["m9d_occurrence_count"]) > 0}
    if len(unique_by_key) != 124 or len(current_reuse) != 124 or set(unique_by_key) != set(current_reuse):
        raise ValueError("M9D lexical and reuse keys do not reconcile")
    historical = load_historical()
    source_order = {row["source_id"]: int(row["pilot_order"]) for row in eligibility}
    if sorted(source_order.values()) != list(range(1, 201)):
        raise ValueError("M9D eligibility no longer follows fixed Pilot order")

    lexical_headers = [
        "lexical_review_key", "target", "subtype", "variant", "occurrence_count",
        "source_count", "example_source_id", "historical_review_status",
        "historical_review_reason", "historical_reviewer", "historical_reason_recovery_status",
        "reuse_classification", "potential_review_reuse", "m9e_reviewer_decision",
        "m9e_reviewer_reason", "m9e_reviewer", "m9e_review_date",
    ]
    lexical_rows = []
    lexical_id = {}
    for index, key in enumerate(sorted(unique_by_key), start=1):
        item, audit = unique_by_key[key], current_reuse[key]
        old = historical.get(key)
        if (item["review_status"] or item["review_reason"] or item["reviewer"]
                or int(item["occurrence_count"]) != int(audit["m9d_occurrence_count"])):
            raise ValueError(f"M9D lexical item has a decision or inconsistent frequency: {key}")
        if old:
            for audit_key, old_key in (("historical_review_status", "review_status"),
                                       ("historical_review_reason", "review_reason"),
                                       ("historical_reviewer", "reviewer")):
                if audit[audit_key] != (old[old_key] or ""):
                    raise ValueError(f"M9D historical review provenance differs: {key}")
        if audit["potential_review_reuse"] not in {"True", "False"}:
            raise ValueError("Invalid M9D reuse flag")
        if audit["potential_review_reuse"] == "True" and audit["classification"] != "EXACT_CONTEXT_EQUIVALENT":
            raise ValueError("Potential reuse lacks exact context equivalence")
        lex_id = f"LEX{index:03d}"
        lexical_id[key] = lex_id
        lexical_rows.append([
            lex_id, key[0], key[1], key[2], int(item["occurrence_count"]),
            int(item["source_count"]), item["example_source_id"],
            audit["historical_review_status"], audit["historical_review_reason"],
            audit["historical_reviewer"], audit["historical_reason_recovery_status"],
            audit["classification"], audit["potential_review_reuse"] == "True",
            None, None, None, None,
        ])

    occurrence_headers = [
        "occurrence_id", "source_id", "target", "subtype", "lexical_review_key",
        "raw_text", "final_canonical", "generated_variant_sentence", "label",
        "matched_surface", "position_id", "start_char", "end_char", "variant",
        "rule_id", "config_version", "contextual_review_decision",
        "contextual_review_reason", "reviewer", "review_date",
    ]
    occurrences = []
    generated_per_source = Counter()
    lexical_per_source = defaultdict(set)
    subtype_order = {"OBF_SEP": 0, "OBF_SUB_LEET": 1, "OBF_MASK": 2}
    for record in sorted(generated, key=lambda row: (
            source_order[row["source_id"]], int(row["start_char"]),
            subtype_order[row["subtype"]], int(row["variant_index"]), row["variant"])):
        sid = record["source_id"]
        source = eligible_by_id[sid]
        key = lexical_tuple(record)
        candidate_key = sid, record["position_id"], record["subtype"], record["rule_id"]
        candidate = candidate_by_key.get(candidate_key)
        start, end = int(record["start_char"]), int(record["end_char"])
        canonical = source["final_canonical"]
        if (candidate is None or key not in unique_by_key
                or record["raw_text"] != source["raw_text"]
                or record["final_canonical"] != canonical
                or record["label"] != source["label"]
                or candidate["canonical_text"] != canonical
                or candidate["canonical_unit"] != record["matched_surface"]
                or canonical[start:end] != record["matched_surface"]
                or record["variant"] not in json.loads(candidate["candidate_variants"])
                or record["generated_text"] != canonical[:start] + record["variant"] + canonical[end:]
                or record["technical_status"] != "candidate"):
            raise ValueError(f"M9D occurrence lineage/reconstruction mismatch: {sid}")
        generated_per_source[sid] += 1
        lexical_per_source[sid].add(key)
        occurrences.append([
            f"OCC{len(occurrences) + 1:03d}", sid, record["target"], record["subtype"],
            lexical_id[key], record["raw_text"], canonical, record["generated_text"],
            int(record["label"]), record["matched_surface"], record["position_id"],
            start, end, record["variant"], record["rule_id"], record["config_version"],
            None, None, None, None,
        ])
    if len(occurrences) != 330:
        raise ValueError("Expected exactly 330 contextual occurrences")
    lexical_counts = Counter(row[4] for row in occurrences)
    if any(lexical_counts[lexical_id[key]] != int(item["occurrence_count"])
           for key, item in unique_by_key.items()):
        raise ValueError("Lexical occurrence frequencies differ from generated rows")

    reuse_headers = [
        "lexical_review_key", "target", "subtype", "variant", "m9d_occurrence_count",
        "m9c1_review_status", "m9c1_review_reason", "m9c1_reviewer",
        "m9c1_reason_recovery_status", "reuse_classification", "source_ids",
        "reviewer_confirmation", "reviewer_reason", "reviewer", "review_date",
    ]
    reuse_rows = []
    for row in lexical_rows:
        if row[12]:
            key = row[1], row[2], row[3]
            old = historical[key]
            if old["review_status"] not in {"provisionally_valid", "reject"}:
                raise ValueError("Potential reuse has unsupported historical status")
            reuse_rows.append([
                row[0], row[1], row[2], row[3], row[4], row[7], row[8], row[9],
                row[10], row[11], unique_by_key[key]["source_ids"],
                None, None, None, None,
            ])
    if len(reuse_rows) != 8:
        raise ValueError("Expected exactly eight potential historical reuse rows")

    overview_headers = [
        "pilot_order", "source_id", "label", "raw_text", "final_canonical",
        "physical_position_count", "candidate_record_count", "variant_occurrence_count",
        "unique_lexical_variant_count", "contextual_sheet_first_row",
        "contextual_sheet_last_row", "contextual_occurrence_ids",
    ]
    occurrence_rows_by_source = defaultdict(list)
    for sheet_row, row in enumerate(occurrences, start=2):
        occurrence_rows_by_source[row[1]].append((sheet_row, row[0]))
    overview = []
    for source in eligibility:
        sid = source["source_id"]
        if not occurrence_rows_by_source[sid]:
            continue
        refs = occurrence_rows_by_source[sid]
        if len(refs) != int(source["generated_variants"]):
            raise ValueError(f"Source overview variant count differs: {sid}")
        overview.append([
            int(source["pilot_order"]), sid, int(source["label"]), source["raw_text"],
            source["final_canonical"], int(source["position_count"]),
            int(source["candidate_records"]), len(refs), len(lexical_per_source[sid]),
            refs[0][0], refs[-1][0], f"{refs[0][1]}–{refs[-1][1]}",
        ])
    if len(overview) != 27 or sum(row[7] for row in overview) != 330:
        raise ValueError("Source overview does not reconcile to 27 sources/330 occurrences")

    guide = [
        ["Item", "Review instruction"],
        ["Lexical review", "One row per target, subtype and lexical variant. Historical M9C.1 columns are reference only."],
        ["Contextual review", "One row per generated occurrence. Compare Original Raw, Final Canonical and generated sentence before deciding."],
        ["Historical reuse", "Eight exact-context candidates only. Confirm or decline manually; prior status does not populate an M9E decision."],
        ["eligible", "Reviewer confirms a valid controlled Obfuscation variant in this context."],
        ["uncertain", "Recognizability, subtype, meaning or label preservation requires discussion."],
        ["rejected", "Variant fails the operational constraints in this context."],
        ["Technical status", "M9D candidate status is not Human Approval. Target approval, occurrence validity and variant validity are separate."],
        ["Review fields", "All M9E decision, reason, reviewer and date cells start blank."],
        ["Lineage", "Lexical key connects the first two review sheets; Source Overview gives exact Contextual sheet row numbers."],
    ]
    return {
        "sheets": [
            {"name": "Lexical Variant Review", "headers": lexical_headers, "rows": lexical_rows},
            {"name": "Contextual Occurrence Review", "headers": occurrence_headers, "rows": occurrences},
            {"name": "Historical Reuse", "headers": reuse_headers, "rows": reuse_rows},
            {"name": "Source Overview", "headers": overview_headers, "rows": overview},
            {"name": "Review Guide", "headers": guide[0], "rows": guide[1:]},
        ],
        "input_sha256": input_hashes,
        "counts": {"lexical_variants": 124, "contextual_occurrences": 330,
                   "historical_reuse_candidates": 8, "source_overview": 27,
                   "current_items_for_contextual_review": 116},
        "validation": {"m9d_output_hashes_match": True, "historical_workbook_hash_matches": True,
                       "all_occurrences_reconstruct": True, "all_lexical_counts_reconcile": True,
                       "all_review_fields_blank": True, "source_overview_reconciles": True},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_JSON)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Refusing to overwrite existing M9E build input")
    result = prepare()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps(result["counts"], ensure_ascii=True))


if __name__ == "__main__":
    main()
