"""CPU checks for one shared notebook, frozen input pins and resume guards."""
import ast
from hashlib import sha256
from pathlib import Path
import shutil
from zipfile import ZipFile

import pytest
import yaml

from scripts import c5_build_shared_colab_v1 as build, c5_verify_colab_smoke_pairs_v1 as pairs
from src.models import c5_colab_training as training, c5_colab_training_io as io


@pytest.fixture(scope="module")
def kit(tmp_path_factory):
    stage = tmp_path_factory.mktemp("kit")
    with ZipFile(build.OUTPUT / build.BUNDLE) as z:
        assert z.testzip() is None
        for name in z.namelist():
            io.safe_relative(stage, name)
        z.extractall(stage)
    return stage / "KLTN_C5"


def test_notebook_cells_and_package_pin_order(kit):
    doc = io.read_json(build.NOTEBOOK)
    assert (doc["nbformat"], doc["nbformat_minor"]) == (4, 5)
    codes = [c for c in doc["cells"] if c["cell_type"] == "code"]
    assert [c["id"] for c in codes] == ["controls", "stage", "dispatch"]
    assert len({c["id"] for c in doc["cells"]}) == len(doc["cells"])
    for cell in codes:
        assert cell["outputs"] == [] and cell["execution_count"] is None
        compile("".join(cell["source"]), cell["id"], "exec")
    controls = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse("".join(codes[0]["source"])).body}
    assert controls["RUN_MODE"] == "preflight" and controls["STRATEGY"] == "C5_A" and controls["MODEL"] == "phobert"
    stage = "".join(codes[1]["source"])
    assert stage.index('if RUN_MODE == "full":') < stage.index("drive.mount(") < stage.index("from src.models import")
    assert "dispatch(" in "".join(codes[-1]["source"]) and "C:/" not in stage and "@gmail.com" not in stage
    manifest = io.read_json(kit / "configs" / build.DISTRIBUTION)
    assert io.sha(build.NOTEBOOK) == manifest["notebook_sha256"]
    for rel, spec in manifest["files"].items():
        io.check(kit / rel, spec["sha256"], spec["bytes"])
    assert io.digest(manifest["code_files"]) == manifest["code_sha256"]
    for rel, pin in manifest["code_files"].items():
        io.check(build.ROOT / rel, pin)


@pytest.mark.parametrize("strategy,owner", list(io.STRATEGY_OWNER.items()))
def test_real_drive_stage_and_preflight_on_both_datasets(kit, tmp_path, strategy, owner):
    io.bootstrap(kit)
    lock = io.read_json(kit / "configs" / io.LOCK)
    contract, train, dev, sources = io.preflight(kit, tmp_path / "local", strategy)
    assert sources["dataset_sha256"] == io.TRAIN_PINS[strategy][0] and sources["original_dev_sha256"] == io.DEV_SHA
    assert len(train) == 30060 and len(dev) == 2672 and train[10950] == ("", 1) and train[20880] == ("", 0)
    for model, grad, budget in zip(io.MODELS, (4, 2, 2), (7520, 7516, 7516), strict=True):
        args, profile, _ = io.training_profile(contract, model)
        io.validate_controls(strategy, model, "preflight", owner, "cpu-test")
        assert args["seed"] == args["data_seed"] == 42 and args["max_steps"] == -1
        assert args["gradient_accumulation_steps"] == grad and profile["training"]["optimizer_steps_planned"] == budget
        assert profile["tokenizer"]["use_fast"] is False
    receipt = training.dispatch(kit, strategy, "phobert", "preflight", owner, "cpu-test", {}, lock)
    assert receipt["status"] == "PREFLIGHT_CPU_ONLY_PASS" and receipt["identity"]["strategy"] == strategy
    assert all((kit / f"runs/{s}/{m}").is_dir() for s in io.STRATEGY_OWNER for m in io.MODELS)


@pytest.mark.parametrize("defect", ["wrong_strategy", "missing_dev", "changed_contract", "wrong_prepared_manifest"])
def test_preflight_pin_failures(kit, tmp_path, defect):
    root = tmp_path / "root"
    shutil.copytree(kit / "configs", root / "configs")
    shutil.copytree(kit / "datasets", root / "datasets")
    if defect == "wrong_strategy":
        shutil.copyfile(root / f"datasets/{io.RUN}/C5_B/combined_train.csv", root / f"datasets/{io.RUN}/C5_A/combined_train.csv")
    elif defect == "missing_dev":
        (root / "datasets/original_dev/dev.csv").unlink()
    elif defect == "changed_contract":
        (root / "configs" / io.CONTRACT).write_text("changed: true\n", encoding="utf-8")
    else:
        shutil.copyfile(root / f"datasets/{io.RUN}/C5_B/combined_train_manifest.json", root / f"datasets/{io.RUN}/C5_A/combined_train_manifest.json")
    with pytest.raises(ValueError, match="pinned file|mismatch"):
        io.preflight(root, tmp_path / "local", "C5_A")


def test_code_hash_mismatch_is_rejected(tmp_path):
    p = tmp_path / "module.py"
    p.write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        io.check(p, sha256(b"expected code version").hexdigest())


@pytest.mark.parametrize("path", ["../escaped", "./x", "C:/foo", "a//b", "a\\b", "/absolute"])
def test_drive_path_escape_rejected(tmp_path, path):
    with pytest.raises(ValueError, match="Unsafe"):
        io.safe_relative(tmp_path, path)


def test_controls_and_full_gate_fail_before_staging(tmp_path):
    with pytest.raises(ValueError, match="Owner and strategy"):
        io.validate_controls("C5_B", "phobert", "preflight", "Giang", "ok")
    with pytest.raises(ValueError, match="Unsafe run ID"):
        io.validate_controls("C5_A", "phobert", "preflight", "Giang", "../other")
    with pytest.raises(ValueError, match="FULL_TRAINING_OWNER_GO_PENDING"):
        training.dispatch(tmp_path, "C5_A", "phobert", "full", "Giang", "full-01", {}, {})
    assert not list(tmp_path.iterdir())


def test_checkpoint_backup_restore_rejects_partial_and_wrong_identity(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "drive"
    checkpoint = local / "checkpoint-2"
    checkpoint.mkdir(parents=True)
    for filename in ("model.safetensors", "config.json", "optimizer.pt", "scheduler.pt", "rng_state.pth", "scaler.pt", "training_args.bin"):
        (checkpoint / filename).write_bytes(filename.encode())
    io.write_json(checkpoint / "trainer_state.json", {"global_step": 2, "best_model_checkpoint": str(checkpoint)})
    identity = {"run_id": "smoke-test", "code_sha256": "a" * 64}
    copied = io.backup_checkpoint(checkpoint, remote, identity, 2)
    assert io.verify_checkpoint(copied, identity)["step"] == 2
    (remote / "checkpoint-3__partial").mkdir()
    renamed = tmp_path / "interrupted"
    local.rename(renamed)
    result, marker, rejected = io.restore_latest(remote, local, identity)
    assert result == checkpoint and io.tree_files(result) == marker["files"]
    assert rejected == [{"path": "checkpoint-3__partial", "reason": "incomplete"}]
    with pytest.raises(ValueError, match="identity mismatch"):
        io.restore_latest(remote, local, {**identity, "code_sha256": "b" * 64})
    (copied / "optimizer.pt").write_bytes(b"damaged")
    valid, rejected = io.completed_checkpoints(remote, identity)
    assert not valid and len(rejected) == 2


def test_pair_report_requires_six_actual_receipts(tmp_path):
    with pytest.raises(ValueError, match="Missing required smoke receipts"):
        pairs.compare(tmp_path, {}, {}, {})


def test_pair_aggregation_rejects_environment_drift_in_mocked_receipts(tmp_path, monkeypatch):
    items = {}
    for model in io.MODELS:
        for strategy in io.STRATEGY_OWNER:
            folder = tmp_path / f"{strategy}-{model}"
            folder.mkdir()
            receipt = folder / "SMOKE_RECEIPT.json"
            receipt.write_bytes(b"synthetic aggregation fixture")
            identity = dict.fromkeys(("contract_sha256", "model_profile_sha256", "training_config_sha256", "notebook_sha256", "code_sha256",
                                      "environment_lock_sha256", "runtime_sha256", "pretrained_revision", "seed", "data_seed", "original_dev_sha256"), "same")
            items[receipt] = ((strategy, model), {"identity": identity, "initialization_sha256": "same", "observed_microbatch_groups": [[1]]})
    monkeypatch.setattr(pairs, "verify_receipt", lambda p, *args: items[p])
    assert pairs.compare(tmp_path, {}, {}, {})["receipt_count"] == 6
    items[tmp_path / "C5_B-phobert/SMOKE_RECEIPT.json"][1]["identity"]["runtime_sha256"] = "different"
    with pytest.raises(ValueError, match="parity mismatch for phobert"):
        pairs.compare(tmp_path, {}, {}, {})


def test_runtime_proposal_is_a_proposal_and_matches_c1_evidence():
    lock = io.read_json(build.ROOT / "configs/models" / io.LOCK)
    contract = yaml.safe_load((build.CONTRACT_DIR / io.CONTRACT).read_bytes())
    assert lock["status"] == "HISTORICAL_C1_STACK_PROPOSED_SMOKE_NOT_VERIFIED"
    assert all(lock["package_versions"][p] == v for p, v in contract["runtime"]["compatibility_candidate_versions"].items())
    assert training.runtime_report(lock).keys() >= {"python", "packages", "differences"}
