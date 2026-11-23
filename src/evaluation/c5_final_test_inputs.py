"""Read-only bindings for Final TEST inputs and C5 training publications."""
from collections import Counter
import csv
import json
import math
from pathlib import Path

from src.data import c3_part1_v2_frozen as p1, c3_part2_frozen as p2
from src.models import c5_colab_training_io as io
from src.models.c3_frozen_inference import MODEL_IDS, validate_logits

PARTS = ("original", "part1", "part2")
COUNTS = dict(zip(PARTS, (6680, 12304, 18000)))
TRAINING_MODELS = dict(zip(MODEL_IDS, io.MODELS))
BASELINE = "C1_OPTUNA_V2_20261115_234902_a582dece"
C1_TRANSFER_SHA = "f2b79015c47de1e812b93e39192a42c5ac4ec237381389bcf53eda11ef16e4e8"
C1_DATASET_SHA = "f82fe2efcb3e2f12a91a4e924c3fa2d1309ce61f934eae35ea140e4c3008f8b3"
TRAINING_LOCK_SHA = "43e487bd5ace0cc61c9476ae82df6c3109ae8c1dbda26c5659ac9704b450d119"
PART1_DIR = "PART1_V2_BENCHMARK_FREEZE_20261113_V1"
C3_ARTIFACTS = {
    "part1": ("2b2159951dc3527c57a687bf3c1fa51c0e0529b06a82b79a562859fc4927e3bd",
              "7aa11d3b5639898b24f823f0f0c2edda26a022641f263b5096d8588edd6d4ab0",
              "51b0ec678d3b372e11c943074662c1a00e457694f47179724e25c7d200e9bf5d"),
    "part2": ("a68ca47b7a3a143fbc0abd25d53c84cbd4494f083ce19a2f7d09844de291a145",
              "71580cdb77fb810021373ffca682011c4bed815eb5a4b762e228a1b4747cbac2",
              "62f1c07140a0279cb454519139c4342f2e9a86f6774ab678d62aef67af875da9"),
}
BATCH_SIZES = {"original": 16, "part1": 8, "part2": 8}
PREDICTION_FILES = ("predictions.jsonl", "metrics.json", "run_manifest.json")


def jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def csv_rows(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        io.require(reader.fieldnames == fields, f"Unexpected CSV schema: {path}")
        return list(reader)


def original_inputs(dataset, pin):
    spec = dataset["splits"]["test"]
    table = csv_rows(pin("datasets/test.csv"), ["source_row_index", "free_text", "label_id"])
    raw = jsonl(pin("datasets/test_raw.jsonl"))
    io.require(len(table) == len(raw) == spec["rows"] == COUNTS["original"], "Original TEST count changed")
    samples = []
    for i, (row, raw_row) in enumerate(zip(table, raw, strict=True)):
        text, gold = row["free_text"], int(row["label_id"])
        io.require(row["source_row_index"] == str(i) and type(raw_row["label_id"]) is int and gold in io.LABELS
                   and raw_row == {"free_text": text, "label_id": gold}, "Original TEST row order, text or label changed")
        samples.append({"source_row_index": i, "input_text": text, "gold_label_id": gold, "input_sha256": p1.digest(text)})
    projection = [[r["source_row_index"], r["input_text"], r["gold_label_id"]] for r in samples]
    io.require(io.digest(projection) == spec["canonical_row_sha256"] and
               Counter(str(r[2]) for r in projection) == spec["label_counts"] and
               len(projection) - len({(r[1], r[2]) for r in projection}) == spec["duplicates_retained"],
               "Original TEST ordered projection, duplicates or label counts changed")
    return samples


def load_baseline(c1, freeze, part1_results, part2_results):
    transfer = io.read_json(io.check(c1 / "TRANSFER_MANIFEST.json", C1_TRANSFER_SHA))
    io.require(transfer["run_id"] == BASELINE, "C1 transfer run mismatch")
    files = {r["package_path"]: r for r in transfer["files"]}
    pins = {"C1_transfer_manifest": C1_TRANSFER_SHA}

    def pin(name):
        row = files[name]
        path = io.check(io.safe_relative(c1, name), row["sha256"], row["bytes"])
        pins[name] = row["sha256"]
        return path

    dataset = io.read_json(io.check(pin("datasets/DATASET_MANIFEST.json"), C1_DATASET_SHA))
    original = original_inputs(dataset, pin)
    baseline_original, original_metrics = {}, {}
    for model in MODEL_IDS:
        folder = f"original_test/{'XLM_R' if model == 'XLM-R' else model}"
        rows = csv_rows(pin(f"{folder}/original_test_predictions.csv"), ["source_row_index", "text_sha256", "gold_label", "prediction"])
        io.require(len(rows) == len(original), "Frozen C1 Original predictions do not cover every row")
        labels = []
        for row, sample in zip(rows, original, strict=True):
            io.require(row["source_row_index"] == str(sample["source_row_index"]) and row["text_sha256"] == sample["input_sha256"]
                       and row["gold_label"] == str(sample["gold_label_id"]) and row["prediction"] in ("0", "1", "2"),
                       "Frozen Original prediction lineage differs")
            labels.append(int(row["prediction"]))
        baseline_original[model] = labels
        original_metrics[model] = io.read_json(pin(f"{folder}/original_test_metrics.json"))
        pin(f"{folder}/original_test_confusion_matrix.csv")

    one, two = p1.load_official(freeze / PART1_DIR), p2.load_official(freeze)
    c3, metrics, run_manifests = {}, {}, {}
    for part, root in zip(PARTS[1:], (part1_results, part2_results), strict=True):
        paths = [io.check(root / name, sha) for name, sha in zip(PREDICTION_FILES, C3_ARTIFACTS[part], strict=True)]
        pins.update({f"C3_{part}/{name}": sha for name, sha in zip(PREDICTION_FILES, C3_ARTIFACTS[part], strict=True)})
        c3[part], metrics[part], manifest = jsonl(paths[0]), io.read_json(paths[1]), io.read_json(paths[2])
        run_manifests[part] = manifest
        io.require(manifest["official_metrics"] is True and len(c3[part]) == manifest["prediction_count"] == len(MODEL_IDS) * COUNTS[part],
                   f"C3 {part} prediction coverage or authority differs")
    o1, o2 = (run_manifests[key] for key in PARTS[1:])
    two_files = {Path(r.path).relative_to(freeze.resolve()).as_posix(): (r.sha256, r.size) for r in two.verified_files}
    expected_two = {"/".join(Path(r["path"]).parts[-2:]): (r["sha256"], r["bytes"]) for r in o2["verified_input_files"]}
    io.require(one.hashes == o1["benchmark_sha256"] and two_files == expected_two and len(one.samples) == COUNTS["part1"]
               and len(two.samples) == COUNTS["part2"] and two.quartet_count == 4500 and len(two.by_condition) == 10,
               "C3 frozen benchmark differs from the inputs used for C1 predictions")
    weights = {model: transfer["models"][model]["sha256"] for model in MODEL_IDS}
    for model, detail in o1["models"].items():
        folder = "XLM_R" if model == "XLM-R" else model
        io.require(detail["component_hashes"][f"{folder}/best_model/model.safetensors"] == weights[model], "C3 used a different C1 checkpoint")
    io.require(set(o1["models"]) == set(MODEL_IDS) and len(o2["models"]) == 30, "C3 model provenance coverage differs")
    for row in o2["models"]:
        model = row["model_id"]
        folder = "XLM_R" if model == "XLM-R" else model
        io.require(row["provenance"]["observed"]["component_hashes"][f"{folder}/best_model/model.safetensors"] == weights[model],
                   "C3 Part2 used a different C1 checkpoint")
    pins.update({f"C3_{PART1_DIR}/{name}": sha for name, sha in one.hashes.items()})
    pins.update({f"C3_{name}": sha for name, (sha, _) in two_files.items()})
    return {"samples": {"original": original, "part1": one.samples, "part2": two.samples}, "part2": two,
            "baseline_predictions": {"original": baseline_original, **c3}, "baseline_metrics": {"original": original_metrics, **metrics},
            "pins": pins, "c1_weights": weights, "tokenizers": {m: o1["models"][m]["tokenizer_contract"] for m in MODEL_IDS},
            "runtime_packages": o1["models"][MODEL_IDS[0]]["runtime_packages"],
            "tokenizer_dependencies": o1["models"][MODEL_IDS[0]]["tokenizer_dependencies"]}


def logits(row):
    values = [row[f"logit_{i}"] for i in range(3)]
    io.require(all(type(v) in (int, float) for v in values), "Invalid prediction logits type")
    validate_logits([values], 1)
    io.require(type(row["pred_label_id"]) is int and row["pred_label_id"] == max(range(3), key=values.__getitem__), "Logits/argmax mismatch")


def selection(result, identity, weight_sha):
    epochs, chosen = result["epochs"], result["selected"]
    steps = list(range(identity["steps_per_epoch"], identity["planned_steps"] + 1, identity["steps_per_epoch"]))
    io.require([r["step"] for r in epochs] == steps and steps[-1] == identity["planned_steps"]
               and all(type(r["eval_macro_f1"]) in (int, float) and math.isfinite(r["eval_macro_f1"]) and 0 <= r["eval_macro_f1"] <= 1 for r in epochs),
               "Missing or invalid Original DEV epoch selection evidence")
    io.require(chosen == max(epochs, key=lambda r: r["eval_macro_f1"]) and result["selected_weight_sha256"] == weight_sha,
               "Publication differs from the previously selected Original DEV best weights")
    return chosen


def publication_group(group, root, strategy, contract, *, metadata_only=False):
    io.require(set(group["models"]) == set(MODEL_IDS), f"{strategy} needs three actual published models")
    sequence_path = io.check(io.safe_relative(root, group["sequence"]), group["sequence_sha256"])
    sequence = io.read_json(sequence_path)
    request = sequence["request"]
    io.require(sequence["status"] == "SEQUENCE_TRAINING_COMPLETE" and request["run_id"] == group["run_id"]
               and request["strategy"] == strategy and request["owner"] == io.STRATEGY_OWNER[strategy] and request["mode"] == "full"
               and request["models"] == list(io.MODELS), f"{strategy} sequence scope differs")
    dist = io.read_json(io.check(io.safe_relative(root, group["distribution"]), request["manifest_sha256"]))
    io.require(dist["contract_sha256"] == io.CONTRACT_SHA and dist["environment_lock_sha256"] == TRAINING_LOCK_SHA,
               "Training distribution has a different accepted contract or runtime lock")
    result = {}
    for model in MODEL_IDS:
        key = TRAINING_MODELS[model]
        binding = group["models"][model]
        run = io.safe_relative(root, binding["run_dir"])
        marker_path = io.check(run / "TRAINING_COMPLETE.json", binding["receipt_sha256"])
        marker = io.read_json(marker_path)
        identity, files, tag = (marker[k] for k in ("identity", "files", "publication"))
        args, profile, profile_sha = io.training_profile(contract, key)
        expected = {"mode": "full", "model": key, "owner": request["owner"], "run_id": group["run_id"], "strategy": strategy,
                    "contract_sha256": io.CONTRACT_SHA, "dataset_sha256": io.TRAIN_PINS[strategy][0], "original_dev_sha256": io.DEV_SHA,
                    "environment_lock_sha256": TRAINING_LOCK_SHA,
                    "train_rows": 30060, "dev_rows": 2672, "seed": args["seed"], "data_seed": args["data_seed"],
                    "model_profile_sha256": profile_sha, "training_config_sha256": io.digest(args), "pretrained_revision": profile["pretrained_revision"],
                    "planned_steps": profile["training"]["optimizer_steps_planned"], "steps_per_epoch": profile["training"]["optimizer_steps_per_epoch_planned"]}
        seq = sequence["models"][key]
        io.require(marker["schema"] == "c5-colab-v3-completion" and marker["mode"] == "full" and tag.startswith("publication-")
                   and all(identity.get(k) == v for k, v in expected.items()) and seq["identity"] == identity
                   and seq["status"] in ("ALREADY_VERIFIED", "TRAINING_COMPLETE") and seq["receipt_sha256"] == binding["receipt_sha256"]
                   and seq["inventory_sha256"] == marker["inventory_sha256"], f"{strategy}/{model}: training publication identity differs")
        folder = io.safe_relative(run, f"publications/{tag}")
        io.require(seq["publication"] in (f"publications/{tag}", folder.relative_to(root).as_posix()), "Sequence publication address differs")
        io.check(folder / "TRAINING_COMPLETE.json", binding["receipt_sha256"])
        sums = io.check(folder / "SHA256SUMS.txt", marker["inventory_sha256"])
        io.require(sums.read_bytes() == io.checksum_text(files), "Publication inventory differs")

        def component(name):
            spec = files[name]
            return io.check(io.safe_relative(folder, name), spec["sha256"], spec["bytes"])

        weight_sha = binding["best_weight_sha256"]
        io.require(files["best_model/model.safetensors"]["sha256"] == weight_sha, "Best-model pin differs from completion marker")
        chosen = selection(io.read_json(component("checkpoint_selection.json")), identity, weight_sha)
        io.require(io.read_json(component("dev_evaluation/metrics.json"))["macro_f1"] == chosen["eval_macro_f1"], "Original DEV publication recheck differs")
        io.require(io.read_json(component("qa/resume_and_readback.json"))["original_dev_recheck"] == "PASS", "DEV recheck evidence missing")
        if "qa/rc2_rescue.json" in files:
            rescue = io.read_json(component("qa/rc2_rescue.json"))
            io.require(rescue["original_dev_recheck"] == "PASS" and rescue["best_weight_sha256"] == weight_sha
                       and rescue["training_updates_in_rescue"] == 0 and rescue["target_distribution_sha256"] == request["manifest_sha256"]
                       and all(rescue[f"target_{k}"] == dist[k] for k in ("code_sha256", "notebook_sha256")),
                       "Rescue publication evidence differs")
        else:
            io.require(all(identity[k] == dist[k] for k in ("code_sha256", "notebook_sha256")), "Published training release differs from sequence")
        cfg = io.read_json(component("best_model/config.json"))
        io.require(cfg["id2label"] == {str(k): v for k, v in io.LABELS.items()} and cfg["label2id"] == {v: k for k, v in io.LABELS.items()},
                   "Published classifier label mapping differs")
        model_files = {name.removeprefix("best_model/"): spec for name, spec in files.items() if name.startswith("best_model/")}
        required = {"model.safetensors", "config.json", *profile["tokenizer"]["asset_sha256"]}
        io.require(required <= model_files.keys() <= required | {"training_args.bin"}, "Incomplete or unexpected published weights/tokenizer bundle")
        core = {"vocab.txt", "bpe.codes"} if model == "PhoBERT" else {"sentencepiece.bpe.model"}
        io.require(all(model_files[n]["sha256"] == profile["tokenizer"]["asset_sha256"][n] for n in core), "Frozen tokenizer vocabulary differs")
        for name in required - {"model.safetensors", "config.json"}:
            component(f"best_model/{name}")
        if not metadata_only:
            io.require({p.name for p in (folder / "best_model").iterdir()} == model_files.keys(), "Unmanifested model or tokenizer component")
            component("best_model/model.safetensors")
        result[model] = {"folder": folder / "best_model", "files": {n: model_files[n] for n in sorted(required)},
                         "identity": identity, "best_step": chosen["step"], "original_dev_macro_f1": chosen["eval_macro_f1"],
                         "receipt_sha256": binding["receipt_sha256"], "best_weight_sha256": weight_sha,
                         "sequence_sha256": group["sequence_sha256"], "training_distribution_sha256": request["manifest_sha256"]}
    return result
