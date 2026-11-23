"""Regression checks for C5 lineage, alias isolation, and capped k accounting."""

import json
from collections import Counter

import pytest

from src.data import c5_coverage as audit


def item(index, text, canonical, label=0):
    sid = f"Train:{index + 1}"
    upstream = dict(id=index, input=[text], output=["external normalized"])
    full = dict(
        id=str(index), smalllex_id=str(index), smalllex_file="train_data.json",
        input=text, output="external normalized", free_text=text, label=str(label),
        split="Train", vihsd_id=sid, match_status="MATCH_UNIQUE", match_method="EXACT",
        match_count="1", candidate_ids=json.dumps([sid]), input_raw_json=json.dumps(upstream["input"]),
        output_raw_json=json.dumps(upstream["output"]), label_method="VIHSD_CONSENSUS",
        label_source_id=sid, label_normalized_text=canonical,
    )
    simple = {key: full[key] for key in ("id", "free_text", "label", "label_normalized_text")}
    simple["smallex_normalized_text"] = full["output"]
    return full, simple, upstream


def test_canonical_field_projection_and_exclusion_precedence():
    train = [[0, "một", 0], [1, "hai", 1], [2, "ba", 2]]
    triples = [item(0, "một", "chung", 0), item(1, "hai", "chung ", 1), item(2, "ba", "giữ riêng", 2)]
    full, simple, external = map(list, zip(*triples))
    rows = audit.audit_sources(full, simple, train, [[0, "chung", 2]], [], external)
    assert [row["canonical"] for row in rows] == ["chung", "chung ", "giữ riêng"]
    assert [row["disposition"] for row in rows] == ["EXCLUDE", "EXCLUDE", "DIAGNOSTIC_ONLY"]
    assert rows[0]["overlap_targets"][0]["method"] == "EXACT"
    assert rows[1]["overlap_targets"][0]["method"] == "TECHNICAL_ONLY"
    assert "LABEL_CONFLICT" in rows[0]["flags"]
    assert rows[2]["source_id"] == "train_000002"
    assert {row["canonical_review_status"] for row in rows} == {"PROVISIONAL"}
    simple[0]["label_normalized_text"] = "external normalized"
    with pytest.raises(ValueError, match="projection mismatch"):
        audit.audit_sources(full, simple, train, [], [], external)


def test_intervals_and_subtypes_are_not_double_counted():
    def pos(start, end, subtype, *replacements):
        return dict(start=start, end=end, subtype=subtype, replacements=replacements)
    positions = [pos(0, 6, "A", "x"), pos(0, 3, "A", "y", "z"),
                 pos(3, 6, "A", "q"), pos(7, 9, "B", "r"),
                 pos(0, 3, "A", "y"), pos(10, 14, "A")]
    assert audit.count_recipes(positions) == {
        "A": {"E": 3, "caps": {1: 2, 2: 2, 3: 0}},
        "B": {"E": 1, "caps": {1: 1, 2: 0, 3: 0}},
    }


def test_alias_preserves_accent_and_does_not_emit_a_replacement():
    key = audit.tone_signature("hòa")
    assert key == audit.tone_signature("hoà")
    assert key != audit.tone_signature("hóa")
    matches = list(audit.alias_hits("hoà #hoà hóa", {key: [("teencode", "hòa")]}))
    assert matches == [("teencode", {"start": 0, "end": 3, "surface": "hoà", "target": "hòa",
                                   "reason": "TONE_RELOCATION_REVIEW_ONLY"})]


def test_k_quotas_share_source_limit_and_preserve_margins():
    assert audit.quota_capacity([{1: 2, 2: 2, 3: 0}], {1: 1, 2: 1, 3: 1}) == 2
    caps = [{1: 2, 2: 2, 3: 0}, {1: 2, 2: 0, 3: 2}]
    assert audit.quota_capacity(caps, {1: 4, 2: 2, 3: 2}) == 4
    results = audit.budgets(24048, {0: 19886, 1: 1606, 2: 2556}, {0: caps})
    assert [r["goal"] for r in results] == [6012, 12024]
    for result in results:
        k = Counter()
        for row in result["labels"]:
            k.update(row["k_quotas"])
        assert k == result["global_k_quotas"]
        assert sum(l["target"] for l in result["labels"]) == result["goal"]
        assert result["quota_reachable_diagnostic_recipes"] == 4
