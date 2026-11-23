"""Validate, synthesize, smoke-test or run pinned C3 Part2 severity inference."""
from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
import gc
from importlib.metadata import PackageNotFoundError, version
import json
from numbers import Integral, Real
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.c3_part2_frozen import LABELS, load_official, reverify_inputs
from src.evaluation.c3_part2_metrics import score
from src.models.c3_frozen_inference import FrozenClassifier, MODEL_IDS, sha256_file, validate_logits
from src.models.c3_part2_authority import (benchmark_pins, load_authority, require, reverify_authority,
                                          RUNTIME_PACKAGES, verify_tokenizer)
from src.models.c3_part2_shards import (bind_context, fingerprint, json_bytes, merge_shards, publish_completion,
                                       publish_directory, read_json, read_shard, shard_name, validate_predictions,
                                       write_shard, writer_lock)


RUNNER_VERSION = "c3-part2-severity-inference-v2"
SOURCES_PER_LABEL = 150
SYNTHETIC_MODELS = tuple("SYNTHETIC_" + model for model in MODEL_IDS)
CODE = (
    "scripts/c3_part2_severity_inference.py", "src/models/c3_part2_authority.py", "src/models/c3_part2_shards.py",
    "src/data/c3_part2_frozen.py", "src/evaluation/c3_part2_metrics.py", "src/evaluation/c3_source_balanced_metrics.py",
    "src/models/c3_frozen_inference.py", "src/models/c3_part1_v2_authority.py", "src/data/c3_part1_v2_frozen.py",
    "src/models/c3_c1_v2_adapter.py",
)


def utc():
    return datetime.now(timezone.utc).isoformat()


def code_state():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    return {"git_head": git("rev-parse", "HEAD"), "git_branch": git("branch", "--show-current"),
            "code_sha256": {name: sha256_file(ROOT / name) for name in CODE}}


def parser():
    result = ArgumentParser(description=__doc__)
    result.add_argument("--mode", choices=("validate-only", "synthetic", "real-smoke", "full"), required=True)
    result.add_argument("--benchmark-root", type=Path, required=True)
    result.add_argument("--evidence-root", type=Path)
    result.add_argument("--output-dir", type=Path, required=True)
    result.add_argument("--durable-root", type=Path, help="Declared persistent storage root, required for real modes")
    result.add_argument("--resume", action="store_true")
    result.add_argument("--c1-authority", type=Path)
    result.add_argument("--c1-authority-sha256")
    result.add_argument("--owner-approval", type=Path)
    result.add_argument("--owner-approval-sha256")
    result.add_argument("--checkpoint-root", type=Path)
    result.add_argument("--device", default="cpu", help="cpu or explicit cuda:N, with no fallback")
    result.add_argument("--batch-size", type=int, default=8)
    return result


def validate_release(benchmark):
    require(len(benchmark.packages) == 8 and len(benchmark.by_condition) == 10, "Expected eight packages and ten conditions")
    for condition, samples in benchmark.by_condition.items():
        counts = Counter((s.original_gold_label, s.k) for s in samples)
        require(counts == {(label, k): SOURCES_PER_LABEL for label in LABELS for k in range(4)},
                f"{condition}: incomplete official label/severity population")
    require(len(benchmark.samples) == 10 * 3 * SOURCES_PER_LABEL * 4, "Incomplete official record population")


def smoke_populations(benchmark):
    populations, selection = {}, []
    for condition, samples in sorted(benchmark.by_condition.items()):
        chosen = set()
        for label in LABELS:
            candidates = [s for s in samples if s.k == 0 and s.original_gold_label == label]
            sample = min(candidates, key=lambda s: (int(s.raw_row["source_rank"]), s.source_id, s.source_profile_id))
            chosen.add(sample.quartet_key)
        rows = tuple(s for s in samples if s.quartet_key in chosen)
        require(len(rows) == 12, "Smoke requires three complete quartets per condition")
        populations[condition] = rows
        selection.extend({"package_id": s.package_id, "condition_id": s.condition_id, "source_profile_id": s.source_profile_id,
                          "source_id": s.source_id, "record_id": s.record_id, "gold_label_id": s.gold_label_id,
                          "k": s.k, "input_sha256": s.input_sha256} for s in rows)
    selection.sort(key=lambda row: (row["condition_id"], row["gold_label_id"], row["source_id"], row["k"]))
    require(len(selection) == 120, "Smoke must contain exactly 30 matched quartets")
    return populations, selection


def configure_runtime(device):
    import torch
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    if device.startswith("cuda"):
        index = int(device.split(":")[1])
        require(torch.cuda.is_available() and index < torch.cuda.device_count(), f"Unavailable GPU {device}")
        require(os.environ.get("CUBLAS_WORKSPACE_CONFIG") in (":4096:8", ":16:8"), "Deterministic CUDA requires CUBLAS_WORKSPACE_CONFIG")
        return {"device": device, "device_name": torch.cuda.get_device_name(index), "cuda": torch.version.cuda,
                "cudnn": torch.backends.cudnn.version(), "cublas_workspace_config": os.environ["CUBLAS_WORKSPACE_CONFIG"]}
    return {"device": "cpu", "processor": platform.processor(), "torch_num_threads": torch.get_num_threads()}


def storage_contract(args, output):
    real = args.mode in ("real-smoke", "full")
    require(not real or args.durable_root, "Real modes require --durable-root on persistent storage")
    if args.durable_root is None:
        return {"durable_root_declared": False, "recovery_scope": "PROCESS_RESTART_WHILE_STORAGE_SURVIVES"}
    durable = args.durable_root.resolve()
    require(durable.is_dir() and output.is_relative_to(durable), "Output must be within the declared durable root")
    if durable == Path("/content") or durable.is_relative_to(Path("/content")):
        drive = Path("/content/drive")
        require(durable.is_relative_to(drive) and os.path.ismount(drive), "Ephemeral /content is not reset-recoverable; mount persistent Drive")
    return {"durable_root_declared": True, "recovery_scope": "DECLARED_PERSISTENT_STORAGE",
            "storage_verification": "Caller declares durability; filesystem must support locks, fsync and atomic rename"}


def prediction_rows(samples, model, values):
    require(len(values) == len(samples), "Missing classifier output rows")
    rows, logits = [], []
    for sample, value in zip(samples, values):
        predicted = value["pred_label_id"]
        require(isinstance(predicted, Integral) and not isinstance(predicted, bool), "Invalid classifier label type")
        line = [value[f"logit_{index}"] for index in range(3)]
        require(all(isinstance(number, Real) and not isinstance(number, bool) for number in line), "Invalid classifier logits type")
        line = [float(number) for number in line]
        logits.append(line)
        rows.append({"model_id": model, "package_id": sample.package_id, "record_id": sample.record_id,
                     "input_sha256": sample.input_sha256, "pred_label_id": int(predicted),
                     **{f"logit_{index}": number for index, number in enumerate(line)}})
    validate_logits(logits, len(samples))
    validate_predictions(samples, rows, (model,))
    return rows


def synthetic_rows(samples, model):
    values = []
    for sample in samples:
        label = int(fingerprint([model, sample.package_id, sample.record_id])[:8], 16) % 3
        values.append({"pred_label_id": label, **{f"logit_{index}": float(index == label) for index in range(3)}})
    return prediction_rows(samples, model, values)


def _model_contracts(authority, models):
    if authority is None:
        return {model: {"prediction_origin": "SYNTHETIC_SHA256_STUB"} for model in models}
    contracts = {model: {"checkpoint_manifest_sha256": authority.files[authority.checkpoint_manifest],
                    "component_hashes": authority.models[model]["component_hashes"],
                    "tokenizer_class": authority.document["models"][model]["tokenizer_class"],
                    "use_fast": authority.document["models"][model]["use_fast"],
                    "input_contract": authority.document["models"][model]["input_contract"],
                    "max_length": authority.document["models"][model]["max_length"]} for model in models}
    for model in models:
        proven = authority.models[model]
        if "tokenizer_contract" in proven:
            contracts[model].update({name: proven[name] for name in ("snapshot_schema", "tokenizer_contract", "tokenizer_dependencies", "evidence_sha256", "inference_contract")})
    return contracts


def _produce_shards(args, output, context, populations, authority):
    for model in context["model_ids"]:
        pending = []
        for condition, samples in sorted(populations.items()):
            if read_shard(output, context, model, condition, samples) is None:
                pending.append((condition, samples))
        if not pending:
            continue
        classifier = None
        try:
            if authority is not None:
                spec = authority.document["models"][model]
                classifier = FrozenClassifier(authority.checkpoint_manifest, model, frozen_root=authority.checkpoint_root,
                                              device=args.device, batch_size=args.batch_size,
                                              max_length=spec["max_length"], use_fast=spec["use_fast"])
                verify_tokenizer(classifier, model, spec)
                require(classifier.provenance["component_hashes"] == authority.models[model]["component_hashes"]
                        and classifier.provenance["checkpoint_sha256_manifest"] == authority.files[authority.checkpoint_manifest],
                        "Loaded C1 checkpoint differs from approved snapshot")
            for condition, samples in pending:
                if classifier is None:
                    rows = synthetic_rows(samples, model)
                    observed = {"prediction_origin": "SYNTHETIC_SHA256_STUB"}
                else:
                    rows = prediction_rows(samples, model, classifier.predict([s.input_text for s in samples]))
                    observed = {**classifier.provenance, "tokenizer_is_fast": classifier.tokenizer.is_fast}
                provenance = {"verified_contract": context["model_contracts"][model], "observed": observed}
                write_shard(output, context, model, condition, samples, rows, provenance)
            if authority is not None:
                reverify_authority(authority)
        finally:
            if classifier is not None:
                del classifier
                gc.collect()
                if args.device.startswith("cuda"):
                    import torch
                    torch.cuda.empty_cache()


def run(args, argv=None):
    started = utc()
    output = args.output_dir.resolve()
    root = args.benchmark_root.resolve()
    evidence = args.evidence_root.resolve() if args.evidence_root else root
    require(not any(output.is_relative_to(path) for path in (root, evidence, ROOT / ".git")), "Output must be outside all frozen roots and Git internals")
    require(args.batch_size > 0 and re.fullmatch(r"cpu|cuda:[0-9]+", args.device), "Positive batch size and explicit cpu/cuda:N required")
    state = code_state()
    benchmark = load_official(root, evidence_root=evidence)
    validate_release(benchmark)
    authority = None
    execution = {"device": args.device, "batch_size": args.batch_size, "seed": 42, "deterministic_algorithms": True}
    hardware = None
    real = args.mode in ("real-smoke", "full")
    if real:
        authority = load_authority(args.c1_authority, args.c1_authority_sha256, args.owner_approval, args.owner_approval_sha256,
                                   mode=args.mode, benchmark=benchmark, execution=execution,
                                   git_head=state["git_head"], code_sha256=state["code_sha256"], runner_version=RUNNER_VERSION,
                                   checkpoint_root=args.checkpoint_root)
        require(not output.is_relative_to(authority.checkpoint_root), "Output must be outside frozen checkpoint root")
        hardware = configure_runtime(args.device)
        if any("tokenizer_contract" in p for p in authority.models.values()):
            import torch
            torch.backends.cuda.matmul.allow_tf32 = False
            torch.backends.cudnn.allow_tf32 = False
            hardware.update({"precision": "float32", "autocast": False, "tf32": False})
    else:
        require(not any((args.c1_authority, args.c1_authority_sha256, args.owner_approval, args.owner_approval_sha256, args.checkpoint_root)),
                "C1 authority inputs are only accepted in real modes")
    storage = storage_contract(args, output)
    populations, selection = benchmark.by_condition, []
    if args.mode == "real-smoke":
        populations, selection = smoke_populations(benchmark)
    models = MODEL_IDS if real else SYNTHETIC_MODELS
    if args.mode == "validate-only":
        models = ()
    runtime = {}
    for package in RUNTIME_PACKAGES:
        try:
            runtime[package] = version(package)
        except PackageNotFoundError:
            runtime[package] = None
    context = {
        "runner_version": RUNNER_VERSION, "mode": args.mode,
        **{key: value for key, value in state.items() if key != "git_branch"},
        "benchmark_packages": benchmark_pins(benchmark),
        "input_files_sha256": {item.path.parent.name + "/" + item.path.name: item.sha256 for item in benchmark.verified_files},
        "model_ids": list(models), "model_contracts": _model_contracts(authority, models),
        "prediction_origin": "FROZEN_C1_V2" if real else "SYNTHETIC_SHA256_STUB",
        "authority_sha256": authority.authority_sha256 if authority else None,
        "owner_approval_sha256": authority.approval_sha256 if authority else None,
        "checkpoint_manifest_sha256": authority.files[authority.checkpoint_manifest] if authority else None,
        "baseline_id": authority.document["baseline_id"] if authority else None,
        "runtime_packages": runtime, "python": platform.python_version(), "hardware": hardware,
        "execution": execution, "storage": storage, "smoke_selection_sha256": fingerprint(selection),
    }
    if output.exists():
        require(args.resume and output.is_dir(), "Existing output requires --resume")
    else:
        require(not args.resume, "Cannot resume a missing output directory")
        output.mkdir(parents=True)
    with writer_lock(output):
        bind_context(output, context, args.resume)
        allowed = {".writer.lock", ".staging", "context", "shards", "smoke", "complete"}
        require(not (set(p.name for p in output.iterdir()) - allowed), "Unexpected run output artifact")
        if selection:
            smoke = output / "smoke"
            value = {"selection_rule": "lowest_MAIN_rank_then_source_id_v1", "records": selection}
            if smoke.exists():
                require(read_json(smoke / "selection_manifest.json") == value, "Changed smoke selection manifest")
            else:
                publish_directory(output, smoke, {"selection_manifest.json": json_bytes(value)})
        rows, metadata, metrics = [], [], None
        if models:
            expected_shards = {shard_name(model, condition) for model in models for condition in populations}
            directory = output / "shards"
            if directory.exists():
                require({p.name for p in directory.iterdir()} <= expected_shards, "Unexpected model/condition shard")
            _produce_shards(args, output, context, populations, authority)
            rows, metadata = merge_shards(output, context, populations)
            expected_count = len(models) * sum(len(samples) for samples in populations.values())
            require(len(rows) == expected_count, "Incomplete full prediction coverage")
        reverify_inputs(benchmark)
        if authority is not None:
            reverify_authority(authority)
        require(code_state() == state, "Git/code changed during execution")
        if args.mode in ("synthetic", "full"):
            metrics = score(benchmark, rows, expected_model_ids=models)
            require((metrics["result_group_count"], metrics["macro_f1_observation_count"], metrics["robustness_drop_count"])
                    == (30, 120, 90), "Incomplete severity scoring coverage")
            reverify_inputs(benchmark)
            if authority is not None:
                reverify_authority(authority)
            require(code_state() == state, "Git/code changed during scoring")
        statuses = {"validate-only": "C3_PART2_DATASET_VALIDATED", "synthetic": "C3_PART2_SYNTHETIC_QA_PASS",
                    "real-smoke": "C3_PART2_REAL_SMOKE_PASS", "full": "C3_PART2_OFFICIAL_FULL_INFERENCE_PASS"}
        report = {
            "status": statuses[args.mode], "mode": args.mode, "runner_version": RUNNER_VERSION,
            "official_metrics": args.mode == "full", "prediction_origin": context["prediction_origin"],
            "prediction_count": len(rows), "shard_count": len(models) * len(populations),
            "result_group_count": metrics["result_group_count"] if metrics else 0,
            "macro_f1_observation_count": metrics["macro_f1_observation_count"] if metrics else 0,
            "robustness_drop_count": metrics["robustness_drop_count"] if metrics else 0,
            "verified_input_files": [{"path": str(item.path), "sha256": item.sha256, "bytes": item.size} for item in benchmark.verified_files],
            "benchmark_root": str(root), "evidence_root": str(evidence), "models": metadata,
            "authority_evidence_sha256": {str(path): checksum for path, checksum in authority.files.items()} if authority else {},
            "started_utc": started, "finished_utc": utc(), "argv": argv,
            "code_state": state, "runtime_packages": runtime, "hardware": hardware, "storage": storage,
        }
        return publish_completion(output, context, rows, metrics, report)


def main(argv=None):
    args_list = sys.argv[1:] if argv is None else list(argv)
    args = parser().parse_args(args_list)
    try:
        report = run(args, [sys.executable, str(Path(__file__).resolve()), *args_list])
        print(f"{report['status']}: {report['prediction_count']} predictions; {args.output_dir.resolve()}")
        return 0
    except Exception as error:
        print(f"C3_PART2_RUNNER_BLOCKED: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
