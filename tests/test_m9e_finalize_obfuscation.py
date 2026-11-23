"""M9E finalization tests use fabricated in-memory reviews only."""

import copy
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from m9e_finalize_obfuscation import (  # noqa: E402
    DEFAULT_FINAL, DEFAULT_PATHS, FinalizationNotReady, build_final_rows,
    finalize, load_snapshot, sha256, validate_snapshot,
)

LEX_HEAD = ["lexical_review_key", "target", "subtype", "variant", "occurrence_count",
            "source_count", "example_source_id", "historical_review_status",
            "historical_review_reason", "historical_reviewer",
            "historical_reason_recovery_status", "reuse_classification",
            "potential_review_reuse"]
CTX_HEAD = ["occurrence_id", "source_id", "target", "subtype", "lexical_review_key",
            "raw_text", "final_canonical", "generated_variant_sentence", "label",
            "matched_surface", "position_id", "start_char", "end_char", "variant",
            "rule_id", "config_version"]


def fixture():
    """Three invented rows per level: refined-rule exclusion, consensus, dispute."""
    lex = [dict(zip(LEX_HEAD, [key, target, subtype, variant, 1, 1, "fake-source",
                               None, None, None, None, None, False]))
           for key, target, subtype, variant in [
               ("L_EXC", "chửi", "OBF_MASK", "*hửi"),
               ("L_CON", "chửi", "OBF_SEP", "c.h.ử.i"),
               ("L_DIS", "chết", "OBF_SUB_LEET", "ch3t")]]

    def ctx(key, lexkey, target, subtype, variant, canonical, start, end):
        return dict(zip(CTX_HEAD, [key, f"fake-{key}", target, subtype, lexkey,
                                   canonical, canonical,
                                   canonical[:start] + variant + canonical[end:], 1,
                                   canonical[start:end], f"fake:{start}-{end}", start,
                                   end, variant, "fake-rule", "fake-version"]))

    context = [
        ctx("O_EXC", "L_EXC", "chửi", "OBF_MASK", "*hửi", "Nó chửi tôi", 3, 7),
        ctx("O_CON", "L_DIS", "chết", "OBF_SUB_LEET", "ch3t", "Nó chết rồi", 3, 7),
        ctx("O_DIS", "L_DIS", "chết", "OBF_SUB_LEET", "ch3t", "chết đi", 0, 4),
    ]

    def review(rows, level, decisions, prefix):
        dcol, rcol = (("m9e_reviewer_decision", "m9e_reviewer_reason")
                      if level == "LEXICAL" else
                      ("contextual_review_decision", "contextual_review_reason"))
        key = "lexical_review_key" if level == "LEXICAL" else "occurrence_id"
        return [dict(row, **{dcol: decision, rcol: f"{prefix}_{row[key]}"})
                for row, decision in zip(rows, decisions)]

    lg = review(lex, "LEXICAL", ["rejected", "eligible", "eligible"], "G")
    lt = review(lex, "LEXICAL", ["eligible", "eligible", "uncertain"], "T")
    cg = review(context, "CONTEXTUAL", ["rejected", "eligible", "eligible"], "G")
    ct = review(context, "CONTEXTUAL", ["eligible", "eligible", "uncertain"], "T")

    excluded = []
    for level, clean, g, t, dcol, rcol in [
        ("LEXICAL", lex[0], lg[0], lt[0], "m9e_reviewer_decision", "m9e_reviewer_reason"),
        ("CONTEXTUAL", context[0], cg[0], ct[0], "contextual_review_decision",
         "contextual_review_reason"),
    ]:
        excluded.append({"review_level": level,
                         "row_key": clean["lexical_review_key"] if level == "LEXICAL"
                                    else clean["occurrence_id"],
                         "lexical_review_key": clean["lexical_review_key"],
                         "target": clean["target"], "subtype": clean["subtype"],
                         "variant": clean["variant"],
                         "giang_decision": g[dcol], "giang_reason": g[rcol],
                         "tin_decision": t[dcol], "tin_reason": t[rcol],
                         "rule_exclusion_reason": "INITIAL_MASK_EXCLUDED",
                         "scope_status": "OUT_OF_SCOPE_BY_RULE_REFINEMENT"})
    consensus = [
        {"review_level": "LEXICAL", "row_key": "L_CON", "target": "chửi",
         "subtype": "OBF_SEP", "variant": "c.h.ử.i", "giang_decision": "eligible",
         "tin_decision": "eligible", "consensus_decision": "eligible"},
        {"review_level": "CONTEXTUAL", "row_key": "O_CON", "target": "chết",
         "subtype": "OBF_SUB_LEET", "variant": "ch3t", "giang_decision": "eligible",
         "tin_decision": "eligible", "consensus_decision": "eligible"},
    ]

    def dispute(clean, giang_reason, tin_reason, final):
        return dict(clean, giang_decision="eligible", giang_reason=giang_reason,
                    tin_decision="uncertain", tin_reason=tin_reason,
                    disagreement_type="ELIGIBLE_vs_UNCERTAIN",
                    final_adjudicated_decision=final,
                    final_adjudicated_reason="SYNTHETIC_TEST_ONLY",
                    adjudicators="Synthetic test pair", adjudication_date="2099-01-01",
                    adjudication_notes=None)

    return {
        "levels": {
            "LEXICAL": {"template_headers": LEX_HEAD, "template": lex, "giang": lg,
                        "tin": lt, "adjudication": [dispute(lex[2], "G_L_DIS", "T_L_DIS",
                                                       "uncertain")]},
            "CONTEXTUAL": {"template_headers": CTX_HEAD, "template": context,
                           "giang": cg, "tin": ct,
                           "adjudication": [dispute(context[2], "G_O_DIS", "T_O_DIS",
                                                    "eligible")]},
        },
        "excluded": excluded, "consensus": consensus, "qa_issues": [],
        "paths": {}, "input_sha256": {},
    }


def snapshot_final_artifacts():
    """Read-only snapshot of existing final artifacts."""
    if not DEFAULT_FINAL.exists():
        return None
    if not DEFAULT_FINAL.is_dir():
        raise AssertionError("Final output path is not a directory")
    return {
        p.relative_to(DEFAULT_FINAL).as_posix(): sha256(p)
        for p in sorted(DEFAULT_FINAL.rglob("*"))
        if p.is_file()
    }


class M9EFinalizationTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()

    def assert_blocked_after_blank(self, level, field, value=None):
        self.data["levels"][level]["adjudication"][0][field] = value
        state = validate_snapshot(self.data)
        self.assertEqual(state["status"], "NOT_READY_FOR_FINALIZATION")
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "final"
            with self.assertRaises(FinalizationNotReady):
                finalize(self.data, state, destination)
            self.assertFalse(destination.exists())
        return state

    def test_incomplete_lexical_adjudication_hard_fails(self):
        state = self.assert_blocked_after_blank("LEXICAL", "final_adjudicated_decision")
        self.assertEqual(state["adjudication"]["LEXICAL"]["incomplete"], 1)

    def test_incomplete_contextual_adjudication_hard_fails(self):
        state = self.assert_blocked_after_blank("CONTEXTUAL", "final_adjudicated_decision")
        self.assertEqual(state["adjudication"]["CONTEXTUAL"]["incomplete"], 1)

    def test_invalid_final_decision_enum_hard_fails(self):
        state = self.assert_blocked_after_blank("LEXICAL", "final_adjudicated_decision", "approved")
        self.assertEqual(state["invalid_decision_values"]["LEXICAL"][0]["value"], "approved")

    def test_missing_final_reason_hard_fails(self):
        self.assert_blocked_after_blank("LEXICAL", "final_adjudicated_reason")

    def test_missing_adjudicators_hard_fails(self):
        self.assert_blocked_after_blank("LEXICAL", "adjudicators")

    def test_missing_adjudication_date_hard_fails(self):
        self.assert_blocked_after_blank("CONTEXTUAL", "adjudication_date")

    def test_rule_excluded_never_enters_eligible_contextual(self):
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        self.assertEqual({r["occurrence_id"] for r in rows["ELIGIBLE_CONTEXTUAL"]},
                         {"O_CON", "O_DIS"})

    def test_consensus_uses_common_decision_and_source(self):
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        row = next(r for r in rows["LEXICAL"] if r["lexical_review_key"] == "L_CON")
        self.assertEqual((row["final_decision"], row["final_decision_source"]),
                         ("eligible", "CONSENSUS"))

    def test_disagreement_uses_joint_decision_and_source(self):
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        row = next(r for r in rows["LEXICAL"] if r["lexical_review_key"] == "L_DIS")
        self.assertEqual((row["final_decision"], row["final_decision_source"]),
                         ("uncertain", "JOINT_ADJUDICATION"))
        self.assertEqual(row["final_reason"], "SYNTHETIC_TEST_ONLY")

    def test_original_reviewer_decisions_and_reasons_preserved(self):
        before = copy.deepcopy(self.data)
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        self.assertEqual(self.data, before)
        row = next(r for r in rows["LEXICAL"] if r["lexical_review_key"] == "L_DIS")
        self.assertEqual((row["giang_decision"], row["giang_reason"],
                          row["tin_decision"], row["tin_reason"]),
                         ("eligible", "G_L_DIS", "uncertain", "T_L_DIS"))

    def test_uncertain_final_not_eligible(self):
        self.data["levels"]["CONTEXTUAL"]["adjudication"][0]["final_adjudicated_decision"] = "uncertain"
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        self.assertNotIn("O_DIS", {r["occurrence_id"] for r in rows["ELIGIBLE_CONTEXTUAL"]})

    def test_rejected_final_not_eligible(self):
        self.data["levels"]["CONTEXTUAL"]["adjudication"][0]["final_adjudicated_decision"] = "rejected"
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        self.assertNotIn("O_DIS", {r["occurrence_id"] for r in rows["ELIGIBLE_CONTEXTUAL"]})

    def test_duplicate_lexical_key_detected(self):
        self.data["levels"]["LEXICAL"]["adjudication"].append(
            copy.deepcopy(self.data["levels"]["LEXICAL"]["adjudication"][0]))
        state = validate_snapshot(self.data)
        self.assertIn("L_DIS", state["duplicate_keys"]["LEXICAL"]["IN_SCOPE_DISAGREEMENT"])

    def test_duplicate_occurrence_id_detected(self):
        self.data["levels"]["CONTEXTUAL"]["adjudication"].append(
            copy.deepcopy(self.data["levels"]["CONTEXTUAL"]["adjudication"][0]))
        state = validate_snapshot(self.data)
        self.assertIn("O_DIS", state["duplicate_keys"]["CONTEXTUAL"]["IN_SCOPE_DISAGREEMENT"])

    def test_missing_partition_row_detected(self):
        self.data["levels"]["CONTEXTUAL"]["adjudication"].clear()
        state = validate_snapshot(self.data)
        self.assertIn("O_DIS", state["partition_validation"]["CONTEXTUAL"]["missing_keys"])

    def test_row_in_multiple_partitions_detected(self):
        duplicate = copy.deepcopy(self.data["consensus"][0])
        duplicate["row_key"] = "L_DIS"
        self.data["consensus"].append(duplicate)
        state = validate_snapshot(self.data)
        self.assertIn("L_DIS", state["partition_validation"]["LEXICAL"]["overlapping_keys"])

    def test_refined_rule_exclusion_leakage_detected(self):
        excluded = next(row for row in self.data["excluded"] if row["row_key"] == "O_EXC")
        self.data["excluded"].remove(excluded)
        self.data["consensus"].append({
            "review_level": "CONTEXTUAL", "row_key": "O_EXC", "target": "chửi",
            "subtype": "OBF_MASK", "variant": "*hửi", "giang_decision": "rejected",
            "tin_decision": "eligible", "consensus_decision": "rejected",
        })
        state = validate_snapshot(self.data)
        self.assertIn("O_EXC", {item["row_key"] for item in state["rule_excluded_leakage"]})
        self.assertEqual(state["status"], "NOT_READY_FOR_FINALIZATION")

    def test_contextual_eligibility_has_no_lexical_gate(self):
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        lexical = next(r for r in rows["LEXICAL"] if r["lexical_review_key"] == "L_DIS")
        contextual = next(r for r in rows["ELIGIBLE_CONTEXTUAL"] if r["occurrence_id"] == "O_CON")
        self.assertEqual(lexical["final_decision"], "uncertain")
        self.assertEqual((contextual["lexical_review_key"], contextual["final_decision"]),
                         ("L_DIS", "eligible"))

    def test_rule_excluded_rows_remain_in_audit_outputs(self):
        rows = build_final_rows(self.data, validate_snapshot(self.data))
        for level, keyname, key in (("LEXICAL", "lexical_review_key", "L_EXC"),
                                    ("CONTEXTUAL", "occurrence_id", "O_EXC")):
            row = next(r for r in rows[level] if r[keyname] == key)
            self.assertEqual(row["scope_status"], "OUT_OF_SCOPE_BY_RULE_REFINEMENT")
            self.assertEqual((row["final_decision"], row["final_decision_source"]),
                             ("", ""))

    def test_synthetic_complete_writer_creates_only_five_isolated_outputs(self):
        final_before = snapshot_final_artifacts()
        state = validate_snapshot(self.data)
        self.assertEqual(state["status"], "READY_FOR_FINALIZATION")
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "synthetic_final"
            metadata = finalize(self.data, state, destination)
            self.assertEqual(metadata["status"], "FINALIZED_HUMAN_VALIDATED")
            self.assertEqual(len(list(destination.iterdir())), 5)
            with (destination / "m9e_final_eligible_contextual.csv").open(
                    encoding="utf-8-sig", newline="") as stream:
                eligible = list(csv.DictReader(stream))
            self.assertEqual({row["occurrence_id"] for row in eligible},
                             {"O_CON", "O_DIS"})
            saved = json.loads((destination / "m9e_finalization_metadata.json").read_text(
                encoding="utf-8"))
            self.assertEqual(saved["eligible_contextual_count"], 2)
        self.assertEqual(snapshot_final_artifacts(), final_before)

    def test_real_workbook_readiness_is_read_only_and_complete(self):
        before = {name: sha256(path) for name, path in DEFAULT_PATHS.items()}
        final_before = snapshot_final_artifacts()

        state = validate_snapshot(load_snapshot())

        self.assertEqual(state["status"], "READY_FOR_FINALIZATION")
        self.assertEqual(state["adjudication"]["LEXICAL"],
                         {"total": 29, "completed": 29, "incomplete": 0})
        self.assertEqual(state["adjudication"]["CONTEXTUAL"],
                         {"total": 34, "completed": 34, "incomplete": 0})
        self.assertEqual(state["total_incomplete"], 0)
        self.assertEqual(state["validation_issues"], [])

        self.assertEqual(
            before,
            {name: sha256(path) for name, path in DEFAULT_PATHS.items()}
        )
        self.assertEqual(snapshot_final_artifacts(), final_before)


if __name__ == "__main__":
    unittest.main()
