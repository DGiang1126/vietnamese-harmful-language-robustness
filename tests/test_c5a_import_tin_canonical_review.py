from copy import deepcopy

import pytest
from openpyxl import Workbook

from scripts import c5a_import_tin_canonical_review as importer


def source(sid, original):
    readonly = (sid, original, "CLEAN", "teencode", "DEFAULT", "1")
    lineage = dict(source_row_index="0", split="TRAIN", label_id="0", label="CLEAN",
                   original_text=original, source_hash="raw-hash", train_provenance="frozen")
    return readonly, lineage


def test_workbook_is_keyed_by_id_and_rejects_source_edits(tmp_path):
    expected = {"train_1": source("train_1", "câu một"), "train_2": source("train_2", "câu hai")}
    book = Workbook()
    sheet = book.active
    sheet.title = importer.REVIEW_SHEET
    sheet.append(importer.HEADERS)
    sheet.append((*expected["train_2"][0], "câu hai", None))
    sheet.append((*expected["train_1"][0], None, "Chưa rõ"))
    path = tmp_path / "review.xlsx"
    book.save(path)
    read = importer.read_workbook(path, expected)
    assert read["train_1"][0][0] is None
    assert read["train_2"][0][0] == "câu hai"
    sheet["C2"] = "HATE"
    book.save(path)
    with pytest.raises(ValueError, match="Source fields"):
        importer.read_workbook(path, expected)
    sheet["C2"] = "CLEAN"
    sheet["A2"] = "train_1"
    sheet["B2"] = "câu một"
    book.save(path)
    with pytest.raises(ValueError, match="duplicate source_id"):
        importer.read_workbook(path, expected)


def test_technical_validation_holds_all_collisions_and_retains_literal_input():
    values = ("đã chuẩn", "  trùng\n nhau  ", "trùng  nhau", "qua DEV", "qua TEST", None,
              "canon cũ", "=1+1", " \u200b ")
    sources = {f"train_{i}": source(f"train_{i}", "đã chuẩn") for i in range(len(values))}
    fields = {sid: ((value, "f" if index == 7 else "s"), (None, "n"))
              for index, (sid, value) in enumerate(zip(sources, values))}
    held = {"DEV": {"qua DEV"}, "TEST": {"qua TEST"}}
    existing = {"canon cũ": {"train_previous"}}
    ledger, accepted = importer.check_canonical(sources, fields, held, existing)
    assert len(accepted) == 1 and accepted[0]["canonical_text"] == "đã chuẩn"
    assert [row["technical_result"] for row in ledger] == ["TECHNICAL_PASS", *["TECHNICAL_HOLD"] * 4,
                                                          "UNFILLED", *["TECHNICAL_HOLD"] * 3]
    assert ledger[1]["collision_source_ids"] == '["train_2"]'
    assert ledger[2]["collision_source_ids"] == '["train_1"]'
    assert "OVERLAP_DEV" in ledger[3]["reason_codes"] and "OVERLAP_TEST" in ledger[4]["reason_codes"]
    assert "train_previous" in ledger[6]["collision_source_ids"]
    assert "CANONICAL_MUST_BE_LITERAL_TEXT" in ledger[7]["reason_codes"]
    assert "CANONICAL_EMPTY_AFTER_TECHNICAL_NORMALIZATION" in ledger[8]["reason_codes"]

    copied = deepcopy(fields)
    copied["train_0"] = (("  Đã chuẩn ", "s"), ("giữ nguyên nội dung nhập", "s"))
    _, accepted = importer.check_canonical(sources, copied, held, existing)
    assert accepted[0]["canonical_text"] == copied["train_0"][0][0]
