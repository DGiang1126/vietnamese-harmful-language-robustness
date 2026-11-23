from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
import pytest

from scripts import c5a_recheck_reviewed_sources as review


def test_mismatched_workbook_hard_stops_and_reports_actual_sha(tmp_path):
    path = tmp_path / "review.xlsx"
    path.write_bytes(b"incorrect workbook")
    actual = review.previous.c1.sha(path.read_bytes())
    with pytest.raises(ValueError, match=actual):
        review.checked_workbook(path)


@pytest.mark.parametrize("value", ["21 - 11 -2026", "2026-11-21", datetime(2026, 11, 21)])
def test_owner_date_format(value):
    assert review.normalized_date(value) == "2026-11-21"


def test_only_source_level_queue_decisions_are_used(monkeypatch):
    selected, backup = "train_000005", "train_000006"
    monkeypatch.setattr(review, "IDS", {selected: 0})
    workbook = Workbook()
    workbook.active.title = "REVIEW_QUEUE"
    queue = workbook.active
    columns = ("review_id", "candidate_rank", "candidate_tier", "source_id", "gold_label_id", "gold_label_name",
               "raw_text", "proposed_canonical_text", "review_decision", "reviewed_canonical_text", "reviewer", "review_date",
               "canonical_meaning_preserved", "variant_1_gold_label_preserved")
    queue.append(columns)
    for i, sid in enumerate((selected, backup), 1):
        queue.append((f"C5A4-{sid[-6:]}", i, review.SELECTED_TIER if i == 1 else review.BACKUP_TIER, sid,
                      0, "CLEAN", "tôi đang đọc", "tôi đang đọc", "ACCEPT", "tôi đang đọc", "Giang, Tín" if i == 1 else None,
                      "21 - 11 -2026" if i == 1 else None, None, "NO"))
    workbook.create_sheet("VARIANT_PREVIEW").append(("human_variant_decision", "REJECT"))
    stream = BytesIO()
    workbook.save(stream)
    rows = review.queue_rows(stream.getvalue())
    originals = {sid: dict(source_hash=str(i), label_id=0, original_text="tôi đang đọc", split="TRAIN",
                           source_row_index=int(sid[-6:]), provenance="fixture") for i, sid in enumerate((selected, backup), 1)}
    audit = {r["source_id"]: dict(source_hash=str(r["candidate_rank"]), rank=str(r["candidate_rank"]), candidate_tier=r["candidate_tier"],
                                  gold_label_name="CLEAN", provisional_canonical_text="tôi đang đọc") for r in rows}
    accepted, pending = review.import_review(rows, audit, originals)
    assert [r["source_id"] for r in accepted] == [selected]
    assert accepted[0]["review_date_original"] == "21 - 11 -2026" and accepted[0]["review_date"] == "2026-11-21"
    assert accepted[0]["variant_label_preservation"] == "ASSUMED_LABEL_PRESERVATION"
    assert pending[0]["source_id"] == backup and pending[0]["disposition"] == "PENDING_REVIEW_EVIDENCE"
