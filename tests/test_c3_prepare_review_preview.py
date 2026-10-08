"""Synthetic unit fixtures; integration reads the existing Pilot audit, never detectors."""
import copy
import csv
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import c3_prepare_review_preview as preview


def candidate(text="Ôi, Không thích con chó!", unit="Không", variants=("Khum", "Hong"),
              phenomenon="teencode", subtype="", source="synthetic_001", label="0", **extra):
    start = text.index(unit)
    row = dict(source_id=source, canonical_text=text, label=label, phenomenon=phenomenon,
               subtype=subtype, position_id=f"{source}_{phenomenon}_{start}",
               start_char=str(start), end_char=str(start + len(unit)), canonical_unit=unit,
               candidate_variants=json.dumps(list(variants), ensure_ascii=False),
               num_candidate_variants=str(len(variants)), rule_id="SYNTHETIC_RULE",
               eligibility_status="candidate", reason_code="SYNTHETIC_ONLY",
               review_note="", config_version="v1")
    row.update(extra)
    return row


def write_input(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=preview.INPUT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def test_explode_multiple_variants_and_preserve_original():
    rows = [candidate()]
    before = copy.deepcopy(rows)
    items = preview.explode_candidates(rows)
    assert len(items) == 2 and rows == before
    assert {i["generated_variant_sentence"] for i in items} == {
        "Ôi, Khum thích con chó!", "Ôi, Hong thích con chó!"}
    assert all(i["label"] == "0" for i in items)


@pytest.mark.parametrize("text,unit,variants,p,st", [
    ('Anh nói: "Mọi người", nhé!', "Mọi người", ("Mn",), "abbreviation", ""),
    ("Con chó!", "chó", ("c hó", "ch ó"), "spacing_manipulation", "SPLIT"),
    ("Con  chó, ở đây.", "Con  chó", ("Conchó",), "spacing_manipulation", "MERGE"),
    ("Đẹp!", "Đẹp", ("Đẹpppp",), "elongation", ""),
    ('=Tôi, "đẹp"\nnhé!', "đẹp", ("dep",), "missing_diacritics", ""),
    ("Tôi thích, đẹp!", "Tôi", ("Toi",), "missing_diacritics", ""),
])
def test_unicode_case_punctuation_multispan_and_csv_roundtrip(tmp_path, text, unit, variants, p, st):
    row = candidate(text, unit, variants, p, st)
    path = tmp_path / "input.csv"
    write_input(path, [row])
    items = preview.explode_candidates(preview.read_candidates(path))
    assert items == preview.explode_candidates([row])
    for item in items:
        a, b = item["start_char"], item["end_char"]
        assert item["canonical_text"] == text
        assert text[a:b] == item["matched_surface"] == unit
        assert item["generated_variant_sentence"] == text[:a] + item["variant"] + text[b:]


def test_shared_offsets_different_subtypes_phenomena_keep_every_item():
    rows = [candidate(variants=("Khôngg",), phenomenon="keyboard_error", subtype="KEY_DUP"),
            candidate(variants=("Khoong",), phenomenon="keyboard_error", subtype="KEY_IME"),
            candidate(variants=("Khong",), phenomenon="missing_diacritics")]
    items = preview.explode_candidates(rows)
    assert len(items) == len({i["review_id"] for i in items}) == 3
    assert len({preview.physical_key(i, False) for i in items}) == 1
    assert len({preview.physical_key(i) for i in items}) == 2


def test_ids_and_output_invariant_to_input_variant_order():
    rows = [candidate(source="s2"), candidate(source="s1")]
    expected = preview.explode_candidates(rows)
    rows.reverse()
    rows[0]["candidate_variants"] = '["Hong", "Khum"]'
    assert preview.explode_candidates(rows) == expected


def test_only_required_review_schema_all_editable_fields_blank():
    items = preview.explode_candidates([candidate()])
    assert all(tuple(i) == preview.ITEM_COLUMNS for i in items)
    assert all(i[name] == "" for i in items for name in preview.REVIEW_FIELDS)


@pytest.mark.parametrize("change", [
    {"candidate_variants": "["}, {"candidate_variants": '"Khum"'},
    {"candidate_variants": "[1, null]"}, {"candidate_variants": "[]", "num_candidate_variants": "0"},
    {"candidate_variants": '["", "Hong"]'}, {"candidate_variants": '["Không", "Hong"]'},
    {"candidate_variants": '["Khum", "Khum"]'}, {"num_candidate_variants": "1"},
    {"label": "3"}, {"label": "CLEAN"}, {"start_char": "-1"}, {"start_char": "4.0"},
    {"start_char": "True"}, {"end_char": "9999"}, {"canonical_unit": "không"},
    {"source_id": ""}, {"position_id": ""}, {"phenomenon": "obfuscation"},
    {"subtype": "KEY_DUP"}, {"eligibility_status": "eligible"}, {"config_version": ""},
])
def test_invalid_input_fails_closed(change):
    row = candidate()
    row.update(change)
    with pytest.raises(preview.PreviewError):
        preview.explode_candidates([row])


@pytest.mark.parametrize("column", preview.INPUT_COLUMNS)
def test_missing_schema_columns_fail_closed(column):
    row = candidate()
    del row[column]
    with pytest.raises(preview.PreviewError):
        preview.explode_candidates([row])


def test_duplicate_identity_and_hash_collision_fail_closed(monkeypatch):
    row = candidate()
    with pytest.raises(preview.PreviewError, match="Duplicate"):
        preview.explode_candidates([row, copy.deepcopy(row)])
    monkeypatch.setattr(preview, "make_review_id", lambda identity: "collision")
    with pytest.raises(preview.PreviewError, match="collision"):
        preview.explode_candidates([candidate()])


def test_conflicting_source_and_position_lineage_rejected():
    with pytest.raises(preview.PreviewError, match="Conflicting canonical"):
        preview.explode_candidates([candidate(), candidate(label="1")])
    row = candidate(unit="chó", variants=("cho",), position_id=candidate()["position_id"])
    with pytest.raises(preview.PreviewError, match="Conflicting position"):
        preview.explode_candidates([candidate(), row])


@pytest.mark.parametrize("change", [{"generated_variant_sentence": "WRONG"},
                                  {"reviewer_decision": "eligible"}, {"review_id": "WRONG"}])
def test_output_reconstruction_or_prefill_failure(change):
    items = preview.explode_candidates([candidate()])
    items[0].update(change)
    with pytest.raises(preview.PreviewError):
        preview.validate_items(items)


def test_excel_literal_formula_text_and_independent_blank_fields(tmp_path):
    items = preview.explode_candidates([candidate(text='=Không, "nhé"!', variants=("Khum", "Hong"))])
    for name in ("Giang", "Tin"):
        path = tmp_path / f"{name}.xlsx"
        preview.create_workbook(path, items, name)
        preview.validate_workbook(path, items)
        book = load_workbook(path)
        sheet = book["Review Items"]
        assert sheet["E2"].data_type == "s" and sheet["L2"].data_type == "s"
        assert sheet.freeze_panes == "C2" and len(sheet.tables) == 1
        assert sheet.data_validations.dataValidation[0].formula1 == '"eligible,uncertain,rejected"'
        assert not sheet.merged_cells.ranges
        book.close()


def test_broken_csv_and_cli_missing_input_leave_no_output(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text(",".join(preview.INPUT_COLUMNS) + "\nshort,row\n")
    with pytest.raises(preview.PreviewError):
        preview.read_candidates(bad)
    output = tmp_path / "out"
    result = subprocess.run([sys.executable, str(ROOT / "scripts/c3_prepare_review_preview.py"),
                             "--input", str(tmp_path / "missing.csv"), "--output-dir", str(output)],
                            capture_output=True, text=True)
    assert result.returncode == 2 and "FAIL CLOSED" in result.stderr
    assert not output.exists()


def test_pilot_expectation_mismatch_does_not_write(tmp_path):
    path = tmp_path / "synthetic.csv"
    write_input(path, [candidate()])
    with pytest.raises(preview.PreviewError, match="regression mismatch"):
        preview.generate_preview(path, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.fixture(scope="module")
def real_audit():
    path = ROOT / "data/interim/c3_6phenom_audit_v1/candidates.csv"
    if not path.exists():
        pytest.skip("Integration requires supplied Pilot audit candidates.csv; do not rerun detectors")
    rows = preview.read_candidates(path)
    return path, rows, preview.explode_candidates(rows)


def test_real_audit_exact_regression_and_shuffle(real_audit):
    _, rows, items = real_audit
    preview.verify_pilot_expectations(rows, items)
    shuffled = copy.deepcopy(rows)
    random.Random(42).shuffle(shuffled)
    assert preview.explode_candidates(shuffled) == items
    assert len(items) == len({i["review_id"] for i in items}) == 6587
    for i in items:
        assert i["generated_variant_sentence"] == (i["canonical_text"][:i["start_char"]]
                 + i["variant"] + i["canonical_text"][i["end_char"]:])


def test_demo_deterministic_full_sources_features(real_audit):
    _, _, items = real_audit
    demo = preview.select_demo(items)
    assert demo == preview.select_demo(list(reversed(items)))[::-1]
    sources = {i["source_id"] for i in demo}
    assert len(sources) == 20
    assert {i["label"] for i in demo} == {"0", "1", "2"}
    assert {i["phenomenon"] for i in demo} == set(preview.PHENOMENA)
    assert demo == [i for i in items if i["source_id"] in sources]
    md = {preview.physical_key(i, False) for i in demo if i["phenomenon"] == "missing_diacritics"}
    kb = {preview.physical_key(i, False) for i in demo if i["phenomenon"] == "keyboard_error"}
    assert md & kb
    from collections import Counter
    assert max(Counter((preview.physical_key(i), i["subtype"], i["rule_id"]) for i in demo).values()) > 1


def test_real_cli_two_xlsx_same_references_and_no_overwrite(real_audit, tmp_path):
    path, _, items = real_audit
    output = tmp_path / "generated"
    command = [sys.executable, str(ROOT / "scripts/c3_prepare_review_preview.py"),
               "--input", str(path), "--output-dir", str(output)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    with (output / "full_items.csv").open(encoding="utf-8-sig", newline="") as stream:
        full = list(csv.DictReader(stream))
    assert len(full) == 6587 and {i["review_id"] for i in full} == {i["review_id"] for i in items}
    with (output / "demo_items.csv").open(encoding="utf-8-sig", newline="") as stream:
        demo_csv = list(csv.DictReader(stream))
    demo = preview.select_demo(items)
    assert [[str(i[c]) for c in preview.ITEM_COLUMNS] for i in demo] == [list(i.values()) for i in demo_csv]
    for reviewer in ("Giang", "Tin"):
        preview.validate_workbook(output / f"demo_{reviewer}_PREVIEW_ONLY.xlsx", demo)
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 2 and "already exists" in result.stderr
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}


def test_xlsx_failure_does_not_publish_partial_outputs(real_audit, tmp_path, monkeypatch):
    path, _, _ = real_audit
    def failed(*args):
        raise ImportError("Synthetic unavailable Excel backend")
    monkeypatch.setattr(preview, "create_workbook", failed)
    with pytest.raises(ImportError):
        preview.generate_preview(path, tmp_path / "failed")
    assert not (tmp_path / "failed").exists()
