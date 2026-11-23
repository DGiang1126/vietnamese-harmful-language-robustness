"""Adversarial readback cases using small synthetic TRAIN payloads."""
import pytest

from scripts import c5_prepare_combined_train_v1 as prepare
from src.data import c5_combined_train as data
from src.data.c5a_allocation_repair import CollisionGuard


def sample_rows():
    original = [data.original_record(dict(source_id=f"train_{i:06d}", original_text=text, source_row_index=i,
                                          label_id=i, source_hash=data.method.digest(str(i))))
                for i, text in enumerate(('', 'Giữ dấu, "nháy"\n và khoảng trắng '))]
    aug = [{**row, "free_text": text, "record_type": data.AUGMENTED, "record_id": f"aug_{i}", "strategy": "C5_A", "recipe_id": f"recipe_{i}",
            "augmented_row_id": f"aug_{i}", "allocation_ordinal": i+1, "text_sha256": data.method.digest(text),
            "canonical_text_sha256": data.method.digest(row["free_text"]), "subtype": "", "frozen_release_id": "fixture", "phenomenon": "teencode",
            "severity_k": 1, "label_preservation_status": "ASSUMED_LABEL_PRESERVATION", "variant_semantic_validation": "UNVERIFIED"}
           for i, (row, text) in enumerate(zip(original, ("mẫu\r\nx ", " ếú\r\u200b"), strict=True))]
    return original + aug


def test_payload_roundtrip_keeps_empty_inputs_unicode_and_embedded_crlf(tmp_path):
    rows = sample_rows()
    data.write_payload(tmp_path, rows)
    actual, stats = data.verify_payload(tmp_path, rows, CollisionGuard({}))
    assert actual == rows and stats["rows"] == 4


@pytest.mark.parametrize("change,match", [("text", "lineage mismatch"), ("label", "lineage mismatch"),
                                         ("deleted", "row count mismatch"), ("order", "lineage mismatch")])
def test_readback_rejects_consistently_mutated_payloads(tmp_path, change, match):
    expected = sample_rows()
    altered = [dict(row) for row in expected]
    if change == "text":
        altered[2]["free_text"] = "changed"
        altered[2]["text_sha256"] = data.method.digest("changed")
    elif change == "label":
        altered[2]["label_id"] = 2
    elif change == "deleted":
        altered.pop()
    else:
        altered[2], altered[3] = altered[3], altered[2]
    data.write_payload(tmp_path, altered)
    with pytest.raises(ValueError, match=match):
        data.verify_payload(tmp_path, expected, CollisionGuard({}))


def test_pair_check_rejects_swapped_source_slots():
    rows = sample_rows()
    slots, _ = data.source_slots(rows[2:])
    pinned = data.method.digest(data.method.compact(slots))
    assert data.verify_pair(rows, rows, 2, pinned)["aligned_augmented_slots"] == 2
    with pytest.raises(ValueError, match="alignment mismatch"):
        data.verify_pair(rows, rows[:2] + list(reversed(rows[2:])), 2, pinned)


def test_frozen_guard_is_reapplied_to_materialized_augmentation(tmp_path):
    rows = sample_rows()
    data.write_payload(tmp_path, rows)
    heldout = CollisionGuard({"ORIGINAL_DEV": [("dev_000001", rows[2]["free_text"])]})
    with pytest.raises(ValueError, match="prohibited corpus overlap"):
        data.verify_payload(tmp_path, rows, heldout)


@pytest.mark.parametrize("defect", ["wrong_contract", "missing_manifest", "missing_checksum"])
def test_inventory_rejects_broken_authority(tmp_path, defect):
    data.write_payload(tmp_path, sample_rows())
    prepare.write_json(tmp_path / prepare.SCHEMA, data.SCHEMA)
    (tmp_path / prepare.QA).write_bytes(b"qa\n")
    files = prepare.descriptors(tmp_path, [data.CSV, data.JSONL, prepare.SCHEMA, prepare.QA])
    manifest = dict(strategy="C5_A", schema_id=data.SCHEMA_ID, prepared_schema=data.SCHEMA, files=files,
                    accepted_contract_sha256="0" * 64 if defect == "wrong_contract" else prepare.pin.APPROVED_SHA)
    if defect != "missing_manifest":
        prepare.write_json(tmp_path / prepare.MANIFEST, manifest)
    if defect == "missing_manifest":
        (tmp_path / prepare.SUMS).write_bytes(b"")
    elif defect != "missing_checksum":
        (tmp_path / prepare.SUMS).write_bytes(prepare.checksum_bytes({**files, **prepare.descriptors(tmp_path, [prepare.MANIFEST])}))
    match = "contract SHA mismatch" if defect == "wrong_contract" else "missing manifest, checksum"
    with pytest.raises(ValueError, match=match):
        prepare.verify_members(tmp_path, "C5_A")
