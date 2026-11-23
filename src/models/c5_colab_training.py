"""Shared C1-aligned TRAIN/Original DEV runner with a bounded Colab smoke path."""
from contextlib import contextmanager
import gc
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import math
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from weakref import ref as weakref

from src.models import c5_colab_training_io as io

SMOKE_STEPS = 4
SMOKE_DEV = 24
SMOKE_CHECKS = ("l4_fp16", "pretrained_and_tokenizer_pins", "seeded_three_label_head", "c1_token_fixture",
                "finite_loss_and_gradients", "optimizer_and_scheduler_steps", "gradient_accumulation_and_remainder",
                "original_dev_and_best_model_reload", "drive_readback", "resume_optimizer_scheduler_scaler_rng",
                "resume_matches_uninterrupted", "incomplete_checkpoint_rejected")
C1_FIXTURE = ['Xin chào Việt Nam!', 't ko biết :))) 😡❤️', 'a\u00a0b\t c\nđẹp', 'điệ̂n thoại 123 @ # <mask>', '', 'rất dài '*400]


def runtime_report(lock, require_gpu=False):
    packages = {}
    for package in lock["package_versions"]:
        try:
            packages[package] = version(package)
        except PackageNotFoundError:
            packages[package] = None
    report = {"python": platform.python_version(), "packages": packages}
    differences = {package: {"expected": wanted, "actual": packages[package]} for package, wanted in lock["package_versions"].items() if packages[package] != wanted}
    if report["python"] != lock["python"]:
        differences["python"] = {"expected": lock["python"], "actual": report["python"]}
    report["differences"] = differences
    if not require_gpu:
        return report
    io.require(not differences, f"Historical runtime lock differs: {differences}")
    import google.colab  # noqa: F401, require the authenticated Colab runtime
    import torch

    io.require(torch.cuda.is_available() and torch.cuda.device_count() == 1, "Exactly one NVIDIA L4 is required")
    gpu = torch.cuda.get_device_name(0)
    io.require(gpu == "NVIDIA L4" and torch.cuda.get_device_capability(0) == (8, 9), f"Expected NVIDIA L4, got {gpu}")
    io.require(torch.version.cuda == lock["cuda"] and torch.backends.cudnn.version() == lock["cudnn"], "CUDA/cuDNN runtime differs from the lock")
    driver = subprocess.check_output(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"], text=True).strip().splitlines()
    io.require(len(driver) == 1 and driver[0], "Could not identify the L4 driver")
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    io.require(not torch.are_deterministic_algorithms_enabled(), "Global PyTorch determinism flag differs from C1")
    report.update(gpu=gpu, gpu_count=1, cuda=torch.version.cuda, cudnn=torch.backends.cudnn.version(), driver=driver[0], precision="FP16",
                  tf32=False, deterministic_algorithms=False, cudnn_deterministic=True, cudnn_benchmark=False)
    return report


def acquire_assets(profile, dev, work):
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer

    repo, revision = profile["pretrained_repo"], profile["pretrained_revision"]
    weights = work / "pretrained"
    weights.mkdir()
    snapshot = Path(snapshot_download(repo, revision=revision, allow_patterns=list(profile["pretrained_assets"])))
    for name, digest in profile["pretrained_assets"].items():
        # HF caches may serve symlinks. Copy pinned bytes to a regular private local file.
        source = snapshot / name
        io.require(source.is_file() and io.sha(source) == digest, f"Pretrained asset hash mismatch: {name}")
        shutil.copyfile(source, weights / name)
        io.check(weights / name, digest)
    tok_cfg = profile["tokenizer"]
    tokenizer_files = work / "tokenizer"
    io.require(tok_cfg["revision"] == revision, "Tokenizer and model revision differ")
    raw = AutoTokenizer.from_pretrained(repo, revision=revision, use_fast=False, trust_remote_code=False)
    raw.save_pretrained(tokenizer_files)
    io.require({p.name: io.sha(p) for p in tokenizer_files.iterdir()} == tok_cfg["asset_sha256"], "Saved C1-style tokenizer assets differ")
    tok = AutoTokenizer.from_pretrained(tokenizer_files, use_fast=False, local_files_only=True, trust_remote_code=False)
    io.require(type(tok).__name__ == tok_cfg["class"] and not tok.is_fast and tok.padding_side == tok.truncation_side == "right", "Slow tokenizer profile mismatch")
    if "sentencepiece.bpe.model" in tok_cfg["asset_sha256"]:
        from sentencepiece import sentencepiece_model_pb2

        model = sentencepiece_model_pb2.ModelProto.FromString((tokenizer_files / "sentencepiece.bpe.model").read_bytes())
        io.require(sentencepiece_model_pb2.TrainerSpec.ModelType.Name(model.trainer_spec.model_type) == tok_cfg["algorithm"], "SentencePiece algorithm differs")
    else:
        io.require(tok_cfg["algorithm"] == "BPE" and (tokenizer_files / "bpe.codes").is_file(), "PhoBERT BPE assets differ")
    fixture = tok(C1_FIXTURE + [r[0] for r in dev[:8]], truncation=True, max_length=128, padding=True)
    evidence = {"input_ids": fixture["input_ids"], "attention_mask": fixture["attention_mask"], "class": type(tok).__name__, "is_fast": tok.is_fast,
                "special_ids": {k: getattr(tok, k + "_id", None) for k in ("bos_token", "eos_token", "pad_token", "unk_token", "mask_token", "cls_token", "sep_token")}}
    io.require(io.digest(evidence) == tok_cfg["fixture_sha256"], "C1 token fixture digest mismatch")
    return weights, tok


def model_fingerprint(model):
    import torch

    digest = sha256()
    for name, tensor in sorted(model.state_dict().items()):
        value = tensor.detach().cpu().contiguous()
        digest.update(f"{name}\0{tuple(value.shape)}\0{value.dtype}\0".encode())
        digest.update(value.reshape(-1).view(torch.uint8).numpy().tobytes())
    return digest.hexdigest()


def tokenized(rows, tok):
    from datasets import Dataset

    ds = Dataset.from_dict({"free_text": [r[0] for r in rows], "labels": [r[1] for r in rows]})
    return ds.map(lambda batch: tok(batch["free_text"], truncation=True, max_length=128, padding=False), batched=True, remove_columns=["free_text"])


def classify(labels, preds):
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

    ids = list(io.LABELS)
    report = classification_report(labels, preds, labels=ids, target_names=list(io.LABELS.values()), zero_division=0, output_dict=True)
    metrics = {"accuracy": float(accuracy_score(labels, preds)), "macro_f1": float(f1_score(labels, preds, labels=ids, average="macro", zero_division=0)),
               "weighted_f1": float(f1_score(labels, preds, labels=ids, average="weighted", zero_division=0)),
               **{f"f1_{name}": report[name]["f1-score"] for name in io.LABELS.values()}}
    return metrics, report, confusion_matrix(labels, preds, labels=ids).tolist()


class SmokeInterruption(Exception):
    """Stop after the first successfully committed smoke epoch."""


def make_trainer(args, weights, tok, train, dev, output, drive_checkpoints=None, identity=None, interrupt=False, instrument=False):
    import numpy as np
    import torch
    from transformers import AutoModelForSequenceClassification, DataCollatorWithPadding, Trainer, TrainerCallback, TrainingArguments, set_seed

    set_seed(args["seed"])
    model = AutoModelForSequenceClassification.from_pretrained(weights, local_files_only=True, trust_remote_code=False,
                                                              num_labels=3, id2label=io.LABELS, label2id={v: k for k, v in io.LABELS.items()})
    io.require(model.config.num_labels == 3 and model.config.id2label == io.LABELS, "Unexpected classification head")
    init = model_fingerprint(model)
    trace = {"groups": [], "updates": [], "restore_hooks": [], "published_steps": []}

    class TracedTrainer(Trainer):
        def get_batch_samples(self, epoch_iterator, num_batches, device):
            batches, items = super().get_batch_samples(epoch_iterator, num_batches, device)
            if instrument and batches:
                trace["groups"].append([len(b["labels"]) for b in batches])
            return batches, items

        def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
            result = super().compute_loss(model, inputs, return_outputs, num_items_in_batch=num_items_in_batch)
            if instrument:
                loss = result[0] if return_outputs else result
                io.require(bool(torch.isfinite(loss).all()), "Non-finite FP16 loss")
                if return_outputs:
                    io.require(result[1].logits.shape[-1] == 3, "Unexpected class-logit dimension")
            return result

        def _load_optimizer_and_scheduler(self, checkpoint):
            super()._load_optimizer_and_scheduler(checkpoint)
            if instrument and checkpoint:
                io.require(self.optimizer.state_dict()["state"] and self.lr_scheduler.state_dict()["last_epoch"] == 2,
                           "Optimizer or scheduler did not restore smoke step 2")
                trace["restore_hooks"].append("optimizer_scheduler")

        def _load_scaler(self, checkpoint):
            super()._load_scaler(checkpoint)
            if instrument and checkpoint:
                expected = torch.load(Path(checkpoint) / "scaler.pt", map_location="cpu", weights_only=True)
                io.require(self.accelerator.scaler is not None and self.accelerator.scaler.state_dict() == expected, "AMP scaler restore mismatch")
                trace["restore_hooks"].append("scaler")

        def _load_rng_state(self, checkpoint):
            super()._load_rng_state(checkpoint)
            if instrument and checkpoint:
                trace["restore_hooks"].append("rng")

    class EvidenceCallback(TrainerCallback):
        def on_pre_optimizer_step(self, args, state, control, model=None, **kwargs):
            if instrument:
                grads = [p.grad for p in model.parameters() if p.grad is not None]
                io.require(grads and bool(torch.stack([torch.isfinite(g).all() for g in grads]).all()), "Non-finite or missing gradients")

        def on_step_end(self, args, state, control, lr_scheduler=None, **kwargs):
            if instrument:
                accelerator = trainer_ref().accelerator
                io.require(not accelerator.optimizer_step_was_skipped and accelerator.scaler is not None, "FP16 optimizer skipped an update or scaler is absent")
                trace["updates"].append({"step": state.global_step, "scheduler_step": lr_scheduler.state_dict()["last_epoch"],
                                         "lr": float(lr_scheduler.get_last_lr()[0])})

        def on_save(self, args, state, control, **kwargs):
            if drive_checkpoints is not None:
                remote = io.backup_checkpoint(output / f"checkpoint-{state.global_step}", drive_checkpoints, identity, state.global_step)
                trace["published_steps"].append({"step": state.global_step, "receipt_sha256": io.sha(remote / io.MARKER)})
                if interrupt:
                    io.require(state.global_step == 2, "Smoke must interrupt at the first two-update epoch only")
                    raise SmokeInterruption

    def metrics(prediction):
        values, _, _ = classify(prediction.label_ids, np.argmax(prediction.predictions, axis=-1))
        return values

    trainer = TracedTrainer(model=model, args=TrainingArguments(output_dir=str(output), **args, logging_strategy="steps", disable_tqdm=True),
                            train_dataset=tokenized(train, tok), eval_dataset=tokenized(dev, tok), processing_class=tok,
                            data_collator=DataCollatorWithPadding(tok), compute_metrics=metrics, callbacks=[EvidenceCallback()])
    trainer_ref = weakref(trainer)
    return trainer, init, trace


def release_gpu(trainer):
    import torch

    trainer.accelerator.free_memory()
    gc.collect()
    torch.cuda.empty_cache()


def smoke_result(trainer, output, trace):
    state = trainer.state
    io.require(state.global_step == SMOKE_STEPS and state.best_model_checkpoint, "Bounded smoke did not finish at step 4 with a best checkpoint")
    epochs = [rec for rec in state.log_history if "eval_macro_f1" in rec]
    io.require([e["step"] for e in epochs] == [2, 4], "Smoke must evaluate only at its two bounded epoch boundaries")
    best = max(epochs, key=lambda e: e["eval_macro_f1"])
    io.require(Path(state.best_model_checkpoint) == output / f"checkpoint-{best['step']}", "Original DEV checkpoint selection drift")
    pred = trainer.predict(trainer.eval_dataset, metric_key_prefix="smoke_dev")
    io.require(pred.predictions.shape == (SMOKE_DEV, 3) and math.isclose(pred.metrics["smoke_dev_macro_f1"], best["eval_macro_f1"], rel_tol=0, abs_tol=1e-12),
               "Best-model reload did not reproduce the bounded Original DEV score")
    return {"best_step": best["step"], "diagnostic_macro_f1": best["eval_macro_f1"], "final_weight_sha256": io.sha(output / "checkpoint-4/model.safetensors"),
            "best_loaded_fingerprint": model_fingerprint(trainer.model), "trace": trace}


@contextmanager
def one_writer(run):
    run.mkdir(parents=True, exist_ok=True)
    lock = run / "WRITER_ACTIVE"
    lock.mkdir(exist_ok=False)
    try:
        yield
    finally:
        lock.rmdir()


def run_smoke(args, profile, train, dev, run, local, identity, runtime):
    io.require(not any((run / "checkpoints").glob("checkpoint-*")) and not (run / "SMOKE_RECEIPT.json").exists(), "Use a new disposable smoke run ID")
    weights, tok = acquire_assets(profile, dev, local)
    batch, grad = args["per_device_train_batch_size"], args["gradient_accumulation_steps"]
    count = batch * grad + 1
    fixture = train[:count-1] + train[24048:24049]
    smoke_args = {**args, "max_steps": SMOKE_STEPS, "num_train_epochs": 2, "logging_steps": 1, "logging_nan_inf_filter": False}
    reference_dir, trial_dir = local / "reference", local / "trial"
    ref, init, ref_trace = make_trainer(smoke_args, weights, tok, fixture, dev[:SMOKE_DEV], reference_dir, instrument=True)
    ref.train()
    first = smoke_result(ref, reference_dir, ref_trace)
    release_gpu(ref)
    del ref
    drive = run / "checkpoints"
    drive.mkdir(exist_ok=False)
    trial, trial_init, prefix_trace = make_trainer(smoke_args, weights, tok, fixture, dev[:SMOKE_DEV], trial_dir, drive, identity, interrupt=True, instrument=True)
    io.require(trial_init == init, "Seeded initialization fingerprint changed")
    try:
        trial.train()
    except SmokeInterruption:
        pass
    else:
        raise ValueError("First checkpoint did not stop the interrupted smoke arm")
    release_gpu(trial)
    del trial
    trial_dir.rename(local / "interrupted_local")
    (drive / "checkpoint-3__incomplete").mkdir()
    restored, marker, rejected = io.restore_latest(drive, trial_dir, identity)
    io.require(restored is not None and marker["step"] == 2 and {"path": "checkpoint-3__incomplete", "reason": "incomplete"} in rejected,
               "Drive restore did not reject the partial checkpoint or restore step 2")
    resumed, resumed_init, suffix_trace = make_trainer(smoke_args, weights, tok, fixture, dev[:SMOKE_DEV], trial_dir, drive, identity, instrument=True)
    io.require(resumed_init == init, "Fresh initialization before loading resume state changed")
    resumed.train(resume_from_checkpoint=str(restored))
    last = smoke_result(resumed, trial_dir, suffix_trace)
    release_gpu(resumed)
    expected_groups = [[batch] * grad, [1]] * 2
    io.require(ref_trace["groups"] == expected_groups == prefix_trace["groups"] + suffix_trace["groups"], "Actual accumulation/partial-batch schedule differs")
    steps = [row["step"] for row in ref_trace["updates"]]
    io.require(steps == [1, 2, 3, 4] and [row["scheduler_step"] for row in ref_trace["updates"]] == steps
               and ref_trace["updates"] == prefix_trace["updates"] + suffix_trace["updates"], "Optimizer or scheduler trace differs after resume")
    io.require(set(suffix_trace["restore_hooks"]) == {"optimizer_scheduler", "scaler", "rng"}, "Resume did not restore all Trainer states")
    io.require(all(first[key] == last[key] for key in ("best_step", "diagnostic_macro_f1", "final_weight_sha256", "best_loaded_fingerprint")),
               "Resumed weights, best model or diagnostics differ from uninterrupted arm")
    evidence_dir = run / "qa"
    evidence_dir.mkdir(exist_ok=False)
    checkpoints, rejections = io.completed_checkpoints(drive, identity)
    io.require(set(checkpoints) == {2, 4} and any(item["reason"] == "incomplete" for item in rejections), "Committed smoke checkpoint inventory differs")
    checkpoint_receipts = {}
    for step, (_, receipt) in checkpoints.items():
        path = evidence_dir / f"checkpoint_{step}_receipt.json"
        io.write_json(path, receipt)
        checkpoint_receipts[str(step)] = io.sha(path)
    io.write_json(evidence_dir / "smoke_trace.json", {"reference": first, "interrupted": prefix_trace, "resumed": last, "rejected_checkpoints": rejected,
                                                        "restored_inventory_sha256": marker["inventory_sha256"], "restored_step": marker["step"]})
    provenance = {"schema": "c5-colab-smoke-receipt-v1", "status": "SMOKE_ONLY", "identity": identity, "runtime": runtime,
                  "checks": dict.fromkeys(SMOKE_CHECKS, True), "initialization_sha256": init, "train_samples": count, "dev_samples": SMOKE_DEV,
                  "optimizer_steps_per_arm": SMOKE_STEPS, "gpu_updates_total": 2 * SMOKE_STEPS, "restored_step": 2,
                  "checkpoint_steps": [2, 4], "observed_microbatch_groups": ref_trace["groups"],
                  "pretrained_assets": profile["pretrained_assets"], "tokenizer": profile["tokenizer"],
                  "trace_sha256": io.sha(evidence_dir / "smoke_trace.json"), "checkpoint_receipt_sha256": checkpoint_receipts}
    io.write_json(run / "SMOKE_RECEIPT.json", provenance)
    return provenance


def run_full(root, args, profile, train, dev, run, local, identity, runtime):
    """Future full path, protected by the Owner pin even if called without dispatch."""
    io.verify_full_go(root, identity)
    import numpy as np

    io.require(not (run / "TRAINING_COMPLETE.json").exists(), "This full run is already complete")
    drive = run / "checkpoints"
    drive.mkdir(exist_ok=True)
    for folder in ("best_model", "training_logs", "dev_evaluation", "provenance", "qa"):
        (run / folder).mkdir(exist_ok=True)
    config = run / "training_config.json"
    if config.exists():
        io.require(io.read_json(config) == {"identity": identity, "training_arguments": args}, "Full run config changed")
    else:
        io.write_json(config, {"identity": identity, "training_arguments": args})
    weights, tok = acquire_assets(profile, dev, local)
    checkpoint_dir = local / "trainer"
    restored, _, rollback = io.restore_latest(drive, checkpoint_dir, identity)
    trainer, init, _ = make_trainer(args, weights, tok, train, dev, checkpoint_dir, drive, identity)
    trainer.train(resume_from_checkpoint=str(restored) if restored else None)
    state = trainer.state
    io.require(state.global_step == profile["training"]["optimizer_steps_planned"] and state.best_model_checkpoint, "Unexpected full step budget or missing DEV-selected checkpoint")
    epochs = [entry for entry in state.log_history if "eval_macro_f1" in entry]
    io.require(len(epochs) == args["num_train_epochs"], "Missing Original DEV epoch metrics")
    best = max(epochs, key=lambda item: item["eval_macro_f1"])
    io.require(Path(state.best_model_checkpoint) == checkpoint_dir / f"checkpoint-{best['step']}", "Best epoch selection mismatch")
    output = trainer.predict(trainer.eval_dataset, metric_key_prefix="original_dev")
    preds = np.argmax(output.predictions, axis=-1)
    io.require(output.predictions.shape == (2672, 3) and output.label_ids.tolist() == [row[1] for row in dev], "Original DEV predictions have wrong coverage or order")
    metrics, report, confusion = classify(output.label_ids, preds)
    io.require(math.isclose(metrics["macro_f1"], best["eval_macro_f1"], rel_tol=0, abs_tol=1e-12), "Best checkpoint failed Original DEV recheck")
    local_model = local / "best_model"
    trainer.save_model(local_model)
    tok.save_pretrained(local_model)
    for rel, spec in io.tree_files(local_model).items():
        io.stage_file(io.safe_relative(local_model, rel), io.safe_relative(run / "best_model", rel), spec["sha256"], spec["bytes"])
    io.write_json(run / "training_logs/training_history.json", state.log_history)
    io.write_json(run / "dev_evaluation/predictions.json", preds.tolist())
    io.write_json(run / "dev_evaluation/metrics.json", metrics)
    io.write_json(run / "dev_evaluation/classification_report.json", report)
    io.write_json(run / "dev_evaluation/confusion_matrix.json", confusion)
    io.write_json(run / "provenance/assets.json", {"initialization_sha256": init, "profile": profile, "identity": identity})
    io.write_json(run / "dataset_manifest.json", {"train_sha256": identity["dataset_sha256"], "train_rows": 30060,
                                                 "original_dev_sha256": io.DEV_SHA, "dev_rows": 2672})
    io.write_json(run / "runtime_environment.json", runtime)
    io.write_json(run / "checkpoint_selection.json", {"epochs": epochs, "selected": best, "rule": "first maximum Original DEV Macro-F1",
                                                       "selected_weights_sha256": io.sha(Path(state.best_model_checkpoint) / "model.safetensors")})
    io.write_json(run / "qa/resume_and_readback.json", {"rollback_events": rollback, "global_step": state.global_step, "best_dev_recheck": "PASS"})
    io.write_json(run / "run_manifest.json", {"schema": "c5-full-training-run-v1", "identity": identity, "status": "FULL"})
    files = io.tree_files(run, (io.SUMS,))
    (run / io.SUMS).write_bytes(io.checksum_text(files))
    io.require(io.tree_files(run, (io.SUMS,)) == files and (run / io.SUMS).read_bytes() == io.checksum_text(files), "Full run Drive readback failed")
    io.write_json(run / "TRAINING_COMPLETE.json", {"identity": identity, "inventory_sha256": io.sha(run / io.SUMS)})


def dispatch(root, strategy, model, mode, owner, run_id, source_pins, lock):
    io.validate_controls(strategy, model, mode, owner, run_id)
    if mode == "full" and io.FULL_GO_SHA256 is None:
        io.verify_full_go(root, {})
    io.bootstrap(root)
    run = io.safe_relative(root, f"runs/{strategy}/{model}/run_{run_id}")
    staging = Path("/content") if Path("/content").is_dir() else None
    with TemporaryDirectory(prefix="c5-inputs-", dir=staging) as folder:
        local = Path(folder)
        contract, train, dev, sources = io.preflight(root, local / "inputs", strategy)
        args, profile, profile_sha = io.training_profile(contract, model)
        identity = {"run_id": run_id, "strategy": strategy, "model": model, "owner": owner, "mode": mode, "contract_sha256": io.CONTRACT_SHA,
                    "model_profile_sha256": profile_sha, "training_config_sha256": io.digest(args), "pretrained_revision": profile["pretrained_revision"],
                    "seed": args["seed"], "data_seed": args["data_seed"], **source_pins, **sources}
        if mode == "preflight":
            result = {"status": "PREFLIGHT_CPU_ONLY_PASS", "identity": identity, "runtime": runtime_report(lock)}
            path = root / "reports/preflight" / f"{strategy}_{model}_{run_id}.json"
            io.write_json(path, result)
            return result
        runtime = runtime_report(lock, require_gpu=True)
        identity["runtime_sha256"] = io.digest(runtime)
        if mode == "full":
            io.verify_full_go(root, identity)
        with one_writer(run):
            if mode == "smoke":
                result = run_smoke(args, profile, train, dev, run, local, identity, runtime)
                destination = root / "reports/smoke" / f"{strategy}_{model}_{run_id}.json"
                io.stage_file(run / "SMOKE_RECEIPT.json", destination, io.sha(run / "SMOKE_RECEIPT.json"))
                return result
            # A stable local checkout keeps Trainer's serialized best-checkpoint path valid after reconnect.
            work = Path("/content/c5_full") / strategy / model / f"run_{run_id}"
            work.mkdir(parents=True, exist_ok=False)
            run_full(root, args, profile, train, dev, run, work, identity, runtime)
            return {"status": "TRAINING_COMPLETE", "identity": identity}
