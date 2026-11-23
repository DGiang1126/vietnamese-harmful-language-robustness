"""Validate, smoke-test, or evaluate frozen C3 Part1-v2 without rebuilding it."""
from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
import gc
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.c3_part1_v2_frozen import BASIS, PAIR, TRACKS, VERSION, digest, load_official, require
from src.evaluation.c3_part1_v2_metrics import score
from src.models.c3_frozen_inference import FrozenClassifier, MODEL_IDS, sha256_file, validate_logits
from src.models.c3_part1_v2_authority import load_authority, verify_model_files, verify_tokenizer

RUNNER_VERSION = "c3-part1-v2-inference-v1"
CODE = (
    "scripts/c3_part1_v2_inference.py", "src/data/c3_part1_v2_frozen.py", "src/evaluation/c3_part1_v2_metrics.py",
    "src/evaluation/c3_source_balanced_metrics.py", "src/models/c3_frozen_inference.py", "src/models/c3_part1_v2_authority.py",
)


def utc():
    return datetime.now(timezone.utc).isoformat()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def parser():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("validate-only", "synthetic", "real-smoke", "full"), required=True)
    p.add_argument("--benchmark-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True, help="A new directory outside the frozen benchmark")
    p.add_argument("--c1-authority", type=Path, help="Giang-approved C1 authority record, required for real modes")
    p.add_argument("--c1-authority-sha256", help="Independently received SHA-256 of the approved record")
    p.add_argument("--checkpoint-root", type=Path, help="Relocation of the exact verified snapshot")
    p.add_argument("--device", default="cpu", help="cpu or cuda:N. No device fallback")
    p.add_argument("--batch-size", type=int, default=8)
    return p


def real_settings(args):
    require(args.c1_authority and args.c1_authority_sha256, "C1 checkpoint/preprocessing and Giang mode approval required")
    require(args.batch_size > 0 and re.fullmatch(r"cpu|cuda:[0-9]+", args.device),
            "Positive batch size and cpu or explicit cuda:N required")
    if args.device.startswith("cuda"):
        require(os.environ.get("CUBLAS_WORKSPACE_CONFIG") in (":4096:8", ":16:8"),
                "Set CUBLAS_WORKSPACE_CONFIG=:4096:8 before starting a deterministic CUDA run")
    return load_authority(args.c1_authority, args.c1_authority_sha256, args.mode, args.checkpoint_root)


def smoke_rows(samples):
    # Only bound the execution check. Preserve all variants for every preview pair.
    chosen = {}
    for s in samples:
        if s.branch == "CLEAN":
            st = s.row["track_id"], s.row["original_gold_label"]
            rank = int(s.row["effective_main_slot_rank"])
            if st not in chosen or rank < chosen[st][0]:
                chosen[st] = rank, s.pair_id
    pairs = {pair for _, pair in chosen.values()}
    require(len(pairs) == 24, "Real smoke requires one matched pair per official track/label stratum")
    return tuple(s for s in samples if s.pair_id in pairs)


def prediction(sample, model, value, origin, checkpoint_hash=None):
    r = sample.row
    return {
        "model_id": model, "prediction_origin": origin, "record_id": sample.record_id,
        PAIR: sample.pair_id, "variant_id": r.get("variant_id"),
        "branch": sample.branch, "benchmark_version": r["benchmark_version"],
        "track_id": r["track_id"], "source_id": r["source_id"],
        "original_gold_label": r["original_gold_label"], "gold_label_id": sample.label_id,
        "gold_label_basis": r["gold_label_basis"], "final_canonical": r["final_canonical"],
        "final_canonical_sha256_utf8": r["final_canonical_sha256_utf8"],
        "input_text": sample.input_text, "input_sha256": sample.input_sha256,
        "weight_numerator": int(r["weight_numerator"]), "weight_denominator": int(r["weight_denominator"]),
        "position_id": r["position_id"], "original_assignment": r["original_assignment"],
        "checkpoint_manifest_sha256": checkpoint_hash, **value,
    }


def synthetic(samples):
    return [prediction(s, m, {"pred_label_id": int(digest(f"{m}|{s.record_id}")[:8], 16) % 3}, "SYNTHETIC_HASH_STUB")
            for m in MODEL_IDS for s in samples]


def classifier_predictions(args, samples, authority):
    a, files, checkpoint_manifest, root, expected = authority
    import torch

    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    if args.device.startswith("cuda"):
        idx = int(args.device.split(":")[1])
        require(idx < torch.cuda.device_count(), f"Unavailable device {args.device}")
        hardware = {"device_name": torch.cuda.get_device_name(idx), "cuda": torch.version.cuda,
                    "cudnn": torch.backends.cudnn.version(), "cublas_workspace_config": os.environ["CUBLAS_WORKSPACE_CONFIG"]}
    else:
        hardware = {"device_name": platform.processor(), "torch_num_threads": torch.get_num_threads()}
    result, model_meta = [], {}
    texts = [s.input_text for s in samples]
    for model in MODEL_IDS:
        spec = a["models"][model]
        classifier = FrozenClassifier(checkpoint_manifest, model, frozen_root=root, device=args.device,
                                      batch_size=args.batch_size, max_length=spec["max_length"], use_fast=spec["use_fast"])
        try:
            verify_tokenizer(classifier, model, spec)
            require(classifier.provenance["component_hashes"] == expected[model]["component_hashes"]
                    and classifier.provenance["checkpoint_sha256_manifest"] == files[checkpoint_manifest],
                    f"{model}: loaded checkpoint differs from approved pins")
            predicted = classifier.predict(texts)
            logits = [[r[f"logit_{i}"] for i in range(3)] for r in predicted]
            validate_logits(logits, len(samples))
            require(all(r["pred_label_id"] == max(range(3), key=line.__getitem__)
                        for r, line in zip(predicted, logits)), f"{model}: prediction differs from argmax")
            for s, r in zip(samples, predicted, strict=True):
                result.append(prediction(s, model, r, "FROZEN_C1", files[checkpoint_manifest]))
            model_meta[model] = {**classifier.provenance, "use_fast": spec["use_fast"],
                                 "tokenizer_is_fast": classifier.tokenizer.is_fast,
                                 "approved_input_authority": spec, "seed": 42, "hardware": hardware,
                                 "deterministic_algorithms": torch.are_deterministic_algorithms_enabled()}
        finally:
            del classifier
            gc.collect()
            if args.device.startswith("cuda"):
                torch.cuda.empty_cache()
    require(verify_model_files(a, files, checkpoint_manifest, root) == expected,
            "Checkpoint/evidence changed during inference")
    return result, model_meta


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf-8", newline="\n")


def installed_packages():
    result = {}
    for package in ("torch", "transformers", "tokenizers", "sentencepiece", "safetensors", "protobuf"):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            result[package] = None
    return result


def run(args, argv):
    started = utc()
    out = args.output_dir.resolve()
    root = args.benchmark_dir.resolve()
    require(not out.exists() and not out.is_relative_to(root), f"Output must be a new directory outside frozen inputs: {out}")
    require(not out.is_relative_to(ROOT / ".git"), "Output must be outside Git internals")
    code = {p: sha256_file(ROOT / p) for p in CODE}
    head = git("rev-parse", "HEAD")
    bench = load_official(root)
    samples = bench.samples
    predictions, metrics, model_meta, pins = [], [], {}, {}
    if args.mode in ("real-smoke", "full"):
        authority = real_settings(args)
        checkpoint_root = authority[3]
        require(not out.is_relative_to(checkpoint_root), "Output must be outside the frozen checkpoint root")
        if args.mode == "real-smoke":
            samples = smoke_rows(samples)
        predictions, model_meta = classifier_predictions(args, samples, authority)
        pins = {str(p): sha for p, sha in authority[1].items()}
    else:
        require(not (args.c1_authority or args.c1_authority_sha256 or args.checkpoint_root),
                "C1 inputs are only used in authorized real modes")
        if args.mode == "synthetic":
            predictions = synthetic(samples)
    if args.mode != "validate-only":
        evaluated = score(samples, predictions, MODEL_IDS)
        require(len(evaluated) == len(MODEL_IDS) * len(TRACKS), "Incomplete model × track comparison coverage")
        if args.mode != "real-smoke":
            metrics = evaluated
    require(all(sha256_file(root / n) == h for n, h in bench.hashes.items()), "Benchmark bytes changed during the run")
    require(all(sha256_file(ROOT / n) == h for n, h in code.items()) and git("rev-parse", "HEAD") == head,
            "Runner code or Git HEAD changed during the run")

    status = {"validate-only": "BENCHMARK_VALIDATED", "synthetic": "SYNTHETIC_QA_PASS",
              "real-smoke": "REAL_SMOKE_PASS", "full": "OFFICIAL_PART1_V2_INFERENCE_PASS"}[args.mode]
    report = {
        "runner_version": RUNNER_VERSION, "benchmark_version": VERSION, "status": status, "mode": args.mode,
        "official_metrics": args.mode == "full", "label_basis": BASIS, "model_ids": list(MODEL_IDS),
        "prediction_count": len(predictions), "comparison_count": len(metrics),
        "benchmark_counts": dict(Counter(s.branch for s in bench.samples)),
        "verified_input_counts": dict(Counter(s.branch for s in samples)),
        "sources_per_track": dict(Counter(s.row["track_id"] for s in samples if s.branch == "CLEAN")),
        "benchmark_strata": bench.strata, "benchmark_directory": str(root), "benchmark_sha256": bench.hashes,
        "c1_approval_and_evidence_sha256": pins, "models": model_meta,
        "code_sha256": code, "git_head": head, "git_branch": git("branch", "--show-current"),
        "device_requested": args.device, "batch_size_requested": args.batch_size, "packages": installed_packages(),
        "python": platform.python_version(), "platform": platform.platform(),
        "argv": argv,
        "started_utc": started, "finished_utc": utc(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".c3-part1-v2-", dir=out.parent) as td:
        stage = Path(td) / "run"
        stage.mkdir()
        if predictions:
            with (stage / "predictions.jsonl").open("x", encoding="utf-8", newline="\n") as f:
                for row in predictions:
                    f.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        if metrics:
            write_json(stage / "metrics.json", metrics)
        report["output_sha256"] = {p.name: sha256_file(p) for p in sorted(stage.iterdir())}
        write_json(stage / "run_manifest.json", report)
        require(not out.exists(), f"Output path appeared during the run: {out}")
        stage.rename(out)
    print(f"{status}: {len(predictions)} predictions; {len(metrics)} comparisons; {out}")


def main(argv=None):
    args_list = sys.argv[1:] if argv is None else list(argv)
    args = parser().parse_args(args_list)
    try:
        command = sys.orig_argv if argv is None else [sys.executable, str(Path(__file__).resolve()), *args_list]
        run(args, command)
        return 0
    except Exception as error:
        print(f"C3_PART1_V2_{args.mode.upper().replace('-', '_')}_BLOCKED: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
