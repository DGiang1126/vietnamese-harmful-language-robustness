"""Exercise the packaged RC2 launcher on CPU with simulated L4 metadata."""
import ast
import importlib.util
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

import pytest

from scripts import c5_build_full_training_rc2 as build
from src.models import c5_colab_training_io as io, c5_full_training_manual_go_rc2 as manual


@pytest.fixture
def kit(tmp_path, monkeypatch):
    with ZipFile(build.OUTPUT / build.BUNDLE) as archive:
        archive.extractall(tmp_path)
    root = tmp_path / manual.DRIVE_ROOT
    code = root / build.CODE
    spec = importlib.util.spec_from_file_location("rc2_test_runner", code / build.rc.RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    observed = []
    lock = io.read_json(root / "configs" / io.LOCK)
    runtime = {**{key: lock[key] for key in ("python", "cuda", "cudnn", "gpu", "precision")},
               "packages": lock["package_versions"], "gpu_count": 1, "driver": "CPU fixture", "differences": {},
               "tf32": False, "deterministic_algorithms": False, "cudnn_deterministic": True, "cudnn_benchmark": False}

    def runtime_report(_, require_gpu):
        assert require_gpu is True
        return runtime

    def dispatch(command, cwd, env, log_folder, model):
        req = io.read_json(Path(command[command.index("--worker") - 1]))
        response = Path(command[command.index("--response") + 1])
        observed.append((req["mode"], model))
        if req["mode"] == "preflight":
            result = runner.model_worker(root, code, req, model)
        else:
            manifest = runner.verify_distribution(root, code, req)
            audit = manual.authorize(root, req, manifest, io.digest(runtime))
            result = {"status": "TRAINING_COMPLETE", "owner_go_audit": audit}
        io.write_json(response, result)

    monkeypatch.setattr(runner.trainer_v2, "runtime_report", runtime_report)
    monkeypatch.setattr(runner.diagnostics, "run", dispatch)
    return root, code, runner, observed


def request(root, owner="Giang", strategy="C5_A"):
    run_id = f"v3-fixture-{strategy.lower()}"
    return {"owner": owner, "strategy": strategy, "run_id": run_id, "mode": "full", "models": list(io.MODELS),
            "check_l4": True, "manifest_sha256": io.sha(root / "configs" / manual.DIST),
            "manual_go": f"GO {owner} {strategy} {run_id}"}


@pytest.mark.parametrize("owner,strategy", [("Giang", "C5_A"), ("Tín", "C5_B")])
def test_manual_go_orders_automatic_preflight_before_full(kit, owner, strategy):
    root, code, runner, observed = kit
    req = request(root, owner, strategy)
    result = runner.execute(root, code, req)
    assert observed == [(mode, model) for mode in ("preflight", "full") for model in io.MODELS]
    assert result["status"] == "SEQUENCE_TRAINING_COMPLETE"
    ref = result["models"]["phobert"]["owner_go_audit"]
    path = root / ref["path"]
    record = io.read_json(path)
    assert ref["sha256"] == io.sha(path) and record["owner"] == owner and record["strategy"] == strategy
    assert record["contract_sha256"] == io.CONTRACT_SHA and record["dataset_sha256"] == io.TRAIN_PINS[strategy][0]
    assert record["preflight_sha256"] == io.sha(root / record["preflight_receipt"])
    full = result["request"]
    manifest = io.read_json(root / "configs" / manual.DIST)
    with pytest.raises(ValueError, match="runtime differs"):
        manual.authorize(root, full, manifest, "0" * 64)
    (root / record["preflight_receipt"]).unlink()
    with pytest.raises(FileNotFoundError):
        manual.authorize(root, full, manifest)


def test_gate_and_preflight_failure_do_not_enter_full(kit, monkeypatch):
    root, code, runner, observed = kit
    req = request(root)
    with pytest.raises(ValueError, match="OWNER_GO_PENDING"):
        runner.execute(root, code, {**req, "manual_go": ""})
    with pytest.raises(ValueError, match="OWNER_GO_PENDING"):
        runner.execute(root, code, {**req, "manual_go": request(root, "Tín", "C5_B")["manual_go"]})
    with pytest.raises(ValueError, match="Owner and strategy"):
        runner.execute(root, code, request(root, "Giang", "C5_B"))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        runner.execute(root, code, {**req, "manifest_sha256": "0" * 64})
    with pytest.raises(ValueError, match="audit from automatic preflight"):
        runner.model_worker(root, code, req, "phobert")
    assert not observed

    def fail_preflight(*args, **kwargs):
        raise ValueError("L4 unavailable fixture")

    monkeypatch.setattr(runner.trainer_v2, "runtime_report", fail_preflight)
    with pytest.raises(ValueError, match="L4 unavailable"):
        runner.execute(root, code, req)
    assert observed == [("preflight", "phobert")]
    assert not (root / manual.AUTHORIZATIONS).exists() and not (root / "runs_full_rc2").exists()


def test_frozen_training_and_notebook_dispatch(monkeypatch):
    manifest = build.verify()
    parent = build.rc.verify()
    assert all(manifest["files"][name] == pin for name, pin in parent["files"].items() if name.startswith(("configs/", "datasets/")))
    assert all(manifest["code_files"][name] == pin for name, pin in parent["code_files"].items() if name not in (build.rc.GO, build.rc.RUNNER))
    assert build.rc.GO not in manifest["code_files"]
    with ZipFile(build.OUTPUT / build.BUNDLE) as archive:
        runner = ast.parse(archive.read(f"{manual.DRIVE_ROOT}/{build.CODE}/{build.rc.RUNNER}"))
    with ZipFile(build.rc.OUTPUT / build.rc.BUNDLE) as archive:
        rc1 = ast.parse(archive.read(f"KLTN_C5/{build.rc.CODE}/{build.rc.RUNNER}"))
    for name in ("fit_full", "local_workspace"):
        old, new = (next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name) for tree in (rc1, runner))
        assert ast.dump(old) == ast.dump(new)

    notebook = io.read_json(build.OUTPUT / build.NOTEBOOK)
    cells = {cell["id"]: "".join(cell["source"]) for cell in notebook["cells"]}
    import tempfile
    with tempfile.TemporaryDirectory() as temporary:
        code = Path(temporary)
        scope = {"CODE": code, "ROOT": code, "MANIFEST_SHA": "a" * 64, "json": json}
        # Dispatch must forward the form value, not simply display a form field.
        import os
        import sys
        scope.update(os=os, sys=sys)
        exec(cells["controls"], scope)
        assert scope["MANUAL_GO"] == "" and scope["RUN_MODE"] == "preflight"
        scope.update(RUN_MODE="full", MANUAL_GO="GO Giang C5_A v3-giang-c5a-full-01")
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: None)
        exec(cells["dispatch"], scope)
        assert io.read_json(code / "request.json")["manual_go"] == scope["MANUAL_GO"]
