"""C5-B prediction identity, immutable shard resume and completion readback."""
from itertools import islice, zip_longest
import math
import os
from pathlib import Path
import tempfile

from src.data.c5b_colab_inputs import PARTS, checked_json, digest, json_bytes, pin, require, records
from src.models.c3_frozen_inference import MODEL_IDS, sha256_file
from src.models.c3_part2_shards import bind_context, publish_directory, read_json, write_bytes, writer_lock


PREDICTION_FIELDS = {"pred_label_id", "logit_0", "logit_1", "logit_2"}
COMPLETION = "completion_manifest.json"


def select_ids(populations, selection=None):
    if selection is None:
        return {part: tuple(pop.offsets) for part, pop in populations.items()}
    require(selection["schema"] == "c5b-colab-smoke-selection-v1"
            and set(selection["groups"]) == set(PARTS)
            and type(selection["max_logical_records"]) is int, "Invalid smoke selection schema")
    chosen = {}
    for part, pop in populations.items():
        rows = selection["groups"][part]
        require(isinstance(rows, list) and rows and all(isinstance(r, list) and len(r) == 2
                                                      and all(isinstance(x, str) for x in r) for r in rows),
                "Smoke must include explicit complete Part1 and Part2 groups")
        keys = {tuple(r) for r in rows}
        require(len(rows) == len(keys) and keys <= pop.groups.keys(), "Unknown or duplicate smoke grouping key")
        chosen[part] = tuple(rid for key, ids in pop.groups.items() if key in keys for rid in ids)
        require(0 < len(chosen[part]) < len(pop.offsets), "Smoke cannot execute an entire official population")
    require(sum(map(len, chosen.values())) <= selection["max_logical_records"], "Smoke exceeds approved bound")
    return chosen


def validate_prediction(result):
    require(set(result) == PREDICTION_FIELDS, "Unexpected prediction fields")
    logits = [result[f"logit_{i}"] for i in range(3)]
    label = result["pred_label_id"]
    require(all(type(x) in (int, float) and math.isfinite(x) for x in logits)
            and type(label) is int and 0 <= label <= 2 and label == max(range(3), key=logits.__getitem__),
            "Nonfinite logits, out-of-range label or argmax mismatch")


def predict_rows(classifier, model, originals):
    results = classifier.predict([r["input_text"] for r in originals])
    require(len(results) == len(originals), "Classifier returned wrong batch size")
    predictions = []
    for original, result in zip(originals, results, strict=True):
        validate_prediction(result)
        predictions.append({**original, "model_id": model, **result})
    return predictions


def check_rows(actual, originals, model):
    for row, original in zip_longest(actual, originals):
        require(row is not None and original is not None and row.get("model_id") == model,
                "Missing, extra or mis-keyed prediction")
        validate_prediction({k: row[k] for k in PREDICTION_FIELDS})
        metadata = {k: v for k, v in row.items() if k != "model_id" and k not in PREDICTION_FIELDS}
        require(json_bytes(metadata) == json_bytes(original), "Prediction record order or official metadata changed")


def shard_specs(ids, chunk_records):
    return {f"{model}__{part}__{start:06d}": (model, part, ids[part][start:start + chunk_records])
            for model in MODEL_IDS for part in PARTS for start in range(0, len(ids[part]), chunk_records)}


def read_shard(path, spec, context_sha, population):
    model, part, ids = spec
    require(path.is_dir() and not path.is_symlink()
            and {p.name for p in path.iterdir()} == {"shard_manifest.json", "predictions.jsonl"}
            and all(p.is_file() and not p.is_symlink() for p in path.iterdir()), "Invalid completed shard directory")
    payload = path / "predictions.jsonl"
    manifest = read_json(path / "shard_manifest.json")
    require(manifest == shard_manifest(context_sha, model, part, ids, sha256_file(payload)),
            "Completed shard pins changed")
    check_rows((r for _, r in records(payload)), population.read(ids), model)
    return payload


def shard_manifest(context_sha, model, part, ids, payload_sha):
    return {"schema": "c5b-colab-prediction-shard-v1", "context_sha256": context_sha, "model_id": model, "part": part,
            "rows": len(ids), "record_ids_sha256": digest(json_bytes(ids)), "predictions_sha256": payload_sha}


def prediction_files(path, populations, ids, manifest):
    require(set(manifest["files"]) == {f"predictions_{p}.jsonl" for p in PARTS}, "Missing or extra final namespaces")
    require(not path.is_symlink() and {p.name for p in path.iterdir()} == set(manifest["files"]) | {COMPLETION, "SHA256SUMS.txt"}
            and all(p.is_file() and not p.is_symlink() for p in path.iterdir()), "Invalid completion directory")
    expected_counts = {p: len(ids[p]) for p in PARTS}
    require(manifest["schema"] == "c5b-colab-completion-v1" and manifest["status"] == "COMPLETE"
            and manifest["model_ids"] == list(MODEL_IDS) and manifest["records_per_model"] == expected_counts
            and manifest["prediction_rows"] == sum(expected_counts.values()) * len(MODEL_IDS)
            and manifest["ordered_ids_sha256"] == {p: digest(json_bytes(ids[p])) for p in PARTS}, "Output grid manifest mismatch")
    expected_sums = {name: spec["sha256"] for name, spec in manifest["files"].items()}
    expected_sums[COMPLETION] = sha256_file(path / COMPLETION)
    require((path / "SHA256SUMS.txt").read_bytes() == checksum_bytes(expected_sums), "Final checksums differ")
    for part in PARTS:
        name = f"predictions_{part}.jsonl"
        spec = manifest["files"][name]
        rows = iter(records(pin(path / name, spec["sha256"], spec["bytes"])))
        for model in MODEL_IDS:
            check_rows((r for _, r in islice(rows, len(ids[part]))), populations[part].read(ids[part]), model)
        require(next(rows, None) is None, f"Extra predictions in {name}")


def checksum_bytes(pins):
    return "".join(f"{checksum}  {name}\n" for name, checksum in sorted(pins.items())).encode("utf-8")


def publish_completion(output, context, payloads, populations, ids):
    target = output / "complete"
    require(not target.exists(), "Already published completion")
    staging_parent = output / ".staging"
    staging_parent.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="complete-", dir=staging_parent))
    files = {}
    for part in PARTS:
        name = f"predictions_{part}.jsonl"
        path = stage / name
        with path.open("xb") as out:
            for shard in payloads[part]:
                with shard.open("rb") as stream:
                    for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
                        out.write(block)
            out.flush()
            os.fsync(out.fileno())
        files[name] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
    manifest = {"schema": "c5b-colab-completion-v1", "status": "COMPLETE", "context": context, "files": files,
                "model_ids": list(MODEL_IDS), "records_per_model": {p: len(ids[p]) for p in PARTS},
                "ordered_ids_sha256": {p: digest(json_bytes(ids[p])) for p in PARTS},
                "prediction_rows": len(MODEL_IDS) * sum(map(len, ids.values()))}
    write_bytes(stage / COMPLETION, json_bytes(manifest))
    write_bytes(stage / "SHA256SUMS.txt", checksum_bytes({**{n: s["sha256"] for n, s in files.items()},
                                                         COMPLETION: sha256_file(stage / COMPLETION)}))
    prediction_files(stage, populations, ids, manifest)
    stage.rename(target)
    return manifest


def execute_grid(output, context, populations, ids, factory, *, resume=False, reverify=None):
    require(not output.is_symlink(), "Unexpected run root symlink")
    require(not resume or (output / "context").is_dir(), "Resume requires an existing run context")
    output.mkdir(exist_ok=True)
    with writer_lock(output):
        context_sha = bind_context(output, context, resume)
        require(all(not p.is_symlink() for p in output.iterdir()), "Unexpected run entry symlink")
        expected = shard_specs(ids, context["compatibility"]["chunk_records"])
        shards = output / "shards"
        shards.mkdir(exist_ok=True)
        committed = {p.name: p for p in shards.iterdir()}
        require(committed.keys() <= expected.keys(), "Unexpected completed shard key")
        for name, path in committed.items():
            spec = expected[name]
            read_shard(path, spec, context_sha, populations[spec[1]])
        target = output / "complete"
        if target.exists():
            require(committed.keys() == expected.keys(), "Completion has incomplete shard grid")
            manifest = read_json(target / COMPLETION)
            require(manifest["context"] == context, "Completed output context mismatch")
            prediction_files(target, populations, ids, manifest)
            if reverify is not None:
                reverify()
            return manifest
        for model in MODEL_IDS:
            pending = [(name, spec) for name, spec in expected.items() if spec[0] == model and name not in committed]
            if not pending:
                continue
            classifier = factory(model)
            for name, spec in pending:
                _, part, keys = spec
                originals = list(populations[part].read(keys))
                rows = predict_rows(classifier, model, originals)
                check_rows(rows, originals, model)
                payload = b"".join(json_bytes(r) for r in rows)
                manifest = shard_manifest(context_sha, model, part, keys, digest(payload))
                target_shard = shards / name
                publish_directory(output, target_shard, {"predictions.jsonl": payload, "shard_manifest.json": json_bytes(manifest)})
                read_shard(target_shard, spec, context_sha, populations[part])
            del classifier
        paths = {part: [shards / name / "predictions.jsonl" for name, spec in expected.items() if spec[1] == part] for part in PARTS}
        if reverify is not None:
            reverify()
        return publish_completion(output, context, paths, populations, ids)


def verify_completion(path, completion_sha, bundle_sha, populations, selection_path=None):
    manifest = checked_json(path / COMPLETION, completion_sha)
    context = manifest["context"]
    require(context["compatibility"]["bundle_manifest_sha256"] == bundle_sha and context["mode"] in {"full", "real-smoke"},
            "Completion refers to another bundle or scope")
    selection = None
    if context["mode"] == "real-smoke":
        require(selection_path is not None, "Smoke readback needs its pinned selection")
        selection = checked_json(selection_path, context["smoke_selection_sha256"])
    else:
        require(selection_path is None, "Full readback must use all official data")
    prediction_files(path, populations, select_ids(populations, selection), manifest)
    return manifest
