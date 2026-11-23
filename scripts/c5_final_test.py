"""Validate inputs, predict with six published C5 classifiers, or score the grid."""
import argparse
import gc
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.c3_part1_v2_inference import prediction as part1_row
from src.evaluation import c5_final_test_inputs as inputs, c5_final_test_scoring as scoring
from src.models import c5_colab_training_io as io
from src.models.c3_c1_v2_adapter import verify_loaded_tokenizer, verify_runtime
from src.models.c3_frozen_inference import FrozenClassifier, tokenizer_compat_kwargs
from src.models.c3_part2_shards import bind_context, json_bytes, publish_directory, writer_lock

SCHEMA = "c5-final-test-v1"
STRATEGIES = ("C5_A", "C5_B")


class C5Classifier(FrozenClassifier):
    def __init__(self, checkpoint, tokenizer_contract, batch_size):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer, set_seed

        folder = checkpoint["folder"]
        for name, spec in checkpoint["files"].items():
            io.check(io.safe_relative(folder, name), spec["sha256"], spec["bytes"])
        config = io.read_json(folder / "tokenizer_config.json")
        self.tokenizer = AutoTokenizer.from_pretrained(folder, use_fast=False, local_files_only=True,
                                                       trust_remote_code=False, **tokenizer_compat_kwargs(config))
        verify_loaded_tokenizer(self.tokenizer, tokenizer_contract)
        set_seed(42)
        model, loading = AutoModelForSequenceClassification.from_pretrained(folder, local_files_only=True,
                                  trust_remote_code=False, use_safetensors=True, output_loading_info=True)
        io.require(not any(loading.get(k) for k in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs"))
                   and model.config.id2label == io.LABELS and model.config.num_labels == 3
                   and len(self.tokenizer) <= model.get_input_embeddings().num_embeddings, "Published model load or label mapping differs")
        self.torch, self.device, self.batch_size, self.max_length = torch, "cuda:0", batch_size, 128
        self._c1_v2_slow = True  # Use the frozen predict method's FP32/no-autocast path.
        self.model = model.float().to(self.device).eval()


def row_for(part, sample, model, value, receipt):
    if part == "original":
        return {"model_id": model, **sample, **value}
    if part == "part1":
        return part1_row(sample, model, value, "C5_PUBLISHED_ORIGINAL_DEV_SELECTED", receipt)
    return {"model_id": model, "package_id": sample.package_id, "record_id": sample.record_id,
            "input_sha256": sample.input_sha256, **value}


def validate_rows(rows, part, samples, model, receipt):
    io.require(len(rows) == len(samples), "Completed prediction shard count mismatch")
    for row, sample in zip(rows, samples, strict=True):
        inputs.logits(row)
        value = {key: row[key] for key in ("pred_label_id", "logit_0", "logit_1", "logit_2")}
        io.require(row == row_for(part, sample, model, value, receipt), "Completed prediction shard changed frozen row identity")


def shard_path(output, strategy, model, part):
    return output / "predictions" / strategy / model / part


def shard_metadata(context, strategy, model, part, count, sha, receipt):
    return {"schema": SCHEMA, "context_sha256": io.digest(context), "strategy": strategy, "model_id": model, "benchmark": part,
            "rows": count, "predictions_sha256": sha, "checkpoint_receipt_sha256": receipt}


def verify_shard(output, context, data, published, strategy, model, part):
    path = shard_path(output, strategy, model, part)
    io.require({p.name for p in path.iterdir()} == {"predictions.jsonl", "manifest.json"}, "Incomplete or extra shard evidence")
    predictions = io.safe_relative(output, (path / "predictions.jsonl").relative_to(output).as_posix())
    receipt = published[strategy][model]["receipt_sha256"]
    samples = data["samples"][part]
    manifest = io.read_json(path / "manifest.json")
    io.require(manifest == shard_metadata(context, strategy, model, part, len(samples), io.sha(predictions), receipt), "Prediction shard pins differ")
    rows = inputs.jsonl(predictions)
    validate_rows(rows, part, samples, model, receipt)
    return rows, manifest["predictions_sha256"]


def write_shard(output, context, data, published, strategy, model, part, classifier):
    samples = data["samples"][part]
    receipt = published[strategy][model]["receipt_sha256"]
    classifier.batch_size = inputs.BATCH_SIZES[part]
    classifier.torch.use_deterministic_algorithms(part != "original")
    text = [s["input_text"] if part == "original" else s.input_text for s in samples]
    predictions = classifier.predict(text)
    rows = [row_for(part, sample, model, value, receipt) for sample, value in zip(samples, predictions, strict=True)]
    validate_rows(rows, part, samples, model, receipt)
    payload = b"".join((json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode("utf-8") for row in rows)
    meta = shard_metadata(context, strategy, model, part, len(rows), sha256(payload).hexdigest(), receipt)
    publish_directory(output, shard_path(output, strategy, model, part), {"predictions.jsonl": payload, "manifest.json": json_bytes(meta)})


def static_context(data, published, bindings):
    code = ("scripts/c5_final_test.py", "scripts/c3_part1_v2_inference.py", "src/evaluation/c5_final_test_inputs.py",
            "src/evaluation/c5_final_test_scoring.py", "src/evaluation/c3_part1_v2_metrics.py", "src/evaluation/c3_part2_metrics.py",
            "src/evaluation/c3_source_balanced_metrics.py", "src/data/c3_part1_v2_frozen.py", "src/data/c3_part2_frozen.py",
            "src/models/c3_frozen_inference.py", "src/models/c3_c1_v2_adapter.py", "src/models/c3_part2_shards.py",
            "src/models/c5_colab_training_io.py")
    return {"schema": SCHEMA, "baseline": inputs.BASELINE, "frozen_sources_sha256": data["pins"], "counts_per_model": inputs.COUNTS,
            "bindings_sha256": bindings, "c1_weights_sha256": data["c1_weights"], "code_sha256": {p: io.sha(ROOT / p) for p in code},
            "models": {s: {m: {k: v for k, v in item.items() if k != "folder"} for m, item in group.items()} for s, group in published.items()},
            "inference": {"dtype": "float32", "autocast": False, "tf32": False, "seed": 42, "max_length": 128, "use_fast": False,
                          "text": "exact frozen text", "batch_size_by_benchmark": inputs.BATCH_SIZES,
                          "deterministic_algorithms_by_benchmark": {"original": False, "part1": True, "part2": True}}}


def hardware(data):
    import platform

    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    io.require(os.environ["CUBLAS_WORKSPACE_CONFIG"] in (":4096:8", ":16:8"), "Incompatible deterministic CUDA workspace config")
    import torch

    verify_runtime(data)
    io.require(torch.cuda.is_available() and torch.cuda.device_count() == 1, "Exactly one CUDA device is required")
    torch.set_float32_matmul_precision("highest")
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    return {"python": platform.python_version(), "gpu": torch.cuda.get_device_name(0), "cuda": torch.version.cuda,
            "cudnn": torch.backends.cudnn.version(), "cublas_workspace_config": os.environ["CUBLAS_WORKSPACE_CONFIG"],
            "packages": {k: importlib.metadata.version(k) for k in data["runtime_packages"] | data["tokenizer_dependencies"]}}


def infer(output, context, data, published, resume):
    output.mkdir(parents=True, exist_ok=True)
    with writer_lock(output):
        bind_context(output, context, resume)
        for strategy in STRATEGIES:
            for model in inputs.MODEL_IDS:
                pending = []
                for part in inputs.PARTS:
                    if shard_path(output, strategy, model, part).exists():
                        verify_shard(output, context, data, published, strategy, model, part)
                    else:
                        pending.append(part)
                if not pending:
                    continue
                classifier = C5Classifier(published[strategy][model], data["tokenizers"][model], inputs.BATCH_SIZES[pending[0]])
                try:
                    for part in pending:
                        write_shard(output, context, data, published, strategy, model, part, classifier)
                        verify_shard(output, context, data, published, strategy, model, part)
                        print(f"Verified {strategy} / {model} / {part}", flush=True)
                finally:
                    torch = classifier.torch
                    del classifier
                    gc.collect()
                    torch.cuda.empty_cache()


def score(output, static, data, published, baseline):
    with writer_lock(output):
        context = io.read_json(output / "context/run_context.json")
        io.require({k: v for k, v in context.items() if k != "hardware"} == static, "Score context differs from the inference run")
        predictions, pins = {}, {}
        for strategy in STRATEGIES:
            predictions[strategy] = {}
            for model in inputs.MODEL_IDS:
                predictions[strategy][model] = {}
                for part in inputs.PARTS:
                    rows, pin = verify_shard(output, context, data, published, strategy, model, part)
                    predictions[strategy][model][part] = rows
                    pins[f"{strategy}/{model}/{part}"] = pin
        scores = {"C1": baseline, **{s: scoring.score_c5(data, predictions[s]) for s in STRATEGIES}}
        rows = [row for s, results in scores.items() for row in scoring.flat_metrics(s, results)]
        keys = ("model_id", "benchmark", "cohort", "metric")
        table = ["| Model | C1 | C5-A | C5-B |", "|---|---:|---:|---:|"]
        for model in inputs.MODEL_IDS:
            values = " | ".join(f"{scores[s]['original'][model]['macro_f1']:.6f}" for s in ("C1", *STRATEGIES))
            table.append(f"| {model} | {values} |")
        summary = ("# C5 Final TEST\n\n## Original TEST Macro-F1 on 6,680 rows\n\n" + "\n".join(table) +
                   "\n\nPart1 reports eight source-balanced tracks. Part2 reports ten matched severity conditions. "
                   "See `metrics.json` and `comparisons.csv` for cohort metrics and signed differences.\n")
        payload = {"metrics.json": json_bytes(scores), "metrics.csv": scoring.csv_bytes(("strategy", *keys, "value"), rows),
                   "comparisons.csv": scoring.csv_bytes(("left", "right", *keys, "left_value", "right_value", "signed_delta",
                                                          "original_macro_f1_cost", "robustness_drop_reduction"), scoring.comparisons(rows)),
                   "summary.md": summary.encode()}
        payload["integrity_manifest.json"] = json_bytes({"context": context, "prediction_sha256": pins,
                                                        "output_sha256": {k: sha256(v).hexdigest() for k, v in payload.items()}})
        payload["SHA256SUMS.txt"] = "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(payload.items())).encode()
        target = output / "scoring"
        if target.exists():
            io.require({p.name for p in target.iterdir()} == payload.keys() and all((target / k).read_bytes() == v for k, v in payload.items()),
                       "Existing scoring release differs. It was preserved")
        else:
            publish_directory(output, target, payload)


def main():
    import yaml

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("validate", "infer", "score"), default="validate")
    for name in ("registry", "c1-root", "c3-freeze-root", "c3-part1-results", "c3-part2-results", "c5a-root"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("c5b-root", "c5b-binding", "output"):
        parser.add_argument(f"--{name}", type=Path)
    parser.add_argument("--metadata-only", action="store_true", help="Validate-only: check publication metadata and tokens, without reading model weight bytes")
    parser.add_argument("--resume", action="store_true", help="Resume the same inference run, verifying and reusing completed shards")
    args = parser.parse_args()
    registry = io.read_json(args.registry)
    io.require(registry["schema"] == SCHEMA and registry["c5_b"] is None, "Use the prepared registry and a separate explicit C5-B binding")
    has_b = args.c5b_binding is not None and args.c5b_root is not None
    io.require((args.c5b_binding is None) == (args.c5b_root is None), "Supply both actual C5-B delivery arguments")
    io.require(args.mode == "validate" or (has_b and args.output is not None and not args.metadata_only),
               "Final TEST execution requires verified actual C5-B delivery, all six weight files and a distinct output path")
    if args.output is not None:
        protected = [args.c1_root, args.c3_freeze_root, args.c3_part1_results, args.c3_part2_results, args.c5a_root, args.c5b_root]
        out = args.output.resolve()
        io.require(all(not (out.is_relative_to(p.resolve()) or p.resolve().is_relative_to(out)) for p in protected if p is not None),
                   "Output overlaps evaluation inputs")
        args.output = out
    contract = yaml.safe_load(io.check(args.c5a_root / "configs" / io.CONTRACT, io.CONTRACT_SHA).read_bytes())
    data = inputs.load_baseline(args.c1_root, args.c3_freeze_root, args.c3_part1_results, args.c3_part2_results)
    baseline = scoring.baseline_scores(data)
    bindings = {"C5_A": io.sha(args.registry)}
    publication_inputs = [("C5_A", registry["c5_a"], args.c5a_root)]
    if has_b:
        delivery = io.read_json(args.c5b_binding)
        io.require(delivery["schema"] == "c5-final-test-c5b-delivery-v1", "Unknown actual C5-B delivery schema")
        publication_inputs.append(("C5_B", delivery, args.c5b_root))
        bindings["C5_B"] = io.sha(args.c5b_binding)
    published = {s: inputs.publication_group(group, root, s, contract, metadata_only=args.metadata_only) for s, group, root in publication_inputs}
    if args.mode == "validate":
        validation = {"status": "FINAL_TEST_PREPARED_NOT_EXECUTED", "rows_per_model": inputs.COUNTS, "frozen_c1_predictions_reconciled": True,
                      "weights_rehashed": not args.metadata_only, "c5_b": "VERIFIED" if has_b else "PENDING_ACTUAL_DELIVERY",
                      "publications": {s: {m: {k: p[k] for k in ("best_step", "original_dev_macro_f1", "best_weight_sha256", "receipt_sha256")}
                                          for m, p in group.items()} for s, group in published.items()}}
        print(json.dumps(validation, ensure_ascii=False, indent=2))
        return
    static = static_context(data, published, bindings)
    if args.mode == "infer":
        infer(args.output, {**static, "hardware": hardware(data)}, data, published, args.resume)
    else:
        score(args.output, static, data, published, baseline)


if __name__ == "__main__":
    main()
