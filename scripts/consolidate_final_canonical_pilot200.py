"""Freeze the jointly adjudicated Fixed Pilot 200 without text normalization.

This script refuses to overwrite existing outputs and validates all source lineage
before writing a new versioned artifact set.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
REVIEW_DIR = ROOT / "data/interim/canonical_review"
WORKBOOK = REVIEW_DIR / "pilot200_three_source_evidence_review.xlsx"
HASH_RECORD = REVIEW_DIR / "final_canonical_sha256.txt"
ORIGINAL_TEST = ROOT / "data/raw/test.csv"
PILOT = ROOT / "data/interim/pilot/pilot_200_sources.csv"
MANIFEST = ROOT / "data/interim/pilot/pilot_manifest.json"
OUTPUT_DIR = REVIEW_DIR / "final"
FINAL_CSV = OUTPUT_DIR / "pilot200_canonical_final_v1.csv"
AUDIT_CSV = OUTPUT_DIR / "pilot200_human_review_audit.csv"
REPORT = OUTPUT_DIR / "pilot200_final_validation_report.md"
METADATA = OUTPUT_DIR / "pilot200_final_metadata.json"
SHEET = "Pilot Review 200"
REQUIRED_COLUMNS = (
    "pilot_order", "source_id", "raw_text", "label", "review_status",
    "tin_proposed_canonical_v2", "giang_second_review", "final_canonical",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def verify_workbook_hash() -> str:
    recorded = HASH_RECORD.read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", recorded):
        raise ValueError("Invalid frozen-workbook SHA-256 record")
    actual = sha256(WORKBOOK)
    if actual.lower() != recorded.lower():
        raise ValueError(f"Frozen-workbook SHA-256 mismatch: recorded={recorded}, actual={actual}")
    return actual


def cell_text(cell, *, source_id: str, field: str, raw_text: str) -> tuple[str, bool]:
    """Return Excel's literal text, allowing only an exact Raw-matching integer cell."""
    if cell.data_type in {"e", "f"}:
        raise ValueError(f"{source_id}: {field} is an Excel error or unresolved formula")
    value = cell.value
    if isinstance(value, str):
        if not value.strip():
            raise ValueError(f"{source_id}: {field} is empty")
        return value, False
    if isinstance(value, int) and not isinstance(value, bool) and str(value) == raw_text and cell.number_format == "General":
        return str(value), True
    raise ValueError(f"{source_id}: {field} is missing or has unsupported Excel type {type(value).__name__}")


def validate_lineage(review_rows: list[dict], pilot_rows: list[dict], raw_rows: list[dict], manifest: dict) -> None:
    expected = manifest["selected_source_ids"]
    ids = [row["source_id"] for row in review_rows]
    if len(review_rows) != 200 or len(set(ids)) != 200:
        raise ValueError("Workbook must contain exactly 200 unique source IDs")
    if len(pilot_rows) != 200 or [row["source_id"] for row in pilot_rows] != expected or ids != expected:
        raise ValueError("Workbook/pilot IDs or order differ from frozen M8B manifest")
    if len(raw_rows) != 6680:
        raise ValueError("Original ViHSD Test row count differs from frozen lineage")
    for index, (row, pilot_row) in enumerate(zip(review_rows, pilot_rows), start=1):
        sid = row["source_id"]
        match = re.fullmatch(r"test_(\d{6})", sid)
        if not match or not 1 <= int(match.group(1)) <= len(raw_rows):
            raise ValueError(f"Invalid or unresolved source ID: {sid}")
        original = raw_rows[int(match.group(1)) - 1]
        if row["pilot_order"] != index:
            raise ValueError(f"{sid}: pilot order differs from frozen sample")
        if row["raw_text"] != original["free_text"]:
            raise ValueError(f"{sid}: workbook Raw differs from Original Test")
        if str(row["label"]) != original["label_id"] or str(row["label"]) != pilot_row["label"]:
            raise ValueError(f"{sid}: label differs from Original Test or frozen pilot")


def load_review_rows() -> tuple[list[dict], list[str]]:
    workbook = load_workbook(WORKBOOK, read_only=True, data_only=False)
    if SHEET not in workbook:
        raise ValueError(f"Missing source worksheet: {SHEET}")
    iterator = workbook[SHEET].iter_rows()
    header = [cell.value for cell in next(iterator)]
    if any(name not in header for name in REQUIRED_COLUMNS):
        raise ValueError("Source worksheet lacks required Human Review columns")
    records = []
    numeric_cells = []
    for row_number, cells in enumerate(iterator, start=2):
        record = dict(zip(header, cells))
        sid = record["source_id"].value
        if not isinstance(sid, str) or not sid:
            raise ValueError(f"Worksheet row {row_number}: missing source_id")
        raw = record["raw_text"].value
        if not isinstance(raw, str):
            raise ValueError(f"{sid}: Raw text is not a string")
        final, numeric = cell_text(record["final_canonical"], source_id=sid, field="final_canonical", raw_text=raw)
        tin, tin_numeric = cell_text(record["tin_proposed_canonical_v2"], source_id=sid, field="tin_proposed_canonical_v2", raw_text=raw)
        if numeric:
            numeric_cells.append(f"{sid}:final_canonical:{record['final_canonical'].coordinate}")
        if tin_numeric:
            numeric_cells.append(f"{sid}:tin_proposed_canonical_v2:{record['tin_proposed_canonical_v2'].coordinate}")
        for field, text in (("final_canonical", final), ("tin_proposed_canonical_v2", tin)):
            if "\ufffd" in text or "\x00" in text or any(ord(char) < 32 and char not in "\n\r\t" for char in text):
                raise ValueError(f"{sid}: {field} contains replacement or invalid control characters")
            text.encode("utf-8", errors="strict")
        if str(record["giang_second_review"].value or "").strip() != "AGREE":
            raise ValueError(f"{sid}: joint second-review AGREE marker missing")
        records.append({
            "pilot_order": record["pilot_order"].value,
            "source_id": sid,
            "raw_text": raw,
            "label": record["label"].value,
            "workbook_review_status": record["review_status"].value,
            "tin_proposed_canonical_v2": tin,
            "giang_second_review": record["giang_second_review"].value,
            "final_canonical": final,
        })
    return records, numeric_cells


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    outputs = (FINAL_CSV, AUDIT_CSV, REPORT, METADATA)
    if any(path.exists() for path in outputs):
        raise FileExistsError("A final v1 output already exists; refusing to overwrite")
    workbook_hash = verify_workbook_hash()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if sha256(ORIGINAL_TEST) != manifest["reference_sha256"]:
        raise ValueError("Original Test hash differs from frozen M8B manifest")
    if sha256(PILOT) != manifest["pilot_sources_sha256"]:
        raise ValueError("Frozen Pilot hash differs from M8B manifest")
    if sha256(ROOT / manifest["source_relative_path"]) != manifest["source_sha256"]:
        raise ValueError("Canonical Draft lineage hash differs from M8B manifest")

    protected_paths = [p for directory in (ROOT / "data/interim/pilot", ROOT / "data/interim/obfuscation_coverage", ROOT / "data/interim/obfuscation_v2_pilot") for p in directory.rglob("*") if p.is_file() and not p.name.startswith("~$")]
    protected_before = {str(path): sha256(path) for path in protected_paths}
    review, numeric_cells = load_review_rows()
    pilot = read_csv(PILOT)
    raw = read_csv(ORIGINAL_TEST)
    validate_lineage(review, pilot, raw, manifest)

    finals = [row["final_canonical"] for row in review]
    if len(set(finals)) != 200:
        raise ValueError("Duplicate final sentence content requires manual review")
    if max(map(len, finals)) >= 32767:
        raise ValueError("Possible Excel cell length truncation")
    by_id = {row["source_id"]: row for row in review}
    if by_id["test_006188"]["final_canonical"] != by_id["test_006188"]["raw_text"]:
        raise ValueError("test_006188 no longer preserves full Original Raw")
    if by_id["test_006085"]["final_canonical"] == by_id["test_006085"]["tin_proposed_canonical_v2"] or " l " not in by_id["test_006085"]["final_canonical"]:
        raise ValueError("test_006085 partial-normalization decision is absent")
    corrected = by_id["test_004654"]["final_canonical"]
    if corrected != by_id["test_004654"]["tin_proposed_canonical_v2"] or not corrected.endswith("Lo chuyện bao đồng"):
        raise ValueError("test_004654 corrected final content requires manual verification")

    final_rows = [{"source_id": row["source_id"], "raw_text": row["raw_text"], "label": str(row["label"]), "final_canonical": row["final_canonical"], "review_status": "HUMAN_APPROVED"} for row in review]
    audit_rows = [{"source_id": row["source_id"], "raw_text": row["raw_text"], "label": str(row["label"]), "tin_proposed_canonical_v2": row["tin_proposed_canonical_v2"], "giang_second_review": row["giang_second_review"], "final_canonical": row["final_canonical"]} for row in review]
    same_raw = sum(row["final_canonical"] == row["raw_text"] for row in review)
    same_tin = sum(row["final_canonical"] == row["tin_proposed_canonical_v2"] for row in review)
    source_status = Counter(str(row["workbook_review_status"]) for row in review)
    checks = {
        "frozen_workbook_sha256_matches_record": True,
        "original_test_sha256_matches_manifest": True,
        "pilot_sha256_matches_manifest": True,
        "draft_lineage_sha256_matches_manifest": True,
        "exactly_200_unique_ids_and_frozen_order": True,
        "raw_and_labels_match_original_test": True,
        "all_200_final_values_present": True,
        "no_excel_error_or_unresolved_formula": True,
        "no_duplicate_final_sentence": True,
        "utf8_round_trip_and_no_replacement_or_invalid_controls": True,
        "known_review_decisions_004654_006085_006188_checked": True,
    }
    report = f"""# Final Canonical Pilot 200 — technical validation

The jointly adjudicated `final_canonical` column in `data/interim/canonical_review/{WORKBOOK.name}` is the sole Canonical text source for this freeze. Its SHA-256 is `{workbook_hash}` ({WORKBOOK.stat().st_size:,} bytes), matching `final_canonical_sha256.txt`. Source worksheet: `{SHEET}`; 200 populated final values and 200 `AGREE` second-review markers. The unchanged template `review_status` column has {dict(source_status)}; it is **not** the exported Human approval field. Joint approval of the final column was explicitly confirmed for this consolidation.

The Original ViHSD Test, frozen M8B pilot, and lineage hashes match the manifest. Exactly 200 unique source IDs and their order match the frozen selection. Every workbook Raw and label matches the Original Test row addressed by `test_NNNNNN`; no source was sampled, removed, or duplicated. The old pilot `canonical_text` was used only for lineage, never for final content.

The export contains 200 `HUMAN_APPROVED` sentences: {same_raw} identical to Raw and {200 - same_raw} changed from Raw. This split is descriptive, **not** a normalization-accuracy metric. {same_tin} finals equal Tín's proposal; {200 - same_tin} differ, and those differences are retained as joint adjudication, not treated as open conflicts. No final Excel error/formula, replacement character, invalid control, duplicate sentence, or Excel-length-limit cell was found. Checks for corrected `test_004654`, partial normalization `test_006085`, and Raw-preserving `test_006188` passed. UTF-8-SIG CSV round-trip, output hashes, and protected historical-file hashes are verified by the runner.

Technical exception: `test_001583` has Excel numeric cell `2009` in both proposal and final columns (General format); Original Raw is exactly `2009`. The CSV stores the same visible four characters as text. No linguistic rewrite was made. Literal duplicate-prefix heuristics on a few other rows reflected approved shortening of elongation or case and are not evidence of output truncation. This validation cannot independently prove linguistic quality; it freezes the recorded human decision.

Outputs: `pilot200_canonical_final_v1.csv`, `pilot200_human_review_audit.csv`, `pilot200_final_metadata.json`. **READY_FOR_M9D = YES**, subject to the stated technical scope. The next milestone is M9D — Obfuscation v2 Integration & Regeneration; it must reuse 18 approved targets and M9B implementation while preserving M9C/M9C.1 history. M9D was not run here.
"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(FINAL_CSV, final_rows, ["source_id", "raw_text", "label", "final_canonical", "review_status"])
    write_csv(AUDIT_CSV, audit_rows, ["source_id", "raw_text", "label", "tin_proposed_canonical_v2", "giang_second_review", "final_canonical"])
    if read_csv(FINAL_CSV) != final_rows or read_csv(AUDIT_CSV) != audit_rows:
        raise ValueError("UTF-8-SIG CSV round-trip did not preserve reviewed text")
    REPORT.write_text(report, encoding="utf-8")
    protected_after = {str(path): sha256(path) for path in protected_paths}
    if protected_after != protected_before or sha256(WORKBOOK) != workbook_hash:
        raise ValueError("A protected input or historical artifact changed during consolidation")
    checks["utf8_sig_csv_round_trip"] = True
    checks["protected_m8b_m9c_artifacts_unchanged"] = True
    metadata = {
        "version": "v1",
        "scope": "Fixed Pilot 200 jointly adjudicated Final Canonical; pre-M9D technical freeze",
        "consolidated_at_utc": datetime.now(timezone.utc).isoformat(),
        "authoritative_workbook": {"path": WORKBOOK.relative_to(ROOT).as_posix(), "sha256": workbook_hash, "size_bytes": WORKBOOK.stat().st_size, "worksheet": SHEET, "review_column": "final_canonical", "hash_record": HASH_RECORD.relative_to(ROOT).as_posix()},
        "original_test": {"path": ORIGINAL_TEST.relative_to(ROOT).as_posix(), "sha256": sha256(ORIGINAL_TEST), "source_id_mapping": "test_NNNNNN maps to 1-based Original Test row number"},
        "frozen_pilot": {"path": PILOT.relative_to(ROOT).as_posix(), "sha256": sha256(PILOT), "manifest_path": MANIFEST.relative_to(ROOT).as_posix(), "manifest_sha256": sha256(MANIFEST), "selected_source_count": manifest["selected_source_count"], "sampling_seed": manifest["seed"], "source_order": "manifest selected_source_ids"},
        "counts": {"reviewed_records": 200, "human_approved": 200, "identical_to_raw": same_raw, "changed_from_raw": 200 - same_raw, "identical_to_tin_proposal": same_tin, "different_from_tin_proposal": 200 - same_tin},
        "workbook_review_status_counts": dict(source_status),
        "numeric_excel_cells_rendered_as_exact_raw_text": numeric_cells,
        "outputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (FINAL_CSV, AUDIT_CSV, REPORT)},
        "validation_checks": checks,
        "ready_for_m9d": True,
    }
    with METADATA.open("x", encoding="utf-8") as stream:
        json.dump(metadata, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"records": 200, "human_approved": 200, "identical_to_raw": same_raw, "changed_from_raw": 200 - same_raw, "outputs": [p.relative_to(ROOT).as_posix() for p in outputs]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
