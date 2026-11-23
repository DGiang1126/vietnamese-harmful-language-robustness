"""Explicit-workbook reconciliation and guarded finalization, PILOT_QA_ONLY."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import c3_prepare_pilot_qa as sampler
import c3_prepare_review_preview as preview
from src.data.c3_pilot_review import (
    ADJUDICATION_COLUMNS, FINAL_FIELDS, REFERENCE_FIELDS, REVIEW_FIELDS, SCOPE,
    AdjudicationIncomplete, ReviewValidationError, adjudication_references,
    finalize_rows, import_adjudication, import_review, reconcile,
)

VERSION = "c3-pilot-review-workflow-v1"
DEFAULT_OUTPUT = ROOT / "tmp/c3_pilot_qa_reconciliation_v1"
STATE_NAME = "reconciliation_state_PILOT_QA_ONLY.json"
MANIFEST_NAME = "reconciliation_manifest_PILOT_QA_ONLY.json"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path, rows):
    if not rows:
        raise ReviewValidationError("Empty export requires an explicit schema")
    columns = list(rows[0])
    if any(list(row) != columns for row in rows):
        raise ReviewValidationError("Inconsistent output schema")
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def load_snapshot(clean_path, manifest_path, giang_path, tin_path, giang_identity, tin_identity,
                  *, expected_items=80):
    if giang_identity == tin_identity or not giang_identity or not tin_identity:
        raise ReviewValidationError("Two distinct explicit reviewer identities required")
    paths = dict(clean_csv=Path(clean_path).resolve(), sample_manifest=Path(manifest_path).resolve(),
                 giang_workbook=Path(giang_path).resolve(), tin_workbook=Path(tin_path).resolve())
    if len(set(paths.values())) != 4:
        raise ReviewValidationError("Clean references, manifest and independent workbooks must be separate files")
    hashes = {k: sha256(p) for k, p in paths.items()}
    clean, _ = sampler.read_items(paths["clean_csv"], require_pilot=False)
    manifest = json.loads(paths["sample_manifest"].read_text(encoding="utf-8"))
    if manifest.get("scope") != SCOPE or manifest.get("official_human_validation") is not False:
        raise ReviewValidationError("Sample manifest must explicitly be PILOT_QA_ONLY")
    selected = manifest.get("selected_review_ids", [])
    if (len(clean) != expected_items or len(selected) != len(set(selected))
            or set(selected) != {i["review_id"] for i in clean}
            or manifest["counts"]["total_items"] != len(clean)
            or manifest["counts"]["total_sources"] != len({i["source_id"] for i in clean})
            or manifest["counts"]["total_phenomenon_positions"] != len(sampler.group_items(clean))):
        raise ReviewValidationError("Clean sample differs from manifest item/source/position universe")
    positions = [dict(source_id=k[0], phenomenon=k[1], start_char=k[2], end_char=k[3],
                      position_id=rows[0]["position_id"], review_ids=[i["review_id"] for i in rows])
                 for k, rows in sampler.group_items(clean).items()]
    if (manifest.get("selected_source_ids") != sorted({i["source_id"] for i in clean})
            or manifest.get("selected_phenomenon_positions") != positions):
        raise ReviewValidationError("Manifest selected sources/physical positions differ from clean sample")
    source = Path(manifest["input"]["path"]).resolve()
    if sha256(source) != manifest["input"]["sha256"]:
        raise ReviewValidationError("Original full-items SHA-256 differs from sample manifest")
    full, _ = sampler.read_items(source, require_pilot=False)
    original = {i["review_id"]: i for i in full}
    if any(row != original.get(row["review_id"]) for row in clean):
        raise ReviewValidationError("Clean sample immutable references differ from original full-items input")
    for relative, digest in manifest["provenance"]["file_sha256"].items():
        path = (ROOT / relative).resolve()
        if not path.is_relative_to(ROOT) or sha256(path) != digest:
            raise ReviewValidationError(f"Sample code/protocol provenance mismatch: {relative}")
    giang = import_review(paths["giang_workbook"], clean, giang_identity)
    tin = import_review(paths["tin_workbook"], clean, tin_identity)
    rows, summary = reconcile(clean, giang, tin)
    snapshot = dict(clean=clean, rows=rows, summary=summary,
                    reviewer_identities=[giang_identity, tin_identity],
                    inputs={k: str(p) for k, p in paths.items()}, input_sha256=hashes)
    snapshot["inputs"]["original_full_items"] = str(source)
    snapshot["input_sha256"]["original_full_items"] = manifest["input"]["sha256"]
    verify_inputs(snapshot)
    return snapshot


def verify_inputs(snapshot):
    for name, path in snapshot["inputs"].items():
        if sha256(path) != snapshot["input_sha256"][name]:
            raise ReviewValidationError(f"Input hash changed since validation: {name}")


def assert_pilot_v1(snapshot):
    """Explicit task-specific regression gate, separate from common algorithms."""
    s = snapshot["summary"]
    observed = (s["total_items"], s["consensus_count"], s["consensus_decisions"], s["disagreement_count"], s["raw_agreement"])
    if observed != (80, 78, {"eligible": 78}, 2, 0.975):
        raise ReviewValidationError(f"Pilot QA expected reconciliation mismatch: {observed}; stop and investigate")
    keys = {(r["source_id"], r["phenomenon"], r["matched_surface"], r["variant"])
            for r in snapshot["rows"] if r["reconciliation_status"] == "DISAGREEMENT"}
    if keys != {("test_000231", "elongation", "nào", "nàoooo"),
                ("test_004769", "elongation", "này", "nàyyyy")}:
        raise ReviewValidationError("Pilot disagreement identities differ from reported cases")


def reported_drafts(snapshot):
    """Only the two human-reported draft cases; never a machine final decision."""
    reported = {
        ("test_000231", "elongation", "nàoooo"): ("rejected",
            'DRAFT — cần hai reviewer xác nhận: Elongation trong cấu trúc "nghìn nào" thiếu contextual naturalness, không phù hợp với expressive elongation.'),
        ("test_004769", "elongation", "nàyyyy"): ("uncertain",
            'DRAFT — cần hai reviewer xác nhận: Vẫn nhận diện được nghĩa "tin này" nhưng mức độ tự nhiên của elongation tại từ chỉ định chưa đủ chắc chắn.'),
    }
    return {r["review_id"]: reported[(r["source_id"], r["phenomenon"], r["variant"])]
            for r in snapshot["rows"]
            if r["reconciliation_status"] == "DISAGREEMENT"
            and (r["source_id"], r["phenomenon"], r["variant"]) in reported}


def code_provenance():
    files = [Path(__file__).resolve(), ROOT / "src/data/c3_pilot_review.py",
             ROOT / "scripts/c3_prepare_pilot_qa.py", ROOT / "scripts/c3_prepare_review_preview.py",
             ROOT / "docs/c3_sixphenom_human_review_protocol.md"]
    return dict(version=VERSION, head_commit=subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        file_sha256={str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in files})


def create_adjudication_template(path, reference_rows, identities):
    """Reuse Tin's workbook layout/backend; final sign-off fields stay blank."""
    from copy import copy
    from openpyxl import load_workbook
    from openpyxl.styles import PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    from openpyxl.utils import get_column_letter
    blank = [{**{k: row[k] for k in REFERENCE_FIELDS}, **{k: "" for k in REVIEW_FIELDS}}
             for row in reference_rows]
    # The current Pilot has disagreements. A header-only sheet is supported below.
    if blank:
        preview.create_workbook(path, blank, "Giang + Tín")
    else:
        from openpyxl import Workbook
        empty = Workbook()
        empty.active.title = "Overview"
        empty.create_sheet("Review Items")
        empty.save(path)
        empty.close()
    book = load_workbook(path)
    try:
        overview = book["Overview"]
        overview.merge_cells("A1:B1")
        overview["A1"] = SCOPE + "\nJoint Adjudication (PREVIEW_ONLY)"
        overview.row_dimensions[1].height = 60
        overview["B2"] = "; ".join(identities)
        overview["B7"] = "Mở Joint Adjudication; chỉ điền bốn final fields cho từng disagreement."
        overview["B8"] = ", ".join(FINAL_FIELDS)
        overview["B9"] = "final_decision: eligible / uncertain / rejected. Draft không phải sign-off."
        overview["B10"] = "Xác nhận final_reason; adjudicators ghi đủ hai tên, phân cách bằng ';'."
        overview["B11"] = "Giữ nguyên hai independent decisions/reasons; không sửa raw review workbooks."
        overview["B12"] = "Ngày adjudication phải là ngày thực sự thống nhất; không tự điền hoặc suy ra ngày."
        overview["B13"] = "Copy template thành bản completed riêng. Draft columns không được dùng để finalize."
        overview["B14"] = "reconciliation_state_PILOT_QA_ONLY.json; protocol §§9–12"
        sheet = book["Review Items"]
        sheet.title = "Joint Adjudication"
        sheet.tables.clear()
        sheet.data_validations.dataValidation.clear()
        for col, name in enumerate(ADJUDICATION_COLUMNS, 1):
            cell = sheet.cell(1, col, name)
            cell._style = copy(sheet.cell(1, 1)._style)
        for n, reference in enumerate(reference_rows, 2):
            row = {**reference, **{field: "" for field in FINAL_FIELDS}}
            for col, field in enumerate(ADJUDICATION_COLUMNS, 1):
                cell = sheet.cell(n, col)
                cell.value = row[field] if row[field] != "" else None
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cell._style = copy(sheet.cell(n, 5)._style)
                cell.fill = PatternFill("solid", fgColor="FFF2CC" if col >= 21 else "F2F6FC")
            sheet.row_dimensions[n].height = max(sheet.row_dimensions[n].height or 100, 150)
        for col in range(15, 25):
            sheet.column_dimensions[get_column_letter(col)].width = (
                70 if col in (16, 18, 20, 22) else 40 if col == 23 else 24)
        if reference_rows:
            table = Table(displayName="JointAdjudication", ref=f"A1:X{len(reference_rows) + 1}")
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=False)
            sheet.add_table(table)
            dv = DataValidation(type="list", formula1='"eligible,uncertain,rejected"', allow_blank=True)
            dv.showErrorMessage = True
            dv.errorStyle = "stop"
            sheet.add_data_validation(dv)
            dv.add(f"U2:U{len(reference_rows) + 1}")
        book.save(path)
    finally:
        book.close()
    _, readiness = import_adjudication(path, reference_rows, identities)
    if readiness["completed"] != 0:
        raise ReviewValidationError("Template must never contain completed joint decisions")


def safe_output(path, inputs):
    output = preview.check_output_directory(path, (), inputs)
    if output.exists():
        raise ReviewValidationError("Output already exists; choose a new versioned directory")
    return output


def publish_reconciliation(snapshot, output_dir, *, include_reported_drafts=False):
    output = safe_output(output_dir, snapshot["inputs"].values())
    references = adjudication_references(snapshot["rows"], reported_drafts(snapshot) if include_reported_drafts else {})
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".c3-review-", dir=output.parent) as directory:
        stage = Path(directory)
        recon, adj = stage / "reconciliation", stage / "adjudication"
        recon.mkdir(); adj.mkdir()
        write_csv(recon / "reconciliation_PILOT_QA_ONLY.csv", snapshot["rows"])
        save_json(recon / "reconciliation_summary_PILOT_QA_ONLY.json", snapshot["summary"])
        state = dict(rows=snapshot["rows"], summary=snapshot["summary"], adjudication_references=references,
                     reviewer_identities=snapshot["reviewer_identities"])
        save_json(recon / STATE_NAME, state)
        create_adjudication_template(adj / "joint_adjudication_PILOT_QA_ONLY.xlsx", references, snapshot["reviewer_identities"])
        report = (f"# {SCOPE}\n\nImport validation: PASS; IDs and 14 immutable fields match clean CSV.\n"
                  f"Total={len(snapshot['rows'])}; consensus={snapshot['summary']['consensus_count']}; "
                  f"disagreements={len(references)}; raw agreement={snapshot['summary']['raw_agreement']:.1%}.\n\n"
                  f"Joint adjudication: 0/{len(references)} completed; final fields blank.\n"
                  "No final eligible subset or official benchmark has been created.\n")
        (recon / "reconciliation_QA_report_PILOT_QA_ONLY.md").write_text(report, encoding="utf-8")
        guide = (f"# {SCOPE}\n\nCopy adjudication/joint_adjudication_PILOT_QA_ONLY.xlsx to a separate completed workbook.\n"
                 "Only edit final_decision, final_reason, adjudicators, adjudication_date.\n"
                 "Draft columns summarize human-reported proposals and never authorize finalization.\n"
                 f"adjudicators must contain: {'; '.join(snapshot['reviewer_identities'])}.\n"
                 "Use the actual agreement date as an Excel date/serial or YYYY-MM-DD; no inferred date.\n"
                 "Preserve independent workbooks. CLI requires their explicit paths and identities again.\n"
                 "Finalization revalidates inputs/hashes and every disagreement. Existing outputs are never overwritten.\n"
                 "Final outputs retain validation_status=PILOT_QA_ONLY and cannot be treated as official human approval.\n"
                 "No Part 1 Builder, Stable Hash, detector or model is invoked.\n")
        (stage / "PILOT_QA_WORKFLOW_README.md").write_text(guide, encoding="utf-8")
        files = [p for p in stage.rglob("*") if p.is_file()]
        manifest = dict(workflow_scope=SCOPE, official_human_validation=False, version=VERSION,
                        inputs=snapshot["inputs"], input_sha256=snapshot["input_sha256"],
                        provenance=code_provenance(),
                        immutable_output_sha256={str(p.relative_to(stage)).replace("\\", "/"): sha256(p)
                                                 for p in files if p.suffix != ".xlsx"},
                        blank_template_sha256=sha256(adj / "joint_adjudication_PILOT_QA_ONLY.xlsx"))
        save_json(recon / MANIFEST_NAME, manifest)
        verify_inputs(snapshot)
        stage.rename(output)
    return snapshot["summary"]


def load_reconciliation_bundle(directory, snapshot):
    root = Path(directory).resolve()
    manifest_path = root / "reconciliation" / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("workflow_scope") != SCOPE or manifest.get("official_human_validation") is not False:
        raise ReviewValidationError("Reconciliation bundle is not PILOT_QA_ONLY")
    if manifest["input_sha256"] != snapshot["input_sha256"] or manifest["inputs"] != snapshot["inputs"]:
        raise ReviewValidationError("Reconciliation input hashes/paths differ from current independent evidence")
    for relative, digest in manifest["provenance"]["file_sha256"].items():
        path = (ROOT / relative).resolve()
        if not path.is_relative_to(ROOT) or sha256(path) != digest:
            raise ReviewValidationError(f"Reconciliation code/protocol hash mismatch: {relative}")
    for relative, digest in manifest["immutable_output_sha256"].items():
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or sha256(path) != digest:
            raise ReviewValidationError(f"Reconciliation output hash mismatch: {relative}")
    state_path = root / "reconciliation" / STATE_NAME
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state["rows"] != snapshot["rows"] or state["summary"] != snapshot["summary"]:
        raise ReviewValidationError("Saved reconciliation differs from recomputed independent evidence")
    return state, dict(reconciliation_manifest=sha256(manifest_path), reconciliation_state=sha256(state_path))


def publish_finalization(snapshot, bundle_dir, adjudication_path, output_dir, *, expect_pilot=False):
    state, bundle_hashes = load_reconciliation_bundle(bundle_dir, snapshot)
    joint_path = Path(adjudication_path).resolve()
    joint_hash = sha256(joint_path)
    joint, readiness = import_adjudication(joint_path, state["adjudication_references"], snapshot["reviewer_identities"])
    final, eligible = finalize_rows(snapshot["rows"], joint, readiness)
    counts = dict(sorted(Counter(r["final_decision"] for r in final).items()))
    if expect_pilot and counts != {"eligible": 78, "uncertain": 1, "rejected": 1}:
        raise ReviewValidationError(f"Expected Pilot final counts differ: {counts}; stop and investigate")
    output = safe_output(output_dir, [*snapshot["inputs"].values(), joint_path,
                                    Path(bundle_dir) / "reconciliation" / STATE_NAME])
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".c3-final-", dir=output.parent) as directory:
        stage = Path(directory)
        write_csv(stage / "final_decisions_PILOT_QA_ONLY.csv", final)
        if eligible:
            write_csv(stage / "eligible_subset_PILOT_QA_ONLY.csv", eligible)
        else:
            with (stage / "eligible_subset_PILOT_QA_ONLY.csv").open("w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f, lineterminator="\n").writerow(list(final[0]))
        save_json(stage / "reconciliation_summary_PILOT_QA_ONLY.json", snapshot["summary"])
        report = (f"# {SCOPE}\n\nFinalization QA: PASS.\n\nTotal={len(final)}; final decisions={counts}.\n"
                  f"Joint adjudication: {readiness['completed']}/{readiness['total']} complete.\n"
                  "Every review_id has exactly one final decision; original decisions/reasons are preserved.\n"
                  "Consensus uncertain/rejected remain unchanged; eligible subset contains only final eligible rows.\n"
                  "validation_status=PILOT_QA_ONLY; this is not an official benchmark or official Human Validation.\n")
        (stage / "finalization_QA_report_PILOT_QA_ONLY.md").write_text(report, encoding="utf-8")
        manifest = dict(workflow_scope=SCOPE, official_human_validation=False, version=VERSION,
            status="FINALIZED_PILOT_QA_ONLY", counts=counts, total=len(final), eligible_count=len(eligible),
            inputs={**snapshot["inputs"], "completed_joint_adjudication": str(joint_path)},
            input_sha256={**snapshot["input_sha256"], "completed_joint_adjudication": joint_hash},
            reconciliation_bundle_sha256=bundle_hashes, provenance=code_provenance(),
            output_sha256={p.name: sha256(p) for p in stage.iterdir()})
        save_json(stage / "finalization_manifest_PILOT_QA_ONLY.json", manifest)
        verify_inputs(snapshot)
        load_reconciliation_bundle(bundle_dir, snapshot)
        if sha256(joint_path) != joint_hash:
            raise ReviewValidationError("Completed adjudication changed during finalization")
        stage.rename(output)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("reconcile", "finalize"):
        p = sub.add_parser(name)
        p.add_argument("--clean-csv", type=Path, default=ROOT / "tmp/c3_pilot_qa_v1/pilot_qa_items.csv")
        p.add_argument("--sample-manifest", type=Path, default=ROOT / "tmp/c3_pilot_qa_v1/pilot_qa_manifest.json")
        p.add_argument("--giang-workbook", type=Path, required=True)
        p.add_argument("--tin-workbook", type=Path, required=True)
        p.add_argument("--giang-reviewer", required=True)
        p.add_argument("--tin-reviewer", required=True)
        p.add_argument("--expected-items", type=int, default=80)
        p.add_argument("--expect-pilot-v1", action="store_true")
        p.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT if name == "reconcile" else DEFAULT_OUTPUT / "finalization")
        if name == "finalize":
            p.add_argument("--reconciliation-dir", type=Path, default=DEFAULT_OUTPUT)
            p.add_argument("--adjudication-workbook", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        snapshot = load_snapshot(args.clean_csv, args.sample_manifest, args.giang_workbook, args.tin_workbook,
                                 args.giang_reviewer, args.tin_reviewer, expected_items=args.expected_items)
        if args.expect_pilot_v1:
            assert_pilot_v1(snapshot)
        if args.command == "reconcile":
            result = publish_reconciliation(snapshot, args.output_dir, include_reported_drafts=args.expect_pilot_v1)
        else:
            result = publish_finalization(snapshot, args.reconciliation_dir, args.adjudication_workbook,
                                          args.output_dir, expect_pilot=args.expect_pilot_v1)
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as error:
        print(f"FAIL CLOSED: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
