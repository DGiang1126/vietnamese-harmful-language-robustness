import json

import pytest

from scripts import c5a_freeze_official_train_v1 as freeze


def test_byte_equality_detects_different_line_endings_and_lengths(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes("Việt\n".encode("utf-8"))
    b.write_bytes(a.read_bytes())
    assert freeze.byte_equal(a, b)
    b.write_bytes("Việt\r\n".encode("utf-8"))
    assert not freeze.byte_equal(a, b)
    b.write_bytes(a.read_bytes() + b"x")
    assert not freeze.byte_equal(a, b)


def test_frozen_schema_rejects_changed_training_text_column(tmp_path):
    file = tmp_path / freeze.generation.SCHEMA
    spec = dict(columns=[dict(name=name, type=kind, description=desc) for name, (kind, desc) in freeze.official.FIELDS.items()],
                schema_id=freeze.official.VERSION, training_input_text="perturbed_text", label_ids=freeze.official.c1.LABELS)
    file.write_text(json.dumps(spec), encoding="utf-8")
    freeze.verify_schema(file)
    file.write_text(json.dumps({**spec, "training_input_text": "canonical_text"}), encoding="utf-8")
    with pytest.raises(ValueError, match="training contract mismatch"):
        freeze.verify_schema(file)


def test_release_inventory_has_no_recursive_checksum_and_detects_tamper(tmp_path, monkeypatch):
    members = freeze.MEMBERS - {freeze.SUMS, freeze.MANIFEST}
    for name in members:
        (tmp_path / name).write_bytes(name.encode("utf-8"))
    entries = {name: dict(bytes=(tmp_path / name).stat().st_size, sha256=freeze.sha(tmp_path / name)) for name in members}
    monkeypatch.setattr(freeze, "CSV_SHA", entries[freeze.official.CSV]["sha256"])
    monkeypatch.setattr(freeze, "JSONL_SHA", entries[freeze.official.JSONL]["sha256"])
    manifest = dict(release_id=freeze.RELEASE_ID, release_status=freeze.FROZEN,
                    allocation=dict(ordered_recipe_ids_sha256=freeze.generation.ALLOCATION_SHA), generation=dict(manifest_sha256=freeze.GEN_SHA),
                    approval=dict(status=freeze.APPROVED), next_gate=freeze.NEXT,
                    training_contract=dict(text_column="perturbed_text", label_column="gold_label_id"), observed=dict(rows=6012), release_files=entries)
    (tmp_path / freeze.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    inv = freeze.checksum_inventory({**{n: x["sha256"] for n, x in entries.items()}, freeze.MANIFEST: freeze.sha(tmp_path / freeze.MANIFEST)})
    assert freeze.SUMS.encode() not in inv
    (tmp_path / freeze.SUMS).write_bytes(inv)
    assert freeze.verify_inventory(tmp_path) == manifest
    (tmp_path / freeze.official.CSV).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="Release SHA-256 mismatch"):
        freeze.verify_inventory(tmp_path)
