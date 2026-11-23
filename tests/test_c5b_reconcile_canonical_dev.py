import json

import pytest

from scripts.c5b_reconcile_canonical_dev import FIELDS, csv_records, reconcile


def source(text, label="0", *, conflict=False, overlap=False):
    return dict(free_text=text, label_id=label, dev_label_conflict=str(conflict), test_matches="[]",
                train_matches='[{"source_id":"train_000100","match_method":"EXACT_TEXT"}]' if overlap else "[]")


def row(raw, canonical, label="0"):
    return dict(free_text=raw, label_id=label, label_normalized_text=canonical)


def test_join_preserves_input_fields_and_leaves_ambiguous_and_unmatched_ids_blank():
    sources = {"dev_000012": source("đẹp 🌻"), "dev_000036": source("trùng"),
               "dev_000049": source("trùng"), "dev_000050": source("đẹp 🌻", "1")}
    records = [row("trùng", "đẹp 🌻"), row("đẹp 🌻", "Còn 🧩\n  nguyên!", "1"),
               row("đẹp 🌻", "đẹp 🌻")]
    out, ledger, stats = reconcile(records, sources)
    assert [r["source_id"] for r in out] == ["", "dev_000050", ""]
    assert [{key: r[key] for key in FIELDS} for r in out] == records
    assert stats["MATCHED"] == stats["AMBIGUOUS"] == stats["UNMATCHED"] == 1
    assert json.loads(ledger[0]["candidate_source_ids"]) == ["dev_000036", "dev_000049"]


def test_reports_collisions_duplicate_ids_and_prior_overlap_without_filtering():
    sources = {"dev_a": source("một", overlap=True), "dev_b": source("hai"),
               "dev_c": source("mâu thuẫn", conflict=True), "dev_d": source("mâu thuẫn", "1", conflict=True)}
    records = [row("một", "canon"), row("một", "canon"), row("hai", "canon")]
    out, ledger, stats = reconcile(records, sources)
    assert len(out) == 3 and [r["source_id"] for r in out] == ["dev_a", "dev_a", "dev_b"]
    assert stats["EXACT_DUPLICATE"] == stats["DUPLICATE_SOURCE_ID"] == stats["CANONICAL_COLLISION"] == 1
    assert stats["RAW_CROSS_SPLIT_OVERLAP"] == stats["FROZEN_LABEL_CONFLICT_ABSENT"] == 2
    assert {r["status"] for r in ledger if r["event"] == "FROZEN_LABEL_CONFLICT_ABSENT"} == {
        "ABSENT_FROM_2650_PRIOR_2652_UNVERIFIED"}


def test_csv_schema_rejects_missing_or_extra_fields():
    with pytest.raises(ValueError, match="incorrect field count"):
        csv_records(b"free_text,label_id,label_normalized_text\nx,0,y,extra\n", FIELDS)
