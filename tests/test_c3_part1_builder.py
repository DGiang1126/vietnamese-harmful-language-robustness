"""Synthetic methodology tests; no model or human decisions are generated."""
import copy
import csv
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.data.c3_part1_builder import (
    BuildValidationError, Part1Build, SUPPORTED_PHENOMENA,
    build_part1, selection_for, validate_input, validate_output,
)


def fixture_rows(phenomenon="obfuscation", source="test_001234"):
    canonical = "chui chui chui"
    rows = []
    for p, start in enumerate((0, 5, 10)):
        for j, replacement in enumerate(("c.h.u.i", "ch* i", "ch01")):
            rows.append(dict(source_id=source, phenomenon=phenomenon, label="2",
                             position_id=f"p{p}", start_char=start, end_char=start + 4,
                             canonical_text=canonical, variant=replacement,
                             generated_variant_sentence=canonical[:start] + replacement + canonical[start + 4:],
                             subtype=("OBF_SEP", "OBF_MASK", "OBF_SUB_LEET")[j], final_decision="eligible"))
    return rows


def test_exact_stable_hash_vector():
    assert selection_for("test_001234", "obfuscation", 3) == (
        "test_001234|obfuscation|part1-v1",
        "0e6ec7680999bad70ffc24d1813e450c829b6d50fc01d917054b3b3cb0492b6b", 0)


@pytest.mark.parametrize("phenomenon", SUPPORTED_PHENOMENA)
def test_all_seven_ids(phenomenon):
    build = build_part1(fixture_rows(phenomenon))
    assert len(build.manifest) == 1
    assert build.manifest[0]["phenomenon"] == phenomenon


def test_deterministic_rerun_and_input_unchanged():
    rows = fixture_rows()
    before = copy.deepcopy(rows)
    assert build_part1(rows) == build_part1(rows)
    assert rows == before


def test_shuffle_does_not_change_output_or_manifest():
    rows = fixture_rows() + fixture_rows(source="test_other")
    before = build_part1(rows)
    random.Random(7).shuffle(rows)  # Only test shuffling; builder never uses randomness.
    assert build_part1(rows) == before


def test_added_source_does_not_change_existing_selection():
    original = build_part1(fixture_rows())
    extended = build_part1(fixture_rows() + fixture_rows(source="another_source"))
    assert [r for r in extended.manifest if r["source_id"] == "test_001234"] == original.manifest
    assert [r for r in extended.variants if r["source_id"] == "test_001234"] == original.variants


def test_single_position_all_variants_no_leak_and_weights():
    build = build_part1(fixture_rows())
    assert build.manifest[0]["eligible_physical_position_count"] == 3
    assert build.manifest[0]["selected_variant_count"] == 3
    assert {r["position_id"] for r in build.variants} == {"p0"}
    assert {r["subtype"] for r in build.variants} == {"OBF_SEP", "OBF_MASK", "OBF_SUB_LEET"}
    assert all(r["variant_weight"] == 1 / 3 for r in build.variants)
    assert sum(r["variant_weight"] for r in build.variants) == pytest.approx(1)


def test_one_position_one_variant():
    build = build_part1(fixture_rows()[:1])
    assert build.manifest[0]["selected_index"] == 0
    assert build.variants[0]["variant_weight"] == 1


def test_offsets_are_sorted_numerically_not_lexically():
    rows = fixture_rows()
    for row in rows:
        row["start_char"], row["end_char"] = str(row["start_char"]), str(row["end_char"])
    build = build_part1(rows)
    assert build.manifest[0]["selected_start_char"] == 0
    # Explicitly choose a source whose hash selects index 1.
    source = next(f"numeric_{i}" for i in range(100) if selection_for(f"numeric_{i}", "obfuscation", 3)[2] == 1)
    for row in rows:
        row["source_id"] = source
    assert build_part1(rows).manifest[0]["selected_start_char"] == 5


@pytest.mark.parametrize("change", [
    {"phenomenon": "spacing"}, {"phenomenon": "keyboard"},
    {"final_decision": "uncertain"}, {"final_decision": "candidate"},
    {"final_decision": "rejected"}, {"final_decision": ""},
    {"eligibility_status": "candidate"}, {"source_id": " x "},
    {"start_char": "0.5"}, {"start_char": -1}, {"end_char": 99},
    {"end_char": 0}, {"label": "9"}, {"generated_variant_sentence": "changed everywhere"},
    {"variant": "chui", "generated_variant_sentence": "chui chui chui"},
    {"matched_surface": "wrong"}, {"variant_weight": 1},
])
def test_fail_closed_invalid_rows(change):
    rows = fixture_rows()
    rows[-1].update(change)  # Unselected position must also be validated.
    with pytest.raises(BuildValidationError):
        build_part1(rows)


@pytest.mark.parametrize("column", ["source_id", "position_id", "canonical_text", "final_decision"])
def test_missing_required_or_approval_column(column):
    rows = fixture_rows()
    del rows[0][column]
    with pytest.raises(BuildValidationError):
        build_part1(rows)


def test_empty_input_rejected():
    with pytest.raises(BuildValidationError):
        build_part1([])


def test_duplicate_variants_rejected_even_with_new_occurrence_id():
    rows = fixture_rows()
    duplicate = {**rows[0], "occurrence_id": "another_id"}
    with pytest.raises(BuildValidationError, match="duplicate"):
        build_part1(rows + [duplicate])


def test_conflicting_position_id_rejected():
    rows = fixture_rows()
    rows[3]["position_id"] = "p0"
    with pytest.raises(BuildValidationError):
        build_part1(rows)


def test_same_span_conflicting_ids_rejected():
    rows = fixture_rows()
    rows[1]["position_id"] = "different"
    with pytest.raises(BuildValidationError):
        build_part1(rows)


def test_inconsistent_reference_rejected():
    rows = fixture_rows()
    rows[-1]["label"] = "0"
    with pytest.raises(BuildValidationError):
        build_part1(rows)


def test_cross_phenomenon_label_mismatch_rejected():
    source = "synthetic_shared_label"
    teencode = fixture_rows("teencode", source)
    abbreviation = fixture_rows("abbreviation", source)
    for row in abbreviation:
        row["label"] = "1"
    assert {row["label"] for row in teencode} == {"2"}
    assert {row["label"] for row in abbreviation} == {"1"}
    with pytest.raises(BuildValidationError, match="across phenomena for source_id"):
        build_part1(teencode + abbreviation)


def test_cross_phenomenon_canonical_mismatch_rejected():
    source = "synthetic_shared_canonical"
    teencode = fixture_rows("teencode", source)
    abbreviation = fixture_rows("abbreviation", source)
    for row in abbreviation:
        canonical = row["canonical_text"] + "!"
        start, end = row["start_char"], row["end_char"]
        row["canonical_text"] = canonical
        row["generated_variant_sentence"] = canonical[:start] + row["variant"] + canonical[end:]
    assert {row["canonical_text"] for row in teencode} == {"chui chui chui"}
    assert {row["canonical_text"] for row in abbreviation} == {"chui chui chui!"}
    assert all(row["generated_variant_sentence"] ==
               row["canonical_text"][:row["start_char"]] + row["variant"] +
               row["canonical_text"][row["end_char"]:] for row in abbreviation)
    with pytest.raises(BuildValidationError, match="across phenomena for source_id"):
        build_part1(teencode + abbreviation)


def test_keyboard_subtypes_share_one_physical_position():
    canonical = "đẹp thật"
    rows = [dict(source_id="synthetic_keyboard", phenomenon="keyboard_error", label="1",
                 position_id="keyboard_p0", start_char=0, end_char=3,
                 canonical_text=canonical, matched_surface="đẹp", variant=variant,
                 generated_variant_sentence=variant + canonical[3:], subtype=subtype,
                 final_decision="approved")
            for subtype, variant in (("KEY_DUP", "đẹpp"), ("KEY_IME", "ddepj"))]
    build = build_part1(rows)
    assert len(build.manifest) == 1
    assert build.manifest[0]["eligible_physical_position_count"] == 1
    assert build.manifest[0]["selected_variant_count"] == 2
    assert {(row["start_char"], row["end_char"], row["position_id"])
            for row in build.variants} == {(0, 3, "keyboard_p0")}
    assert {row["subtype"] for row in build.variants} == {"KEY_DUP", "KEY_IME"}
    assert all(row["variant_weight"] == 0.5 for row in build.variants)
    assert sum(row["variant_weight"] for row in build.variants) == 1


@pytest.mark.parametrize("corruption", ["leak", "omit", "weight", "manifest"])
def test_output_audit_detects_corruption(corruption):
    rows = fixture_rows()
    build = copy.deepcopy(build_part1(rows))
    if corruption == "leak":
        build.variants.append({**rows[-1], "variant_weight": 1 / 3})
    elif corruption == "omit":
        build.variants.pop()
    elif corruption == "weight":
        build.variants[0]["variant_weight"] = 0.5
    else:
        build.manifest[0]["selected_index"] = 1
    with pytest.raises(BuildValidationError):
        validate_output(build, validate_input(rows))


def run_cli(input_path, output_path, *extra):
    return subprocess.run([sys.executable, str(ROOT / "scripts/06_build_part1.py"),
                           "--input", str(input_path), "--output-dir", str(output_path), *extra],
                          capture_output=True, text=True)


def test_cli_synthetic_outputs_and_no_overwrite(tmp_path):
    source = ROOT / "tests/fixtures/c3_part1_builder_synthetic.csv"
    output = tmp_path / "build"
    result = run_cli(source, output)
    assert result.returncode == 0, result.stderr
    assert {p.name for p in output.iterdir()} == {
        "part1_variants.csv", "part1_selection_manifest.csv", "part1_build_metadata.json"}
    assert json.loads((output / "part1_build_metadata.json").read_text())["validation_status"] == "PASS"
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    assert run_cli(source, output).returncode == 2
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}


def test_cli_validation_failure_writes_nothing(tmp_path):
    source, output = tmp_path / "bad.csv", tmp_path / "output"
    source.write_text("source_id,phenomenon\nx,unknown\n", encoding="utf-8")
    assert run_cli(source, output).returncode == 2
    assert not output.exists()


def test_cli_explicit_m9e_adapter(tmp_path):
    rows = fixture_rows()
    for i, row in enumerate(rows):
        row["occurrence_id"] = f"OCC{i}"
        row["final_canonical"] = row.pop("canonical_text")
        del row["phenomenon"]
    source, output = tmp_path / "m9e.csv", tmp_path / "output"
    with source.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = run_cli(source, output, "--input-format", "m9e-obfuscation")
    assert result.returncode == 0, result.stderr
    assert json.loads((output / "part1_build_metadata.json").read_text())["output_row_count"] == 3


def test_cli_frozen_output_rejected(tmp_path):
    output = tmp_path / "obfuscation_v2_m9e/final/new_build"
    result = run_cli(ROOT / "tests/fixtures/c3_part1_builder_synthetic.csv", output)
    assert result.returncode == 2
    assert not output.exists()
