"""Read-only RC2 inspection and inference-only PhoBERT finalization on Colab."""
import argparse
import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from src.models import c5_colab_training_io as io, c5_colab_v3_recovery as recovery
from src.models import c5_full_result_hotfix as result, c5_full_training_manual_go_rc2 as old_go

RUN_ID = "v3-giang-c5a-full-01"
SCOPE = {"run_id": RUN_ID, "owner": "Giang", "strategy": "C5_A", "mode": "full"}
PATH = f"C5_A/phobert/run_{RUN_ID}"
PARENT_DIST = "72968a8fc79e3dd01fe6717ed4ce02432c7294d51bba9e09e4c2d703a4dcfbd6"
WEIGHT_SHA = "27b88234c942b4c7d2c71004a3a9331da2c6a4bf65a6340b25270471970b2b2c"
STEPS = tuple(range(940, 7521, 940))
BEST = 3760
FAILED = f"{old_go.SEQUENCES}/C5_A/full/{RUN_ID}/attempt-770a10bef9ef4e4cba6fbb3691f1ddf7"
OLD_PINS = {
    "summary_00.json": "d8f96f5f0923ff282301c4f742b89a4df4db4ff1914594c3b395e978688ad5ca",
    "diagnostics/phobert/worker_diagnostics.json": "b96668a9d7584222f03ee8bdfeb788166609eba8623d0ec9f1665f6992f6ab62",
}
MARKER_PINS = {
    940: "313eec63c45ab0207d45c7dfadd8aae1078dbb5ae34bace921aa4c9c831f3c84",
    1880: "beae09003f8dbc87c39fb7eeddddbbbef1d14517c798ad2cc6b9569b0476740f",
    2820: "c8b23f5ae23d0e1d146517555fba68bb1063202446f3e8ed5cfaf5db822582c4",
    3760: "52b387a7a906b544064cf3c9679ed6d38c4557f7d1201e3375724d2d51c6bec3",
    4700: "64cffe63ba2a0630ffc8fd9f51707d22ca2eb78c8b035974bb502366de871d09",
    5640: "39e2cf0fb3a109e4994d67f5395e77fd8f188e9ca0184f9cdc2c1d5a9654d226",
    6580: "5b70c32a43603009e3bf499e6265ca8475545ea6215beb70a83350c79ee71358",
    7520: "212e6f9d9ae0cd7071df082b6f9d743f1140e31f10fe839d7628b2d933ac9663",
}
FULL_REHASH = (BEST, STEPS[-1])
REQUIRED_RESULT = {"best_model/model.safetensors", "best_model/config.json", "best_model/training_args.bin",
                   "training_logs/history.json", "training_logs/non_finite.json", "dev_evaluation/predictions.json",
                   "dev_evaluation/metrics.json", "dev_evaluation/classification_report.json", "dev_evaluation/confusion_matrix.json",
                   "provenance/assets.json", "training_config.json", "dataset_manifest.json", "runtime_environment.json",
                   "checkpoint_selection.json", "qa/resume_and_readback.json", "run_manifest.json"}
RESCUE_QA = "qa/rc2_rescue.json"
RAW_STATE = "provenance/rc2_trainer_state.json.raw"


def applies(request, model):
    return model == "phobert" and all(request.get(key) == value for key, value in SCOPE.items())


def old_failure(legacy, manifest):
    failure = io.safe_relative(legacy, FAILED)
    observed = {name: io.read_json(io.check(io.safe_relative(failure, name), sha)) for name, sha in OLD_PINS.items()}
    summary, diagnostics = observed.values()
    request, models = summary["request"], summary["models"]
    io.require(applies(request, "phobert") and request["manifest_sha256"] == PARENT_DIST and summary["status"] == "STOPPED_ON_ERROR"
               and [models[m]["status"] for m in io.MODELS] == ["FAILED", "NOT_RUN", "NOT_RUN"] and diagnostics["exit_code"] == 1,
               "Original STOPPED_ON_ERROR sequence differs")
    logs = {kind: io.check(failure / "diagnostics/phobert" / f"{kind}.tail.log", diagnostics["logs"][kind]["sha256"],
                          diagnostics["logs"][kind]["retained_bytes"]).read_text(encoding="utf-8") for kind in ("stdout", "stderr")}
    io.require('"training_logs/history.json"' in logs["stderr"] and "Out of range float values are not JSON compliant: inf" in logs["stderr"],
               "Original traceback does not match the serialization failure")
    terminal = [ast.literal_eval(line) for line in logs["stdout"].splitlines() if line.startswith("{'train_runtime':")]
    io.require(len(terminal) == 1 and terminal[0]["epoch"] == 8 and terminal[0]["train_runtime"] == 2007.0458,
               "Original training completion stats differ")
    grant = io.read_json(io.check(io.safe_relative(legacy, request["manual_go_audit"]), request["manual_go_audit_sha256"]))
    expected = {**old_go.scope(request, manifest), "decision": "GO", "confirmation": old_go.confirm(request),
                **old_go.preflight_evidence(legacy, request, manifest, grant["preflight_receipt"])}
    io.require(all(grant.get(key) == value for key, value in expected.items()), "Original RC2 Manual GO and preflight lineage differ")
    provenance = {"failed_attempt": FAILED, "failure_sha256": OLD_PINS, "stdout_sha256": diagnostics["logs"]["stdout"]["sha256"],
                  "stderr_sha256": diagnostics["logs"]["stderr"]["sha256"], "original_go_sha256": request["manual_go_audit_sha256"],
                  "terminal_training_stdout": terminal[0]}
    return grant["runtime_sha256"], terminal[0], provenance


def old_identity(legacy, staging):
    manifest = io.read_json(io.check(legacy / "configs" / old_go.DIST, PARENT_DIST))
    for key in ("contract_sha256", "code_sha256", "notebook_sha256", "environment_lock_sha256"):
        io.require(isinstance(manifest[key], str), "RC2 manifest is malformed")
    io.check(legacy / "notebooks/source/C5_FULL_TRAINING_RC2.ipynb", manifest["notebook_sha256"])
    runtime_sha, terminal, provenance = old_failure(legacy, manifest)
    contract, train, dev, sources = io.preflight(legacy, staging, "C5_A")
    args, profile, profile_sha = io.training_profile(contract, "phobert")
    training = profile["training"]
    identity = {**SCOPE, "model": "phobert", "contract_sha256": io.CONTRACT_SHA, "model_profile_sha256": profile_sha,
                "training_config_sha256": io.digest(args), "pretrained_revision": profile["pretrained_revision"],
                "seed": args["seed"], "data_seed": args["data_seed"], "runtime_sha256": runtime_sha,
                "planned_steps": training["optimizer_steps_planned"], "steps_per_epoch": training["optimizer_steps_per_epoch_planned"],
                **sources, **{key: manifest[key] for key in ("notebook_sha256", "code_sha256", "environment_lock_sha256")}}
    return identity, args, profile, train, dev, terminal, provenance, manifest


def checked_epochs(legacy, identity, epoch_count):
    path = io.safe_relative(legacy, f"runs_full_rc2/{PATH}/checkpoints")
    candidates = {}
    for folder in sorted(path.glob("checkpoint-*")):
        marker_path = folder / io.MARKER
        if not marker_path.is_file():
            continue
        marker = io.read_json(marker_path)
        step, files = marker["step"], marker["files"]
        io.require(marker["identity"] == identity and marker["schema"] == "c5-colab-checkpoint-v1" and step in STEPS
                   and folder.name.split("__")[0] == f"checkpoint-{step}" and step not in candidates,
                   f"Unexpected or ambiguous RC2 checkpoint: {folder.name}")
        inventory = io.check(folder / io.SUMS, marker["inventory_sha256"])
        io.require(inventory.read_bytes() == io.checksum_text(files), f"Epoch {step} checksum inventory differs")
        for name, spec in files.items():
            item = io.safe_relative(folder, name)
            io.require(item.is_file() and item.stat().st_size == spec["bytes"], f"Epoch {step} file size differs: {name}")
        raw_state = io.check(folder / "trainer_state.json", files["trainer_state.json"]["sha256"])
        state = recovery.checkpoint_state(folder, step, files, identity)
        io.check(marker_path, MARKER_PINS[step])
        if step in FULL_REHASH:
            io.verify_checkpoint(folder, identity)
        candidates[step] = {"folder": folder, "marker": marker, "state": state, "raw_state": raw_state, "receipt_sha256": io.sha(marker_path)}
    io.require(tuple(sorted(candidates)) == STEPS, "All eight original committed epochs are required. Rescue never restarts training")
    state = candidates[STEPS[-1]]["state"]
    epochs, best = result.epoch_selection(state["log_history"], state["global_step"], state["best_model_checkpoint"], state["best_metric"], identity, epoch_count)
    expected_work = Path(f"/content/c5_full_rc2/{PATH}/trainer/checkpoint-{BEST}")
    io.require(best["step"] == BEST == state["best_global_step"] and state["best_model_checkpoint"] == expected_work.as_posix()
               and best["eval_macro_f1"] == 0.7008779681412062, "RC2 PhoBERT best checkpoint or recorded score differs")
    for row in epochs:
        epoch_state = candidates[row["step"]]["state"]
        observed = [r for r in epoch_state["log_history"] if r.get("step") == row["step"] and "eval_macro_f1" in r]
        io.require(observed == [row], f"Epoch {row['step']} does not match the final TrainerState evaluation history")
    return candidates, best


def audit(legacy, stage):
    identity, args, profile, train, dev, terminal, evidence, manifest = old_identity(legacy, stage)
    candidates, best = checked_epochs(legacy, identity, args["num_train_epochs"])
    best_checkpoint, latest = candidates[BEST], candidates[STEPS[-1]]
    snapshot = io.safe_relative(legacy, f"rescue_snapshots/{PATH}/result/best_model")
    names = {"model.safetensors", "config.json", "training_args.bin", *profile["tokenizer"]["asset_sha256"]}
    best_files = {key: best_checkpoint["marker"]["files"][key] for key in names}
    weight = best_files["model.safetensors"]
    io.require(weight["sha256"] == WEIGHT_SHA, "Committed best checkpoint weight differs")
    io.check(snapshot / "model.safetensors", WEIGHT_SHA, weight["bytes"])
    history = [*latest["state"]["log_history"], {**terminal, "step": STEPS[-1]}]
    changes = result.json_history(history)[1]
    io.require(changes == [{"json_pointer": "/182/grad_norm", "original_value": "+Infinity"}]
               and history[182]["step"] == 3600, "Original non-finite log evidence differs")
    evidence.update({"source_distribution_sha256": PARENT_DIST, "checkpoint_receipts": {str(step): row["receipt_sha256"] for step, row in candidates.items()},
                     "fully_rehashed_checkpoints": list(FULL_REHASH), "best_weight_sha256": WEIGHT_SHA, "best_step": BEST,
                     "original_dev_macro_f1": best["eval_macro_f1"], "non_finite_values": changes,
                     "raw_trainer_state_sha256": io.sha(latest["raw_state"]), "training_updates_in_rescue": 0})
    return {"identity": identity, "args": args, "profile": profile, "train": train, "dev": dev, "manifest": manifest,
            "best_model_source": best_checkpoint["folder"], "best_model_files": best_files, "latest": latest,
            "history": history, "evidence": evidence}


def destination(root):
    return io.safe_relative(root, f"rescued_rc2_publications/{PATH}")


def target_pins(manifest, manifest_sha):
    return {"target_distribution_sha256": manifest_sha, **{f"target_{name}": manifest[name] for name in ("code_sha256", "notebook_sha256")}}


def publication(root, legacy, manifest, manifest_sha, *, prepared=None, fence=None):
    if prepared is None:
        with TemporaryDirectory(prefix="c5-bridge-") as temporary:
            identity, _, profile, _, _, _, _, _ = old_identity(legacy, Path(temporary))
    else:
        identity, profile = prepared["identity"], prepared["profile"]
    target = destination(root)
    checked = recovery.verified_result(target, identity, fence=fence)
    if checked is None:
        return None
    folder = io.safe_relative(target, checked["publication"])
    inventory = io.read_json(folder / recovery.COMPLETE)["files"]
    required = REQUIRED_RESULT | {RESCUE_QA, RAW_STATE, *(f"best_model/{name}" for name in profile["tokenizer"]["asset_sha256"])}
    io.require(required <= set(inventory) and inventory["best_model/model.safetensors"]["sha256"] == WEIGHT_SHA,
               "Rescued result inventory or best weight differs")
    evidence = io.read_json(folder / RESCUE_QA)
    pins = {**target_pins(manifest, manifest_sha), "source_distribution_sha256": PARENT_DIST, "original_dev_recheck": "PASS",
            "training_updates_in_rescue": 0, "best_weight_sha256": WEIGHT_SHA, "best_step": BEST}
    io.require(all(evidence.get(key) == value for key, value in pins.items()), "Rescue publication is not bound to this continuation")
    return {**checked, "publication": folder.relative_to(root).as_posix(), "identity": identity, "rescue_evidence": evidence}


def continue_phobert(root, request, manifest, approval):
    checked = publication(root, root.parent / old_go.DRIVE_ROOT, manifest, request["manifest_sha256"])
    io.require(checked is not None, "PhoBERT is protected. Run rescue_audit and rescue_finalize before continuing. No retraining attempted")
    return {**checked, "status": "ALREADY_VERIFIED", "owner_go_audit": approval, "lineage": "RESCUED_RC2_PHO_BERT"}


def finalize(root, legacy, runner, manifest, manifest_sha, prepared, work):
    from transformers import TrainerState

    identity, args, profile = (prepared[key] for key in ("identity", "args", "profile"))
    runtime = runner.trainer_v2.runtime_report(old_go.runtime_lock(legacy, prepared["manifest"]), require_gpu=True)
    io.require(io.digest(runtime) == identity["runtime_sha256"], "L4 runtime fingerprint differs from original PhoBERT training")
    target = destination(root)
    with recovery.writer(target) as fence:
        prior = publication(root, legacy, manifest, manifest_sha, prepared=prepared, fence=fence)
        if prior is not None:
            return prior
        dev = prepared["dev"]
        weights, tok = runner.trainer_v2.acquire_assets(profile, dev, work)
        checkpoint_dir = work / "trainer"
        best_path = checkpoint_dir / f"checkpoint-{BEST}"
        best_path.mkdir(parents=True)
        for name in ("model.safetensors", "config.json"):
            spec = prepared["best_model_files"][name]
            io.stage_file(prepared["best_model_source"] / name, best_path / name, spec["sha256"], spec["bytes"])
        trainer, init, _ = runner.trainer_v2.make_trainer(args, weights, tok, prepared["train"], dev, checkpoint_dir)
        trainer.state = TrainerState.load_from_json(str(io.check(prepared["latest"]["raw_state"], prepared["evidence"]["raw_trainer_state_sha256"])))
        trainer.state.best_model_checkpoint = str(best_path)
        trainer.state.log_history = prepared["history"]
        trainer._load_from_checkpoint(best_path, model=trainer.model)
        extra = {"best_model_source": prepared["best_model_source"], "best_model_files": prepared["best_model_files"],
                 "raw_state": prepared["latest"]["raw_state"], "evidence": {**prepared["evidence"], **target_pins(manifest, manifest_sha)}}
        runner.finalize_full(args, profile, dev, target, work, identity, runtime, fence, trainer, init, tok, checkpoint_dir,
                             STEPS[-1], [], rescue_evidence=extra)
        checked = publication(root, legacy, manifest, manifest_sha, prepared=prepared)
        io.require(checked is not None, "Rescue publication commit missing")
        return checked


def main():
    from src.models import c5_colab_training_v3 as runner

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("code", type=Path)
    parser.add_argument("manifest_sha256")
    parser.add_argument("--finalize", action="store_true", help="Run Original DEV recheck and publish. Never trains")
    args = parser.parse_args()
    legacy = args.root.parent / old_go.DRIVE_ROOT
    try:
        manifest = runner.verify_distribution(args.root, args.code, {"manifest_sha256": args.manifest_sha256})
        with TemporaryDirectory(prefix="c5-phobert-rescue-") as temporary:
            work = Path(temporary)
            prepared = audit(legacy, work / "inputs")
            output = (finalize(args.root, legacy, runner, manifest, args.manifest_sha256, prepared, work)
                      if args.finalize else {"status": "RESCUE_AUDIT_PASS_PENDING_DEV_RECHECK", **prepared["evidence"]})
        print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False), flush=True)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        raise SystemExit(f"PHOBERT_RESCUE_BLOCKED: {exc}") from exc


if __name__ == "__main__":
    main()
