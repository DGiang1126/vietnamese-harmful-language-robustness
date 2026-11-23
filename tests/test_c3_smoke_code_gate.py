"""Synthetic complete-code gate QA only; fixtures are never real Owner authority."""
from pathlib import Path
import json
import os

import pytest

from src.models import c3_smoke_code_gate as gate

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def code_root(tmp_path):
    tree = tmp_path / "repo"
    inventory = gate.executable_inventory(ROOT, "part1")
    for rel in inventory["code_sha256"]:
        p = tree / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((ROOT / rel).read_bytes())
    return tree


def test_complete_inventory_covers_both_previously_omitted_dependencies():
    for part in ("part1", "part2"):
        inventory = gate.executable_inventory(ROOT, part)
        assert "src/models/c3_c1_v2_adapter.py" in inventory["code_sha256"]
        assert "src/data/c3_part1_builder.py" in inventory["code_sha256"]
        assert set(gate.GATE_FILES) <= set(inventory["code_sha256"])


def test_correct_adapter_hash_passes(code_root):
    inventory = gate.executable_inventory(code_root, "part1")
    assert gate.verify_code(code_root, "part1", inventory) == inventory


def test_modified_adapter_fails_closed(code_root):
    inventory = gate.executable_inventory(code_root, "part1")
    p = code_root / "src/models/c3_c1_v2_adapter.py"
    p.write_bytes(p.read_bytes() + b"\n# synthetic tampering test\n")
    with pytest.raises(gate.CodePinError, match="pin mismatch"):
        gate.verify_code(code_root, "part1", inventory)


@pytest.mark.parametrize("rel", ["src/models/c3_c1_v2_adapter.py", "src/data/c3_part1_builder.py"])
def test_missing_dependency_fails_closed(code_root, rel):
    inventory = gate.executable_inventory(code_root, "part1")
    (code_root / rel).unlink()
    with pytest.raises(gate.CodePinError, match="Missing executable dependency"):
        gate.verify_code(code_root, "part1", inventory)


def test_omitted_untracked_dependency_fails(code_root):
    inventory = gate.executable_inventory(code_root, "part1")
    inventory["code_sha256"].pop("src/models/c3_c1_v2_adapter.py")
    with pytest.raises(gate.CodePinError, match="pin mismatch"):
        gate.verify_code(code_root, "part1", inventory)


def test_new_package_initializer_cannot_enter_namespace(code_root):
    inventory = gate.executable_inventory(code_root, "part1")
    (code_root / "src/__init__.py").write_text("# synthetic initializer\n", encoding="utf-8")
    with pytest.raises(gate.CodePinError, match="pin mismatch"):
        gate.verify_code(code_root, "part1", inventory)


def test_external_module_shadow_is_rejected(code_root):
    (code_root / "json.py").write_text("# synthetic shadow\n", encoding="utf-8")
    with pytest.raises(gate.CodePinError, match="external-import shadow"):
        gate.executable_inventory(code_root, "part1")


def test_dynamic_import_requires_review(code_root):
    p = code_root / "src/data/c3_part1_builder.py"
    p.write_bytes(p.read_bytes() + b"\n__import__('src.unreviewed')\n")
    with pytest.raises(gate.CodePinError, match="dynamic import"):
        gate.executable_inventory(code_root, "part1")


def test_draft_and_missing_pin_never_authorize(tmp_path):
    p = tmp_path / "DRAFT.json"
    p.write_text(json.dumps({"schema_version": gate.SCHEMA, "owner": "Giang", "decision": "DRAFT", "mode": "real-smoke"}), encoding="utf-8")
    with pytest.raises(gate.CodePinError, match="DRAFT is not authorized"):
        gate.verify_launch(ROOT, p, gate.sha256(p), "0" * 64, check_runtime=False)
    with pytest.raises(gate.CodePinError, match="Missing independent SHA"):
        gate.verify_launch(ROOT, p, None, None, check_runtime=False)


@pytest.fixture
def test_only_launch(tmp_path, monkeypatch):
    # Ephemeral TEST_ONLY mock authority: no model bytes, no real approvals.
    authority = tmp_path / "TEST_ONLY_authority.json"
    authority.write_text(json.dumps({"TEST_ONLY": True, "owner": "Giang", "decision": "APPROVED",
        "schema_version": "c3-part1-v2-c1-authority-v1", "approved_modes": ["real-smoke"]}), encoding="utf-8")
    c1_pin = gate.sha256(authority)
    doc = {"TEST_ONLY": True, "schema_version": gate.SCHEMA, "owner": "Giang", "decision": "APPROVED",
           "part": "part1", "mode": "real-smoke", "repository": str(ROOT), "git_head": "TEST_ONLY_HEAD",
           "run_id": "C1_OPTUNA_V2_20261115_234902_a582dece", "runtime_packages": gate.RUNTIME,
           "python_version": "3.13.16", "execution": dict(gate.PROFILE),
           "c1_authority": {"path": str(authority), "sha256": c1_pin},
           "durable_root": str(tmp_path), "output_dir": str(tmp_path / "future_output"),
           "checkpoint_root": str(tmp_path / "models"), "benchmark_root": str(tmp_path / "benchmark"),
           **gate.executable_inventory(ROOT, "part1")}
    doc["runner_argv"] = [str(ROOT / gate.ENTRYPOINTS["part1"]), "--mode", "real-smoke", "--benchmark-dir", doc["benchmark_root"],
        "--output-dir", doc["output_dir"], "--c1-authority", str(authority), "--c1-authority-sha256", c1_pin,
        "--checkpoint-root", doc["checkpoint_root"], "--device", "cpu", "--batch-size", "8"]
    monkeypatch.setattr(gate.subprocess, "check_output", lambda *a, **k: "TEST_ONLY_HEAD\n")
    p = tmp_path / "TEST_ONLY_launch.json"
    def check():
        p.write_text(json.dumps(doc), encoding="utf-8")
        return gate.verify_launch(ROOT, p, gate.sha256(p), c1_pin, check_runtime=False)
    return doc, check


def test_complete_owner_binding_positive_without_execution(test_only_launch):
    _, check = test_only_launch
    assert check()[0]["part"] == "part1"


@pytest.mark.parametrize("change", ["batch", "argv", "code", "authority", "head", "mode"])
def test_owner_binding_mismatch_fails(test_only_launch, change):
    doc, check = test_only_launch
    if change == "batch":
        doc["execution"]["batch_size"] = 16
    elif change == "argv":
        doc["runner_argv"][-1] = "16"
    elif change == "code":
        doc["code_sha256"]["src/models/c3_c1_v2_adapter.py"] = "0" * 64
    elif change == "authority":
        doc["c1_authority"]["sha256"] = "0" * 64
    elif change == "head":
        doc["git_head"] = "OTHER_HEAD"
    else:
        doc["mode"] = "full"
    with pytest.raises(gate.CodePinError):
        check()


@pytest.mark.skipif(os.name != "nt", reason="Reviewed Windows deny-write sharing only")
def test_windows_source_lock_denies_modification(tmp_path):
    p = tmp_path / "TEST_ONLY_code.py"
    p.write_bytes(b"# synthetic\n")
    with gate.windows_source_locks([p]):
        assert p.read_bytes() == b"# synthetic\n"
        with pytest.raises(PermissionError):
            p.write_bytes(b"changed")
        with pytest.raises(PermissionError):
            p.unlink()
    p.write_bytes(b"released")
    assert p.read_bytes() == b"released"
