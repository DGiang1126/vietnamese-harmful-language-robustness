"""Frozen lexical inventory QA, including targets with zero candidate hits."""
import copy
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import c3_resource_hit_matrix as matrix
import c3_prepare_review_preview as preview
try:  # Existing repo has tests/__init__.py; also support a standalone code ZIP.
    from .test_c3_prepare_review_preview import candidate
except ImportError:
    from test_c3_prepare_review_preview import candidate


def resource(p="teencode", subtype="", target="không"):
    return dict(phenomenon=p, subtype=subtype, canonical_target=target, resource_version="v1")


def synthetic_yaml_set(path):
    for p, st, filename, key, name in matrix.RESOURCE_SPECS:
        target = {"teencode": "không", "abbreviation": "mọi người",
                  "elongation": "đẹp", "SPLIT": "chó", "MERGE": "con chó"}.get(st or p)
        cfg = dict(version="v1", status="frozen", phenomenon=name)
        if st:
            cfg["subtype"] = st
        cfg[key] = {target: ["short"]} if key == "mappings" else [target]
        (path / filename).write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")


def test_no_hit_inventory_and_alternative_variants_not_extra_positions():
    inventory = [resource(), resource(target="vợ")]
    rows = [candidate(), candidate(source="synthetic_002", label="2")]
    before = copy.deepcopy(rows)
    output = matrix.matrix_from_candidates(rows, inventory)
    assert rows == before
    hit, miss = output
    assert tuple(hit) == matrix.MATRIX_COLUMNS
    assert [hit[c] for c in matrix.METRIC_COLUMNS[:4]] == [2, 2, 2, 4]
    assert hit["sources_label_0"] == hit["sources_label_2"] == 1
    assert hit["sources_label_1"] == 0
    assert miss["hit_status"] == "NO_HIT" and all(miss[c] == 0 for c in matrix.METRIC_COLUMNS)


def test_case_nfc_whitespace_exact_span_lookup_no_mutation():
    row = candidate(text="Chào MỌI  NGƯỜI!", unit="MỌI  NGƯỜI", variants=("MN",), phenomenon="abbreviation")
    out = matrix.matrix_from_candidates([row], [resource("abbreviation", target="mọi người")])
    assert out[0]["unique_physical_positions"] == 1
    assert row["canonical_text"] == "Chào MỌI  NGƯỜI!"
    with pytest.raises(preview.PreviewError, match="outside frozen"):
        matrix.matrix_from_candidates([row], [resource("abbreviation", target="người")])


def test_spacing_subtypes_separate_and_merge_whole_span():
    rows = [candidate(text="Con  chó!", unit="chó", variants=("c hó", "ch ó"),
                      phenomenon="spacing_manipulation", subtype="SPLIT"),
            candidate(text="Con  chó!", unit="Con  chó", variants=("Conchó",),
                      phenomenon="spacing_manipulation", subtype="MERGE")]
    inventory = [resource("spacing_manipulation", "SPLIT", "chó"),
                 resource("spacing_manipulation", "MERGE", "con chó"),
                 resource("spacing_manipulation", "MERGE", "1 tháng")]
    output = matrix.matrix_from_candidates(rows, inventory)
    assert [r["candidate_variants"] for r in output] == [2, 1, 0]
    assert sum(r["candidate_records"] for r in output) == 2


@pytest.mark.parametrize("change", [{"config_version": "v2"}, {"canonical_unit": "unknown"}])
def test_invalid_candidate_fail_closed(change):
    row = candidate()
    row.update(change)
    with pytest.raises(preview.PreviewError):
        matrix.matrix_from_candidates([row], [resource()])


def test_inventory_duplicate_keys_not_silently_overwritten():
    with pytest.raises(preview.PreviewError, match="Duplicate inventory"):
        matrix.matrix_from_candidates([candidate()], [resource(), resource(target="KHÔNG")])


def test_yaml_inventory_reads_all_targets_not_just_candidates(tmp_path):
    synthetic_yaml_set(tmp_path)
    inventory, provenance = matrix.load_resources(tmp_path)
    assert len(inventory) == len(provenance) == 5
    assert {r["phenomenon"] for r in inventory} == {
        "teencode", "abbreviation", "elongation", "spacing_manipulation"}


@pytest.mark.parametrize("invalid", [
    'version: v1\nversion: v2\n',
    'version: v1\nstatus: frozen\nphenomenon: teencode\nmappings:\n  không: [k]\n  không: [ko]\n',
    'version: v1\nstatus: draft\nphenomenon: teencode\nmappings: {không: [k]}\n',
    'version: v1\nstatus: frozen\nphenomenon: teencode\nmappings: {không: []}\n',
    'version: v1\nstatus: frozen\nphenomenon: teencode\nmappings: {không: [k], KHÔNG: [ko]}\n',
    'version: v1\nstatus: frozen\nphenomenon: teencode\nmappings: {không: [không]}\n',
])
def test_invalid_yaml_rejected(tmp_path, invalid):
    synthetic_yaml_set(tmp_path)
    (tmp_path / "teencode.yaml").write_text(invalid, encoding="utf-8")
    with pytest.raises(preview.PreviewError):
        matrix.load_resources(tmp_path)


def test_real_inventory_matrix_regression_includes_all_no_hit_targets():
    path = ROOT / "data/interim/c3_6phenom_audit_v1/candidates.csv"
    configs = ROOT / "configs/perturbations"
    if not path.exists() or not (configs / "teencode.yaml").exists():
        pytest.skip("Integration requires existing Pilot audit and frozen repo YAMLs")
    rows = preview.read_candidates(path)
    inventory, _ = matrix.load_resources(configs)
    output = matrix.matrix_from_candidates(rows, inventory)
    assert len(output) == len(inventory) == 33
    assert {(r["phenomenon"], r["subtype"], r["canonical_target"]) for r in output} == {
        (r["phenomenon"], r["subtype"], r["canonical_target"]) for r in inventory}
    assert {r["canonical_target"] for r in output if r["hit_status"] == "NO_HIT"} == {
        "vợ", "cay", "dài", "1 tháng"}
    expectations = {"teencode": (35, 113), "abbreviation": (48, 121),
                    "elongation": (149, 149), "spacing_manipulation": (10, 18)}
    for p, expected in expectations.items():
        group = [r for r in output if r["phenomenon"] == p]
        assert (sum(r["candidate_records"] for r in group), sum(r["candidate_variants"] for r in group)) == expected


def test_real_matrix_cli_and_no_overwrite(tmp_path):
    source = ROOT / "data/interim/c3_6phenom_audit_v1/candidates.csv"
    configs = ROOT / "configs/perturbations"
    if not source.exists() or not (configs / "teencode.yaml").exists():
        pytest.skip("Integration requires existing Pilot audit and frozen repo YAMLs")
    output = tmp_path / "out"
    command = [sys.executable, str(ROOT / "scripts/c3_resource_hit_matrix.py"),
               "--input", str(source), "--output-dir", str(output)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 2 and "already exists" in result.stderr
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}


def test_refuse_frozen_output_directory():
    with pytest.raises(preview.PreviewError, match="frozen data"):
        preview.check_output_directory(ROOT / "data/interim/canonical_review/final", ("test.csv",))
