"""Fail-closed Manual GO for the RC2 Colab kit. Drive custody establishes authority."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from uuid import uuid4

from src.models import c5_colab_training_io as io

DRIVE_ROOT = "KLTN_C5_RC2"
DIST = "c5_full_training_rc2_distribution.json"
SEQUENCES = "reports/full_rc2_sequences"
GRANT_SCHEMA = "c5-full-training-manual-go-rc2"
AUTHORIZATIONS = "reports/full_rc2_authorizations"


def confirm(request):
    expected = f"GO {request['owner']} {request['strategy']} {request['run_id']}"
    io.require(request.get("manual_go") == expected, f"FULL_TRAINING_OWNER_GO_PENDING: enter exactly {expected}")
    return expected


def scope(request, manifest):
    owner, strategy, run_id = (request[key] for key in ("owner", "strategy", "run_id"))
    io.validate_controls(strategy, io.MODELS[0], "full", owner, run_id)
    io.require(run_id.startswith("v3-") and request["models"] == list(io.MODELS), "Manual GO must cover the accepted three-model sequence and RUN_ID")
    io.require(manifest["contract_sha256"] == io.CONTRACT_SHA, "Manual GO contract differs from the frozen contract")
    return {"schema": GRANT_SCHEMA, "owner": owner, "strategy": strategy, "run_id": run_id, "models": list(io.MODELS),
            "contract_sha256": io.CONTRACT_SHA, "dataset_sha256": io.TRAIN_PINS[strategy][0], "original_dev_sha256": io.DEV_SHA,
            "distribution_sha256": request["manifest_sha256"],
            **{key: manifest[key] for key in ("notebook_sha256", "code_sha256", "environment_lock_sha256")}}


def runtime_lock(root, manifest):
    return io.read_json(io.check(io.safe_relative(root, f"configs/{io.LOCK}"), manifest["environment_lock_sha256"]))


def receipt_runtime(receipt, request, lock):
    expected = {**{key: request[key] for key in ("owner", "strategy", "run_id", "models", "manifest_sha256")},
                "mode": "preflight", "check_l4": True}
    io.require(receipt.get("status") == "SEQUENCE_PREFLIGHT_PASS" and receipt.get("request") == expected,
               "Preflight sequence did not PASS for this release, owner, strategy and RUN_ID")
    models = receipt.get("models", {})
    io.require(set(models) == set(io.MODELS), "Preflight receipt lacks an accepted model")
    hashes = set()
    for model, row in models.items():
        expected_row = {"status": "PREFLIGHT_L4_PASS", "model": model, "strategy": request["strategy"], "owner": request["owner"],
                        "dataset_sha256": io.TRAIN_PINS[request["strategy"]][0], "original_dev_sha256": io.DEV_SHA,
                        "train_rows": 30060, "dev_rows": 2672}
        io.require(all(row.get(key) == value for key, value in expected_row.items()), f"Invalid preflight model receipt: {model}")
        runtime = row["runtime"]
        required_runtime = {"python": lock["python"], "packages": lock["package_versions"], "cuda": lock["cuda"],
                            "cudnn": lock["cudnn"], "gpu": lock["gpu"], "precision": lock["precision"], "gpu_count": 1,
                            "differences": {}, "tf32": False, "deterministic_algorithms": False,
                            "cudnn_deterministic": True, "cudnn_benchmark": False}
        io.require(all(runtime.get(key) == value for key, value in required_runtime.items()) and runtime.get("driver"),
                   f"Preflight runtime does not match the accepted lock: {model}")
        digest = io.digest(runtime)
        io.require(digest == row["runtime_sha256"], f"Preflight runtime fingerprint differs: {model}")
        hashes.add(digest)
    io.require(len(hashes) == 1, "The three model workers used different preflight runtimes")
    return hashes.pop()


def preflight_evidence(root, request, manifest, receipt):
    prefix = f"{SEQUENCES}/{request['strategy']}/preflight/{request['run_id']}"
    io.require(isinstance(receipt, str) and re.fullmatch(re.escape(prefix) + r"/attempt-[0-9a-f]{32}/summary_03\.json", receipt),
               "Manual GO requires the matching L4 preflight receipt")
    data = io.safe_relative(root, receipt).read_bytes()
    runtime = receipt_runtime(json.loads(data), request, runtime_lock(root, manifest))
    return {"preflight_receipt": receipt, "preflight_sha256": sha256(data).hexdigest(), "runtime_sha256": runtime}


def record(root, request, manifest, receipt):
    confirmation = confirm(request)
    evidence = preflight_evidence(root, request, manifest, receipt)
    now = datetime.now(timezone.utc)
    expiry = (now + timedelta(days=7)).isoformat(timespec="seconds").replace("+00:00", "Z")
    # Each Run all records only the user's explicit, run-specific confirmation.
    relative = f"{AUTHORIZATIONS}/{request['strategy']}/{request['run_id']}/attempt-{uuid4().hex}.json"
    path = io.safe_relative(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    io.write_json(path, {**scope(request, manifest), **evidence, "decision": "GO", "confirmation": confirmation,
                        "expires_at": expiry, "confirmed_at": now.isoformat(timespec="seconds").replace("+00:00", "Z")})
    return {**request, "manual_go_audit": relative, "manual_go_audit_sha256": io.sha(path)}


def authorize(root, request, manifest, runtime_sha=None):
    if request["mode"] != "full":
        return None
    expected = {**scope(request, manifest), "decision": "GO", "confirmation": confirm(request)}
    relative = request.get("manual_go_audit", "")
    prefix = f"{AUTHORIZATIONS}/{expected['strategy']}/{expected['run_id']}"
    io.require(re.fullmatch(re.escape(prefix) + r"/attempt-[0-9a-f]{32}\.json", relative), "Manual GO requires an audit from automatic preflight")
    raw = io.safe_relative(root, relative).read_bytes()
    digest = sha256(raw).hexdigest()
    io.require(digest == request.get("manual_go_audit_sha256"), "Manual GO audit SHA-256 differs")
    grant = json.loads(raw)
    io.require(all(grant.get(key) == value for key, value in expected.items()), "Manual GO owner, strategy, RUN_ID or frozen hashes differ")
    now = datetime.now(timezone.utc)
    timestamp = lambda key: datetime.strptime(grant[key], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    io.require(timestamp("confirmed_at") <= now < timestamp("expires_at"), "Manual GO is not yet valid or has expired")
    evidence = preflight_evidence(root, request, manifest, grant["preflight_receipt"])
    io.require(all(grant.get(key) == value for key, value in evidence.items()), "Manual GO preflight SHA-256 differs")
    io.require(runtime_sha is None or runtime_sha == grant["runtime_sha256"], "Manual GO runtime differs from the L4 preflight")
    return {"path": relative, "sha256": digest}
