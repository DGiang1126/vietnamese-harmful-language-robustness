"""Exercise freeze checks on fixtures without modifying the official artifacts."""
from types import SimpleNamespace

import pytest

from scripts import c5b_freeze_official_train_s0_v1 as freeze
from tests.test_c5a_official_train import fixture_row


def test_inventory_checks_for_modified_report_and_self_consistent_payload_tamper(tmp_path, monkeypatch):
    for name in freeze.MEMBERS - {freeze.MANIFEST, freeze.SUMS}:
        (tmp_path / name).write_bytes(name.encode("utf-8"))
    entries = freeze.gen.inventory(tmp_path)
    csv_name, jsonl_name = freeze.dataset.CSV, freeze.dataset.JSONL
    monkeypatch.setattr(freeze, "CSV_SHA", entries[csv_name]["sha256"])
    monkeypatch.setattr(freeze, "JSONL_SHA", entries[jsonl_name]["sha256"])

    def write_inventory():
        manifest = dict(schema=freeze.SCHEMA, release_id=freeze.RELEASE_ID, release_status=freeze.FROZEN, release_files=entries)
        freeze.gen.evidence.write_json(tmp_path / freeze.MANIFEST, manifest)
        hashes = {**{name: e["sha256"] for name, e in entries.items()}, freeze.MANIFEST: freeze.sha(tmp_path / freeze.MANIFEST)}
        (tmp_path / freeze.SUMS).write_bytes(freeze.base.checksum_inventory(hashes))

    write_inventory()
    assert freeze.verify_inventory(tmp_path)["release_status"] == freeze.FROZEN
    assert freeze.SUMS.encode() not in (tmp_path / freeze.SUMS).read_bytes()
    report = tmp_path / "dataset_card.md"
    report.write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        freeze.verify_inventory(tmp_path)
    report.write_bytes(report.name.encode("utf-8"))
    altered = tmp_path / csv_name
    altered.write_bytes(b"changed CSV")
    entries[csv_name] = {"sha256": freeze.sha(altered), "bytes": altered.stat().st_size}
    write_inventory()
    with pytest.raises(ValueError, match="Owner approved hashes"):
        freeze.verify_inventory(tmp_path)


def test_witness_readback_checks_lineage_and_edit_offsets_without_renderer(monkeypatch):
    row = {**fixture_row(), "generation_run_id": freeze.gen.RUN, "allocation_retention": "SHARED_C5A_RECIPE"}
    sid, pid = row["source_id"], row["track_or_profile"]
    original = dict(source_row_index=row["original_train_row_index"], original_text=row["original_raw_text"], split="TRAIN",
                    label_id=row["gold_label_id"], provenance=row["label_provenance"], source_hash=row["source_identity_sha256"])
    auth = SimpleNamespace(sources={sid: freeze.method.Source(sid, original["label_id"], row["canonical_text"])}, originals={sid: original},
                           lineage={sid: row["source_review_provenance"]}, resources={pid: row["resource_authority_hashes_json"]},
                           approved={}, revision=row["generator_revision"])
    spec = dict(source_id=sid, recipe_id=row["recipe_id"], witness=freeze.method.compact(dict(edits=row["edit_operations_json"],
                rendered_sha256=row["perturbed_text_sha256"], operator=row["mapping_or_operator_ids_json"]["operator"])), footprints="[null]",
                rendered_sha256=row["perturbed_text_sha256"], profile=pid, phenomenon=row["phenomenon"], subtype=row["subtype"],
                k=row["severity_k"], retention=row["allocation_retention"])

    def forbid_render(*args, **kwargs):
        pytest.fail("Freeze cannot call the native renderer")

    monkeypatch.setattr(freeze.method, "_render", forbid_render)
    freeze.verify_row(row, spec, auth)
    with pytest.raises(ValueError, match="source or witness metadata mismatch"):
        freeze.verify_row({**row, "gold_label_id": 2}, spec, auth)
    with pytest.raises(ValueError, match="source or witness metadata mismatch"):
        freeze.verify_row({**row, "original_edit_positions_json": []}, spec, auth)
