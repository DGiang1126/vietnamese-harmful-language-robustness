import json
from pathlib import Path

import pytest

from src.canonical.visolex_evidence import (
    DictionaryLookup, combine, dictionary_rows, infer_one, load_inputs, select_pilot, write_csv,
)


def entry(*candidates):
    return {"normalized": list(candidates), "response": {"normalized": [
        {"word": c, "definition": "definition", "example": "example"} for c in candidates]}}


def test_all_candidates_repetitions_case_phrases_and_offsets():
    dictionary = {"t": entry("tôi", "tao"), "ko": entry("không"), "ko biet": entry("không biết")}
    text = "t test ko KO! ko biet; xko kot t\u0301"
    hits = DictionaryLookup(dictionary).lookup(text)
    assert [h["dictionary_key"] for h in hits] == ["t", "ko", "ko", "ko", "ko biet"]
    assert hits[0]["published_entry"] == dictionary["t"]
    assert hits[0]["normalized_candidates"] == ["tôi", "tao"]
    assert all(text[h["start_char"]:h["end_char"]] == h["matched_surface"] for h in hits)
    assert not DictionaryLookup({"ko biet": entry("không biết")}).lookup("ko, biet ko  biet")


def test_no_match_and_preserve_published_string_response():
    payload = {"normalized": ["foo"], "response": "<p>published HTML</p>"}
    lookup = DictionaryLookup({"k": payload})
    rows = list(dictionary_rows([{"source_id": "x", "raw_text": "okay", "label": "0"}], lookup))
    assert rows[0]["dictionary_hit_count"] == 0
    assert rows[0]["lookup_status"] == "NO_MATCH"
    assert json.loads(rows[0]["dictionary_matches_json"]) == []
    assert lookup.lookup("k")[0]["published_entry"] == payload


def test_pilot_is_id_join_not_suffix_or_canonical_text():
    sources = [{"source_id": "opaque-b", "raw_text": "RAW B", "label": "2"},
               {"source_id": "test_999999", "raw_text": " RAW A\t", "label": "0"}]
    pilot = [{"source_id": "test_999999", "canonical_text": "NEVER INPUT", "label": "0"},
             {"source_id": "opaque-b", "canonical_text": "ALSO NEVER", "label": "2"}]
    selected = select_pilot(sources, pilot)
    assert selected == [sources[1], sources[0]]
    calls = []
    def predict(text):
        calls.append(text)
        return text, []
    assert infer_one(selected[0], predict)["text_changed"] is False
    assert calls == [" RAW A\t"]


@pytest.mark.parametrize("pilot", [
    [{"source_id": "missing", "label": "0"}],
    [{"source_id": "x", "label": "2"}],
    [{"source_id": "x", "label": "0"}] * 2,
])
def test_pilot_missing_mismatch_duplicate_block(pilot):
    with pytest.raises(ValueError):
        select_pilot([{"source_id": "x", "raw_text": "raw", "label": "0"}], pilot)


def test_error_retains_id_and_no_fabricated_prediction():
    source = {"source_id": "x", "raw_text": "raw", "label": "1"}
    def fail(text):
        raise RuntimeError("load failed")
    row = infer_one(source, fail)
    assert row["source_id"] == "x" and row["raw_text"] == "raw"
    assert row["inference_status"] == "ERROR"
    assert row["normalized_prediction"] == row["text_changed"] == ""
    assert "load failed" in row["error_message"]


def test_combine_id_order_and_reject_mismatched_raw():
    pilot = [{"source_id": "b", "raw_text": "b", "label": "0"},
             {"source_id": "a", "raw_text": "a", "label": "1"}]
    dictionary = list(dictionary_rows(pilot[::-1], DictionaryLookup({"a": entry("aa")})))
    predictions = [infer_one(r, lambda text: (text, [])) for r in pilot[::-1]]
    combined = combine(pilot, dictionary, predictions)
    assert [r["source_id"] for r in combined] == ["b", "a"]
    assert combined[1]["visolex_normalized_prediction"] == "a"
    assert all(r["review_status"] == "MODEL_SUGGESTION_UNREVIEWED" for r in combined)
    predictions[0]["raw_text"] = "different"
    with pytest.raises(ValueError):
        combine(pilot, dictionary, predictions)


def test_output_never_overwrites(tmp_path):
    path = tmp_path / "evidence.csv"
    write_csv(path, [{"a": "original"}])
    with pytest.raises(FileExistsError):
        write_csv(path, [{"a": "replacement"}])
    assert "original" in path.read_text()


def test_real_frozen_pilot_join():
    root = Path(__file__).resolve().parents[1]
    if not (root / "data/raw/test.csv").exists():
        pytest.skip("Local ViHSD data unavailable")
    sources, pilot, metadata = load_inputs(root)
    assert len(sources) == 6680 and len(pilot) == 200
    assert len({r["source_id"] for r in pilot}) == 200
    assert metadata["full_test_verification"]["label_matches"] == 6680
    assert all(set(r) == {"source_id", "raw_text", "label"} for r in pilot)
    assert [r["source_id"] for r in pilot] == metadata["pilot_source_ids"]
