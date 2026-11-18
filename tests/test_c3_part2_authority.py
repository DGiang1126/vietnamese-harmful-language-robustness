"""Authority documents and checkpoint bytes here are synthetic test fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from src.models import c3_part2_authority as authority
from src.models.c3_frozen_inference import InferenceError, MODEL_IDS, sha256_file
from tests.test_c3_frozen_inference import mock_snapshot
from tests.test_c3_part2_metrics import make_benchmark


CONDITIONS = tuple(f"fixture-{index}" for index in range(7)) + ("OBF_FF_GF_SEP", "OBF_FF_GF_LEET", "OBF_FF_GF_MASK")


@pytest.fixture
def approved_inputs(tmp_path, monkeypatch):
    benchmark = make_benchmark(conditions=CONDITIONS)
    checkpoint_root = tmp_path / "TEST_ONLY_CHECKPOINTS"
    components = []
    for model in MODEL_IDS:
        manifest, _ = mock_snapshot(checkpoint_root, model)
        components.extend(json.loads(manifest.read_text())["files"])
    checkpoint_manifest = checkpoint_root / "snapshot.json"
    checkpoint_manifest.write_text(json.dumps({"snapshot_status": "SNAPSHOT_COMPLETE", "frozen_root": str(checkpoint_root),
                                               "files": components}), encoding="utf-8")
    train = tmp_path / "TEST_ONLY_TRAIN_INPUT.txt"
    train.write_text("SYNTHETIC_TEST_ONLY_NO_REAL_C1_EVIDENCE", encoding="utf-8")
    models = {}
    for model in MODEL_IDS:
        key = "XLM_R" if model == "XLM-R" else model
        models[model] = {
            "input_contract": "EXACT_TEXT_NO_EXTERNAL_PREPROCESSING", "external_segmentation": "NONE",
            "max_length": 128, "truncation": True, "padding": "DYNAMIC_BATCH", "use_fast": False,
            "tokenizer_class": "TestTokenizer", "component_sha256": {r["relative_path"]: r["sha256"] for r in components if r["model"] == key},
            "train_time_input_evidence": {"path": str(train), "sha256": sha256_file(train)},
        }
    packages = authority.benchmark_pins(benchmark)
    document = {
        "schema_version": authority.AUTHORITY_VERSION, "owner": "Giang", "decision": "APPROVED",
        "baseline_generation": "C1_V2", "baseline_id": "SYNTHETIC_TEST_ONLY_C1_V2",
        "label_mapping": {"CLEAN": 0, "OFFENSIVE": 1, "HATE": 2}, "benchmark_packages": packages,
        "checkpoint_manifest": {"path": str(checkpoint_manifest), "sha256": sha256_file(checkpoint_manifest)},
        "runtime_packages": dict.fromkeys(authority.RUNTIME_PACKAGES, "TEST_ONLY"), "models": models,
    }
    shared = deepcopy(document)
    shared["schema_version"] = "SYNTHETIC_TEST_ONLY_PART1_REFERENCE"
    part1_path = tmp_path / "TEST_ONLY_PART1_AUTHORITY.json"
    path = tmp_path / "TEST_ONLY_PART2_AUTHORITY.json"
    approval_path = tmp_path / "TEST_ONLY_OWNER_APPROVAL.json"
    execution = {"device": "cpu", "batch_size": 2, "seed": 42, "deterministic_algorithms": True}
    code = {"TEST_ONLY_CODE": sha256_file(train)}
    approval = {
        "schema_version": authority.APPROVAL_VERSION, "owner": "Giang", "decision": "APPROVED",
        "mode": "real-smoke", "runner_version": "TEST_ONLY_RUNNER", "git_head": "f" * 40,
        "code_sha256": code, "execution": execution, "benchmark_packages": packages,
    }
    monkeypatch.setattr(authority, "registry_pins", lambda: packages)
    monkeypatch.setattr(authority, "runtime_versions", lambda: dict.fromkeys(authority.RUNTIME_PACKAGES, "TEST_ONLY"))

    def save():
        part1_path.write_text(json.dumps(shared), encoding="utf-8")
        document["part1_c1_authority"] = {"path": str(part1_path), "sha256": sha256_file(part1_path)}
        path.write_text(json.dumps(document), encoding="utf-8")
        approval["c1_authority_sha256"] = sha256_file(path)
        approval_path.write_text(json.dumps(approval), encoding="utf-8")

    def check(mode="real-smoke", **overrides):
        save()
        kwargs = dict(mode=mode, benchmark=benchmark, execution=execution, git_head="f" * 40,
                      code_sha256=code, runner_version="TEST_ONLY_RUNNER", checkpoint_root=checkpoint_root)
        kwargs.update(overrides)
        return authority.load_authority(path, sha256_file(path), approval_path, sha256_file(approval_path), **kwargs)

    save()
    return SimpleNamespace(benchmark=benchmark, document=document, shared=shared, approval=approval,
                           path=path, approval_path=approval_path, checkpoint_manifest=checkpoint_manifest,
                           checkpoint_root=checkpoint_root, execution=execution, code=code, save=save, check=check)


def test_valid_authority_and_reverification(approved_inputs):
    accepted = approved_inputs.check()
    assert set(accepted.models) == set(MODEL_IDS)
    assert authority.reverify_authority(accepted) == accepted.models


def test_full_needs_distinct_owner_mode(approved_inputs):
    with pytest.raises(InferenceError, match="approval for full"):
        approved_inputs.check("full")
    approved_inputs.approval["mode"] = "full"
    assert approved_inputs.check("full").approval["mode"] == "full"


@pytest.mark.parametrize("field", ["owner", "decision"])
def test_missing_owner_approval(approved_inputs, field):
    approved_inputs.approval.pop(field)
    with pytest.raises(InferenceError, match="Giang approval"):
        approved_inputs.check()


def test_missing_or_wrong_independent_authority_pin(approved_inputs):
    a = approved_inputs
    kwargs = dict(mode="real-smoke", benchmark=a.benchmark, execution=a.execution, git_head="f" * 40,
                  code_sha256=a.code, runner_version="TEST_ONLY_RUNNER")
    with pytest.raises(InferenceError, match="required"):
        authority.load_authority(None, None, a.approval_path, sha256_file(a.approval_path), **kwargs)
    with pytest.raises(InferenceError, match="SHA-256"):
        authority.load_authority(a.path, "0" * 64, a.approval_path, sha256_file(a.approval_path), **kwargs)
    with pytest.raises(InferenceError, match="SHA-256"):
        authority.load_authority(a.path, sha256_file(a.path), a.approval_path, "0" * 64, **kwargs)


@pytest.mark.parametrize("change,message", [
    ("schema", "schema"), ("dataset", "dataset"), ("checkpoint", "SHA-256"),
    ("tokenizer", "preprocessing"), ("segmentation", "preprocessing"),
    ("length", "preprocessing"), ("training", "SHA-256"), ("labels", "label mapping"),
    ("part1", "Part1"), ("part1_tokenizer", "Part1"), ("generation", "C1 V2"),
    ("code", "Git/code"), ("head", "Git/code"), ("execution", "execution"),
])
def test_fail_closed_contracts(approved_inputs, change, message):
    a = approved_inputs
    if change == "schema":
        a.document["schema_version"] = "part1-authority"
    elif change == "dataset":
        a.document["benchmark_packages"] = {}
    elif change == "checkpoint":
        a.document["checkpoint_manifest"]["sha256"] = "0" * 64
    elif change == "tokenizer":
        a.document["models"]["PhoBERT"]["use_fast"] = "unverified"
    elif change == "segmentation":
        a.document["models"]["PhoBERT"]["external_segmentation"] = "UNKNOWN"
    elif change == "length":
        a.document["models"]["PhoBERT"]["max_length"] = 256
    elif change == "training":
        a.document["models"]["PhoBERT"]["train_time_input_evidence"]["sha256"] = "0" * 64
        a.shared["models"]["PhoBERT"]["train_time_input_evidence"]["sha256"] = "0" * 64
    elif change == "labels":
        a.document["label_mapping"]["CLEAN"] = 2
    elif change == "part1":
        a.shared["baseline_id"] = "OTHER_SNAPSHOT"
    elif change == "part1_tokenizer":
        a.shared["models"]["ViSoBERT"]["use_fast"] = True
    elif change == "generation":
        a.document["baseline_generation"] = "C1_UNVERIFIED"
    elif change == "code":
        a.approval["code_sha256"] = {}
    elif change == "head":
        a.approval["git_head"] = "0" * 40
    else:
        a.approval["execution"] = {**a.execution, "batch_size": 999}
    with pytest.raises(InferenceError, match=message):
        a.check()


def test_wrong_model_component_hash(approved_inputs):
    weight = approved_inputs.checkpoint_root / "PhoBERT/best_model/model.safetensors"
    weight.write_text("TAMPERED_TEST_WEIGHTS", encoding="utf-8")
    with pytest.raises(InferenceError, match="hash mismatch"):
        approved_inputs.check()


def test_incompatible_runtime(approved_inputs, monkeypatch):
    monkeypatch.setattr(authority, "runtime_versions", lambda: dict.fromkeys(authority.RUNTIME_PACKAGES, "OTHER_RUNTIME"))
    with pytest.raises(InferenceError, match="runtime"):
        approved_inputs.check()


def test_authority_changed_after_acceptance(approved_inputs):
    accepted = approved_inputs.check()
    approved_inputs.path.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        authority.reverify_authority(accepted)


def test_boolean_label_mapping_is_rejected(approved_inputs):
    approved_inputs.document["label_mapping"]["CLEAN"] = False
    with pytest.raises(InferenceError, match="label mapping"):
        approved_inputs.check()


def test_boolean_execution_values_are_not_coerced(approved_inputs):
    approved_inputs.approval["execution"] = {**approved_inputs.execution, "deterministic_algorithms": 1}
    with pytest.raises(InferenceError, match="execution"):
        approved_inputs.check()


def test_relative_evidence_and_relocated_checkpoint(approved_inputs, tmp_path):
    fixture = approved_inputs
    for document in (fixture.document, fixture.shared):
        document["checkpoint_manifest"]["path"] = "TEST_ONLY_CHECKPOINTS/snapshot.json"
        for spec in document["models"].values():
            spec["train_time_input_evidence"]["path"] = "TEST_ONLY_TRAIN_INPUT.txt"
    relocated = tmp_path / "TEST_ONLY_RELOCATED_CHECKPOINTS"
    shutil.copytree(fixture.checkpoint_root, relocated)
    accepted = fixture.check(checkpoint_root=relocated)
    assert accepted.checkpoint_root == relocated
    assert all(Path(row["folder"]).is_relative_to(relocated) for row in accepted.models.values())
