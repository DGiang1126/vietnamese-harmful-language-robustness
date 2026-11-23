"""S0-specific typed file QA, strategy IDs, and exact source-usage guard."""
import pytest

from src.data import c5b_official_train as train
from src.data.c5a_allocation_repair import CollisionGuard, RAW
from tests.test_c5a_official_train import fixture_row


ALLOCATION = "a" * 64
QUOTAS = ({"abbreviation": 1}, {0: 1}, {1: 1})


def test_s0_disk_qa_reuses_typed_serialization_and_keeps_unicode(tmp_path, monkeypatch):
    monkeypatch.setattr(train, "USAGE", {1: 1})
    row = fixture_row()
    rid = row["recipe_id"]
    original_id = row["augmented_row_id"]
    row["augmented_row_id"] = train.row_id(ALLOCATION, rid)
    assert row["augmented_row_id"] != original_id
    train.write_datasets(tmp_path, [row])
    saved, stats = train.readback(tmp_path, [row], [rid], CollisionGuard({}), ALLOCATION, QUOTAS, {row["source_id"]: 1})
    assert saved == [row] and stats["rows"] == 1 and stats["c5a_usage_match"] == "EXACT"
    assert saved[0]["original_raw_text"] == '=Việt "được"\r\n' and saved[0]["perturbed_text"] == 'Việt "đc"\n'
    assert {p.name for p in tmp_path.iterdir()} == {train.CSV, train.JSONL}
    # Extra JSONL rows cannot pass as a matched prefix of the expected records.
    path = tmp_path / train.JSONL
    path.write_bytes(path.read_bytes() * 2)
    with pytest.raises(ValueError, match="typed readback mismatch"):
        train.readback(tmp_path, [row], [rid], CollisionGuard({}), ALLOCATION, QUOTAS, {row["source_id"]: 1})


def test_s0_rejects_substituted_source_and_technical_collision(monkeypatch):
    monkeypatch.setattr(train, "USAGE", {1: 1})
    row = fixture_row()
    rid = row["recipe_id"]
    with pytest.raises(ValueError, match="augmented row ID drift"):
        train.verify_records([row], [rid], CollisionGuard({}), ALLOCATION, QUOTAS, {row["source_id"]: 1})
    row["augmented_row_id"] = train.row_id(ALLOCATION, rid)
    with pytest.raises(ValueError, match="per-source counts"):
        train.verify_records([row], [rid], CollisionGuard({}), ALLOCATION, QUOTAS, {"train_000008": 1})
    guard = CollisionGuard({RAW: [("train_000021", ' Việt "đc"\t')]})
    with pytest.raises(ValueError, match="TECHNICAL_ONLY"):
        train.verify_records([row], [rid], guard, ALLOCATION, QUOTAS, {row["source_id"]: 1})
