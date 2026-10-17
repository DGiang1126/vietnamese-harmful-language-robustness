"""SMOKE_QA_ONLY: validate existing Generic Builder output and evaluate/load frozen models."""
from __future__ import annotations
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version, PackageNotFoundError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.evaluation.c3_source_balanced_metrics import make_samples, evaluate_predictions, EvaluationError, label_id
from src.models.c3_frozen_inference import FrozenClassifier, MODEL_IDS, sha256_file

HISTORICAL_DEVELOPMENT_BASE_SHA = "a5bd7dbbcd080828171afc17f8f1ebe18e75b7e5"
TMP = ROOT / "tmp/tin_c3_inference_readiness_v1"


def git_provenance():
    """Observe local Git refs without fetching or substituting historical values."""
    result = dict(historical_development_base_sha=HISTORICAL_DEVELOPMENT_BASE_SHA,
                  base_ref="origin/Giang",
                  base_ref_observation="LOCAL_REMOTE_TRACKING_REF_NO_FETCH")
    for field, ref in [("local_head", "HEAD"), ("observed_base_sha", result["base_ref"])]:
        try:
            commit = subprocess.check_output(
                ["git", "--no-optional-locks", "rev-parse", "--verify", ref + "^{commit}"],
                cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
            if not commit:
                raise ValueError("Empty Git commit metadata")
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            result[field] = None
            result[field + "_status"] = "UNAVAILABLE"
            result[field + "_error"] = type(error).__name__
        else:
            result[field] = commit
            result[field + "_status"] = "AVAILABLE"
    return result


def read_csv(path):
    reader = csv.DictReader(io.StringIO(Path(path).read_text(encoding="utf-8-sig"), newline=""))
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise EvaluationError("Missing/duplicate CSV headers")
    rows = list(reader)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise EvaluationError("CSV row/header width mismatch")
    return rows


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=sorted({k for r in rows for k in r}), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=["synthetic", "real"], required=True)
    p.add_argument("--input-kind", choices=["SYNTHETIC", "PILOT_QA_ONLY"], required=True)
    for name in ["canonical", "variants", "selection-manifest", "approved-input", "builder-metadata", "output-dir"]:
        p.add_argument("--" + name, required=True, type=Path)
    p.add_argument("--fixture-predictions", type=Path)
    p.add_argument("--checkpoint-manifest", type=Path)
    p.add_argument("--frozen-root", type=Path)
    p.add_argument("--pilot-evidence", type=Path)
    p.add_argument("--device", default="cpu")
    p.add_argument("--batch-size", type=int, default=16)
    return p


def run(args, *, classifier_factory=FrozenClassifier):
    # Windows checkout may use CRLF; compare the Builder's LF-normalized bytes.
    builder_bytes = (ROOT / "src/data/c3_part1_builder.py").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(builder_bytes).hexdigest() != "e682c6c10df770896423b88d3b58b68ff72251dc9b59d6b8b919ef9c295fbca6":
        raise EvaluationError("Generic Builder differs from observed Giang base; review version before running")
    out = args.output_dir.resolve()
    if not out.is_relative_to(TMP.resolve()) or out == TMP.resolve() or out.exists():
        raise EvaluationError("Use a NEW output directory under tmp/tin_c3_inference_readiness_v1/")
    if args.mode == "synthetic" and args.input_kind != "SYNTHETIC":
        raise EvaluationError("Mock predictions may only use SYNTHETIC input")
    paths = {k: getattr(args, k) for k in ["canonical", "variants", "selection_manifest", "approved_input", "builder_metadata"]}
    if args.input_kind == "PILOT_QA_ONLY":
        if not args.pilot_evidence or not args.pilot_evidence.is_file():
            raise EvaluationError("Pilot smoke requires separate Human Review provenance evidence")
        paths["pilot_evidence"] = args.pilot_evidence
    inputs = {k: sha256_file(v) for k, v in paths.items()}
    metadata = json.loads(args.builder_metadata.read_text(encoding="utf-8"))
    if metadata.get("input_sha256") != inputs["approved_input"]:
        raise EvaluationError("Builder input digest differs from approved-input bytes")
    samples = make_samples(read_csv(args.canonical), read_csv(args.variants),
                           read_csv(args.selection_manifest), read_csv(args.approved_input), metadata)
    checkpoint_manifest = None
    if args.mode == "real":
        if args.fixture_predictions:
            raise EvaluationError("Real smoke cannot use fixture predictions")
        if not args.checkpoint_manifest:
            raise EvaluationError("Real smoke requires a complete frozen manifest")
        checkpoint_manifest = json.loads(args.checkpoint_manifest.read_text(encoding="utf-8"))
        inputs["checkpoint_manifest"] = sha256_file(args.checkpoint_manifest)
    elif not args.fixture_predictions:
        raise EvaluationError("Synthetic mode requires explicitly supplied mock predictions")
    started = datetime.now(timezone.utc).isoformat()
    predictions, model_statuses = [], {}
    if args.mode == "synthetic":
        inputs["fixture_predictions"] = sha256_file(args.fixture_predictions)
        fixture = json.loads(args.fixture_predictions.read_text(encoding="utf-8"))
        fixture_lookup = {}
        for r in fixture:
            key = r.get("model_id"), r.get("sample_id")
            if key in fixture_lookup:
                raise EvaluationError("Duplicate fixture prediction")
            fixture_lookup[key] = label_id(r.get("pred_label_id"))
        expected = {(m, s["sample_id"]) for m in MODEL_IDS for s in samples}
        if set(fixture_lookup) != expected:
            raise EvaluationError("Fixture coverage mismatch")
        for model in MODEL_IDS:
            predictions.extend({**s, "run_id": out.name, "model_id": model,
                                "checkpoint_sha256_manifest": "SYNTHETIC_NO_MODEL",
                                "pred_label_id": fixture_lookup[model, s["sample_id"]],
                                "prediction_origin": "SYNTHETIC"} for s in samples)
            model_statuses[model] = {"status": "SYNTHETIC_MOCK_ONLY"}
    else:
        for model in MODEL_IDS:
            classifier = None
            try:
                classifier = classifier_factory(args.checkpoint_manifest, model, frozen_root=args.frozen_root,
                                                device=args.device, batch_size=args.batch_size)
                pred = classifier.predict([s["input_text"] for s in samples])
                if len(pred) != len(samples):
                    raise EvaluationError("Model returned wrong number of samples")
                predictions.extend({**s, **p, "run_id": out.name, "model_id": model,
                                    "checkpoint_sha256_manifest": inputs["checkpoint_manifest"],
                                    "prediction_origin": "REAL_MODEL" if classifier_factory is FrozenClassifier else "SYNTHETIC_TEST_DOUBLE"}
                                   for s, p in zip(samples, pred))
                model_statuses[model] = {"status": "PASS", "provenance": classifier.provenance}
            except Exception as error:
                model_statuses[model] = {"status": "FAIL", "error_type": type(error).__name__, "error": str(error)}
            finally:
                if classifier is not None:
                    del classifier
                import gc
                gc.collect()
                torch = sys.modules.get("torch")
                if torch and torch.cuda.is_available():
                    torch.cuda.empty_cache()
    failed = any(v["status"] == "FAIL" for v in model_statuses.values())
    # No metric on silently reduced model/source populations.
    metrics = [] if failed else evaluate_predictions(samples, predictions, list(MODEL_IDS))
    if args.mode == "synthetic" or classifier_factory is not FrozenClassifier:
        status = "SYNTHETIC_LOGIC_QA_PASS" if not failed else "SYNTHETIC_LOGIC_QA_FAIL"
    elif failed:
        status = "PARTIAL_REAL_MODEL_SMOKE"
    else:
        approved = checkpoint_manifest.get("baseline_approval") == "VERIFIED_BY_GIANG"
        status = "THREE_MODEL_SMOKE_PASS" if approved else "PROVISIONAL_SMOKE_PASS"
    packages = {}
    for package in ["torch", "transformers", "tokenizers", "numpy", "pytest"]:
        try:
            packages[package] = version(package)
        except PackageNotFoundError:
            packages[package] = "NOT_INSTALLED"
    provenance = git_provenance()
    # Ensure files used for validation have not changed during inference.
    if any(sha256_file(paths[k]) != inputs[k] for k in paths):
        raise EvaluationError("Input bytes changed during smoke")
    if args.checkpoint_manifest and sha256_file(args.checkpoint_manifest) != inputs["checkpoint_manifest"]:
        raise EvaluationError("Checkpoint manifest changed during smoke")
    if args.mode == "real" and classifier_factory is FrozenClassifier and not failed:
        from src.models.c3_frozen_inference import verify_checkpoint
        for model in MODEL_IDS:
            verify_checkpoint(args.checkpoint_manifest, model, args.frozen_root)
    run_manifest = dict(scope="SMOKE_QA_ONLY_NOT_OFFICIAL_C3", status=status,
                        input_kind=args.input_kind, mode=args.mode, model_statuses=model_statuses,
                        builder_version=metadata["builder_version"], selection_version="part1-v1",
                        **provenance,
                        input_sha256=inputs, sample_count=len(samples), source_group_count=len(samples)-len(read_csv(args.variants)),
                        prediction_count=len(predictions), started_utc=started,
                        finished_utc=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
                        packages=packages, command=sys.argv, exit_code=2 if failed else 0,
                        code_sha256={str(p.relative_to(ROOT)): sha256_file(p) for p in [Path(__file__), ROOT / "src/models/c3_frozen_inference.py", ROOT / "src/evaluation/c3_source_balanced_metrics.py", ROOT / "src/data/c3_part1_builder.py"]})
    out.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".smoke-", dir=out.parent))
    try:
        write_csv(staging / "predictions.csv", predictions)
        write_json(staging / "metrics.json", metrics)
        write_json(staging / "smoke_manifest.json", run_manifest)
        hashes = {p.name: sha256_file(p) for p in staging.iterdir()}
        write_json(staging / "output_sha256.json", hashes)
        staging.rename(out)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    print(f"{status}: {len(predictions)} predictions, output={out}")
    return 2 if failed else 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return run(args)
    except Exception as error:
        print(f"SMOKE_QA_FAIL: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
