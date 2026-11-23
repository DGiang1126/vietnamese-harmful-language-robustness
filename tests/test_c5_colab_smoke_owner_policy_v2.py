"""CPU tests of the shipped V2 code and strict receipt-generation boundaries."""
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest
import yaml

from scripts import c5_build_shared_colab_v2 as build, c5_verify_colab_smoke_pairs_v1 as pairs_v1, c5_verify_colab_smoke_pairs_v2 as pairs_v2
from src.models import c5_colab_training as training, c5_colab_training_io as io


@pytest.fixture(scope="module")
def materials():
    manifest = build.verify()
    lock = io.read_json(build.ROOT / "configs/models" / io.LOCK)
    contract = yaml.safe_load((build.v1.CONTRACT_DIR / io.CONTRACT).read_bytes())
    return manifest, contract, lock


def test_v1_content_and_v2_training_semantics_are_byte_identical(materials):
    old_manifest, old = build.v1_inputs()
    current, _, _ = materials
    with ZipFile(build.OUTPUT / build.BUNDLE) as z:
        def read(rel):
            return z.read(f"KLTN_C5/{rel}")

        for rel, payload in old.items():
            if rel.startswith(("configs/", "datasets/")):
                assert read(rel) == payload, rel
        trainer = build.TRAINING_MODULE
        assert read(f"{build.CODE_DIR}/{trainer}") == old[f"notebooks/code/{trainer}"]
        io_source = read(f"{build.CODE_DIR}/{build.IO_MODULE}").decode()
        reverted = io_source.replace("\n" + build.IMPORT, "", 1).replace(build.NEW_CHECK, build.OLD_CHECK, 1)
        assert reverted.encode() == old[f"notebooks/code/{build.IO_MODULE}"]
    assert current["environment_lock_sha256"] == old_manifest["environment_lock_sha256"]
    assert current["contract_sha256"] == old_manifest["contract_sha256"]
    assert current["code_sha256"] != old_manifest["code_sha256"] and current["notebook_sha256"] != old_manifest["notebook_sha256"]


@pytest.mark.parametrize("mode", ["preflight", "smoke", "full"])
@pytest.mark.parametrize("owner,strategy", [("Giang", "C5_A"), ("Giang", "C5_B"), ("Tín", "C5_A"), ("Tín", "C5_B"), ("Other", "C5_A")])
def test_owner_policy_by_mode(mode, owner, strategy):
    allowed = io.STRATEGY_OWNER[strategy] == owner or (owner == "Giang" and mode != "full")
    args = (strategy, "phobert", mode, owner, "smoke-v2-fixture" if mode == "smoke" else "v2-fixture")
    if allowed:
        build.verify_controls(*args)
    else:
        with pytest.raises(ValueError, match="Owner and strategy"):
            build.verify_controls(*args)


def test_shipped_v2_preflight_and_smoke_dispatch_preserve_giang_and_deny_full(tmp_path):
    with ZipFile(build.OUTPUT / build.BUNDLE) as z:
        for path in z.namelist():
            io.safe_relative(tmp_path, path)
        z.extractall(tmp_path)
    root = tmp_path / "KLTN_C5"
    code = root / build.CODE_DIR
    snippet = """
import sys
from pathlib import Path
from unittest.mock import patch
from src.models import c5_colab_training as t, c5_colab_training_io as io
root = Path(sys.argv[1])
lock = io.read_json(root / 'configs' / io.LOCK)
for strategy in ('C5_A', 'C5_B'):
    expected = io.TRAIN_PINS[strategy][0]
    data = t.dispatch(root, strategy, 'phobert', 'preflight', 'Giang', 'cpu-v2-real', {}, lock)
    assert data['identity']['owner'] == 'Giang' and data['identity']['dataset_sha256'] == expected
def controlled_runtime(*args, **kwargs):
    assert kwargs == {'require_gpu': True}
    return {'cpu_dispatch_fixture': True}
def capture(args, profile, train, dev, run, local, identity, runtime):
    assert identity['owner'] == 'Giang' and identity['strategy'] == 'C5_B' and identity['mode'] == 'smoke'
    proof = {'identity': identity}
    io.write_json(run / 'SMOKE_RECEIPT.json', proof)
    return proof
with patch.object(t, 'runtime_report', controlled_runtime), patch.object(t, 'run_smoke', capture):
    result = t.dispatch(root, 'C5_B', 'phobert', 'smoke', 'Giang', 'smoke-v2-dispatch-fixture', {}, lock)
    assert result['identity']['owner'] == 'Giang'
for strategy, owner, error in [('C5_A','Giang','FULL_TRAINING_OWNER_GO_PENDING'), ('C5_B','Tín','FULL_TRAINING_OWNER_GO_PENDING'), ('C5_B','Giang','Owner and strategy')]:
    try:
        t.dispatch(root, strategy, 'phobert', 'full', owner, 'full-v2-fixture', {}, lock)
    except ValueError as exc:
        assert error in str(exc)
    else:
        raise AssertionError('Full mode must fail closed')
    assert not (root / 'runs' / strategy / 'phobert/run_full-v2-fixture').exists()
"""
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", snippet, str(root)], cwd=code,
                          env={**os.environ, "PYTHONPATH": str(code)}, capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr


def synthetic_receipt(root, distribution, contract, lock, strategy, model, owner):
    """Temporary schema/aggregation fixture only. This does not execute a smoke run."""
    args, profile, profile_sha = io.training_profile(contract, model)
    run_id = f"smoke-cpu-fixture-{strategy}-{model}"
    run = root / f"run_{run_id}"
    qa = run / "qa"
    qa.mkdir(parents=True)
    runtime = {**{key: lock[key] for key in ("python", "cuda", "cudnn", "gpu", "precision")}, "packages": lock["package_versions"],
               "gpu_count": 1, "differences": {}, "tf32": False, "deterministic_algorithms": False, "driver": "CPU fixture",
               "cudnn_deterministic": True, "cudnn_benchmark": False}
    identity = {"run_id": run_id, "strategy": strategy, "model": model, "owner": owner, "mode": "smoke", "contract_sha256": io.CONTRACT_SHA,
                "model_profile_sha256": profile_sha, "training_config_sha256": io.digest(args), "pretrained_revision": profile["pretrained_revision"],
                "seed": 42, "data_seed": 42, "dataset_sha256": io.TRAIN_PINS[strategy][0], "original_dev_sha256": io.DEV_SHA,
                "train_rows": 30060, "dev_rows": 2672, "runtime_sha256": io.digest(runtime),
                **{k: distribution[k] for k in ("notebook_sha256", "code_sha256", "environment_lock_sha256")}}
    grad = args["gradient_accumulation_steps"]
    groups = [[8] * grad, [1]] * 2
    updates = [{"step": i, "scheduler_step": i} for i in (1, 2, 3, 4)]
    common = {"best_step": 2, "diagnostic_macro_f1": 0.0, "final_weight_sha256": "a" * 64, "best_loaded_fingerprint": "b" * 64}
    files = {name: {"sha256": "a" * 64, "bytes": 1} for name in
             ("optimizer.pt", "scheduler.pt", "scaler.pt", "rng_state.pth", "model.safetensors", "trainer_state.json")}
    from hashlib import sha256

    inventory = sha256(io.checksum_text(files)).hexdigest()
    receipt_hashes = {}
    for step in (2, 4):
        marker = qa / f"checkpoint_{step}_receipt.json"
        io.write_json(marker, {"schema": "c5-colab-checkpoint-v1", "step": step, "identity": identity, "files": files, "inventory_sha256": inventory})
        receipt_hashes[str(step)] = io.sha(marker)
    trace = qa / "smoke_trace.json"
    io.write_json(trace, {"reference": {**common, "trace": {"groups": groups, "updates": updates}},
                         "interrupted": {"groups": groups[:2], "updates": updates[:2]}, "restored_step": 2, "restored_inventory_sha256": inventory,
                         "resumed": {**common, "trace": {"groups": groups[2:], "updates": updates[2:], "restore_hooks": ["optimizer_scheduler", "scaler", "rng"]}},
                         "rejected_checkpoints": [{"path": "checkpoint-3__incomplete", "reason": "incomplete"}]})
    receipt = run / "SMOKE_RECEIPT.json"
    io.write_json(receipt, {"schema": "c5-colab-smoke-receipt-v1", "status": "SMOKE_ONLY", "identity": identity, "runtime": runtime,
                            "checks": dict.fromkeys(training.SMOKE_CHECKS, True), "initialization_sha256": "c" * 64, "train_samples": grad*8+1,
                            "dev_samples": 24, "optimizer_steps_per_arm": 4, "gpu_updates_total": 8, "restored_step": 2, "checkpoint_steps": [2, 4],
                            "observed_microbatch_groups": groups, "pretrained_assets": profile["pretrained_assets"], "tokenizer": profile["tokenizer"],
                            "trace_sha256": io.sha(trace), "checkpoint_receipt_sha256": receipt_hashes})
    return receipt


def test_pair_accepts_six_consistent_v2_receipts_with_actual_executor(materials, tmp_path):
    manifest, contract, lock = materials
    for strategy in io.STRATEGY_OWNER:
        for model in io.MODELS:
            synthetic_receipt(tmp_path, manifest, contract, lock, strategy, model, "Giang")
    report = pairs_v2.compare(tmp_path, contract, manifest, lock)
    assert report["receipt_count"] == 6 and set(report["executors"].values()) == {"Giang"}


def test_v1_receipt_remains_valid_under_v1_but_cannot_be_mixed_into_v2(materials, tmp_path):
    v2, contract, lock = materials
    old, _ = build.v1_inputs()
    receipt = synthetic_receipt(tmp_path, old, contract, lock, "C5_A", "phobert", "Giang")
    assert pairs_v1.verify_receipt(receipt, contract, old, lock)[0] == ("C5_A", "phobert")
    synthetic_receipt(tmp_path, v2, contract, lock, "C5_B", "phobert", "Giang")
    with pytest.raises(ValueError, match="fingerprint does not match V2"):
        pairs_v2.compare(tmp_path, contract, v2, lock)
