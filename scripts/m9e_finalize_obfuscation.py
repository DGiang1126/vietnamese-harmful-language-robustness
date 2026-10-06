"""Validate M9E joint adjudication and, only when complete, freeze its decisions.

Current use: --check-readiness.  --finalize fails closed unless every joint
adjudication field and every provenance/partition invariant passes. This script
never decides a review row or changes any source workbook.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from prepare_obfuscation_m9e_adjudication import (  # noqa: E402
    disagreement_type, mask_rule_exclusion_reason, reconstruct,
    reference_equal, require_current_rulebook,
)


VERSION = "m9e-finalization-pipeline-v1"
BASE = ROOT / "data/interim/obfuscation_v2_m9e"
DEFAULT_PATHS = {
    "comparison": BASE / "m9e_adjudication_comparison.xlsx",
    "template": BASE / "m9e_contextual_review_template.xlsx",
    "giang": BASE / "m9e_Giang_secondary_review.xlsx",
    "tin": BASE / "m9e_Tin_first_review.xlsx",
    "rulebook": ROOT / "docs/rules/obfuscation.md",
}
DEFAULT_FINAL = BASE / "final"
ALLOWED_DECISIONS = frozenset({"eligible", "uncertain", "rejected"})
REQUIRED_ADJUDICATION = (
    "final_adjudicated_decision", "final_adjudicated_reason",
    "adjudicators", "adjudication_date",
)
LEVELS = {
    "LEXICAL": {
        "template_sheet": "Lexical Variant Review", "adjudication_sheet": "Lexical Adjudication",
        "key": "lexical_review_key", "decision": "m9e_reviewer_decision",
        "reason": "m9e_reviewer_reason", "reference": (
            "lexical_review_key", "target", "subtype", "variant", "occurrence_count",
            "source_count", "example_source_id"),
    },
    "CONTEXTUAL": {
        "template_sheet": "Contextual Occurrence Review",
        "adjudication_sheet": "Contextual Adjudication", "key": "occurrence_id",
        "decision": "contextual_review_decision", "reason": "contextual_review_reason",
        "reference": (
            "occurrence_id", "source_id", "lexical_review_key", "target", "subtype",
            "variant", "label", "matched_surface", "position_id", "start_char",
            "end_char", "rule_id", "config_version", "final_canonical",
            "generated_variant_sentence"),
    },
}
PARTITIONS = ("RULE_EXCLUDED", "IN_SCOPE_CONSENSUS", "IN_SCOPE_DISAGREEMENT")
SHARED_OUTPUT_COLUMNS = (
    "scope_status", "rule_exclusion_reason", "giang_decision", "giang_reason",
    "tin_decision", "tin_reason", "final_decision", "final_reason",
    "final_decision_source", "adjudicators", "adjudication_date",
    "adjudication_notes",
)


class FinalizationNotReady(RuntimeError):
    """Raised before any final output is written when readiness fails."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def text_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def read_sheet(book, name: str, required_columns: tuple[str, ...]) -> tuple[list[str], list[dict]]:
    if name not in book.sheetnames:
        raise ValueError(f"Required worksheet missing: {name}")
    iterator = book[name].values
    header = list(next(iterator))
    missing = [column for column in required_columns if column not in header]
    if missing:
        raise ValueError(f"{name} missing columns: {missing}")
    rows = [dict(zip(header, values)) for values in iterator
            if any(not is_blank(value) for value in values)]
    return header, rows


def load_snapshot(paths: dict[str, Path] | None = None) -> dict:
    """Read the comparison, clean template and both immutable reviewer files."""
    paths = {key: Path(value) for key, value in (paths or DEFAULT_PATHS).items()}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Required M9E input missing: {missing}")
    require_current_rulebook(paths["rulebook"].read_text(encoding="utf-8"))
    initial_hashes = {name: sha256(path) for name, path in paths.items()}
    books = {name: load_workbook(paths[name], read_only=True, data_only=True)
             for name in ("comparison", "template", "giang", "tin")}
    try:
        snapshot = {
            "paths": {name: str(path.resolve()) for name, path in paths.items()},
            "input_sha256": initial_hashes,
            "levels": {},
        }
        comparison = books["comparison"]
        _, snapshot["excluded"] = read_sheet(comparison, "Rule Excluded", (
            "review_level", "row_key", "lexical_review_key", "target", "subtype",
            "variant", "giang_decision", "giang_reason", "tin_decision",
            "tin_reason", "rule_exclusion_reason", "scope_status"))
        _, snapshot["consensus"] = read_sheet(comparison, "In-Scope Consensus", (
            "review_level", "row_key", "target", "subtype", "variant",
            "giang_decision", "tin_decision", "consensus_decision"))
        _, snapshot["qa_issues"] = read_sheet(comparison, "QA Issues", ("issue_type",))
        for level, spec in LEVELS.items():
            template_headers, template_rows = read_sheet(
                books["template"], spec["template_sheet"], spec["reference"])
            _, giang_rows = read_sheet(books["giang"], spec["template_sheet"],
                                       (spec["key"], spec["decision"], spec["reason"]))
            _, tin_rows = read_sheet(books["tin"], spec["template_sheet"],
                                     (spec["key"], spec["decision"], spec["reason"]))
            _, adjudication_rows = read_sheet(comparison, spec["adjudication_sheet"],
                                               (*spec["reference"],
                                                "giang_decision", "giang_reason",
                                                "tin_decision", "tin_reason",
                                                *REQUIRED_ADJUDICATION))
            snapshot["levels"][level] = {
                "template_headers": template_headers,
                "template": template_rows,
                "giang": giang_rows,
                "tin": tin_rows,
                "adjudication": adjudication_rows,
            }
    finally:
        for book in books.values():
            book.close()
    after_hashes = {name: sha256(path) for name, path in paths.items()}
    if after_hashes != initial_hashes:
        raise RuntimeError("An M9E input changed while it was being read")
    return snapshot


def duplicates(values: list[object]) -> list[str]:
    return sorted(str(key) for key, count in Counter(values).items() if count > 1)


def index_unique(rows: list[dict], key: str) -> dict[str, dict]:
    return {row[key]: row for row in rows if not is_blank(row.get(key))}


def partition_rows(snapshot: dict, level: str) -> dict[str, list[dict]]:
    return {
        "RULE_EXCLUDED": [row for row in snapshot["excluded"]
                          if row["review_level"] == level],
        "IN_SCOPE_CONSENSUS": [row for row in snapshot["consensus"]
                               if row["review_level"] == level],
        "IN_SCOPE_DISAGREEMENT": snapshot["levels"][level]["adjudication"],
    }


def validate_snapshot(snapshot: dict) -> dict:
    """Validate completeness, provenance, and the full 124/330 partition.

    No expected M9E count is forced. Template keys define the actual universe.
    Every issue is reported; no missing field or decision is repaired.
    """
    issues: list[dict] = []
    missing_fields: dict[str, dict[str, list[str]]] = {}
    invalid_decisions: dict[str, list[dict]] = {}
    partition_summary = {}
    duplicate_keys = {}
    leakage = []
    field_counts = Counter()

    def add(code: str, level: str, key: object, detail: str) -> None:
        issues.append({"code": code, "level": level, "row_key": text_value(key),
                       "detail": detail})

    for level, spec in LEVELS.items():
        tables = snapshot["levels"][level]
        template_rows = tables["template"]
        template_keys = [row.get(spec["key"]) for row in template_rows]
        template_set = set(template_keys)
        duplicate_keys[level] = {}
        for source_name in ("template", "giang", "tin"):
            keys = [row.get(spec["key"]) for row in tables[source_name]]
            duplicate_keys[level][source_name] = duplicates(keys)
            if duplicate_keys[level][source_name]:
                add("DUPLICATE_KEY", level, ",".join(duplicate_keys[level][source_name]),
                    f"Duplicate {spec['key']} in {source_name}")
            if set(keys) != template_set:
                add("SOURCE_KEY_SET_MISMATCH", level, source_name,
                    f"missing={len(template_set - set(keys))}, extra={len(set(keys) - template_set)}")
        template = index_unique(template_rows, spec["key"])
        giang = index_unique(tables["giang"], spec["key"])
        tin = index_unique(tables["tin"], spec["key"])
        immutable_columns = tables["template_headers"][:(13 if level == "LEXICAL" else 16)]
        for reviewer_name, reviewer_rows in (("giang", giang), ("tin", tin)):
            for key in template_set & set(reviewer_rows):
                for column in immutable_columns:
                    if not reference_equal(reviewer_rows[key][column], template[key][column]):
                        add("REVIEWER_REFERENCE_MISMATCH", level, key,
                            f"{reviewer_name}.{column} differs from clean template")

        parts = partition_rows(snapshot, level)
        keys_by_part = {}
        for part, rows in parts.items():
            key_column = spec["key"] if part == "IN_SCOPE_DISAGREEMENT" else "row_key"
            keys = [row.get(key_column) for row in rows]
            keys_by_part[part] = keys
            duplicate_keys[level][part] = duplicates(keys)
            if duplicate_keys[level][part]:
                add("DUPLICATE_KEY", level, ",".join(duplicate_keys[level][part]),
                    f"Duplicate {key_column} in {part}")
            if any(is_blank(key) for key in keys):
                add("MISSING_KEY", level, part, "Partition row has blank key")
        memberships = defaultdict(list)
        for part, keys in keys_by_part.items():
            for key in keys:
                memberships[key].append(part)
        missing = sorted(template_set - set(memberships))
        extra = sorted(set(memberships) - template_set, key=str)
        overlap = sorted((key for key, parts_of_key in memberships.items()
                          if len(set(parts_of_key)) > 1), key=str)
        for key in missing:
            add("MISSING_PARTITION_ROW", level, key, "Template key is absent from all partitions")
        for key in extra:
            add("UNKNOWN_PARTITION_ROW", level, key, "Partition key is absent from template")
        for key in overlap:
            add("MULTIPLE_PARTITIONS", level, key,
                f"Key appears in {memberships[key]}")
        partition_summary[level] = {
            "template_rows": len(template_rows),
            "rule_excluded": len(parts["RULE_EXCLUDED"]),
            "in_scope_consensus": len(parts["IN_SCOPE_CONSENSUS"]),
            "adjudication": len(parts["IN_SCOPE_DISAGREEMENT"]),
            "missing_keys": [text_value(k) for k in missing],
            "extra_keys": [text_value(k) for k in extra],
            "overlapping_keys": [text_value(k) for k in overlap],
            "valid": not (missing or extra or overlap or any(duplicate_keys[level].values())),
        }
        missing_fields[level] = {}
        invalid_decisions[level] = []

        # The refined MASK rule determines the partition, independent of
        # Giang/Tín decisions. Included old-rule MASK rows are leakage.
        for key, clean in template.items():
            reason = mask_rule_exclusion_reason(
                clean["target"], clean["subtype"], clean["variant"])
            memberships_for_key = memberships.get(key, [])
            if reason and "RULE_EXCLUDED" not in memberships_for_key:
                leakage.append({"level": level, "row_key": key, "reason": reason})
                add("RULE_EXCLUDED_LEAKAGE", level, key,
                    f"Refined MASK rule requires exclusion: {reason}")
            if not reason and "RULE_EXCLUDED" in memberships_for_key:
                add("UNWARRANTED_RULE_EXCLUSION", level, key,
                    "Current rule does not exclude this item")
            if level == "CONTEXTUAL":
                try:
                    expected = reconstruct(clean["final_canonical"],
                                           clean["start_char"], clean["end_char"],
                                           clean["variant"])
                    if expected != clean["generated_variant_sentence"]:
                        add("RECONSTRUCTION_MISMATCH", level, key,
                            "Template generated sentence differs from canonical replacement")
                    if clean["final_canonical"][clean["start_char"]:clean["end_char"]] != clean["matched_surface"]:
                        add("MATCHED_SPAN_MISMATCH", level, key,
                            "Matched surface differs from canonical offsets")
                except (TypeError, ValueError) as exc:
                    add("INVALID_OFFSETS", level, key, str(exc))

        for part, rows in parts.items():
            key_column = spec["key"] if part == "IN_SCOPE_DISAGREEMENT" else "row_key"
            for row in rows:
                key = row.get(key_column)
                if key not in template or key not in giang or key not in tin:
                    continue
                clean, g, t = template[key], giang[key], tin[key]
                for column in spec["reference"]:
                    if column in row and not reference_equal(row[column], clean[column]):
                        add("REFERENCE_MISMATCH", level, key,
                            f"{part}.{column} differs from clean template")
                for reviewer_name, reviewer_row in (("giang", g), ("tin", t)):
                    expected_decision = reviewer_row[spec["decision"]]
                    expected_reason = reviewer_row[spec["reason"]]
                    if expected_decision not in ALLOWED_DECISIONS:
                        add("INVALID_REVIEWER_DECISION", level, key,
                            f"{reviewer_name} original decision is invalid")
                    if row[f"{reviewer_name}_decision"] != expected_decision:
                        add("REVIEWER_DECISION_MISMATCH", level, key,
                            f"{part} {reviewer_name} decision differs from source workbook")
                    if f"{reviewer_name}_reason" in row and not reference_equal(
                            row[f"{reviewer_name}_reason"], expected_reason):
                        add("REVIEWER_REASON_MISMATCH", level, key,
                            f"{part} {reviewer_name} reason differs from source workbook")
                gd, td = g[spec["decision"]], t[spec["decision"]]
                if part == "RULE_EXCLUDED":
                    expected_reason = mask_rule_exclusion_reason(
                        clean["target"], clean["subtype"], clean["variant"])
                    if row["scope_status"] != "OUT_OF_SCOPE_BY_RULE_REFINEMENT":
                        add("INVALID_SCOPE_STATUS", level, key,
                            "Rule Excluded row lacks out-of-scope status")
                    if row["rule_exclusion_reason"] != expected_reason:
                        add("RULE_REASON_MISMATCH", level, key,
                            "Exclusion reason differs from current rule")
                elif part == "IN_SCOPE_CONSENSUS":
                    if gd != td or row["consensus_decision"] != gd:
                        add("INVALID_CONSENSUS", level, key,
                            "Consensus row does not match both reviewer decisions")
                else:
                    if gd == td:
                        add("INVALID_DISAGREEMENT", level, key,
                            "Adjudication row has reviewer agreement")
                    if "disagreement_type" in row and gd != td and row["disagreement_type"] != disagreement_type(gd, td):
                        add("DISAGREEMENT_TYPE_MISMATCH", level, key,
                            "Direction label differs from reviewer decisions")
                    absent = [field for field in REQUIRED_ADJUDICATION
                              if is_blank(row.get(field))]
                    if absent:
                        missing_fields[level][text_value(key)] = absent
                        for field in absent:
                            field_counts[(level, field)] += 1
                    decision = row.get("final_adjudicated_decision")
                    if not is_blank(decision) and decision not in ALLOWED_DECISIONS:
                        invalid_decisions[level].append({"row_key": text_value(key),
                                                         "value": text_value(decision)})

    if snapshot["qa_issues"]:
        add("UPSTREAM_QA_ISSUES", "ALL", "QA Issues",
            f"Comparison workbook contains {len(snapshot['qa_issues'])} QA issue rows")
    unknown_levels = [row for row in snapshot["excluded"] + snapshot["consensus"]
                      if row.get("review_level") not in LEVELS]
    for row in unknown_levels:
        add("UNKNOWN_REVIEW_LEVEL", "ALL", row.get("row_key"),
            f"Unexpected review_level {row.get('review_level')!r}")

    incomplete_count = {
        level: len(set(missing_fields[level]) |
                   {row["row_key"] for row in invalid_decisions[level]})
        for level in LEVELS
    }
    total_incomplete = sum(incomplete_count.values())
    structural_ok = not issues and not any(invalid_decisions.values())
    ready = structural_ok and total_incomplete == 0
    return {
        "status": "READY_FOR_FINALIZATION" if ready else "NOT_READY_FOR_FINALIZATION",
        "script_version": VERSION,
        "adjudication": {
            level: {"total": partition_summary[level]["adjudication"],
                    "completed": partition_summary[level]["adjudication"] - incomplete_count[level],
                    "incomplete": incomplete_count[level]}
            for level in LEVELS
        },
        "total_incomplete": total_incomplete,
        "missing_required_fields": missing_fields,
        "missing_field_counts": {level: {field: field_counts[(level, field)]
                                         for field in REQUIRED_ADJUDICATION}
                                 for level in LEVELS},
        "invalid_decision_values": invalid_decisions,
        "duplicate_keys": duplicate_keys,
        "partition_validation": partition_summary,
        "rule_excluded_leakage": leakage,
        "validation_issues": issues,
        "upstream_qa_issue_count": len(snapshot["qa_issues"]),
        "input_sha256": snapshot["input_sha256"],
    }


def build_final_rows(snapshot: dict, readiness: dict) -> dict[str, list[dict]]:
    """Merge only explicit consensus or completed joint decisions."""
    if readiness["status"] != "READY_FOR_FINALIZATION":
        raise FinalizationNotReady("Joint adjudication is incomplete or validation failed")
    result = {}
    for level, spec in LEVELS.items():
        tables = snapshot["levels"][level]
        giang = index_unique(tables["giang"], spec["key"])
        tin = index_unique(tables["tin"], spec["key"])
        partitions = partition_rows(snapshot, level)
        by_key = {}
        for part, rows in partitions.items():
            column = spec["key"] if part == "IN_SCOPE_DISAGREEMENT" else "row_key"
            by_key.update({row[column]: (part, row) for row in rows})
        final_rows = []
        for clean in tables["template"]:
            key = clean[spec["key"]]
            part, row = by_key[key]
            base = {column: clean[column] for column in tables["template_headers"][:(
                13 if level == "LEXICAL" else 16)]}
            gd, td = giang[key][spec["decision"]], tin[key][spec["decision"]]
            base.update({
                "scope_status": ("OUT_OF_SCOPE_BY_RULE_REFINEMENT" if part == "RULE_EXCLUDED"
                                 else part),
                "rule_exclusion_reason": row["rule_exclusion_reason"] if part == "RULE_EXCLUDED" else "",
                "giang_decision": gd, "giang_reason": giang[key][spec["reason"]],
                "tin_decision": td, "tin_reason": tin[key][spec["reason"]],
                "final_decision": "", "final_reason": "", "final_decision_source": "",
                "adjudicators": "", "adjudication_date": "", "adjudication_notes": "",
            })
            if part == "IN_SCOPE_CONSENSUS":
                base["final_decision"] = gd
                base["final_decision_source"] = "CONSENSUS"
            elif part == "IN_SCOPE_DISAGREEMENT":
                base["final_decision"] = row["final_adjudicated_decision"]
                base["final_reason"] = row["final_adjudicated_reason"]
                base["final_decision_source"] = "JOINT_ADJUDICATION"
                base["adjudicators"] = row["adjudicators"]
                base["adjudication_date"] = row["adjudication_date"]
                base["adjudication_notes"] = row.get("adjudication_notes") or ""
            final_rows.append(base)
        result[level] = final_rows
    result["ELIGIBLE_CONTEXTUAL"] = [row for row in result["CONTEXTUAL"]
                                     if row["scope_status"] != "OUT_OF_SCOPE_BY_RULE_REFINEMENT"
                                     and row["final_decision"] == "eligible"]
    return result


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="raise")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: text_value(row.get(column)) for column in columns})


def finalize(snapshot: dict, readiness: dict, output_dir: Path = DEFAULT_FINAL) -> dict:
    """Write future final outputs only after all readiness gates pass."""
    if readiness["status"] != "READY_FOR_FINALIZATION":
        raise FinalizationNotReady(
            f"Cannot finalize: {readiness['total_incomplete']} incomplete adjudications; "
            f"{len(readiness['validation_issues'])} validation issues; "
            f"{sum(map(len, readiness['invalid_decision_values'].values()))} invalid decisions")
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing final output directory: {output_dir}")
    for name, path_text in snapshot.get("paths", {}).items():
        if sha256(Path(path_text)) != snapshot["input_sha256"][name]:
            raise RuntimeError(f"Input changed after readiness validation: {name}")
    rows = build_final_rows(snapshot, readiness)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    files = {
        "LEXICAL": "m9e_final_lexical_decisions.csv",
        "CONTEXTUAL": "m9e_final_contextual_decisions.csv",
        "ELIGIBLE_CONTEXTUAL": "m9e_final_eligible_contextual.csv",
    }
    with tempfile.TemporaryDirectory(prefix="m9e_final_staging_", dir=output_dir.parent) as tmp:
        staging = Path(tmp)
        for level, filename in files.items():
            columns = (list(rows[level][0]) if rows[level] else
                       list(snapshot["levels"]["CONTEXTUAL" if level == "ELIGIBLE_CONTEXTUAL" else level]
                            ["template_headers"][:(16 if level != "LEXICAL" else 13)]) +
                       list(SHARED_OUTPUT_COLUMNS))
            write_csv(staging / filename, rows[level], columns)
            with (staging / filename).open(encoding="utf-8-sig", newline="") as stream:
                written = list(csv.DictReader(stream))
            if len(written) != len(rows[level]):
                raise RuntimeError(f"CSV round-trip row count differs: {filename}")
        with (staging / files["ELIGIBLE_CONTEXTUAL"]).open(
                encoding="utf-8-sig", newline="") as stream:
            saved_eligible = list(csv.DictReader(stream))
        if any(row["scope_status"] == "OUT_OF_SCOPE_BY_RULE_REFINEMENT"
               or row["final_decision"] != "eligible" for row in saved_eligible):
            raise RuntimeError("Eligible contextual CSV contains an excluded/non-eligible row")
        metadata = {
            "milestone": "M9E", "script_version": VERSION,
            "status": "FINALIZED_HUMAN_VALIDATED",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "inputs": snapshot["paths"], "input_sha256": snapshot["input_sha256"],
            "partition": readiness["partition_validation"],
            "row_counts": {level: len(rowset) for level, rowset in rows.items()},
            "final_decision_distribution": {
                level: dict(Counter(row["final_decision"] or "OUT_OF_SCOPE"
                                    for row in rows[level]))
                for level in ("LEXICAL", "CONTEXTUAL")},
            "eligible_contextual_count": len(rows["ELIGIBLE_CONTEXTUAL"]),
            "excluded_counts": {level: sum(row["scope_status"] == "OUT_OF_SCOPE_BY_RULE_REFINEMENT"
                                           for row in rows[level])
                                for level in ("LEXICAL", "CONTEXTUAL")},
            "csv_sha256": {filename: sha256(staging / filename) for filename in files.values()},
        }
        metadata_path = staging / "m9e_finalization_metadata.json"
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2, default=text_value) + "\n",
                                 encoding="utf-8")
        report_lines = [
            "# M9E finalization — Human-Validated Obfuscation v2 decisions",
            "",
            "Final decisions originate only from **CONSENSUS** or **JOINT_ADJUDICATION**. "
            "Rule-excluded historical rows have no final benchmark decision.",
            "",
            "## Partition and final decisions",
            "",
            "| Level | Rule excluded | Consensus | Joint adjudication | Total | Eligible | Uncertain | Rejected |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for level in ("LEXICAL", "CONTEXTUAL"):
            part = readiness["partition_validation"][level]
            dist = Counter(row["final_decision"] for row in rows[level])
            report_lines.append(
                f"| {level} | {part['rule_excluded']} | {part['in_scope_consensus']} | "
                f"{part['adjudication']} | {part['template_rows']} | "
                f"{dist['eligible']} | {dist['uncertain']} | {dist['rejected']} |")
        report_lines += [
            "", f"Eligible contextual occurrences: **{len(rows['ELIGIBLE_CONTEXTUAL'])}**. "
            "This set is filtered by contextual scope and contextual final decision only; "
            "lexical decisions are retained separately.", "",
            "## Subtype distribution", "",
            "| Level | Subtype | Total | Eligible | Uncertain | Rejected | Rule excluded |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for level in ("LEXICAL", "CONTEXTUAL"):
            for subtype in ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK"):
                subset = [row for row in rows[level] if row["subtype"] == subtype]
                dist = Counter(row["final_decision"] for row in subset)
                report_lines.append(
                    f"| {level} | {subtype} | {len(subset)} | {dist['eligible']} | "
                    f"{dist['uncertain']} | {dist['rejected']} | {dist['']} |")
        report_lines += ["", "## Technical QA and lineage", "",
                         "- All template keys occur exactly once across the three scope partitions.",
                         "- No refined-rule MASK exclusion leaks into the eligible set.",
                         "- Original reviewer decisions and reasons are preserved unchanged.",
                         "- All adjudication fields were complete and final decisions were in the allowed enum.",
                         "- All contextual generated sentences reconstruct from Final Canonical and offsets.",
                         "- Inputs and SHA-256 hashes are recorded in metadata.", "",
                         "## Output files and SHA-256", ""]
        for filename in files.values():
            report_lines.append(f"- `{output_dir / filename}` — `{metadata['csv_sha256'][filename]}`")
        report_lines.append(f"- `{output_dir / metadata_path.name}` — `{sha256(metadata_path)}`")
        report_lines += [f"- `{output_dir / 'm9e_finalization_report.md'}`", "",
                         "No classifier, normalizer, Severity, or C3 benchmark construction was run.", ""]
        (staging / "m9e_finalization_report.md").write_text("\n".join(report_lines), encoding="utf-8")
        for name, path_text in snapshot.get("paths", {}).items():
            if sha256(Path(path_text)) != snapshot["input_sha256"][name]:
                raise RuntimeError(f"Input changed during final output staging: {name}")
        # The destination does not exist and no source file is touched.
        staging.rename(output_dir)
    return metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check-readiness", action="store_true")
    modes.add_argument("--finalize", action="store_true")
    parser.add_argument("--workbook", type=Path, default=DEFAULT_PATHS["comparison"])
    parser.add_argument("--template", type=Path, default=DEFAULT_PATHS["template"])
    parser.add_argument("--giang", type=Path, default=DEFAULT_PATHS["giang"])
    parser.add_argument("--tin", type=Path, default=DEFAULT_PATHS["tin"])
    parser.add_argument("--rulebook", type=Path, default=DEFAULT_PATHS["rulebook"])
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_FINAL)
    args = parser.parse_args(argv)
    paths = {"comparison": args.workbook, "template": args.template,
             "giang": args.giang, "tin": args.tin, "rulebook": args.rulebook}
    try:
        snapshot = load_snapshot(paths)
        readiness = validate_snapshot(snapshot)
        if args.check_readiness:
            print(json.dumps(readiness, ensure_ascii=False, indent=2, default=text_value))
            return 0
        metadata = finalize(snapshot, readiness, args.output_dir)
        print(json.dumps({"status": metadata["status"],
                          "output_dir": str(args.output_dir.resolve()),
                          "row_counts": metadata["row_counts"]}, ensure_ascii=False))
        return 0
    except (FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        print(json.dumps({"status": "FINALIZATION_BLOCKED" if args.finalize else "INVALID_INPUT",
                          "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
