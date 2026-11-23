"""Synthetic C5 discovery regressions using the same Stage A adapters."""

import json

import pandas as pd
import pytest

from src.data import c5_train_candidates as c5


def test_frozen_split_verification_preserves_na_strings_and_checks_order(tmp_path):
    original = [[0, "NA", 0], [1, "", 1], [2, "a\nb", 2]]
    frame = pd.DataFrame(original, columns=["source_row_index", "free_text", "label_id"])
    frozen_csv = frame.to_csv(index=False, lineterminator="\n").encode()
    raw = frame[["free_text", "label_id"]].copy()
    raw.loc[1, "free_text"] = None
    spec = {
        "rows": 3, "null_texts": 1, "label_counts": {"0": 1, "1": 1, "2": 1},
        "raw_duplicate_rows": 0, "duplicates_retained": 0,
        "canonical_row_sha256": c5.sha(c5.compact(original).encode()),
        "csv_sha256": c5.sha(frozen_csv),
        "raw_file_sha256": c5.sha(raw.to_json(orient="records", lines=True, force_ascii=False).encode()),
    }
    path = tmp_path / "train.csv"
    path.write_bytes(b'free_text,label_id\r\nNA,0\r\n,1\r\n"a\r\nb",2\r\n')
    assert c5.verify_split(path, spec, frozen=False)[0] == original
    path.write_bytes(b'free_text,label_id\r\n,1\r\nNA,0\r\n"a\r\nb",2\r\n')
    with pytest.raises(ValueError, match="ordered rows"):
        c5.verify_split(path, spec, frozen=False)


def test_train_only_review_and_seven_phenomena():
    train = [[0, "không  được\tchia tay chó đẹp ắ\u200b 🙂", 0],
             [1, "không  được\tchia tay chó đẹp ắ\u200b 🙂", 1],
             [2, "kho\u0302ng", 2],
             [3, "", 0]]
    dev = [[0, "không", 2]]
    test = [[0, "không  được\tchia tay chó đẹp ắ\u200b 🙂", 1],
            [1, "heldout-only marker", 0]]
    provenance = {"splits": {"train": {"repo": "synthetic", "revision": "fixture", "csv_sha256": "fixture"}}}
    sources = c5.prepare_train(train, dev, test, provenance)
    positions = c5.detect_positions(sources)
    pool, audit, queue = c5.review_rows(sources, positions)
    assert {row["phenomenon"] for row in pool if row["source_id"] == "train_000000"} == set(c5.PHENOMENA)
    assert len(audit) == 21
    assert len(queue) == 4
    assert {row["eligibility_status"] for row in pool + queue} == {c5.REVIEW}
    assert {row["split"] for row in pool + queue} == {"TRAIN"}
    assert len({(row["source_id"], row["phenomenon"]) for row in pool}) == len(pool)
    assert "heldout-only marker" not in str(pool + queue)
    assert {"TEST_TEXT_OVERLAP", "TRAIN_TEXT_LABEL_CONFLICT"} <= set(json.loads(queue[0]["review_reasons"]))
    assert json.loads(queue[2]["split_overlap"]) == {"DEV": {"exact": 0, "technical": 1, "different_label": 0}}
    assert json.loads(queue[3]["phenomena"]) == []
    for row in pool:
        positions = json.loads(row["candidate_positions"])
        for start, end, rule_indices in positions["spans"]:
            assert 0 <= start < end <= len(row["scan_text"])
            assert all(0 <= index < len(positions["rules"]) for index in rule_indices)
        if row["phenomenon"] in {"teencode", "abbreviation", "obfuscation", "elongation"}:
            assert json.loads(row["screening_scope"]) == [c5.DIAGNOSTIC]
    sources["train_000000"]["split"] = "TEST"
    with pytest.raises(ValueError, match="TRAIN only"):
        c5.detect_positions(sources)


def test_technical_preprocessing_preserves_controls_with_semantic_risk():
    assert c5.technical_text("  a\u0301  \r\nB\u200b\t👩\u200d🔬!  ") == "á   B 👩\u200d🔬!"
