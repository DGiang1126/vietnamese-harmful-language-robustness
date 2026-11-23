import json

from scripts.c5b_audit_clean_dev_coverage import scope_metrics
from src.data import c5b_coverage as audit


def test_detected_nfc_spans_map_back_to_exact_canonical_and_nested_prefixes():
    original = "a\u0301 x y z"
    nfc, edges = audit.coordinate_map(original)
    assert nfc == "á x y z"
    hits = [(start, start+1, (form,), "RULE", [], "")
            for start, form in ((2, "xx"), (4, "yy"), (6, "zz"))]
    out = audit.audit_track(original, (nfc, edges), hits, audit.TRACK_BY_PROFILE["KEY_DUP_V1"])
    nested = out["severity"]
    assert nested["position_ids"] == ["3:4", "5:6", "7:8"]
    assert nested["prefix_sha256"] == [audit.digest(t) for t in
                                        (original, "a\u0301 xx y z", "a\u0301 xx yy z", "a\u0301 xx yy zz")]


def test_three_mechanical_positions_can_be_incompatible():
    text = "ban dau ba"
    hits = [(0, 3, ("b an",), "RULE", [], ""), (0, 7, ("bandau",), "RULE", [], ""),
            (8, 10, ("b a",), "RULE", [], ""), (4, 7, ("d au",), "RULE", [], "CASE_PENDING")]
    result = audit.audit_track(text, audit.coordinate_map(text), hits, audit.TRACK_BY_PROFILE["SPLIT_V2"])
    assert len(result["positions"]) == 3
    assert len(result["severity"]["position_ids"]) == 2
    assert result["holds"] == {"CASE_PENDING": 1}


def test_severity_requires_each_prefix_to_pass_and_be_distinct():
    spans = [(0, 1, "A"), (2, 3, "B"), (4, 5, "C")]

    def bad_middle(prefix):
        return None if len(prefix) == 2 else json.dumps(prefix)

    assert len(audit.longest_prefix(spans, bad_middle, "a b c")[0]) == 1


def test_phenomenon_union_cannot_manufacture_quartet_from_different_profiles():
    split = audit.TRACK_BY_PROFILE["SPLIT_V2"]
    merge = audit.TRACK_BY_PROFILE["MERGE_COHESIVE_V1"]
    def result(*positions):
        return dict(positions=[{"position_id": p} for p in positions],
                    severity={"position_ids": positions}, part1={})
    metrics = scope_metrics({split.profile: result("0:3", "5:8"), merge.profile: result("0:3", "9:15")},
                            [split, merge])
    assert metrics == (3, 1, 2, 3, 2)
