"""Deduplicate M9C Obfuscation variants into lexical Human Review tasks.

Target keys are NFC/casefold; variant surfaces remain case-sensitive and NFC.
No review decision is inferred from candidate status, count, or subtype.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eligibility.candidate_utils import CANDIDATE_COLUMNS


DEFAULT_INPUT = ROOT / "data/interim/obfuscation_v2_pilot/obfuscation_v2_candidates.csv"
DEFAULT_OUTPUT = ROOT / "data/interim/obfuscation_v2_pilot/obfuscation_variant_pre_review.csv"
SUBTYPE_ORDER = {"OBF_SEP": 0, "OBF_SUB_LEET": 1, "OBF_MASK": 2}
OUTPUT_COLUMNS = [
    "target", "subtype", "variant", "occurrence_count", "example_source_id",
    "review_status", "review_reason", "reviewer",
    "source_count", "source_ids", "occurrence_refs",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def prepare(input_path: Path = DEFAULT_INPUT, output_path: Path = DEFAULT_OUTPUT) -> dict:
    input_path, output_path = Path(input_path), Path(output_path)
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing review file: {output_path}")
    input_hash = sha256(input_path)
    groups = {}
    record_keys = set()
    input_records = 0
    input_variants = 0
    with input_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != CANDIDATE_COLUMNS:
            raise ValueError("M9C candidate CSV does not have the common candidate schema")
        for record in reader:
            input_records += 1
            if (record["phenomenon"] != "obfuscation"
                    or record["subtype"] not in SUBTYPE_ORDER
                    or record["eligibility_status"] != "candidate"
                    or record["config_version"] != "v2"):
                raise ValueError(f"Unexpected candidate record at CSV row {input_records + 1}")
            source_id, position_id = record["source_id"], record["position_id"]
            if not source_id or not position_id:
                raise ValueError("Missing source_id or position_id")
            record_key = (position_id, record["subtype"], record["rule_id"])
            if record_key in record_keys:
                raise ValueError(f"Duplicate candidate record key: {record_key}")
            record_keys.add(record_key)
            text = nfc(record["canonical_text"])
            start, end = int(record["start_char"]), int(record["end_char"])
            surface = record["canonical_unit"]
            if (text != record["canonical_text"] or surface != nfc(surface)
                    or not 0 <= start < end <= len(text) or text[start:end] != surface):
                raise ValueError(f"Invalid NFC surface or offsets at CSV row {input_records + 1}")
            target = nfc(surface.casefold())
            variants = json.loads(record["candidate_variants"])
            if (not isinstance(variants, list) or not variants
                    or len(variants) != int(record["num_candidate_variants"])
                    or any(not isinstance(v, str) or not v for v in variants)
                    or len(variants) != len(set(variants))):
                raise ValueError(f"Invalid variant list at CSV row {input_records + 1}")
            for raw_variant in variants:
                variant = nfc(raw_variant)
                key = (target, record["subtype"], variant)
                group = groups.setdefault(key, {"refs": [], "seen_positions": set(), "source_ids": []})
                occurrence_key = (source_id, position_id)
                if occurrence_key in group["seen_positions"]:
                    raise ValueError(f"Duplicate variant occurrence: {key}, {occurrence_key}")
                group["seen_positions"].add(occurrence_key)
                group["refs"].append({
                    "source_id": source_id,
                    "position_id": position_id,
                    "start_char": start,
                    "end_char": end,
                    "matched_surface": surface,
                })
                if source_id not in group["source_ids"]:
                    group["source_ids"].append(source_id)
                input_variants += 1

    if input_records == 0 or input_variants == 0:
        raise ValueError("No technical Obfuscation variants found")
    rows = []
    for target, subtype, variant in sorted(
        groups, key=lambda key: (key[0], SUBTYPE_ORDER[key[1]], key[2])
    ):
        group = groups[(target, subtype, variant)]
        refs = group["refs"]
        rows.append({
            "target": target,
            "subtype": subtype,
            "variant": variant,
            "occurrence_count": len(refs),
            "example_source_id": refs[0]["source_id"],
            "source_count": len(group["source_ids"]),
            "source_ids": json.dumps(group["source_ids"], ensure_ascii=False),
            "occurrence_refs": json.dumps(refs, ensure_ascii=False),
            "review_status": "",
            "review_reason": "",
            "reviewer": "",
        })
    if sum(row["occurrence_count"] for row in rows) != input_variants:
        raise AssertionError("Deduplicated frequency does not reconcile with input variants")
    if sha256(input_path) != input_hash:
        raise AssertionError("Candidate CSV changed during pre-review preparation")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    by_subtype = Counter(row["subtype"] for row in rows)
    by_target = Counter(row["target"] for row in rows)
    return {
        "input_records": input_records,
        "input_generated_variants": input_variants,
        "total_review_workload": len(rows),
        "unique_variants_per_subtype": {
            subtype: by_subtype[subtype] for subtype in SUBTYPE_ORDER
        },
        "variants_per_target": dict(sorted(by_target.items())),
        "frequency_sum": sum(row["occurrence_count"] for row in rows),
        "source_sha256_before_after_equal": sha256(input_path) == input_hash,
        "output_sha256": sha256(output_path),
        "output": str(output_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    print(json.dumps(prepare(args.input, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
