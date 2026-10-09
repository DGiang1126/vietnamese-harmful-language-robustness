"""Model-independent import/reconciliation/finalization for PILOT_QA_ONLY.

The clean reference set is authoritative. No selection, generation or linguistic
decision is performed here. Raw workbooks remain immutable evidence.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime
import math
import re

from openpyxl import load_workbook
from openpyxl.utils.datetime import WINDOWS_EPOCH, from_excel

SCOPE = "PILOT_QA_ONLY — NOT OFFICIAL HUMAN VALIDATION"
REFERENCE_FIELDS = (
    "review_id", "source_id", "phenomenon", "subtype", "canonical_text", "label",
    "matched_surface", "position_id", "start_char", "end_char", "variant",
    "generated_variant_sentence", "rule_id", "config_version",
)
REVIEW_FIELDS = ("reviewer_decision", "reviewer_reason", "reviewer", "review_date")
REVIEW_COLUMNS = REFERENCE_FIELDS + REVIEW_FIELDS
PAIRED_FIELDS = ("giang_decision", "giang_reason", "tin_decision", "tin_reason")
DRAFT_FIELDS = ("draft_final_decision", "draft_final_reason")
FINAL_FIELDS = ("final_decision", "final_reason", "adjudicators", "adjudication_date")
ADJUDICATION_COLUMNS = REFERENCE_FIELDS + PAIRED_FIELDS + DRAFT_FIELDS + FINAL_FIELDS
ALLOWED = frozenset({"eligible", "uncertain", "rejected"})


class ReviewValidationError(ValueError):
    """Reject invalid evidence without repairing or silently filtering rows."""


class AdjudicationIncomplete(ReviewValidationError):
    """A joint human decision has not been recorded completely."""


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def normalize_date(value, epoch=WINDOWS_EPOCH):
    """Accept a date, Excel datetime/serial (workbook epoch), or ISO date string.

    Dates are normalized only in derived evidence; source cells are never edited.
    Excel's fictitious 1900-02-29 (serial 60) and non-date values are rejected.
    """
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if type(value) in (int, float):
        if not math.isfinite(value) or value < 1 or (epoch == WINDOWS_EPOCH and int(value) == 60):
            raise ReviewValidationError("Invalid Excel serial date")
        try:
            converted = from_excel(value, epoch=epoch)
        except (OverflowError, ValueError) as exc:
            raise ReviewValidationError("Invalid Excel serial date") from exc
        if isinstance(converted, datetime):
            return converted.date().isoformat()
        raise ReviewValidationError("Excel serial must represent a calendar date")
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise ReviewValidationError("Invalid ISO calendar date") from exc
    raise ReviewValidationError("Date must be an Excel date/serial or YYYY-MM-DD")


def unique_index(rows, context, expected_ids=None):
    result = {}
    for row in rows:
        rid = row.get("review_id")
        if not nonblank(rid) or rid in result:
            raise ReviewValidationError(f"{context}: blank/duplicate review_id {rid!r}")
        result[rid] = row
    if expected_ids is not None and set(result) != set(expected_ids):
        raise ReviewValidationError(
            f"{context}: review_id set mismatch; missing={sorted(set(expected_ids) - set(result))}; "
            f"extra={sorted(set(result) - set(expected_ids))}")
    return result


def read_excel_rows(path, sheet_name, columns):
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        if sheet_name not in book.sheetnames or "Overview" not in book.sheetnames:
            raise ReviewValidationError("Missing review/adjudication sheet or Overview")
        if SCOPE not in str(book["Overview"]["A1"].value):
            raise ReviewValidationError("Workbook is missing PILOT_QA_ONLY scope")
        sheet = book[sheet_name]
        if sheet.max_column != len(columns):
            raise ReviewValidationError(f"{sheet_name}: unexpected column count")
        cells = sheet.iter_rows()
        header = next(cells, ())
        if tuple(c.value for c in header) != columns or any(c.data_type == "f" for c in header):
            raise ReviewValidationError(f"{sheet_name}: exact schema required")
        rows = []
        for number, row in enumerate(cells, 2):
            if any(cell.data_type == "f" for cell in row):
                raise ReviewValidationError(f"{sheet_name} row {number}: formulas forbidden")
            rows.append(dict(zip(columns, ("" if c.value is None else c.value for c in row))))
        return rows, book.epoch
    finally:
        book.close()


def compare_references(row, clean, fields=REFERENCE_FIELDS):
    for field in fields:
        actual, expected = row[field], clean[field]
        # Offset cells must stay numeric; bool is never a valid offset.
        if field in ("start_char", "end_char"):
            valid = type(actual) in (int, float) and actual == expected
        else:
            valid = isinstance(actual, str) and actual == expected
        if not valid:
            raise ReviewValidationError(f"{row['review_id']}: immutable reference mismatch: {field}")


def import_review(path, clean_rows, expected_reviewer):
    if not nonblank(expected_reviewer):
        raise ReviewValidationError("An explicit reviewer identity is required")
    clean = unique_index(clean_rows, "clean references")
    rows, epoch = read_excel_rows(path, "Review Items", REVIEW_COLUMNS)
    indexed = unique_index(rows, "independent review", clean)
    for rid, row in indexed.items():
        compare_references(row, clean[rid])
        if row["reviewer_decision"] not in ALLOWED:
            raise ReviewValidationError(f"{rid}: invalid/blank reviewer decision")
        if not nonblank(row["reviewer_reason"]):
            raise ReviewValidationError(f"{rid}: reviewer_reason is required")
        if row["reviewer"] != expected_reviewer:
            raise ReviewValidationError(f"{rid}: reviewer identity mismatch")
        raw = row["review_date"]
        row["review_date_raw"] = raw.isoformat() if isinstance(raw, (date, datetime)) else raw
        row["review_date_input_type"] = type(raw).__name__
        row["review_date"] = normalize_date(raw, epoch)
    return indexed


def reconcile(clean_rows, giang, tin):
    """Every decision is preserved; agreement never means automatic approval."""
    clean = unique_index(clean_rows, "clean references")
    if set(giang) != set(clean) or set(tin) != set(clean):
        raise ReviewValidationError("Independent review key sets differ from clean set")
    rows = []
    for rid in sorted(clean):
        g, t = giang[rid], tin[rid]
        for review in (g, t):
            compare_references(review, clean[rid])
            if review["reviewer_decision"] not in ALLOWED or not nonblank(review["reviewer_reason"]):
                raise ReviewValidationError("Invalid independent decision/reason")
        same = g["reviewer_decision"] == t["reviewer_decision"]
        row = {field: clean[rid][field] for field in REFERENCE_FIELDS}
        for name, review in (("giang", g), ("tin", t)):
            row.update({f"{name}_decision": review["reviewer_decision"],
                        f"{name}_reason": review["reviewer_reason"],
                        f"{name}_reviewer": review["reviewer"],
                        f"{name}_review_date": review["review_date"],
                        f"{name}_review_date_raw": review["review_date_raw"],
                        f"{name}_review_date_input_type": review["review_date_input_type"]})
        row.update(reconciliation_status="CONSENSUS" if same else "DISAGREEMENT",
                   consensus_decision=g["reviewer_decision"] if same else "", workflow_scope=SCOPE)
        rows.append(row)
    n = len(rows)
    consensus = [r for r in rows if r["reconciliation_status"] == "CONSENSUS"]
    summary = dict(workflow_scope=SCOPE, official_human_validation=False,
        total_items=n, consensus_count=len(consensus), disagreement_count=n - len(consensus),
        raw_agreement=len(consensus) / n if n else 0,
        consensus_decisions=dict(sorted(Counter(r["consensus_decision"] for r in consensus).items())),
        disagreement_ids=[r["review_id"] for r in rows if r["reconciliation_status"] == "DISAGREEMENT"],
        decisions_by_reviewer={name: dict(sorted(Counter(r[f"{name}_decision"] for r in rows).items()))
                               for name in ("giang", "tin")})
    return rows, summary


def adjudication_references(reconciliation_rows, drafts=None):
    drafts = drafts or {}
    rows = []
    for row in reconciliation_rows:
        if row["reconciliation_status"] != "DISAGREEMENT":
            continue
        out = {field: row[field] for field in REFERENCE_FIELDS + PAIRED_FIELDS}
        decision, reason = drafts.get(row["review_id"], ("", ""))
        out.update(draft_final_decision=decision, draft_final_reason=reason)
        rows.append(out)
    return rows


def import_adjudication(path, reference_rows, reviewer_identities):
    """Draft cells are reference only; all four final fields require human input."""
    expected = unique_index(reference_rows, "adjudication references")
    rows, epoch = read_excel_rows(path, "Joint Adjudication", ADJUDICATION_COLUMNS)
    indexed = unique_index(rows, "joint adjudication", expected)
    missing = {}
    for rid, row in indexed.items():
        compare_references(row, expected[rid], REFERENCE_FIELDS + PAIRED_FIELDS + DRAFT_FIELDS)
        absent = [field for field in FINAL_FIELDS if row[field] == "" or
                  (isinstance(row[field], str) and not row[field].strip())]
        if absent:
            missing[rid] = absent
        decision = row["final_decision"]
        if decision != "" and decision not in ALLOWED:
            raise ReviewValidationError(f"{rid}: invalid final_decision")
        if "final_reason" not in absent and not nonblank(row["final_reason"]):
            raise ReviewValidationError(f"{rid}: final_reason must be text")
        if "adjudicators" not in absent:
            if not isinstance(row["adjudicators"], str):
                raise ReviewValidationError(f"{rid}: adjudicators must be names separated by ';'")
            names = [s.strip() for s in row["adjudicators"].split(";")]
            if len(names) != 2 or set(names) != set(reviewer_identities):
                raise ReviewValidationError(f"{rid}: both independent reviewer identities required")
        if "adjudication_date" not in absent:
            row["adjudication_date"] = normalize_date(row["adjudication_date"], epoch)
    readiness = dict(workflow_scope=SCOPE, total=len(rows), completed=len(rows) - len(missing),
                     incomplete=len(missing), missing_fields=missing, ready=not missing)
    return indexed, readiness


def finalize_rows(reconciliation_rows, adjudication, readiness):
    if not readiness["ready"]:
        raise AdjudicationIncomplete(f"{readiness['incomplete']} incomplete joint adjudication rows; "
                                    f"missing_fields={readiness['missing_fields']}")
    unique_index(reconciliation_rows, "reconciliation")
    disagreement_ids = {r["review_id"] for r in reconciliation_rows
                        if r["reconciliation_status"] == "DISAGREEMENT"}
    if set(adjudication) != disagreement_ids:
        raise ReviewValidationError("Joint adjudication must cover exactly the disagreements")
    final = []
    for row in reconciliation_rows:
        out = dict(row)
        if row["reconciliation_status"] == "CONSENSUS":
            decision = row["consensus_decision"]
            if decision != row["giang_decision"] or decision != row["tin_decision"]:
                raise ReviewValidationError("Consensus conflicts with independent reviews")
            out.update(final_decision=decision, final_reason="", adjudicators="", adjudication_date="",
                       final_decision_source="CONSENSUS")
        elif row["reconciliation_status"] == "DISAGREEMENT":
            joint = adjudication[row["review_id"]]
            if row["giang_decision"] == row["tin_decision"]:
                raise ReviewValidationError("Disagreement contains matching decisions")
            if any(field not in joint or joint[field] == "" for field in FINAL_FIELDS):
                raise AdjudicationIncomplete("Joint fields are incomplete")
            out.update({field: joint[field] for field in FINAL_FIELDS})
            out["final_decision_source"] = "JOINT_ADJUDICATION"
        else:
            raise ReviewValidationError("Unknown reconciliation status")
        if out["final_decision"] not in ALLOWED:
            raise ReviewValidationError("Invalid final partition decision")
        # Also blocks accidental generic-builder approval: this is QA evidence only.
        out.update(validation_status="PILOT_QA_ONLY", official_human_validation=False)
        final.append(out)
    unique_index(final, "final decisions", {r["review_id"] for r in reconciliation_rows})
    eligible = [r for r in final if r["final_decision"] == "eligible"]
    return final, eligible
