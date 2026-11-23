"""Locked RC tests. All signatures and worker failures are disposable CPU fixtures."""
import ast
import base64
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
import pytest

from scripts import c5_build_full_training_rc1 as build
from src.models import c5_colab_training_io as io, c5_colab_training_v3 as runner
from src.models import c5_full_training_go_rc1 as go, c5_full_worker_diagnostics_rc1 as diagnostics


def request(strategy="C5_A", owner="Giang", mode="full", run_id="v3-rc-fixture"):
    return dict(strategy=strategy, owner=owner, mode=mode, run_id=run_id, models=go.MODELS, manifest_sha256="a" * 64)


@pytest.fixture
def fixture_go(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    path = tmp_path / go.KEY
    path.parent.mkdir()
    path.write_bytes(public)
    monkeypatch.setattr(go, "TRUSTED_OWNER_PUBLIC_KEY_SHA256", io.sha(path))

    def verify(raw, payload, signature):
        from cryptography.exceptions import InvalidSignature

        try:
            serialization.load_pem_public_key(raw).verify(signature, json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                                                                   separators=(",", ":"), allow_nan=False).encode())
        except InvalidSignature as error:
            raise ValueError("invalid fixture signature") from error

    monkeypatch.setattr(go, "verify_signature", verify)
    manifest = {"notebook_sha256": "b" * 64, "code_sha256": "c" * 64, "environment_lock_sha256": "d" * 64}
    runtime = "e" * 64
    now = datetime.now(timezone.utc)

    def grant(req, **changes):
        payload = {**go.scope(req, manifest), "schema": "c5-full-training-go-rc1", "decision": "GO", "authorized_by": "Giang",
                   "approval_id": "0" * 32, "runtime_sha256": runtime, "issued_at": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
                   "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"), **changes}
        message = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        dest = tmp_path / f"configs/full_owner_go/{req['strategy']}/{req['run_id']}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        io.write_json(dest, {"signed": payload, "signature": base64.b64encode(key.sign(message)).decode()})
        return dest

    return manifest, runtime, grant


def test_locked_package_cannot_accept_a_uploaded_go(tmp_path):
    assert go.TRUSTED_OWNER_PUBLIC_KEY_SHA256 is None
    with pytest.raises(ValueError, match="no separately pinned Owner public key"):
        go.authorize(tmp_path, request(), {})
    assert not (tmp_path / "reports").exists()


def test_mock_signed_go_runtime_and_idempotent_resume(tmp_path, fixture_go):
    manifest, runtime, grant = fixture_go
    req = request("C5_B", "Tín")
    dest = grant(req)
    assert go.authorize(tmp_path, req, manifest) is None and not (tmp_path / "reports").exists()
    with pytest.raises(ValueError, match="runtime fingerprint differs"):
        go.authorize(tmp_path, req, manifest, "1" * 64)
    assert not (tmp_path / "reports").exists()
    first = go.authorize(tmp_path, req, manifest, runtime)
    assert first["owner"] == "Tín" and first["grant_sha256"] == io.sha(dest)
    assert go.authorize(tmp_path, req, manifest, runtime) == first
    assert len(list((tmp_path / "reports/full_rc1_authorizations").iterdir())) == 1


@pytest.mark.parametrize("defect,match", [("missing", "approval missing"), ("contract", "scope or artifact hashes"),
                                         ("notebook", "scope or artifact hashes"), ("owner", "Owner and strategy"),
                                         ("expired", "expired"), ("unsigned_edit", "invalid fixture signature"),
                                         ("wrong_key", "public key SHA-256 differs")])
def test_invalid_go_fails_without_ledger(tmp_path, fixture_go, defect, match):
    manifest, runtime, grant = fixture_go
    req = request()
    if defect == "contract":
        grant(req, contract_sha256="0" * 64)
    elif defect == "notebook":
        grant(req, notebook_sha256="0" * 64)
    elif defect == "owner":
        req["owner"] = "Tín"
    elif defect == "expired":
        grant(req, expires_at="2000-01-01T00:00:00Z")
    elif defect == "unsigned_edit":
        file = grant(req)
        data = io.read_json(file)
        data["signed"]["runtime_sha256"] = "1" * 64
        file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    elif defect == "wrong_key":
        grant(req)
        (tmp_path / go.KEY).write_bytes(b"Unpinned key fixture")
    with pytest.raises(ValueError, match=match):
        go.authorize(tmp_path, req, manifest, runtime)
    assert not (tmp_path / "reports").exists()


def test_replay_rejects_reused_id_for_different_run(tmp_path, fixture_go):
    manifest, runtime, grant = fixture_go
    first, second = request(), request(run_id="v3-rc-different")
    grant(first)
    recorded = go.authorize(tmp_path, first, manifest, runtime)
    grant(second)
    with pytest.raises(ValueError, match="already bound"):
        go.authorize(tmp_path, second, manifest, runtime)
    assert go.authorize(tmp_path, first, manifest, runtime) == recorded


def test_production_openssl_invocation_uses_canonical_signed_bytes(monkeypatch):
    def fake(command, **kwargs):
        assert command[:4] == ["openssl", "pkeyutl", "-verify", "-pubin"] and "-rawin" in command
        assert Path(command[command.index("-in")+1]).read_bytes() == b'{"a":1,"b":2}'
        assert Path(command[command.index("-sigfile")+1]).read_bytes() == bytes(64)
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(go, "which", lambda name: name)
    monkeypatch.setattr(go.subprocess, "run", fake)
    with pytest.raises(ValueError, match="signature verification failed"):
        go.verify_signature(b"fixture", {"b": 2, "a": 1}, bytes(64))


def test_missing_openssl_fails_closed(monkeypatch):
    monkeypatch.setattr(go, "which", lambda name: None)
    with pytest.raises(ValueError, match="requires OpenSSL 3"):
        go.verify_signature(b"fixture", {}, bytes(64))


def test_bounded_diagnostics_and_worker_failure_then_retry(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(diagnostics, "TAIL_BYTES", 128)
    entered, summaries = [], []
    done = set()

    def worker(model):
        if model in done:
            return {"status": "ALREADY_VERIFIED"}
        failed = model == "visobert" and model not in entered
        entered.append(model)
        log = tmp_path / f"{model}-{len(entered)}"
        payload = ("import sys; print('x'*1000); print('ValueError: CPU fixture',file=sys.stderr); sys.exit(1)"
                   if failed else "print('verified checkpoint resumed')")
        diagnostics.run([sys.executable, "-B", "-c", payload], tmp_path, os.environ, log, model)
        done.add(model)
        return {"status": "SMOKE_ONLY_PASS"}

    args = request(mode="smoke", run_id="smoke-v3-diag-fixture")
    with pytest.raises(ValueError, match="worker_diagnostics.json"):
        runner.run_sequence(args, worker, lambda s: summaries.append(s["status"]))
    data = io.read_json(tmp_path / "visobert-2/worker_diagnostics.json")
    assert data["exit_code"] == 1 and data["logs"]["stdout"]["truncated"] and data["logs"]["stdout"]["retained_bytes"] == 128
    assert "CPU fixture" in (tmp_path / "visobert-2/stderr.tail.log").read_text()
    result = runner.run_sequence(args, worker, lambda s: summaries.append(s["status"]))
    assert result["models"]["phobert"]["status"] == "ALREADY_VERIFIED" and result["status"] == "SEQUENCE_SMOKE_ONLY_PASS"
    assert summaries == ["IN_PROGRESS", "STOPPED_ON_ERROR", "IN_PROGRESS", "IN_PROGRESS", "IN_PROGRESS", "SEQUENCE_SMOKE_ONLY_PASS"]
    capsys.readouterr()


def test_release_real_cpu_preflight_and_full_rejection(tmp_path):
    m = build.verify()
    with ZipFile(build.OUTPUT / build.BUNDLE) as z:
        z.extractall(tmp_path)
    root = tmp_path / "KLTN_C5"
    code = root / build.CODE
    for req in (request(mode="preflight"), request("C5_B", "Tín", "preflight"), request()):
        config = {**req, "manifest_sha256": io.sha(root / "configs" / build.DIST), "check_l4": False}
        file = tmp_path / (req["strategy"] + req["mode"] + ".json")
        io.write_json(file, config)
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "src.models.c5_colab_training_v3", str(root), str(code), str(file)],
                              cwd=code, env={**os.environ, "PYTHONPATH": str(code)}, capture_output=True, encoding="utf-8")
        if req["mode"] == "full":
            assert proc.returncode != 0 and "FULL_TRAINING_OWNER_GO_PENDING" in proc.stderr
        else:
            assert proc.returncode == 0 and "SEQUENCE_PREFLIGHT_PASS" in proc.stdout, proc.stderr
            reports = root / "reports/full_rc1_sequences" / req["strategy"] / "preflight" / req["run_id"]
            attempt, = reports.iterdir()
            final = io.read_json(attempt / "summary_03.json")
            assert all(r["train_rows"] == 30060 and r["dev_rows"] == 2672 and r["owner"] == req["owner"]
                       and len(r["runtime_sha256"]) == 64 for r in final["models"].values())
            assert len(list(attempt.glob("diagnostics/*/worker_diagnostics.json"))) == 3
    assert not (root / "runs_full_rc1").exists() and m["approval_trust"] == "UNCONFIGURED"


def test_frozen_v3_training_and_recovery_code_in_rc():
    prior = build.v3.verify()
    current = build.verify()
    for name, spec in prior["files"].items():
        if name.startswith(("configs/", "datasets/")):
            assert current["files"][name] == spec
    assert all(current["code_files"][k] == value for k, value in prior["code_files"].items() if k != build.RUNNER)
    with ZipFile(build.OUTPUT / build.BUNDLE) as z:
        rc = ast.parse(z.read(f"KLTN_C5/{build.CODE}/{build.RUNNER}"))
    historical = ast.parse((build.ROOT / build.RUNNER).read_bytes())
    for name in ("fit_full", "bounded_smoke", "local_workspace", "run_sequence", "validate"):
        a, b = [next(f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name) for tree in (historical, rc)]
        assert ast.dump(a) == ast.dump(b), name
