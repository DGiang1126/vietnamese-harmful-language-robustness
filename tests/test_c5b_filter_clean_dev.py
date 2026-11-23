import json

from scripts.c5b_filter_clean_dev import RAW_NAMES, filter_rows, near_flags


def record(raw, canonical, index, label=0):
    return dict(source_id="" if index is None else f"dev_{index:06d}", free_text=raw,
                label_id=str(label), label_normalized_text=canonical)


def test_filters_in_order_with_one_exclusion_per_record_and_deterministic_representative():
    dev = list(enumerate(("trùng raw", "câu B", "không rõ ID", "không rõ ID", "câu D",
                          "câu E", "câu F", "câu G", "câu H")))
    dev = [(i, text, int(i == 7)) for i, text in dev]
    rows = [record("trùng raw", "trùng canonical", 0), record("câu B", "trùng canonical", 1),
            record("không rõ ID", "chưa rõ", None), record("câu D", "cùng canon", 4),
            record("câu E", "cùng canon", 5), record("câu F", "khác nhãn", 6),
            record("câu G", " khác nhãn ", 7, 1), record("câu H", "giữ lại 🧩", 8),
            record("câu H", "giữ lại 🧩", 8)]
    ledger = [dict(event="RAW_CROSS_SPLIT_OVERLAP", input_record_numbers="[1]", test_matches="[]",
                   train_matches='[{"source_id":"train_0","match_method":"TECHNICAL_NORMALIZED"}]'),
              dict(event="AMBIGUOUS", input_record_numbers="[3]",
                   candidate_source_ids='["dev_000002","dev_000003"]')]
    refs = {RAW_NAMES[0]: [("train_0", " trùng raw ")], RAW_NAMES[1]: [],
            "CANONICAL_TEST_STAGE_I": [("test_000101", "trùng canonical")]}
    retained, excluded, stages, overlaps, reasons = filter_rows(rows, ledger, dev, refs)
    assert retained == [rows[3], rows[7]]
    assert [s["excluded"] for s in stages] == [1, 1, 1, 1, 3]
    assert len({x["input_record_number"] for x in excluded}) == len(excluded) == 7
    assert overlaps["RAW_OVERLAP"]["corpora"][RAW_NAMES[0]]["technical_only"] == 1
    assert overlaps["CANONICAL_OVERLAP"]["supplementary_only"] == 1
    assert reasons["CANONICAL_COLLISION_CROSS_LABEL"] == 2
    assert next(x for x in excluded if x["input_record_number"] == 5)["retained_source_id"] == "dev_000004"
    assert all(json.loads(x["evidence"])["match_method"] == "TECHNICAL_NORMALIZED" for x in excluded
               if x["reason"] == "CANONICAL_COLLISION_CROSS_LABEL")


def test_near_duplicate_flags_keep_frozen_reference_id_and_input_intact():
    row = record("Chào bạn", "Chào bạn", 1)
    refs = {RAW_NAMES[0]: [("train_009300", "chào bạn!")], RAW_NAMES[1]: []}
    flags = near_flags([row], refs)
    assert {x["source_id"] for x in flags["dev_000001"]} == {"train_009300"}
    assert {x["field"] for x in flags["dev_000001"]} == {"free_text", "label_normalized_text"}
    assert row == record("Chào bạn", "Chào bạn", 1)
