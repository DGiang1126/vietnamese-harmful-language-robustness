"""Atomic completed shards and strict resume for Part2 runner outputs."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile

from src.evaluation.c3_part2_metrics import _predictions
from src.models.c3_frozen_inference import sha256_file
from src.models.c3_part2_authority import require


SHARD_VERSION = "c3-part2-shard-v1"


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(json_bytes(value)).hexdigest()


def write_bytes(path, payload):
    with Path(path).open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _output_path(output, path):
    require(Path(path).resolve().is_relative_to(Path(output).resolve()), "Output path escapes the persistent run directory")
    return Path(path)


@contextmanager
def writer_lock(output):
    """OS advisory lock released by process exit, including interrupted runs."""
    path = _output_path(output, Path(output) / ".writer.lock")
    stream = path.open("a+b")
    try:
        if path.stat().st_size == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("Output already has an active writer or storage does not support locking") from error
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        stream.close()


def publish_directory(output, destination, payloads):
    """Stage closed/fsynced files on the destination filesystem, then rename.

    Interrupted staging folders are never treated as completed shards. They are
    retained for inspection and ignored on restart. Call under writer_lock.
    """
    output, destination = Path(output), Path(destination)
    _output_path(output, destination)
    staging_root = _output_path(output, output / ".staging")
    staging_root.mkdir(exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    require(not destination.exists(), f"Completed output already exists: {destination}")
    stage = Path(tempfile.mkdtemp(prefix=destination.name + "-", dir=staging_root))
    for name, payload in payloads.items():
        require(Path(name).name == name and name not in (".", ".."), "Invalid staged filename")
        write_bytes(stage / name, payload)
    require(not destination.exists(), f"Completed output appeared during staging: {destination}")
    stage.rename(destination)


def bind_context(output, context, resume):
    target = _output_path(output, Path(output) / "context")
    if target.exists():
        require(resume, "Existing run requires --resume")
        require({p.name for p in target.iterdir()} == {"run_context.json"}, "Incomplete run context")
        require(read_json(_output_path(output, target / "run_context.json")) == context,
                "Resume with changed authority/benchmark/code/runtime/context")
    else:
        allowed = {".staging", ".writer.lock"}
        require(not (set(p.name for p in Path(output).iterdir()) - allowed), "Missing or incomplete run context")
        publish_directory(output, target, {"run_context.json": json_bytes(context)})
    return fingerprint(context)


def shard_name(model, condition):
    return "shard_" + fingerprint([model, condition])


def expected_identities(samples):
    return [{"package_id": s.package_id, "record_id": s.record_id, "input_sha256": s.input_sha256}
            for s in sorted(samples, key=lambda sample: sample.record_key)]


def validate_predictions(samples, rows, models):
    # Reuse Task3's strict prediction validator without computing partial scores.
    expected = {sample.record_key: sample for sample in samples}
    require(len(expected) == len(samples), "Duplicate expected shard record identities")
    return _predictions(rows, expected, tuple(models))


def _shard_contract(context, model, condition, samples):
    return {
        "schema_version": SHARD_VERSION, "status": "COMPLETED",
        "context_sha256": fingerprint(context), "model_id": model, "condition_id": condition,
        "mode": context["mode"], "prediction_origin": context["prediction_origin"],
        "benchmark_sha256": fingerprint(context["benchmark_packages"]),
        "checkpoint_manifest_sha256": context["checkpoint_manifest_sha256"],
        "expected_records_sha256": fingerprint(expected_identities(samples)), "row_count": len(samples),
    }


def _validate_provenance(context, model, provenance):
    contract = context["model_contracts"][model]
    require(provenance.get("verified_contract") == contract, "Shard tokenizer/checkpoint provenance differs from authority")
    observed = provenance.get("observed", {})
    if context["mode"] in ("real-smoke", "full"):
        require(observed.get("checkpoint_sha256_manifest") == contract["checkpoint_manifest_sha256"]
                and observed.get("component_hashes") == contract["component_hashes"]
                and observed.get("tokenizer_class") == contract["tokenizer_class"]
                and observed.get("tokenizer_is_fast") is contract["use_fast"]
                and observed.get("device") == context["execution"]["device"], "Observed shard model/tokenizer provenance mismatch")
        for name in ("snapshot_schema", "tokenizer_contract", "tokenizer_dependencies", "evidence_sha256", "inference_contract"):
            if name in contract:
                require(json_bytes(observed.get(name)) == json_bytes(contract[name]),
                        f"Observed shard C1 V2 {name} mismatch")
    else:
        require(observed == contract, "Synthetic shard provenance mismatch")


def read_shard(output, context, model, condition, samples):
    folder = _output_path(output, Path(output) / "shards" / shard_name(model, condition))
    if not folder.exists():
        return None
    require({p.name for p in folder.iterdir()} == {"predictions.jsonl", "completion_receipt.json"},
            f"Corrupted or incomplete shard: {folder}")
    receipt = read_json(_output_path(output, folder / "completion_receipt.json"))
    contract = _shard_contract(context, model, condition, samples)
    require(all(receipt.get(key) == value for key, value in contract.items()), "Shard has changed or mixed authority/model/benchmark")
    _validate_provenance(context, model, receipt.get("model_provenance", {}))
    payload = _output_path(output, folder / "predictions.jsonl").read_bytes()
    require(hashlib.sha256(payload).hexdigest() == receipt.get("predictions_sha256"), "Corrupted shard output hash")
    require(payload.endswith(b"\n"), "Incomplete shard JSONL record")
    rows = [json.loads(line) for line in payload.decode("utf-8").splitlines()]
    require(len(rows) == len(samples), "Missing or duplicate shard prediction records")
    validate_predictions(samples, rows, (model,))
    return rows, receipt["model_provenance"]


def write_shard(output, context, model, condition, samples, rows, provenance):
    require(len(rows) == len(samples), "Wrong shard prediction count")
    _validate_provenance(context, model, provenance)
    validate_predictions(samples, rows, (model,))
    payload = b"".join((json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode("utf-8") for row in rows)
    receipt = {**_shard_contract(context, model, condition, samples),
               "predictions_sha256": hashlib.sha256(payload).hexdigest(), "model_provenance": provenance}
    target = Path(output) / "shards" / shard_name(model, condition)
    publish_directory(output, target, {"predictions.jsonl": payload, "completion_receipt.json": json_bytes(receipt)})


def merge_shards(output, context, populations):
    """Accept exactly the expected completed model × condition shards."""
    expected = {shard_name(model, condition) for model in context["model_ids"] for condition in populations}
    directory = Path(output) / "shards"
    require(directory.is_dir() and {p.name for p in directory.iterdir()} == expected, "Missing or unexpected completed shard")
    rows, provenance = [], {}
    for model in context["model_ids"]:
        for condition in sorted(populations):
            loaded = read_shard(output, context, model, condition, populations[condition])
            require(loaded is not None, "Missing completed shard")
            values, metadata = loaded
            rows.extend(values)
            provenance[model, condition] = metadata
    rows.sort(key=lambda row: (row["model_id"], row["package_id"], row["record_id"]))
    validate_predictions(tuple(s for samples in populations.values() for s in samples), rows, context["model_ids"])
    return rows, [{"model_id": model, "condition_id": condition, "provenance": metadata}
                  for (model, condition), metadata in sorted(provenance.items())]


def publish_completion(output, context, rows, metrics, report):
    """Publish final outputs only after caller's complete-coverage checks."""
    official = context["mode"] == "full"
    require(report["official_metrics"] is official, "Synthetic/smoke output cannot be marked official")
    require(not official or (context["prediction_origin"] == "FROZEN_C1_V2"
                            and context["owner_approval_sha256"] and context["authority_sha256"]),
            "Missing authority for official output")
    payloads = {}
    if rows:
        payloads["predictions.jsonl"] = b"".join((json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode("utf-8") for row in rows)
    if metrics is not None:
        name = "metrics.json" if official else "synthetic_metrics.json"
        require(context["mode"] in ("synthetic", "full"), "Smoke/validation cannot publish metrics")
        payloads[name] = json_bytes(metrics)
    report = {**report, "context_sha256": fingerprint(context),
              "output_sha256": {name: hashlib.sha256(value).hexdigest() for name, value in payloads.items()}}
    target = _output_path(output, Path(output) / "complete")
    if target.exists():
        previous = read_json(_output_path(output, target / "run_manifest.json"))
        require(previous.get("context_sha256") == fingerprint(context)
                and previous.get("official_metrics") is official and previous.get("status") == report["status"]
                and previous.get("prediction_count") == report["prediction_count"]
                and previous.get("output_sha256") == report["output_sha256"], "Changed or mixed final completion receipt")
        require({p.name for p in target.iterdir()} == set(payloads) | {"run_manifest.json"}, "Incomplete final outputs")
        require(all(sha256_file(_output_path(output, target / name)) == checksum for name, checksum in previous["output_sha256"].items()),
                "Corrupted completed merged output")
        return previous
    payloads["run_manifest.json"] = json_bytes(report)
    publish_directory(output, target, payloads)
    return report
