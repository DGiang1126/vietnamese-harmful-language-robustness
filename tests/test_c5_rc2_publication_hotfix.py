"""CPU regression of RC2 publication, rescue-only execution and continuation."""
import ast
from dataclasses import dataclass
import importlib.util
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest

from scripts import c5_build_rc2_publication_hotfix as build
from src.models import c5_colab_training_io as io, c5_colab_v3_recovery as recovery
from src.models import c5_full_result_hotfix as result, c5_phobert_rescue_rc2 as rescue


def test_strict_nested_history_and_lossless_non_finite_audit(tmp_path):
    history = [{"grad_norm": float("inf"), "a/b~": [float("nan"), {"extra": -float("inf"), "finite": 0.21}]}]
    result.write_history(tmp_path, history)
    assert io.read_json(tmp_path / "history.json") == [{"grad_norm": None, "a/b~": [None, {"extra": None, "finite": 0.21}]}]
    audit = io.read_json(tmp_path / "non_finite.json")
    assert audit["count"] == 3 and audit["values"] == [
        {"json_pointer": "/0/grad_norm", "original_value": "+Infinity"},
        {"json_pointer": "/0/a~1b~0/0", "original_value": "NaN"},
        {"json_pointer": "/0/a~1b~0/1/extra", "original_value": "-Infinity"},
    ]
    assert math.isinf(history[0]["grad_norm"]) and math.isnan(history[0]["a/b~"][0])
    with pytest.raises(ValueError):
        io.write_json(tmp_path / "strict_elsewhere.json", history)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
def test_invalid_selection_metric_fails_before_serialization(bad):
    with pytest.raises(ValueError, match="Original DEV selection metric"):
        result.epoch_selection([{"step": 1, "eval_macro_f1": bad}], 1, "checkpoint-1", bad,
                               {"planned_steps": 1, "steps_per_epoch": 1}, 1)


def test_selection_preserves_first_tie_and_finite_epoch_rows():
    identity = {"planned_steps": 4, "steps_per_epoch": 2}
    rows = [{"step": 1, "grad_norm": float("inf")}, {"step": 2, "eval_macro_f1": 0.7}, {"step": 4, "eval_macro_f1": 0.7}]
    assert result.epoch_selection(rows, 4, "checkpoint-2", 0.7, identity, 2) == (rows[1:], rows[1])
    with pytest.raises(ValueError, match="first-best"):
        result.epoch_selection(rows, 4, "checkpoint-4", 0.7, identity, 2)
    rows[-1]["eval_loss"] = float("nan")
    with pytest.raises(ValueError, match="Non-finite epoch evaluation"):
        result.epoch_selection(rows, 4, "checkpoint-2", 0.7, identity, 2)


def test_all_eight_epochs_checked_no_fallback_on_damage(tmp_path, monkeypatch):
    drive = tmp_path / f"runs_full_rc2/{rescue.PATH}/checkpoints"
    identity = {"planned_steps": 7520, "steps_per_epoch": 940}
    source = tmp_path / "source"
    source.mkdir()
    for name in ("model.safetensors", "config.json", "optimizer.pt", "scheduler.pt", "rng_state.pth", "scaler.pt", "training_args.bin"):
        (source / name).write_bytes(b"fixture")
    evals = [{"step": step, "eval_macro_f1": 0.7008779681412062 if step == 3760 else 0.5} for step in rescue.STEPS]
    for epoch, row in enumerate(evals, 1):
        step = row["step"]
        best = max(evals[:epoch], key=lambda x: x["eval_macro_f1"])
        index = best["step"]
        state = {"global_step": step, "max_steps": 7520, "epoch": epoch, "best_global_step": index,
                 "best_metric": best["eval_macro_f1"], "log_history": evals[:epoch],
                 "best_model_checkpoint": f"/content/c5_full_rc2/{rescue.PATH}/trainer/checkpoint-{index}"}
        (source / "trainer_state.json").write_text(json.dumps(state), encoding="utf-8")
        recovery.backup_epoch(source, drive, identity, step, lambda: None)
    pins = {step: io.sha(next(drive.glob(f"checkpoint-{step}__*")) / io.MARKER) for step in rescue.STEPS}
    monkeypatch.setattr(rescue, "MARKER_PINS", pins)
    candidates, best = rescue.checked_epochs(tmp_path, identity, 8)
    assert len(candidates) == 8 and best == evals[3]
    (candidates[7520]["folder"] / "optimizer.pt").write_bytes(b"broken!")
    with pytest.raises(ValueError, match="inventory or checksum"):
        rescue.checked_epochs(tmp_path, identity, 8)
    (candidates[7520]["folder"] / io.MARKER).unlink()
    with pytest.raises(ValueError, match="All eight"):
        rescue.checked_epochs(tmp_path, identity, 8)


@pytest.fixture
def packaged_runner(tmp_path):
    with ZipFile(build.OUTPUT / build.BUNDLE) as archive:
        path = tmp_path / "test_runner.py"
        path.write_bytes(archive.read(f"{build.DRIVE_ROOT}/{build.CODE}/{build.RUNNER}"))
    spec = importlib.util.spec_from_file_location("hotfix_test_runner", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


@dataclass
class FakeState:
    global_step: int
    best_metric: float
    best_model_checkpoint: str
    log_history: list

    @classmethod
    def load_from_json(cls, path):
        return cls(**io.read_json(Path(path)))


def test_rescue_real_publication_dispatches_predict_only(tmp_path, packaged_runner, monkeypatch):
    runner = packaged_runner
    root, legacy, work, source = (tmp_path / name for name in ("new", "legacy", "work", "best"))
    source.mkdir()
    work.mkdir()
    for name in ("model.safetensors", "config.json", "training_args.bin", "vocab.txt"):
        (source / name).write_bytes(name.encode())
    weight_sha = io.sha(source / "model.safetensors")
    monkeypatch.setattr(rescue, "WEIGHT_SHA", weight_sha)
    manifest = {"code_sha256": "new-code", "notebook_sha256": "new-notebook"}
    runtime = {"gpu": "CPU fixture"}
    identity = {**rescue.SCOPE, "model": "phobert", "planned_steps": 7520, "steps_per_epoch": 940,
                "runtime_sha256": io.digest(runtime), "dataset_sha256": "old-train", "original_dev_sha256": "old-dev",
                "train_rows": 30060, "dev_rows": 2672, "code_sha256": "old-code"}
    profile = {"tokenizer": {"asset_sha256": {"vocab.txt": "test-pin"}}}
    evaluations = [{"step": step, "eval_macro_f1": 0.7 if step == 3760 else 0.5, "eval_accuracy": 0.8} for step in rescue.STEPS]
    history = [{"step": 3600, "grad_norm": float("inf")}, *evaluations]
    raw = work / "trainer_state.json"
    raw.write_bytes(json.dumps({"global_step": 7520, "best_metric": 0.7, "best_model_checkpoint": "checkpoint-3760",
                                "log_history": history}).encode())
    dev = [("row", i % 3) for i in range(2672)]
    prepared = {"identity": identity, "args": {"num_train_epochs": 8}, "profile": profile, "dev": dev, "train": [], "manifest": {},
                "best_model_source": source, "best_model_files": io.tree_files(source), "latest": {"raw_state": raw}, "history": history,
                "evidence": {"raw_trainer_state_sha256": io.sha(raw), "source_distribution_sha256": rescue.PARENT_DIST, "best_step": 3760,
                             "training_updates_in_rescue": 0, "best_weight_sha256": weight_sha}}
    calls = []

    def predict(*args, **kwargs):
        calls.append("predict")
        return SimpleNamespace(predictions=np.zeros((2672, 3)), label_ids=np.asarray([row[1] for row in dev]))

    def never(*args, **kwargs):
        pytest.fail("PhoBERT training or model reserialization entered during rescue")

    trainer = SimpleNamespace(model=object(), eval_dataset=object(), train=never, save_model=never, predict=predict,
                              _load_from_checkpoint=lambda *a, **k: calls.append("load"))
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(TrainerState=FakeState))
    monkeypatch.setattr(rescue.old_go, "runtime_lock", lambda *a: {})
    monkeypatch.setattr(runner.trainer_v2, "runtime_report", lambda *a, **k: runtime)
    monkeypatch.setattr(runner.trainer_v2, "acquire_assets", lambda *a: (None, None))
    monkeypatch.setattr(runner.trainer_v2, "make_trainer", lambda *a: (trainer, "initialization-fingerprint", {}))
    monkeypatch.setattr(runner.trainer_v2, "classify", lambda *a: ({"macro_f1": 0.7, "accuracy": 0.8}, {}, []))
    monkeypatch.setattr(runner.trainer_v2, "release_gpu", lambda *a: None)
    output = rescue.finalize(root, legacy, runner, manifest, "hotfix-dist", prepared, work)
    assert calls == ["load", "predict"] and output["identity"]["code_sha256"] == "old-code"
    published = root / output["publication"]
    assert io.sha(published / "best_model/model.safetensors") == weight_sha
    assert io.read_json(published / "training_logs/non_finite.json")["count"] == 1
    assert io.sha(published / rescue.RAW_STATE) == io.sha(raw)
    assert rescue.finalize(root, legacy, runner, manifest, "hotfix-dist", prepared, work) == output
    assert calls == ["load", "predict"]
    with pytest.raises(ValueError, match="not bound"):
        rescue.publication(root, legacy, manifest, "other-hotfix", prepared=prepared)


def test_continuation_does_not_fall_through_to_phobert_training(packaged_runner, tmp_path, monkeypatch):
    runner = packaged_runner
    request = {**rescue.SCOPE, "models": list(io.MODELS), "check_l4": True, "manifest_sha256": "dist"}
    manifest = {"notebook_sha256": "nb", "code_sha256": "code", "environment_lock_sha256": "lock"}
    profile = {"pretrained_revision": "rev", "training": {"optimizer_steps_planned": 7520, "optimizer_steps_per_epoch_planned": 940}}
    monkeypatch.setattr(runner, "verify_distribution", lambda *a: manifest)
    monkeypatch.setattr(runner, "authorize", lambda *a: {"scope": "confirmed"})
    monkeypatch.setattr(io, "check", lambda path, *a: path)
    monkeypatch.setattr(io, "read_json", lambda *a: {})
    monkeypatch.setattr(io, "preflight", lambda *a: (None, [], [], {}))
    monkeypatch.setattr(io, "training_profile", lambda *a: ({"seed": 42, "data_seed": 42}, profile, "profile"))
    monkeypatch.setattr(runner.trainer_v2, "runtime_report", lambda *a, **k: {})
    monkeypatch.setattr(runner.recovery, "writer", lambda *a: pytest.fail("PhoBERT training reached"))
    monkeypatch.setattr(rescue, "publication", lambda *a: None)
    with pytest.raises(ValueError, match="No retraining attempted"):
        runner.model_worker(tmp_path, tmp_path, request, "phobert")
    monkeypatch.setattr(rescue, "publication", lambda *a: {"identity": {"code_sha256": "old-code"}})
    visited = []

    def visit(model):
        visited.append(model)
        return runner.model_worker(tmp_path, tmp_path, request, model) if model == "phobert" else {"status": "TRAINING_COMPLETE"}

    final = runner.run_sequence(request, visit, lambda _summary: None)
    assert final["models"]["phobert"]["status"] == "ALREADY_VERIFIED" and visited == list(io.MODELS)


def test_release_preserves_frozen_contract_data_and_recovery():
    manifest = build.verify()
    parent = build.rc2.verify()
    assert all(manifest["files"][name] == info for name, info in parent["files"].items() if name.startswith(("datasets/", "configs/")))
    assert all(manifest["code_files"][name] == pin for name, pin in parent["code_files"].items() if name != build.RUNNER)
    with ZipFile(build.OUTPUT / build.BUNDLE) as archive:
        tree = ast.parse(archive.read(f"{build.DRIVE_ROOT}/{build.CODE}/{build.RUNNER}"))
    finalize = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "finalize_full")
    assert not any(isinstance(n, ast.Attribute) and n.attr == "train" for n in ast.walk(finalize))
