import json
from pathlib import Path

import pytest

from src.canonical.nsw_dictionary import (
    NSWMatcher, build_evidence, download_dictionary, nfc_projection, parse_dictionary,
)
from scripts.export_nsw_dictionary import load_raw, preserve_xlsx_carriage_returns, write_csv


def test_unicode_projection_preserves_raw_offsets_and_token_boundaries():
    raw = "xbiết biết bie\u0302\u0301t BIẾT biếtz"
    hits = NSWMatcher({"biết": ["hiểu"]}).matches(raw)
    assert len(hits) == 3
    assert [h["matched_surface"] for h in hits] == ["biết", "bie\u0302\u0301t", "BIẾT"]
    assert all(raw[h["start_char"]:h["end_char"]] == h["matched_surface"] for h in hits)
    assert not NSWMatcher({"a": ["anh"]}).matches("a\u0301 aa xa _a a2")
    assert nfc_projection("") == ("", [])


def test_multiword_punctuation_and_repeated_overlapping_positions():
    raw = "ko biet; ko\t  biet ko, biet"
    hits = NSWMatcher({"ko": ["không"], "ko biet": ["không biết"]}).matches(raw)
    assert len(hits) == 5
    assert sum(h["dictionary_key"] == "ko biet" for h in hits) == 2
    assert len(NSWMatcher({"bao ? ke": ["bảo kê"]}).matches("bao ? ke bao ke")) == 1


def test_punctuation_only_is_explicit_standalone_token():
    raw = "# + = #tag a+b x=y ++ == (#) # #"
    hits = NSWMatcher({"#": ["khác"], "+": ["cộng"], "=": ["bằng"]}).matches(raw)
    assert [h["matched_surface"] for h in hits] == ["#", "+", "=", "#", "#"]
    assert all(h["match_kind"] == "standalone_symbol" for h in hits)


def test_verbatim_candidates_keys_and_key_counts_not_candidate_correctness():
    dictionary = {"lm ": ["làm", "làm "], "m": ["mày", "mình"]}
    sources = [{"source_id": "a", "raw_text": "lm lm m", "label": "0"},
               {"source_id": "b", "raw_text": "LM", "label": "2"},
               {"source_id": "c", "raw_text": "!", "label": "1"}]
    lookup, mapping, stats = build_evidence(sources, dictionary)
    assert lookup[2]["lookup_status"] == "NO_MATCH"
    assert json.loads(lookup[2]["dictionary_matches_json"]) == []
    lm = [r for r in mapping if r["dictionary_key"] == "lm "]
    assert len(lm) == 2 and {r["canonical_core"] for r in lm} == {"làm", "làm "}
    assert all(r["variant_core"] == "lm " and r["vihsd_position_count"] == 3
               and r["vihsd_source_count"] == 2 and r["vihsd_clean_source_count"] == 1
               and r["vihsd_hate_source_count"] == 1 for r in lm)
    assert all(json.loads(r["all_candidates_json"]) == dictionary[r["dictionary_key"]] for r in mapping)
    assert all(r["review_status"] == "needs_review" and "DERIVED_FROM_VILEXNORM" in r["evidence_type"] for r in mapping)
    assert stats["matched_sentences"] == 2 and stats["match_occurrences"] == 4


@pytest.mark.parametrize("payload", [b'[]', b'{"a":"b"}', b'{"a":[]}', b'{"a":[2]}', b'{"a":["b"],"a":["c"]}'])
def test_malformed_dictionary_rejected(payload):
    with pytest.raises(ValueError):
        parse_dictionary(payload, expected=False)


def test_csv_bom_quoting_unicode_roundtrip_and_no_overwrite(tmp_path):
    import csv
    path = tmp_path / "data.csv"
    rows = [{"key": "=", "json": '["tôi", "tao"]', "raw": 'dòng 1\n"dòng 2", 🙂'}]
    write_csv(path, list(rows[0]), rows)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        assert list(csv.DictReader(stream)) == rows
    with pytest.raises(FileExistsError):
        write_csv(path, list(rows[0]), rows)


def test_existing_published_dictionary_is_verified_without_network(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "data/interim/canonical_evidence/nsw_dictionary/vi-nsw-dict.json"
    if not path.exists():
        pytest.skip("Downloaded resource not present")
    monkeypatch.setattr("src.canonical.nsw_dictionary.urlopen", lambda *a, **k: pytest.fail("No download needed"))
    original = path.read_bytes()
    dictionary, metadata = download_dictionary(path)
    assert len(dictionary) == 3506 and sum(map(len, dictionary.values())) == 3748
    assert path.read_bytes() == original and metadata["download_status"] == "VERIFIED_EXISTING"


def test_tampered_existing_dictionary_not_overwritten(tmp_path):
    path = tmp_path / "dictionary.json"
    path.write_bytes(b'{"a":["b"]}')
    with pytest.raises(ValueError):
        download_dictionary(path)
    assert path.read_bytes() == b'{"a":["b"]}'


def test_original_test_lineage():
    if not (Path(__file__).resolve().parents[1] / "data/raw/test.csv").exists():
        pytest.skip("Local ViHSD data unavailable")
    sources, info = load_raw()
    assert len(sources) == len({r["source_id"] for r in sources}) == 6680
    assert info["lineage_verification"]["label_matches"] == 6680
    assert all(set(r) == {"source_id", "raw_text", "label"} for r in sources)


@pytest.mark.parametrize("storage", ["s", "str"])
def test_xlsx_export_preserves_crlf_exactly(tmp_path, storage):
    import zipfile
    import xml.etree.ElementTree as ET
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    path = tmp_path / "newline-fixture.xlsx"
    # Minimal serialization fixture, not a user-facing authored workbook.
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}" count="2" uniqueCount="1"><si><t>a\nb</t></si></sst>')
        for number, cell in ((1, "H2"), (2, "L2")):
            value = "0" if storage == "s" else "a\nb"
            archive.writestr(f"xl/worksheets/sheet{number}.xml", f'<worksheet xmlns="{ns}"><sheetData><row r="2"><c r="{cell}" t="{storage}"><v>{value}</v></c></row></sheetData></worksheet>')
    from src.canonical.nsw_dictionary import MAPPING_COLUMNS
    row = dict.fromkeys(MAPPING_COLUMNS, "plain")
    row["example_raw_text"] = "a\r\nb"
    assert preserve_xlsx_carriage_returns(path, [row]) == 2
    with zipfile.ZipFile(path) as archive:
        content = archive.read("xl/sharedStrings.xml")
        if storage == "s":
            assert b"&#13;" in content
            strings = ET.fromstring(content)
            assert "".join(strings[1].itertext()) == "a\r\nb"
            assert "".join(strings[2].itertext()) == "a\r\nb"
        else:
            for number in (1, 2):
                content = archive.read(f"xl/worksheets/sheet{number}.xml")
                assert b"&#13;" in content
                sheet = ET.fromstring(content)
                assert next(sheet.iter(f"{{{ns}}}v")).text == "a\r\nb"
