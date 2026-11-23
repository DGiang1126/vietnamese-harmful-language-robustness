"""Exercise source triage, scope isolation and the canonical review CSV contract."""

import csv
import json

import pytest

from scripts.c5_prepare_canonical_review import TEMPLATE_FIELDS, review_artifacts
from src.data import c5_canonical_review as review
from src.data import c5_train_candidates as discovery


def prepare(train, dev=(), test=()):
    return discovery.prepare_train(train, dev, test, {"splits": {"train": {
        "repo": "synthetic", "revision": "fixture", "csv_sha256": "fixture",
    }}})


def test_heldout_and_conflict_precede_duplicate_selection():
    sources = prepare(
        [[0, "trùng", 0], [1, "trùng", 1], [2, "khác", 0], [3, "khác", 0],
         [4, "khác", 0], [5, "", 0], [6, "x  y", 2], [7, "dev", 1], [8, "dev ", 1]],
        dev=[[0, "dev", 0]], test=[[0, "trùng", 2]],
    )
    decisions = review.dispositions(sources)
    assert [status for status, _ in decisions.values()] == [
        "EXCLUDE_HELDOUT_OVERLAP", "EXCLUDE_HELDOUT_OVERLAP", "DUPLICATE_REPRESENTATIVE",
        "HOLD_DUPLICATE_PEER", "HOLD_DUPLICATE_PEER", "EXCLUDE_EMPTY_SOURCE", "HOLD_FORMAT_REVIEW",
        "EXCLUDE_HELDOUT_OVERLAP", "EXCLUDE_HELDOUT_OVERLAP",
    ]
    assert decisions["train_000003"][1] == "train_000002"
    assert sources["train_000008"]["split_overlap"]["DEV"] == {
        "exact": 0, "technical": 1, "different_label": 1,
    }
    local = prepare([[0, "trùng", 0], [1, "trùng", 1]])
    assert set(review.dispositions(local).values()) == {("HOLD_TRAIN_LABEL_CONFLICT", "")}


def test_detector_ambiguity_does_not_turn_into_a_usable_position():
    source = prepare([[0, "á câu 🙂", 1]])["train_000000"]
    row = {key: str(source[key]) for key in discovery.SOURCE_FIELDS}
    row.update(
        split_overlap="{}", phenomenon="keyboard_error", eligibility_status=discovery.REVIEW,
        candidate_position_count="2", rule_ids='["R0","R1"]',
        screening_scope=discovery.compact([discovery.STRUCTURAL]),
        candidate_positions=discovery.compact({
            "spans": [[0, 1, [0]], [2, 5, [1]]],
            "rules": [["R0", "KEY_DUP", discovery.STRUCTURAL, "FINAL_BASE_REPEAT_AMBIGUOUS", True],
                      ["R1", "KEY_IME", discovery.STRUCTURAL, "AUTOMATIC", True]],
        }),
    )
    hit = review.decode_hit(row, source)
    assert hit.detector_holds and hit.has_mechanical_alternative
    assert hit.positions.get((discovery.STRUCTURAL, "KEY_DUP")) is None
    assert hit.positions[discovery.STRUCTURAL, "KEY_IME"] == {"câu"}
    with pytest.raises(ValueError, match="differs from verified TRAIN"):
        review.decode_hit(dict(row, split="TEST"), source)


def test_shortlist_reserves_rare_subtype_without_lexical_influence_on_structural():
    sources = prepare([[0, "đẹp", 2], [1, "quá", 2], [2, "được", 2],
                       [3, "x y", 2], [4, "có  lỗi", 2]])
    structural = {
        sid: {"keyboard_error": review.Hit({discovery.STRUCTURAL}, {(discovery.STRUCTURAL, ""): {surface}})}
        for sid, surface in (("train_000000", "đẹp"), ("train_000001", "quá"), ("train_000004", "có"))
    }
    lexical_merge = review.Hit({discovery.DIAGNOSTIC}, {(discovery.DIAGNOSTIC, "MERGE"): {"x y"}})
    all_hits = dict(structural, train_000003={"spacing_manipulation": lexical_merge})
    decisions = review.dispositions(sources)
    primary, _ = review.make_shortlist(sources, structural, decisions, slots=2)
    selected, audit = review.make_shortlist(sources, all_hits, decisions, slots=2)
    assert selected[:-1] == primary
    assert {r["source_id"] for r in selected} == {"train_000000", "train_000001", "train_000003"}
    assert selected[-1]["focus_subtype"] == "MERGE"
    assert next(r for r in audit if r["subtype"] == "MERGE" and r["label_id"] == 1)["selected"] == 0
    assert review.make_shortlist(sources, dict(reversed(list(all_hits.items()))), decisions, slots=2)[0] == selected


def test_template_round_trip_keeps_exact_text_and_empty_human_fields(tmp_path):
    raw = '  "không"\t🙂\n'
    sources = prepare([[0, raw, 0]])
    sid = "train_000000"
    hits = {sid: {"teencode": review.Hit({discovery.DIAGNOSTIC}, {(discovery.DIAGNOSTIC, ""): {"không"}})}}
    decisions = review.dispositions(sources)
    selection, _ = review.make_shortlist(sources, hits, decisions)
    data = review_artifacts(sources, hits, {sid: []}, decisions, selection)
    path = tmp_path / "template.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TEMPLATE_FIELDS)
        writer.writeheader()
        writer.writerows(data["template"])
    row, = review.csv_rows(path, TEMPLATE_FIELDS)
    assert row["original_text"] == raw
    assert row["review_status"] == review.PENDING
    assert row["proposed_canonical"] == row["proposal_evidence"] == row["reviewer_canonical"] == ""
    assert json.loads(row["structural_phenomena"]) == []
    assert json.loads(row["lexical_diagnostic_phenomena"]) == ["teencode"]
    assert data["ledger"][0]["lexical_provenance_status"] == "BLOCKED"
