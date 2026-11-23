"""Synthetic coverage for DEV overlap routing, near duplicates and CSV lineage."""

import csv
import json

import pytest

from scripts.c5_prepare_dev_pool import write_csv
from src.data import c5_dev_preparation as prep


def test_cross_split_match_precedes_dev_conflict_and_logs_target_ids():
    dev = [[0, "trùng", 1], [1, "trùng", 2], [2, "tách\tchữ", 0], [3, "riêng", 0]]
    train = [(8, "trùng"), (9, "tách chữ"), (10, "trùng\u200b")]
    test = [(3, "trùng"), (5, "khác")]
    ledger, pool, report = prep.prepare_dev(dev, train, test)
    assert [r["disposition"] for r in ledger] == ["EXCLUDE", "EXCLUDE", "EXCLUDE", "READY_FOR_CANONICAL_REVIEW"]
    assert ledger[0]["dev_label_conflict"]
    assert json.loads(ledger[0]["train_matches"]) == [
        {"source_id": "train_000008", "match_method": prep.EXACT},
        {"source_id": "train_000010", "match_method": prep.TECHNICAL},
    ]
    assert json.loads(ledger[0]["test_matches"]) == [{"source_id": "test_000003", "match_method": prep.EXACT}]
    assert json.loads(ledger[2]["train_matches"])[0]["match_method"] == prep.TECHNICAL
    assert report["counts"]["overlap_both"] == 2
    assert report["counts"]["overlap_union"] == 3
    assert [r["source_id"] for r in pool] == ["dev_000003"]


def test_same_label_duplicate_representation_and_label_conflict_hold():
    dev = [[0, " nha\u0300 ", 2], [1, "nhà", 2], [2, "nhà", 2],
           [3, "câu này", 0], [4, "câu\tnày", 1], [5, "\u200b", 0]]
    ledger, pool, report = prep.prepare_dev(dev, [], [])
    assert [r["disposition"] for r in ledger] == [
        "DUPLICATE_PEER", "READY_FOR_CANONICAL_REVIEW", "DUPLICATE_PEER", "HOLD", "HOLD", "HOLD",
    ]
    assert pool[0]["source_id"] == "dev_000001"
    assert json.loads(pool[0]["represented_source_ids"]) == ["dev_000000", "dev_000001", "dev_000002"]
    assert json.loads(ledger[3]["dev_duplicate_members"]) == [
        {"source_id": "dev_000003", "label_id": 0, "match_method": prep.EXACT},
        {"source_id": "dev_000004", "label_id": 1, "match_method": prep.TECHNICAL},
    ]
    assert report["dev_duplicate_groups"] == 2
    assert report["dev_conflict_groups"] == 1
    assert report["counts"]["dev_exact_duplicate_rows"] == 2


def test_near_duplicate_is_review_only_and_preserves_diacritics():
    long = "một hai ba bốn năm sáu bảy tám chín"
    dev = [[0, "Bạn ơi!", 0], [1, "ban ơi", 1], [2, long, 2], [3, "BẠN ƠI!", 0]]
    train = [(9, "Bạn ơi"), (10, long.replace("tám", "mười"))]
    test = [(18, long.replace(" tám", ""))]
    ledger, pool, report = prep.prepare_dev(dev, train, test)
    assert len(pool) == 4
    assert [r["disposition"] for r in ledger] == [
        "REVIEW_REQUIRED", "READY_FOR_CANONICAL_REVIEW", "REVIEW_REQUIRED", "REVIEW_REQUIRED",
    ]
    assert json.loads(ledger[2]["near_duplicate_targets"]) == [
        {"split": "TEST", "source_id": "test_000018", "match_method": prep.NEAR_TOKEN},
        {"split": "TRAIN", "source_id": "train_000010", "match_method": prep.NEAR_TOKEN},
    ]
    assert any(row["source_id"] == "dev_000003" for row in json.loads(ledger[0]["near_duplicate_targets"]))
    assert report["counts"]["overlap_union"] == 0


def test_source_identity_and_template_survive_csv_round_trip(tmp_path):
    text = '  "xin"\nchào 🙂'
    _, pool, _ = prep.prepare_dev([[0, text, 1]], [], [])
    template = [dict(pool[0], proposed_canonical="", review_status="PENDING_REVIEW", reviewer="", review_notes="")]
    path = tmp_path / "review.csv"
    write_csv(path, prep.TEMPLATE_FIELDS, template)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        row, = csv.DictReader(handle, strict=True)
    assert row["original_text"] == text
    assert row["original_split"] == "validation"
    assert row["label_id"] == "1"
    assert row["gold_label"] == "OFFENSIVE"
    assert row["review_status"] == "PENDING_REVIEW"
    assert row["proposed_canonical"] == row["reviewer"] == row["review_notes"] == ""
    assert row["original_text_sha256"] != row["technical_text_sha256"]
    with pytest.raises(ValueError, match="zero-based"):
        prep.prepare_dev([[1, text, 1]], [], [])
