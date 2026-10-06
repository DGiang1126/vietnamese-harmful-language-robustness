"""Compare immutable M9E reviews and prepare, but never decide, adjudication rows.

The clean M9E template is the sole authority for reference columns. Reviewer
workbooks are read-only evidence. Historical M9D MASK output is classified
against the current M9E-refined rule without changing those outputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.perturbations.keyboard import alphabetic_graphemes


DIRECTORY = ROOT / "data/interim/obfuscation_v2_m9e"
FILES = {
    "template": DIRECTORY / "m9e_contextual_review_template.xlsx",
    "giang": DIRECTORY / "m9e_Giang_secondary_review.xlsx",
    "tin": DIRECTORY / "m9e_Tin_first_review.xlsx",
}
RULEBOOK = ROOT / "docs/rules/obfuscation.md"
DEFAULT_JSON = ROOT / "tmp/m9e_adjudication_build_input.json"
ALLOWED = frozenset({"eligible", "uncertain", "rejected"})

REVIEW_SPECS = {
    "Lexical Variant Review": {
        "level": "LEXICAL", "key": "lexical_review_key", "expected": 124,
        "immutable_count": 13, "decision": "m9e_reviewer_decision",
        "reason": "m9e_reviewer_reason", "reviewer": "m9e_reviewer",
        "date": "m9e_review_date",
    },
    "Contextual Occurrence Review": {
        "level": "CONTEXTUAL", "key": "occurrence_id", "expected": 330,
        "immutable_count": 16, "decision": "contextual_review_decision",
        "reason": "contextual_review_reason", "reviewer": "reviewer",
        "date": "review_date",
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_current_rulebook(text: str) -> None:
    """Fail closed if the local rulebook/pipeline lacks M9E MASK refinement."""
    required = (
        "## 21. MASK Part 1 Rule - M9E-refined",
        "replace exactly 1 non-initial grapheme",
        "preserve grapheme đầu tiên",
        "sau masking phải còn ít nhất 2 grapheme",
        "target có < 3 grapheme",
        "# Final Operational Pipeline",
        "generate non-initial mask positions only",
    )
    missing = [phrase for phrase in required if phrase not in text]
    if missing:
        raise ValueError(f"Local Giang rulebook lacks current M9E MASK refinement: {missing}")


def mask_rule_exclusion_reason(target: str, subtype: str, variant: str) -> str | None:
    """Classify M9D historical MASK lexical forms under the refined rule.

    Target lookup is case-insensitive because M9D variants retain the source
    sentence's case. No accent stripping or fuzzy match is used.
    """
    if subtype != "OBF_MASK":
        return None
    graphemes = alphabetic_graphemes(unicodedata.normalize("NFC", target))
    if len(graphemes) < 3:
        return "SHORT_TARGET_MASK_EXCLUDED"
    surface = unicodedata.normalize("NFC", variant).casefold()
    positions = [index for index in range(len(graphemes))
                 if ("".join(graphemes[:index]) + "*" +
                     "".join(graphemes[index + 1:])).casefold() == surface]
    if len(positions) != 1:
        return "MASK_STRUCTURE_EXCLUDED"
    if positions[0] == 0:
        return "INITIAL_MASK_EXCLUDED"
    return None


def reviewer_agreement(giang: object, tin: object) -> str:
    return "AGREE" if giang == tin else "DISAGREE"


def disagreement_type(giang: str, tin: str) -> str:
    if giang == tin:
        raise ValueError("A disagreement type requires two different decisions")
    order = {"eligible": 0, "uncertain": 1, "rejected": 2}
    return "_vs_".join(value.upper() for value in
                        sorted((str(giang), str(tin)), key=lambda value: order.get(value, 99)))


def reconstruct(canonical: str, start: int, end: int, variant: str) -> str:
    if not isinstance(canonical, str) or not isinstance(variant, str):
        raise ValueError("Canonical text and variant must be strings")
    if not (0 <= start < end <= len(canonical)):
        raise ValueError("Invalid canonical character offsets")
    return canonical[:start] + variant + canonical[end:]


def outside_target_modified(canonical: str, generated: str, start: int, end: int) -> bool:
    return not (isinstance(generated, str)
                and generated.startswith(canonical[:start])
                and generated.endswith(canonical[end:]))


def blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def reference_equal(left: object, right: object) -> bool:
    # WPS serializes empty cells as either None or ""; both mean blank.
    return (blank(left) and blank(right)) or left == right


def json_cell(value: object) -> object:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def load_sheet(workbook, sheet_name: str) -> tuple[list[str], list[dict]]:
    rows = workbook[sheet_name].values
    headers = list(next(rows))
    return headers, [dict(zip(headers, row)) for row in rows]


def issue(kind: str, sheet: str, key: str, column: str, giang: object, tin: object,
          template: object, severity: str, note: str) -> list:
    return [kind, sheet, key, column, json_cell(giang), json_cell(tin),
            json_cell(template), severity, note]


def analyze() -> dict:
    if not all(path.is_file() for path in FILES.values()):
        missing = [str(path) for path in FILES.values() if not path.is_file()]
        raise FileNotFoundError(f"Missing required workbook: {missing}")
    require_current_rulebook(RULEBOOK.read_text(encoding="utf-8"))
    initial_hashes = {name: sha256(path) for name, path in FILES.items()}
    initial_hashes["rulebook"] = sha256(RULEBOOK)
    books = {name: load_workbook(path, read_only=True, data_only=True)
             for name, path in FILES.items()}
    try:
        source = {}
        qa = []
        for sheet_name, spec in REVIEW_SPECS.items():
            payload = {}
            for reviewer_name, workbook in books.items():
                headers, rows = load_sheet(workbook, sheet_name)
                if len(rows) != spec["expected"]:
                    raise ValueError(f"{reviewer_name} {sheet_name} has {len(rows)} rows")
                keys = [row[spec["key"]] for row in rows]
                if any(blank(key) for key in keys) or len(set(keys)) != len(keys):
                    raise ValueError(f"Missing/duplicated {spec['key']} in {reviewer_name}")
                payload[reviewer_name] = (headers, {row[spec["key"]]: row for row in rows}, keys)
            template_headers = payload["template"][0]
            for name in ("giang", "tin"):
                if payload[name][0] != template_headers:
                    raise ValueError(f"Header schema differs in {name} {sheet_name}")
                if set(payload[name][1]) != set(payload["template"][1]):
                    raise ValueError(f"Key set differs in {name} {sheet_name}")
            source[sheet_name] = payload

        # Ancillary reference sheets are not adjudication targets. Flag any
        # immutable changes there too, without treating confirmation cells as
        # review decisions.
        for sheet_name, immutable_count, key_column in (
                ("Historical Reuse", 11, "lexical_review_key"),
                ("Source Overview", 12, "source_id")):
            rows_by_book = {}
            for name, workbook in books.items():
                headers, rows = load_sheet(workbook, sheet_name)
                rows_by_book[name] = (headers, {row[key_column]: row for row in rows})
            headers, template_rows = rows_by_book["template"]
            for name in ("giang", "tin"):
                other_headers, other_rows = rows_by_book[name]
                if other_headers != headers or set(other_rows) != set(template_rows):
                    raise ValueError(f"Reference-only sheet schema/keys differ: {name} {sheet_name}")
                for row_key, clean in template_rows.items():
                    other = other_rows[row_key]
                    for column in headers[:immutable_count]:
                        if not reference_equal(other[column], clean[column]):
                            qa.append(issue("IMMUTABLE_MISMATCH", sheet_name, row_key, column,
                                            rows_by_book["giang"][1][row_key][column],
                                            rows_by_book["tin"][1][row_key][column],
                                            clean[column], "ERROR", f"{name} reference cell differs"))
    finally:
        for workbook in books.values():
            workbook.close()

    occurrence_template = source["Contextual Occurrence Review"]["template"][1]
    context_by_lexical = defaultdict(list)
    for row in occurrence_template.values():
        context_by_lexical[row["lexical_review_key"]].append(row)

    lexical_adjudication = []
    contextual_adjudication = []
    rule_excluded = []
    consensus = []
    records = []
    decision_counts = Counter()
    comparison_counts = Counter()
    exclusion_counts = Counter()
    subtype_counts = Counter()
    direction_counts = Counter()
    matrix = Counter()
    reconstruction_counts = Counter()

    for sheet_name, spec in REVIEW_SPECS.items():
        level = spec["level"]
        headers, template_rows, ordered_keys = source[sheet_name]["template"]
        immutable_columns = headers[:spec["immutable_count"]]
        giang_rows = source[sheet_name]["giang"][1]
        tin_rows = source[sheet_name]["tin"][1]
        for row_key in ordered_keys:
            clean = template_rows[row_key]
            giang = giang_rows[row_key]
            tin = tin_rows[row_key]
            for reviewer_name, row in (("giang", giang), ("tin", tin)):
                for column in immutable_columns:
                    if not reference_equal(row[column], clean[column]):
                        qa.append(issue("IMMUTABLE_MISMATCH", sheet_name, row_key, column,
                                        giang[column], tin[column], clean[column], "ERROR",
                                        f"{reviewer_name} reference cell differs"))
                for column, missing_type in ((spec["decision"], "MISSING_DECISION"),
                                             (spec["reason"], "MISSING_REASON"),
                                             (spec["reviewer"], "MISSING_REVIEWER"),
                                             (spec["date"], "MISSING_REVIEW_DATE")):
                    if blank(row[column]):
                        qa.append(issue(missing_type, sheet_name, row_key, column,
                                        giang[column], tin[column], clean[column], "ERROR",
                                        f"{reviewer_name} field is blank"))
                if not blank(row[spec["decision"]]) and row[spec["decision"]] not in ALLOWED:
                    qa.append(issue("INVALID_DECISION_ENUM", sheet_name, row_key,
                                    spec["decision"], giang[spec["decision"]],
                                    tin[spec["decision"]], None, "ERROR",
                                    f"{reviewer_name} decision is outside allowed enum"))

            gd, td = giang[spec["decision"]], tin[spec["decision"]]
            agreement = reviewer_agreement(gd, td)
            target, subtype = clean["target"], clean["subtype"]
            variant = clean["variant"]
            exclusion = mask_rule_exclusion_reason(target, subtype, variant)
            scope = ("OUT_OF_SCOPE_BY_RULE_REFINEMENT" if exclusion else
                     "IN_SCOPE_CONSENSUS" if agreement == "AGREE" else
                     "IN_SCOPE_DISAGREEMENT")
            adjudication_required = scope == "IN_SCOPE_DISAGREEMENT"
            direction = disagreement_type(gd, td) if agreement == "DISAGREE" else None
            decision_counts[(level, "giang", gd)] += 1
            decision_counts[(level, "tin", td)] += 1
            comparison_counts[(level, agreement)] += 1
            matrix[(level, gd, td)] += 1
            subtype_counts[(level, subtype, "total")] += 1
            if agreement == "DISAGREE":
                direction_counts[(level, "raw", direction)] += 1
                subtype_counts[(level, subtype, "raw_disagreement")] += 1
            if exclusion:
                exclusion_counts[(level, exclusion, agreement)] += 1
                subtype_counts[(level, subtype, "rule_excluded")] += 1
            elif adjudication_required:
                direction_counts[(level, "in_scope", direction)] += 1
                subtype_counts[(level, subtype, "adjudication_required")] += 1
            else:
                subtype_counts[(level, subtype, "in_scope_consensus")] += 1

            records.append({"level": level, "row_key": row_key, "subtype": subtype,
                            "giang_decision": gd, "tin_decision": td,
                            "reviewer_agreement": agreement, "scope_status": scope,
                            "rule_exclusion_reason": exclusion,
                            "adjudication_required": adjudication_required,
                            "disagreement_type": direction})

            if level == "CONTEXTUAL":
                canonical = clean["final_canonical"]
                start, end = clean["start_char"], clean["end_char"]
                if not isinstance(start, int) or not isinstance(end, int):
                    raise ValueError(f"Non-integer offsets in clean template: {row_key}")
                expected = reconstruct(canonical, start, end, variant)
                for name, row in (("template", clean), ("giang", giang), ("tin", tin)):
                    generated = row["generated_variant_sentence"]
                    if generated != expected:
                        reconstruction_counts[(name, "mismatch")] += 1
                        qa.append(issue("RECONSTRUCTION_MISMATCH", sheet_name, row_key,
                                        "generated_variant_sentence",
                                        giang["generated_variant_sentence"],
                                        tin["generated_variant_sentence"], expected,
                                        "ERROR", f"{name} sentence differs from template reconstruction"))
                    if outside_target_modified(canonical, generated, start, end):
                        reconstruction_counts[(name, "outside_target_modification")] += 1
                if canonical[start:end] != clean["matched_surface"]:
                    qa.append(issue("MATCHED_SPAN_MISMATCH", sheet_name, row_key,
                                    "matched_surface", giang["matched_surface"],
                                    tin["matched_surface"], clean["matched_surface"],
                                    "ERROR", "Clean template matched span does not match offsets"))

            if exclusion:
                if level == "LEXICAL":
                    contexts = context_by_lexical[row_key]
                    if not contexts:
                        raise ValueError(f"No contextual source for lexical key {row_key}")
                    example = next((r for r in contexts
                                    if r["source_id"] == clean["example_source_id"]), contexts[0])
                    source_id = example["source_id"]
                    canonical = example["final_canonical"]
                    generated = example["generated_variant_sentence"]
                    lexical_key = row_key
                else:
                    source_id = clean["source_id"]
                    canonical = clean["final_canonical"]
                    generated = clean["generated_variant_sentence"]
                    lexical_key = clean["lexical_review_key"]
                rule_excluded.append([level, row_key, source_id, lexical_key, target,
                                      subtype, variant, canonical, generated, gd,
                                      giang[spec["reason"]], td, tin[spec["reason"]],
                                      exclusion, scope])
            elif adjudication_required:
                if level == "LEXICAL":
                    lexical_adjudication.append([
                        clean["lexical_review_key"], target, subtype, variant,
                        clean["occurrence_count"], clean["source_count"],
                        clean["example_source_id"], gd, giang[spec["reason"]],
                        td, tin[spec["reason"]], direction,
                        None, None, None, None, None,
                    ])
                else:
                    contextual_adjudication.append([
                        clean["occurrence_id"], clean["source_id"],
                        clean["lexical_review_key"], target, subtype, variant,
                        clean["label"], clean["matched_surface"], clean["position_id"],
                        clean["start_char"], clean["end_char"], clean["rule_id"],
                        clean["config_version"], clean["final_canonical"],
                        clean["generated_variant_sentence"], gd,
                        giang[spec["reason"]], td, tin[spec["reason"]], direction,
                        None, None, None, None, None,
                    ])
            else:
                consensus.append([level, row_key,
                                  clean["example_source_id"] if level == "LEXICAL" else clean["source_id"],
                                  target, subtype, variant, gd, td, gd])

    # Every reviewed row appears exactly once in one of the three scope tabs.
    if len(rule_excluded) + len(lexical_adjudication) + len(contextual_adjudication) + len(consensus) != 454:
        raise ValueError("Scope partition does not cover all 454 review rows")
    if {r[0] for r in lexical_adjudication} & {r[1] for r in rule_excluded if r[0] == "LEXICAL"}:
        raise ValueError("Excluded lexical item reached adjudication")
    if {r[0] for r in contextual_adjudication} & {r[1] for r in rule_excluded if r[0] == "CONTEXTUAL"}:
        raise ValueError("Excluded contextual item reached adjudication")

    def count(level: str, agreement: str) -> int:
        return comparison_counts[(level, agreement)]

    summary_rows = []
    def add(section: str, level: str, metric: str, subtype: str = "",
            direction: str = "", value: object = "", note: str = "") -> None:
        summary_rows.append([section, level, metric, subtype, direction, value, note])

    for level in ("LEXICAL", "CONTEXTUAL", "TOTAL"):
        levels = ("LEXICAL", "CONTEXTUAL") if level == "TOTAL" else (level,)
        total = sum(124 if part == "LEXICAL" else 330 for part in levels)
        agree = sum(count(part, "AGREE") for part in levels)
        disagree = sum(count(part, "DISAGREE") for part in levels)
        excluded = sum(v for (part, _, _), v in exclusion_counts.items() if part in levels)
        removed = sum(v for (part, _, agr), v in exclusion_counts.items()
                      if part in levels and agr == "DISAGREE")
        actionable = disagree - removed
        add("scope", level, "total_rows", value=total)
        add("scope", level, "raw_agree", value=agree)
        add("scope", level, "raw_disagree", value=disagree)
        add("scope", level, "raw_agreement_rate", value=f"{agree / total:.2%}")
        add("scope", level, "rule_excluded", value=excluded)
        add("scope", level, "disagreements_removed_by_rule", value=removed)
        add("scope", level, "in_scope_consensus", value=agree - (excluded - removed))
        add("scope", level, "adjudication_required", value=actionable)
        for reviewer in ("giang", "tin"):
            for decision in ("eligible", "uncertain", "rejected"):
                value = sum(decision_counts[(part, reviewer, decision)] for part in levels)
                add("reviewer_distribution", level, f"{reviewer}_{decision}", value=value)
        for subtype in ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK"):
            for metric in ("total", "raw_disagreement", "rule_excluded", "adjudication_required"):
                value = sum(subtype_counts[(part, subtype, metric)] for part in levels)
                add("subtype", level, metric, subtype=subtype, value=value)
        for stage in ("raw", "in_scope"):
            for direction in ("ELIGIBLE_vs_UNCERTAIN", "ELIGIBLE_vs_REJECTED",
                              "UNCERTAIN_vs_REJECTED"):
                value = sum(direction_counts[(part, stage, direction)] for part in levels)
                add("disagreement_direction", level, stage, direction=direction, value=value)
        for gd in ("eligible", "uncertain", "rejected"):
            for td in ("eligible", "uncertain", "rejected"):
                value = sum(matrix[(part, gd, td)] for part in levels)
                add("agreement_matrix", level, "giang_to_tin", direction=f"{gd} → {td}", value=value)

    for name in ("template", "giang", "tin"):
        add("technical_validation", "CONTEXTUAL", "reconstruction_mismatch",
            direction=name, value=reconstruction_counts[(name, "mismatch")])
        add("technical_validation", "CONTEXTUAL", "outside_target_modification",
            direction=name, value=reconstruction_counts[(name, "outside_target_modification")])
    qa_types = Counter(row[0] for row in qa)
    for kind, value in sorted(qa_types.items()):
        add("qa", "TOTAL", kind, value=value)
    add("qa", "TOTAL", "total_issues", value=len(qa))

    sheets = [
        {"name": "Summary", "headers": ["section", "review_level", "metric", "subtype",
                                        "disagreement_direction_or_reviewer", "value", "note"],
         "rows": summary_rows},
        {"name": "QA Issues", "headers": ["issue_type", "sheet", "row_key", "column",
                                          "giang_value", "tin_value", "template_value",
                                          "severity", "note"], "rows": qa},
        {"name": "Rule Excluded", "headers": ["review_level", "row_key", "source_id",
                                              "lexical_review_key", "target", "subtype", "variant",
                                              "canonical_sentence", "generated_variant_sentence",
                                              "giang_decision", "giang_reason", "tin_decision",
                                              "tin_reason", "rule_exclusion_reason", "scope_status"],
         "rows": rule_excluded},
        {"name": "Lexical Adjudication", "headers": ["lexical_review_key", "target", "subtype",
                                                      "variant", "occurrence_count", "source_count",
                                                      "example_source_id", "giang_decision",
                                                      "giang_reason", "tin_decision", "tin_reason",
                                                      "disagreement_type", "final_adjudicated_decision",
                                                      "final_adjudicated_reason", "adjudicators",
                                                      "adjudication_date", "adjudication_notes"],
         "rows": lexical_adjudication},
        {"name": "Contextual Adjudication", "headers": ["occurrence_id", "source_id",
                                                         "lexical_review_key", "target", "subtype",
                                                         "variant", "label", "matched_surface",
                                                         "position_id", "start_char", "end_char",
                                                         "rule_id", "config_version", "final_canonical",
                                                         "generated_variant_sentence", "giang_decision",
                                                         "giang_reason", "tin_decision", "tin_reason",
                                                         "disagreement_type", "final_adjudicated_decision",
                                                         "final_adjudicated_reason", "adjudicators",
                                                         "adjudication_date", "adjudication_notes"],
         "rows": contextual_adjudication},
        {"name": "In-Scope Consensus", "headers": ["review_level", "row_key", "source_id",
                                                 "target", "subtype", "variant", "giang_decision",
                                                 "tin_decision", "consensus_decision"],
         "rows": consensus},
    ]
    current_hashes = {name: sha256(path) for name, path in FILES.items()}
    current_hashes["rulebook"] = sha256(RULEBOOK)
    if current_hashes != initial_hashes:
        raise RuntimeError("Input file changed during M9E analysis")
    return {
        "sheets": sheets,
        "input_paths": {name: str(path.relative_to(ROOT)).replace("\\", "/")
                        for name, path in FILES.items()} | {"rulebook": "docs/rules/obfuscation.md"},
        "input_sha256_before": initial_hashes,
        "input_sha256_after": current_hashes,
        "counts": {
            "lexical_rows": 124, "contextual_rows": 330,
            "raw_agreement": {level: {agr.lower(): count(level, agr)
                                      for agr in ("AGREE", "DISAGREE")}
                              for level in ("LEXICAL", "CONTEXTUAL")},
            "rule_excluded": {"LEXICAL": sum(r[0] == "LEXICAL" for r in rule_excluded),
                              "CONTEXTUAL": sum(r[0] == "CONTEXTUAL" for r in rule_excluded)},
            "adjudication_required": {"LEXICAL": len(lexical_adjudication),
                                      "CONTEXTUAL": len(contextual_adjudication)},
            "in_scope_consensus": {"LEXICAL": sum(r[0] == "LEXICAL" for r in consensus),
                                   "CONTEXTUAL": sum(r[0] == "CONTEXTUAL" for r in consensus)},
            "qa_issues": len(qa),
            "qa_by_type": dict(sorted(qa_types.items())),
            "reconstruction": {name: {kind: reconstruction_counts[(name, kind)]
                                      for kind in ("mismatch", "outside_target_modification")}
                               for name in ("template", "giang", "tin")},
        },
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_JSON)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite existing build input: {args.output}")
    result = analyze()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n",
                           encoding="utf-8")
    print(json.dumps(result["counts"], ensure_ascii=True))


if __name__ == "__main__":
    main()
