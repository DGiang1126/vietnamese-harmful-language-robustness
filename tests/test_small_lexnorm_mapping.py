"""Focused checks for source-preserving Small-LexNorm candidate extraction."""

from scripts.build_small_lexnorm_mapping import enrich, lexical_tokens, match_variants, validate


def test_whole_token_nfc_casefold_and_original_offsets():
    sources = [
        {"source_id": "test_000001", "source_row_number": 1,
         "label": "OFFENSIVE", "text": "CHÓ chó ngủ chuyện"},
    ]
    physical = match_variants(sources, {"chó", "ngu", "ch"})
    assert [(r["variant_core"], r["matched_surface"], r["start_char"], r["end_char"])
            for r in physical] == [
        ("chó", "CHÓ", 0, 3),
        ("chó", "chó", 4, 7),
    ]
    assert lexical_tokens("cho\u0301") == lexical_tokens("chó")


def test_phrase_does_not_bridge_punctuation():
    sources = [
        {"source_id": "test_000001", "source_row_number": 1,
         "label": "CLEAN", "text": "anh em; anh, em; anh em"},
    ]
    physical = match_variants(sources, {"anh em"})
    assert [(r["start_char"], r["end_char"]) for r in physical] == [(0, 6), (17, 23)]


def test_multiple_candidates_remain_distinct_and_need_review():
    provenance = [{
        "split": "train", "record_id": 7, "token_index": 0,
        "input_context": '["t"]', "output_context": '["tao"]',
    }]
    groups = {
        ("t", "tao"): {"count_train": 1, "count_test": 0,
                       "provenance": provenance},
        ("t", "tôi"): {"count_train": 0, "count_test": 1,
                       "provenance": provenance},
    }
    sources = [
        {"source_id": "test_000001", "source_row_number": 1,
         "label": "CLEAN", "text": "t t"},
    ]
    physical = match_variants(sources, {"t"})
    mappings, queue, occurrences = enrich(groups, physical, "a" * 40)
    assert len(mappings) == 2
    assert {r["canonical_core"] for r in mappings} == {"tao", "tôi"}
    assert all(r["review_status"] == "needs_review" for r in mappings)
    assert all(r["has_source_conflict"] == 1 for r in mappings)
    assert len(queue) == 2 and len(occurrences) == 4
    assert validate(mappings, physical, occurrences, sources)["mapping_key_uniqueness"]
