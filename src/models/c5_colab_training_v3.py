"""C5 V3 sequence controller and one-model worker. ML code is the sealed V2 Trainer."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from src.models import c5_colab_training as trainer_v2, c5_colab_training_io as io
from src.models import c5_colab_smoke_owner_policy_v2 as owner_policy, c5_colab_v3_recovery as recovery

MODELS = list(io.MODELS)
DIST = "c5_final_colab_training_v3_distribution.json"
NOTEBOOK = "C5_FINAL_FINETUNING_L4_V3.ipynb"
CODE = "notebooks/code_v3"
FULL_GO_PUBLIC_KEY = None


def validate(request):
    mode, owner, strategy = (request[k] for k in ("mode", "owner", "strategy"))
    io.require(request["models"] == MODELS, "MODELS must be PhoBERT, ViSoBERT, XLM-R in accepted sequence")
    io.require(owner_policy.owner_allowed(io.STRATEGY_OWNER, strategy, mode, owner), "Owner and strategy do not match")
    # The inherited checks enforce model/mode/run ID syntax. Provenance always uses the real executor.
    io.validate_controls(strategy, MODELS[0], mode, io.STRATEGY_OWNER[strategy], request["run_id"])
    io.require(request["run_id"].startswith("smoke-v3-") if mode == "smoke" else request["run_id"].startswith("v3-"),
               "V3 run IDs start with smoke-v3- for smoke, v3- otherwise")


def authorize(root, request, manifest, runtime_sha=None):
    if request["mode"] != "full":
        return
    io.require(FULL_GO_PUBLIC_KEY is not None, "FULL_TRAINING_OWNER_GO_PENDING: V3 has no trusted Owner GO public key")
    record = io.read_json(io.safe_relative(root, "configs/FULL_TRAINING_OWNER_GO_V3.json"))
    payload = record["signed"]
    expected = {"schema": "c5-colab-v3-full-go", "decision": "GO", "contract_sha256": io.CONTRACT_SHA,
                **{k: request[k] for k in ("owner", "strategy", "run_id", "models")},
                **{k: manifest[k] for k in ("notebook_sha256", "code_sha256", "environment_lock_sha256")},
                "dataset_sha256": io.TRAIN_PINS[request["strategy"]][0], "original_dev_sha256": io.DEV_SHA}
    io.require(all(payload[k] == value for k, value in expected.items()), "Full GO does not authorize this exact run and artifact set")
    if runtime_sha is not None:
        io.require(payload["runtime_sha256"] == runtime_sha, "Full GO runtime fingerprint differs")
    with TemporaryDirectory(prefix="c5-go-") as folder:
        base = Path(folder)
        key, sig, message = (base / name for name in ("key.pem", "signature.bin", "message.json"))
        key.write_text(FULL_GO_PUBLIC_KEY, encoding="ascii")
        sig.write_bytes(base64.b64decode(record["signature"], validate=True))
        message.write_bytes(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))
        result = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(key), "-rawin", "-in", str(message), "-sigfile", str(sig)],
                                capture_output=True)
        io.require(result.returncode == 0, "Full GO signature verification failed")


def verify_distribution(root, code, request):
    path = io.check(io.safe_relative(root, f"configs/{DIST}"), request["manifest_sha256"])
    manifest = io.read_json(path)
    io.require(manifest["schema"] == "c5-final-colab-training-v3-distribution" and manifest["contract_sha256"] == io.CONTRACT_SHA,
               "Distribution schema or accepted contract mismatch")
    io.require(io.digest(manifest["code_files"]) == manifest["code_sha256"], "Code-set fingerprint differs")
    for relative, spec in manifest["files"].items():
        io.check(io.safe_relative(root, relative), spec["sha256"], spec["bytes"])
    for relative, expected in manifest["code_files"].items():
        io.check(io.safe_relative(code, relative), expected)
    io.check(io.safe_relative(root, f"notebooks/source/{NOTEBOOK}"), manifest["notebook_sha256"])
    return manifest


def local_workspace(base, strategy, model, run_id):
    work = base / strategy / model / f"run_{run_id}"
    if work.exists():
        previous = work.with_name(f"{work.name}__abandoned_{uuid4().hex}")
        work.rename(previous)
        print(f"Preserved interrupted local checkout at {previous}", flush=True)
    work.mkdir(parents=True, exist_ok=False)
    return work


def fit_full(root, request, manifest, args, profile, train, dev, run, work, identity, runtime, fence):
    """Train under the accepted C1 profile, or finalize an already completed epoch budget."""
    authorize(root, request, manifest, identity["runtime_sha256"])
    import numpy as np
    from transformers import TrainerCallback, TrainerState

    weights, tok = trainer_v2.acquire_assets(profile, dev, work)
    checkpoint_dir = work / "trainer"
    drive = run / "checkpoints"
    drive.mkdir(exist_ok=True)
    restored, resumed_step, rejected = recovery.restore_epoch(drive, checkpoint_dir, identity)
    print(f"Resume checkpoint step {resumed_step}. Rejected checkpoints {rejected}", flush=True)
    trainer, init, _ = trainer_v2.make_trainer(args, weights, tok, train, dev, checkpoint_dir)

    class SaveEpoch(TrainerCallback):
        def on_save(self, args, state, control, **kwargs):
            recovery.backup_epoch(checkpoint_dir / f"checkpoint-{state.global_step}", drive, identity, state.global_step, fence)

    trainer.add_callback(SaveEpoch())
    if resumed_step == identity["planned_steps"]:
        trainer.state = TrainerState.load_from_json(str(restored / "trainer_state.json"))
        trainer._load_from_checkpoint(trainer.state.best_model_checkpoint, model=trainer.model)
    else:
        fence()
        trainer.train(resume_from_checkpoint=str(restored) if restored else None)
    state = trainer.state
    epochs = [entry for entry in state.log_history if "eval_macro_f1" in entry]
    io.require(state.global_step == identity["planned_steps"] and len(epochs) == args["num_train_epochs"]
               and [e["step"] for e in epochs] == list(range(identity["steps_per_epoch"], identity["planned_steps"] + 1, identity["steps_per_epoch"])),
               "Full epoch or optimizer step budget differs from the accepted contract")
    best = max(epochs, key=lambda item: item["eval_macro_f1"])
    best_path = checkpoint_dir / f"checkpoint-{best['step']}"
    io.require(Path(state.best_model_checkpoint) == best_path, "Original DEV first-best epoch selection mismatch")
    pred = trainer.predict(trainer.eval_dataset, metric_key_prefix="original_dev")
    io.require(pred.predictions.shape == (2672, 3) and pred.label_ids.tolist() == [row[1] for row in dev], "Original DEV predictions differ in shape or order")
    labels = np.argmax(pred.predictions, axis=-1)
    metrics, classification, confusion = trainer_v2.classify(pred.label_ids, labels)
    io.require(math.isclose(metrics["macro_f1"], best["eval_macro_f1"], rel_tol=0, abs_tol=1e-12), "Selected checkpoint failed Original DEV recheck")
    final = work / "result"
    for folder in ("best_model", "training_logs", "dev_evaluation", "provenance", "qa"):
        (final / folder).mkdir(parents=True, exist_ok=False)
    trainer.save_model(final / "best_model")
    tok.save_pretrained(final / "best_model")
    io.write_json(final / "training_logs/history.json", state.log_history)
    io.write_json(final / "dev_evaluation/predictions.json", {"gold": pred.label_ids.tolist(), "predicted": labels.tolist()})
    io.write_json(final / "dev_evaluation/metrics.json", metrics)
    io.write_json(final / "dev_evaluation/classification_report.json", classification)
    io.write_json(final / "dev_evaluation/confusion_matrix.json", confusion)
    io.write_json(final / "provenance/assets.json", {"initialization_sha256": init, "profile": profile, "identity": identity})
    io.write_json(final / "training_config.json", {"identity": identity, "training_arguments": args})
    io.write_json(final / "dataset_manifest.json", {k: identity[k] for k in ("dataset_sha256", "original_dev_sha256", "train_rows", "dev_rows")})
    io.write_json(final / "runtime_environment.json", runtime)
    io.write_json(final / "checkpoint_selection.json", {"epochs": epochs, "selected": best, "selected_weight_sha256": io.sha(best_path / "model.safetensors")})
    io.write_json(final / "qa/resume_and_readback.json", {"resumed_step": resumed_step, "rejected": rejected, "original_dev_recheck": "PASS"})
    io.write_json(final / "run_manifest.json", {"schema": "c5-colab-v3-training-result", "identity": identity, "status": "FULL"})
    trainer_v2.release_gpu(trainer)
    return recovery.commit_result(run, final, identity, fence)


def bounded_smoke(args, profile, train, dev, run, identity, runtime, fence):
    # The existing V2 bounded protocol stays within eight GPU updates. Interrupted
    # attempts are retained separately and never promoted without all checks.
    attempt = run / "smoke_attempts" / f"attempt-{uuid4().hex}"
    attempt.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir="/content", prefix="c5-v3-smoke-") as work:
        work = Path(work)
        trainer_v2.run_smoke(args, profile, train, dev, attempt, work, identity, runtime)
        # Restore the real bounded epoch bytes through the V3 path as well. The
        # sealed V2 smoke already exercises optimizer/scaler/RNG replay on GPU.
        (work / "trial").rename(work / "verified_smoke_trial")
        selected, step, rejected = recovery.restore_epoch(attempt / "checkpoints", work / "trial", identity)
        io.require(selected is not None and step == 4 and any("incomplete" in r["path"] for r in rejected),
                   "V3 recovery did not restore the final bounded epoch and reject the partial one")
        result = work / "result"
        result.mkdir()
        shutil.copyfile(attempt / "SMOKE_RECEIPT.json", result / "SMOKE_RECEIPT.json")
        shutil.copytree(attempt / "qa", result / "qa")
        io.write_json(result / "qa/v3_epoch_recovery.json", {"restored_step": step, "rejected": rejected,
                      "trainer_state_sha256": io.sha(selected / "trainer_state.json"), "optimizer_updates_added": 0})
        return recovery.commit_result(run, result, identity, fence, smoke=True)


def model_worker(root, code, request, model):
    validate(request)
    io.require(model in MODELS, "Unknown V3 worker model")
    if request["mode"] == "full" and FULL_GO_PUBLIC_KEY is None:
        authorize(root, request, {})
    manifest = verify_distribution(root, code, request)
    authorize(root, request, manifest)
    strategy, run_id, mode = (request[k] for k in ("strategy", "run_id", "mode"))
    lock = io.read_json(io.check(io.safe_relative(root, f"configs/{io.LOCK}"), manifest["environment_lock_sha256"]))
    runtime = trainer_v2.runtime_report(lock, require_gpu=mode in ("smoke", "full"))
    runtime_sha = io.digest(runtime)
    authorize(root, request, manifest, runtime_sha)
    with TemporaryDirectory(prefix="c5-v3-inputs-") as local:
        contract, train, dev, sources = io.preflight(root, Path(local), strategy)
        args, profile, profile_sha = io.training_profile(contract, model)
    if mode == "preflight":
        return {"status": "PREFLIGHT_CPU_ONLY_PASS", "model": model, "strategy": strategy, "owner": request["owner"],
                "model_profile_sha256": profile_sha, "runtime": runtime, **sources}
    identity = {"run_id": run_id, "strategy": strategy, "mode": mode, "owner": request["owner"], "model": model,
                "contract_sha256": io.CONTRACT_SHA, "model_profile_sha256": profile_sha, "training_config_sha256": io.digest(args),
                "pretrained_revision": profile["pretrained_revision"], "seed": args["seed"], "data_seed": args["data_seed"], "runtime_sha256": runtime_sha,
                "planned_steps": profile["training"]["optimizer_steps_planned"] if mode == "full" else 4,
                "steps_per_epoch": profile["training"]["optimizer_steps_per_epoch_planned"] if mode == "full" else 2,
                **sources, **{k: manifest[k] for k in ("notebook_sha256", "code_sha256", "environment_lock_sha256")}}
    run = io.safe_relative(root, f"runs_v3/{strategy}/{model}/run_{run_id}")
    smoke = mode == "smoke"
    with recovery.writer(run) as fence:
        prior = recovery.verified_result(run, identity, smoke=smoke, fence=fence)
        if prior is not None:
            return {"status": "ALREADY_VERIFIED", "identity": identity, **prior}
        if smoke:
            result = bounded_smoke(args, profile, train, dev, run, identity, runtime, fence)
        else:
            work = local_workspace(Path("/content/c5_training_v3"), strategy, model, run_id)
            result = fit_full(root, request, manifest, args, profile, train, dev, run, work, identity, runtime, fence)
    return {"status": "SMOKE_ONLY_PASS" if smoke else "TRAINING_COMPLETE", "identity": identity, **result}


def run_sequence(request, start, publish):
    validate(request)
    summary = {"schema": "c5-colab-v3-sequence", "request": request, "models": {model: {"status": "NOT_RUN"} for model in MODELS}}
    for model in MODELS:
        try:
            result = start(model)
            allowed = {"preflight": {"PREFLIGHT_CPU_ONLY_PASS"}, "smoke": {"SMOKE_ONLY_PASS", "ALREADY_VERIFIED"},
                       "full": {"TRAINING_COMPLETE", "ALREADY_VERIFIED"}}[request["mode"]]
            io.require(result["status"] in allowed, f"Unexpected worker result for {model}")
        except Exception as exc:
            summary["models"][model] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
            summary["status"] = "STOPPED_ON_ERROR"
            publish(summary)
            raise
        summary["models"][model] = result
        summary["status"] = "IN_PROGRESS"
        publish(summary)
    summary["status"] = {"preflight": "SEQUENCE_PREFLIGHT_PASS", "smoke": "SEQUENCE_SMOKE_ONLY_PASS", "full": "SEQUENCE_TRAINING_COMPLETE"}[request["mode"]]
    publish(summary)
    return summary


def execute(root, code, request):
    validate(request)
    if request["mode"] == "full" and FULL_GO_PUBLIC_KEY is None:
        authorize(root, request, {})
    manifest = verify_distribution(root, code, request)
    authorize(root, request, manifest)
    io.bootstrap(root)
    folder = io.safe_relative(root, f"reports/v3_sequences/{request['strategy']}/{request['mode']}/{request['run_id']}/attempt-{uuid4().hex}")
    folder.mkdir(parents=True, exist_ok=False)
    print(f"Sequence summaries: {folder}", flush=True)
    with TemporaryDirectory(prefix="c5-v3-workers-") as tmp:
        tmp = Path(tmp)
        req = tmp / "request.json"
        io.write_json(req, request)

        def start(model):
            print(f"Starting isolated worker for {model}", flush=True)
            response = tmp / f"{model}.json"
            proc = subprocess.run([sys.executable, "-B", "-m", "src.models.c5_colab_training_v3", str(root), str(code), str(req),
                                   "--worker", model, "--response", str(response)], cwd=code, env={**os.environ, "PYTHONPATH": str(code)})
            io.require(proc.returncode == 0 and response.is_file(), f"Worker {model} failed with exit code {proc.returncode}. See its output and the sequence summary.")
            return io.read_json(response)

        def publish(summary):
            name = f"{len(list(folder.glob('summary_*.json'))):02d}"
            io.write_json(folder / f"summary_{name}.json", summary)

        return run_sequence(request, start, publish)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "code", "request"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--worker", choices=MODELS)
    parser.add_argument("--response", type=Path)
    args = parser.parse_args()
    request = io.read_json(args.request)
    try:
        if args.worker:
            io.require(args.response is not None, "Worker response path is required")
            io.write_json(args.response, model_worker(args.root, args.code, request, args.worker))
        else:
            summary = execute(args.root, args.code, request)
            print(summary["status"], flush=True)
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        raise SystemExit(f"C5_V3_STOPPED: {exc}") from exc


if __name__ == "__main__":
    main()
