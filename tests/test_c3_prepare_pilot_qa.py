"""Synthetic QA fixtures; optional integration reads existing review items only."""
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
import c3_prepare_pilot_qa as qa
import c3_prepare_review_preview as preview


def synthetic_items():
    """Every source shares MD/keyboard offsets; spacing has both subtypes."""
    candidates = []
    text = '=Đẹp, con chó! Tôi nhé.'
    for index in range(36):
        sid, label = f"synthetic_{index:03d}", str(index % 3)
        specs = [
            ("teencode", "", "Đẹp", ("Dẹp", "Đep")),
            ("abbreviation", "", "con chó", ("cc", "cch")),
            ("missing_diacritics", "", "Đẹp", ("Dep",)),
            ("keyboard_error", "KEY_DUP", "Đẹp", ("Đẹpp",)),
            ("keyboard_error", "KEY_IME", "Đẹp", ("DDepj",)),
            ("elongation", "", "Đẹp", ("Đẹpppp",)),
        ]
        if index < 3:
            specs += [("spacing_manipulation", "SPLIT", "chó", ("c hó", "ch ó")),
                      ("spacing_manipulation", "MERGE", "con chó", ("conchó",))]
        for p, st, unit, variants in specs:
            a = text.index(unit)
            candidates.append(dict(source_id=sid, canonical_text=text, label=label,
                phenomenon=p, subtype=st, position_id=f"{sid}_{p}_{a}", start_char=str(a),
                end_char=str(a + len(unit)), canonical_unit=unit,
                candidate_variants=json.dumps(list(variants), ensure_ascii=False),
                num_candidate_variants=str(len(variants)), rule_id="SYNTHETIC_" + (st or p),
                eligibility_status="candidate", reason_code="SYNTHETIC_ONLY", review_note="",
                config_version="synthetic-v1"))
    return preview.explode_candidates(candidates)


@pytest.fixture
def items():
    return synthetic_items()


def write_input(path, items):
    preview.write_csv(path, items)


def test_deterministic_seed_shuffle_and_no_mutation(items):
    before = copy.deepcopy(items)
    first, coverage = qa.sample_groups(items)
    shuffled = copy.deepcopy(items)
    random.Random(9).shuffle(shuffled)
    assert qa.sample_groups(shuffled) == (first, coverage)
    assert qa.sample_groups(items) == (first, coverage)
    assert items == before
    assert qa.sample_groups(items, seed=7)[0] != first


def test_all_coverage_complete_alternatives_ids_and_references(items):
    sample, report = qa.sample_groups(items)
    assert report["all_passed"] and all(report["checks"].values())
    assert 60 <= len(sample) <= 100
    original = qa.group_items(items)
    for key, rows in qa.group_items(sample).items():
        assert rows == original[key]
    assert len(sample) == len({i["review_id"] for i in sample})
    assert report["multiple_alternative_positions"]
    assert report["shared_missing_diacritics_key_ime_spans"]
    assert len(report["feasible_phenomenon_label"]) == 18
    assert all(i[c] == "" for i in sample for c in preview.REVIEW_FIELDS)


def test_shared_span_keeps_two_keyboard_subtypes_and_other_phenomenon(items):
    sample, report = qa.sample_groups(items)
    for sid, a, b in report["shared_missing_diacritics_key_ime_spans"]:
        keyboard = [i for i in sample if preview.physical_key(i) == (sid, "keyboard_error", a, b)]
        assert {i["subtype"] for i in keyboard} == {"KEY_DUP", "KEY_IME"}
        assert any(preview.physical_key(i) == (sid, "missing_diacritics", a, b) for i in sample)


def test_unavailable_cell_recorded_without_creating_candidates(items):
    reduced = [i for i in items if not (i["phenomenon"] == "spacing_manipulation" and i["label"] == "1")]
    _, report = qa.sample_groups(reduced)
    assert report["all_passed"]
    assert report["unavailable_phenomenon_label"] == [["spacing_manipulation", "1"]]
    assert report["missing_feasible_phenomenon_label"] == []


def test_read_csv_unicode_offsets_and_original_ids(tmp_path, items):
    path = tmp_path / "full.csv"
    write_input(path, items)
    read, digest = qa.read_items(path, require_pilot=False)
    assert read == items and digest == qa.sha256(path)
    assert all("Tôi" in i["canonical_text"] for i in read)  # NFD remains NFD.
    assert all(i["canonical_text"].startswith("=Đẹp") for i in read)
    with pytest.raises(qa.PilotQAError, match="regression"):
        qa.read_items(path)  # Production defaults never accept synthetic counts.


@pytest.mark.parametrize("change", [
    {"review_id": "wrong"}, {"generated_variant_sentence": "wrong"},
    {"label": "3"}, {"phenomenon": "obfuscation"}, {"subtype": "WRONG"},
    {"reviewer_decision": "eligible"}, {"reviewer_reason": " "},
    {"reviewer": "Giang"}, {"review_date": "2026-10-08"},
    {"start_char": "01"}, {"start_char": "-1"}, {"end_char": "99999"},
    {"variant": ""}, {"matched_surface": "wrong"}, {"config_version": ""},
])
def test_invalid_input_fails_closed(tmp_path, items, change):
    rows = copy.deepcopy(items)
    rows[0].update(change)
    path = tmp_path / "bad.csv"
    write_input(path, rows)
    with pytest.raises(ValueError):
        qa.read_items(path, require_pilot=False)


def test_bad_schema_row_width_duplicates_and_position_lineage(tmp_path, items):
    path = tmp_path / "bad.csv"
    path.write_text("review_id,source_id\nx,y\n", encoding="utf-8")
    with pytest.raises(qa.PilotQAError, match="18"):
        qa.read_items(path, require_pilot=False)
    path.write_text(",".join(preview.ITEM_COLUMNS) + "\nshort,row\n", encoding="utf-8")
    with pytest.raises(qa.PilotQAError, match="row width"):
        qa.read_items(path, require_pilot=False)
    write_input(path, items + [items[0]])
    with pytest.raises(ValueError, match="collision"):
        qa.read_items(path, require_pilot=False)
    broken = copy.deepcopy(items)
    multiple = next(rows for rows in qa.group_items(broken).values() if len(rows) > 1)
    same = multiple[1]
    same["position_id"] = "conflicting_id"
    with pytest.raises(qa.PilotQAError, match="conflicting position IDs"):
        qa.validate_reference_items(broken)


def test_impossible_coverage_or_over_budget_fails(items):
    with pytest.raises(qa.PilotQAError, match="coverage infeasible"):
        qa.sample_groups([i for i in items if i["phenomenon"] != "elongation"])
    with pytest.raises(qa.PilotQAError, match="shared source/span"):
        qa.sample_groups([i for i in items if i["phenomenon"] != "missing_diacritics"])
    # The seed cannot silently omit any selected spacing alternatives to fit the limit.
    crowded = []
    prototype = next(i for i in items if i["phenomenon"] == "spacing_manipulation")
    for n in range(101):
        row = dict(prototype, source_id=f"synthetic_crowded_{n}", position_id=f"p{n}")
        row["review_id"] = preview.make_review_id(preview.review_identity(row))
        crowded.append(row)
    with pytest.raises(qa.PilotQAError, match="more than 100"):
        qa.sample_groups(crowded)


def test_generation_two_workbooks_and_reproducible_manifest(tmp_path, items):
    path = tmp_path / "synthetic.csv"
    write_input(path, items)
    outputs = [tmp_path / "first", tmp_path / "second"]
    results = [qa.generate_qa(path, output, require_pilot=False, canonical_path=None) for output in outputs]
    assert results[0] == results[1]
    assert (outputs[0] / "pilot_qa_manifest.json").read_bytes() == (outputs[1] / "pilot_qa_manifest.json").read_bytes()
    assert (outputs[0] / "pilot_qa_items.csv").read_bytes() == (outputs[1] / "pilot_qa_items.csv").read_bytes()
    sample, _ = qa.read_items(outputs[0] / "pilot_qa_items.csv", require_pilot=False)
    references = []
    for reviewer in ("Giang", "Tin"):
        book_path = outputs[0] / f"pilot_qa_{reviewer}.xlsx"
        qa.validate_qa_workbook(book_path, sample)
        book = load_workbook(book_path, data_only=False)
        sheet = book["Review Items"]
        references.append(list(sheet.values))
        assert qa.NOTICE in book["Overview"]["A1"].value
        assert sheet.freeze_panes == "C2" and len(sheet.tables) == 1
        assert sheet["E2"].data_type == sheet["L2"].data_type == "s"
        assert all(all(v is None for v in row[14:]) for row in list(sheet.values)[1:])
        book.close()
    assert references[0] == references[1]
    before = {p.name: p.read_bytes() for p in outputs[0].iterdir()}
    with pytest.raises(ValueError, match="already exists"):
        qa.generate_qa(path, outputs[0], require_pilot=False, canonical_path=None)
    assert before == {p.name: p.read_bytes() for p in outputs[0].iterdir()}


def test_export_failure_publishes_nothing(tmp_path, items, monkeypatch):
    path = tmp_path / "synthetic.csv"
    write_input(path, items)
    def fail(*args, **kwargs):
        raise ImportError("Synthetic unavailable workbook backend")
    monkeypatch.setattr(qa, "create_qa_workbook", fail)
    with pytest.raises(ImportError):
        qa.generate_qa(path, tmp_path / "failed", require_pilot=False, canonical_path=None)
    assert not (tmp_path / "failed").exists()


def test_canonical_mismatch_and_cli_fail_closed(tmp_path, items):
    path = tmp_path / "canonical.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=("source_id", "final_canonical", "label"))
        writer.writeheader()
        writer.writerows(dict(source_id=f"synthetic_{n:03d}", final_canonical="WRONG", label=str(n % 3))
                         for n in range(200))
    with pytest.raises(qa.PilotQAError, match="frozen canonical/label"):
        qa.validate_canonical_references(items, path)
    output = tmp_path / "missing"
    result = subprocess.run([sys.executable, str(ROOT / "scripts/c3_prepare_pilot_qa.py"),
        "--input", str(tmp_path / "absent.csv"), "--output-dir", str(output)], capture_output=True, text=True)
    assert result.returncode == 2 and "FAIL CLOSED" in result.stderr and not output.exists()


def test_real_input_regression_and_qa_export(tmp_path):
    if not qa.DEFAULT_INPUT.exists():
        pytest.skip("Existing full_items.csv required; never regenerate detectors or fixtures")
    before = qa.sha256(qa.DEFAULT_INPUT)
    items, digest = qa.read_items(qa.DEFAULT_INPUT)
    sample, report = qa.sample_groups(items)
    assert report["all_passed"]
    assert digest == before and len(items) == 6587
    output = tmp_path / "real_qa"
    manifest = qa.generate_qa(qa.DEFAULT_INPUT, output)
    assert manifest["selected_review_ids"] == [i["review_id"] for i in sample]
    assert manifest["coverage"]["unavailable_phenomenon_label"] == [["spacing_manipulation", "1"]]
    assert qa.sha256(qa.DEFAULT_INPUT) == before
    for reviewer in ("Giang", "Tin"):
        qa.validate_qa_workbook(output / f"pilot_qa_{reviewer}.xlsx", sample)
