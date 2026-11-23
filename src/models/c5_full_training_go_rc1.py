"""Fail-closed authorization for a later, explicitly signed Owner Full GO."""
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import which
import subprocess
from tempfile import TemporaryDirectory

from src.models import c5_colab_training_io as io

# A separately reviewed distribution must pin Giang's public key. An uploaded
# key, signed file, or UI toggle cannot establish trust in this candidate.
TRUSTED_OWNER_PUBLIC_KEY_SHA256 = None
KEY = "configs/C5_OWNER_ED25519_PUBLIC.pem"
MODELS = list(io.MODELS)


def utc(value):
    io.require(isinstance(value, str) and value.endswith("Z"), "GO time must be an ISO-8601 UTC timestamp")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def scope(request, manifest):
    strategy = request["strategy"]
    io.require(io.STRATEGY_OWNER.get(strategy) == request["owner"] and strategy in io.STRATEGY_OWNER,
               "Owner and strategy do not match for official full training")
    io.require(request["models"] == MODELS, "Full GO must cover the accepted three-model order")
    io.validate_controls(strategy, MODELS[0], "full", request["owner"], request["run_id"])
    return {"owner": request["owner"], "strategy": strategy, "run_id": request["run_id"], "models": MODELS,
            "contract_sha256": io.CONTRACT_SHA, "dataset_sha256": io.TRAIN_PINS[strategy][0], "original_dev_sha256": io.DEV_SHA,
            "distribution_sha256": request["manifest_sha256"],
            **{k: manifest[k] for k in ("notebook_sha256", "code_sha256", "environment_lock_sha256")}}


def verify_signature(key_bytes, payload, signature):
    openssl = which("openssl")
    io.require(openssl is not None, "Owner GO requires OpenSSL 3 with Ed25519 verification support")
    with TemporaryDirectory(prefix="c5-owner-go-") as tmp:
        folder = Path(tmp)
        key, sig, body = (folder / name for name in ("key.pem", "sig.bin", "payload.json"))
        key.write_bytes(key_bytes)
        sig.write_bytes(signature)
        body.write_bytes(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())
        proc = subprocess.run([openssl, "pkeyutl", "-verify", "-pubin", "-inkey", str(key), "-rawin", "-in", str(body), "-sigfile", str(sig)],
                              capture_output=True, check=False)
        io.require(proc.returncode == 0, "Owner GO Ed25519 signature verification failed. Check the signature and OpenSSL pkeyutl -rawin support")


def bind_approval(root, grant_sha256, payload, runtime_sha):
    ledger = io.safe_relative(root, "reports/full_rc1_authorizations")
    ledger.mkdir(parents=True, exist_ok=True)
    target = io.safe_relative(ledger, f"{payload['approval_id']}.json")
    binding = {"schema": "c5-full-training-authorization-audit-v1", "approval_id": payload["approval_id"],
               "grant_sha256": grant_sha256, "signed_scope_sha256": io.digest(payload), "runtime_sha256": runtime_sha,
               **{k: payload[k] for k in ("owner", "strategy", "run_id", "models", "distribution_sha256")}}
    try:
        io.write_json(target, binding)
    except FileExistsError:
        io.require(io.read_json(target) == binding, "Owner GO approval ID was already bound to a different grant or scope")
    return binding


def authorize(root, request, manifest, runtime_sha=None):
    if request["mode"] != "full":
        return None
    io.require(TRUSTED_OWNER_PUBLIC_KEY_SHA256 is not None,
               "FULL_TRAINING_OWNER_GO_PENDING: RC1 has no separately pinned Owner public key")
    expected = scope(request, manifest)
    path = io.safe_relative(root, f"configs/full_owner_go/{request['strategy']}/{request['run_id']}.json")
    io.require(path.is_file(), "FULL_TRAINING_OWNER_GO_PENDING: separate signed approval missing for this run")
    grant_bytes = path.read_bytes()
    record = json.loads(grant_bytes)
    io.require(set(record) == {"signed", "signature"}, "Invalid Owner GO envelope")
    payload = record["signed"]
    fields = set(expected) | {"schema", "decision", "authorized_by", "approval_id", "runtime_sha256", "issued_at", "expires_at"}
    io.require(isinstance(payload, dict) and set(payload) == fields and payload["schema"] == "c5-full-training-go-rc1"
               and payload["decision"] == "GO" and payload["authorized_by"] == "Giang", "Invalid signed Owner GO schema or authority")
    io.require(all(payload[k] == value for k, value in expected.items()), "Owner GO scope or artifact hashes differ")
    io.require(re.fullmatch(r"[0-9a-f]{32}", payload["approval_id"]) is not None
               and re.fullmatch(r"[0-9a-f]{64}", payload["runtime_sha256"]) is not None, "Invalid approval ID or runtime SHA-256")
    issued = utc(payload["issued_at"])
    now = datetime.now(timezone.utc)
    io.require(issued <= now and (payload["expires_at"] is None or issued <= now < utc(payload["expires_at"])),
               "Owner GO is not yet valid or has expired")
    key_path = io.safe_relative(root, KEY)
    io.require(key_path.is_file(), f"Pinned Owner public key is missing: {KEY}")
    key = key_path.read_bytes()
    io.require(sha256(key).hexdigest() == TRUSTED_OWNER_PUBLIC_KEY_SHA256, "Pinned Owner public key SHA-256 differs")
    signature = base64.b64decode(record["signature"], validate=True)
    io.require(len(signature) == 64, "Expected an Ed25519 signature")
    verify_signature(key, payload, signature)
    if runtime_sha is not None:
        io.require(payload["runtime_sha256"] == runtime_sha, "Owner GO runtime fingerprint differs")
        return bind_approval(root, sha256(grant_bytes).hexdigest(), payload, runtime_sha)
    return None
