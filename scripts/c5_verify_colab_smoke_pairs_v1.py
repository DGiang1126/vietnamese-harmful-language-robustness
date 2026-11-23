"""Verify six collected SMOKE_ONLY run receipts against the shipped V1 pins."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_build_shared_colab_v1 as build
from src.models import c5_colab_training as training, c5_colab_training_io as io


def verify_receipt(file, contract, distribution, lock, *, validate_controls=io.validate_controls):
    receipt = io.read_json(file)
    identity, runtime = receipt["identity"], receipt["runtime"]
    strategy, model = identity["strategy"], identity["model"]
    validate_controls(strategy, model, "smoke", identity["owner"], identity["run_id"])
    io.require(receipt["schema"] == "c5-colab-smoke-receipt-v1" and receipt["status"] == "SMOKE_ONLY" and identity["mode"] == "smoke"
               and not (file.parent / "TRAINING_COMPLETE.json").exists() and file.parent.name == "run_" + identity["run_id"],
               "Expected an isolated smoke run with no full completion marker")
    io.require(re.fullmatch(r"[0-9a-f]{64}", receipt["initialization_sha256"]), "Missing seeded initialization fingerprint")
    args, profile, profile_sha = io.training_profile(contract, model)
    expected = dict(contract_sha256=io.CONTRACT_SHA, model_profile_sha256=profile_sha, training_config_sha256=io.digest(args),
                    pretrained_revision=profile["pretrained_revision"], seed=42, data_seed=42, dataset_sha256=io.TRAIN_PINS[strategy][0],
                    original_dev_sha256=io.DEV_SHA, train_rows=30060, dev_rows=2672, runtime_sha256=io.digest(runtime),
                    **{key: distribution[key] for key in ("notebook_sha256", "code_sha256", "environment_lock_sha256")})
    io.require(all(identity[k] == v for k, v in expected.items()), "Smoke authority, strategy, code or environment pin mismatch")
    required_runtime = {**{key: lock[key] for key in ("python", "cuda", "cudnn", "gpu", "precision")}, "packages": lock["package_versions"],
                        "gpu_count": 1, "differences": {}, "tf32": False, "deterministic_algorithms": False,
                        "cudnn_deterministic": True, "cudnn_benchmark": False}
    io.require(all(runtime[k] == v for k, v in required_runtime.items()) and runtime["driver"], "Runtime does not satisfy the L4 FP16 lock")
    groups = [[8] * args["gradient_accumulation_steps"], [1]] * 2
    io.require(receipt["checks"] == dict.fromkeys(training.SMOKE_CHECKS, True) and receipt["train_samples"] == args["gradient_accumulation_steps"] * 8 + 1
               and receipt["dev_samples"] == 24 and receipt["optimizer_steps_per_arm"] == 4 and receipt["gpu_updates_total"] == 8
               and receipt["restored_step"] == 2 and receipt["checkpoint_steps"] == [2, 4] and receipt["observed_microbatch_groups"] == groups
               and receipt["pretrained_assets"] == profile["pretrained_assets"] and receipt["tokenizer"] == profile["tokenizer"], "Incomplete bounded smoke evidence")
    trace = io.read_json(io.check(file.parent / "qa/smoke_trace.json", receipt["trace_sha256"]))
    ref, prefix, resumed = trace["reference"], trace["interrupted"], trace["resumed"]
    io.require(ref["trace"]["groups"] == groups == prefix["groups"] + resumed["trace"]["groups"]
               and ref["trace"]["updates"] == prefix["updates"] + resumed["trace"]["updates"]
               and [u["step"] for u in ref["trace"]["updates"]] == [1, 2, 3, 4]
               and [u["scheduler_step"] for u in ref["trace"]["updates"]] == [1, 2, 3, 4]
               and set(resumed["trace"]["restore_hooks"]) == {"optimizer_scheduler", "scaler", "rng"}
               and trace["restored_step"] == 2 and {"path": "checkpoint-3__incomplete", "reason": "incomplete"} in trace["rejected_checkpoints"]
               and all(ref[k] == resumed[k] for k in ("best_step", "diagnostic_macro_f1", "final_weight_sha256", "best_loaded_fingerprint")),
               "Smoke trace does not prove bounded replay parity")
    io.require(set(receipt["checkpoint_receipt_sha256"]) == {"2", "4"}, "Missing checkpoint readback receipts")
    for step in (2, 4):
        path = io.check(file.parent / f"qa/checkpoint_{step}_receipt.json", receipt["checkpoint_receipt_sha256"][str(step)])
        marker = io.read_json(path)
        io.require(marker["schema"] == "c5-colab-checkpoint-v1" and marker["step"] == step and marker["identity"] == identity
                   and {"optimizer.pt", "scheduler.pt", "scaler.pt", "rng_state.pth", "model.safetensors", "trainer_state.json"} <= set(marker["files"])
                   and sha256(io.checksum_text(marker["files"])).hexdigest() == marker["inventory_sha256"],
                   "Checkpoint readback receipt has missing states or the wrong run identity")
        if step == 2:
            io.require(marker["inventory_sha256"] == trace["restored_inventory_sha256"], "Restored inventory digest mismatch")
        else:
            io.require(marker["files"]["model.safetensors"]["sha256"] == resumed["final_weight_sha256"], "Final checkpoint differs from smoke trace")
    return (strategy, model), receipt


def compare(root, contract, distribution, lock, *, receipt_verifier=None):
    receipt_verifier = receipt_verifier or verify_receipt
    receipts = {}
    for path in sorted(root.rglob("SMOKE_RECEIPT.json")):
        key, value = receipt_verifier(path, contract, distribution, lock)
        io.require(key not in receipts, f"Multiple receipts for {key}")
        receipts[key] = path, value
    missing = {(s, m) for s in io.STRATEGY_OWNER for m in io.MODELS} - receipts.keys()
    io.require(not missing, f"Missing required smoke receipts: {sorted(missing)}")
    pairs = {}
    for model in io.MODELS:
        (a_path, a), (b_path, b) = (receipts[s, model] for s in io.STRATEGY_OWNER)
        fields = ("contract_sha256", "model_profile_sha256", "training_config_sha256", "notebook_sha256", "code_sha256",
                  "environment_lock_sha256", "runtime_sha256", "pretrained_revision", "seed", "data_seed", "original_dev_sha256")
        io.require(all(a["identity"][field] == b["identity"][field] for field in fields)
                   and a["initialization_sha256"] == b["initialization_sha256"] and a["observed_microbatch_groups"] == b["observed_microbatch_groups"],
                   f"Paired runtime, training, initialization or accumulation parity mismatch for {model}")
        pairs[model] = {"status": "PASS", "C5_A_receipt_sha256": io.sha(a_path), "C5_B_receipt_sha256": io.sha(b_path),
                        "model_profile_sha256": a["identity"]["model_profile_sha256"], "runtime_sha256": a["identity"]["runtime_sha256"]}
    return {"status": "C5_COLAB_L4_FP16_SMOKE_QA_PASS", "next_gate": "C5_FULL_TRAINING_OWNER_GO_PENDING", "receipt_count": 6, "pairs": pairs,
            "scope": "Collected SMOKE_ONLY receipts and readback evidence, no official metrics or full training"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_root", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        io.require(args.evidence_root.is_dir(), "Evidence directory is missing")
        distribution = io.read_json(build.OUTPUT / build.DISTRIBUTION)
        io.require(distribution["schema"] == "c5-shared-colab-v1-distribution" and set(distribution["code_files"]) == set(build.MODULES),
                   "Wrong distribution manifest schema or code set")
        io.check(build.NOTEBOOK, distribution["notebook_sha256"])
        for name, wanted in distribution["code_files"].items():
            io.check(ROOT / name, wanted)
        io.require(io.digest(distribution["code_files"]) == distribution["code_sha256"], "Distribution code identity mismatch")
        lock = io.read_json(io.check(ROOT / "configs/models" / io.LOCK, distribution["environment_lock_sha256"]))
        contract = yaml.safe_load(io.check(build.CONTRACT_DIR / io.CONTRACT, io.CONTRACT_SHA).read_bytes())
        report = compare(args.evidence_root, contract, distribution, lock)
        io.write_json(args.out, report)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"C5_COLAB_L4_SMOKE_QA_BLOCKED: {exc}") from exc
    print(report["status"], report["next_gate"])


if __name__ == "__main__":
    main()
