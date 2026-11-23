"""Independent Owner pins and runtime inspection for C5-B Colab execution."""
from importlib.metadata import distributions, version
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from src.data.c5b_colab_inputs import BASELINE, LAYOUT, checked_json, digest, json_bytes, pin, portable, require
from src.models.c3_c1_v2_adapter import INFERENCE_CONTRACT, PREPROCESSING
from src.models.c3_frozen_inference import MODEL_IDS, sha256_file
from src.models.c3_part2_shards import publish_directory, writer_lock


TARGET = "GOOGLE_COLAB_GPU"
BINDING = "authority/c5b_c1_v2_authority_binding_manifest.json"
SNAPSHOT = "authority/c1_structural_snapshot.json"
ENV_FLAGS = {
    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "USE_TF": "0", "USE_FLAX": "0", "USE_TORCH": "1",
    "CUBLAS_WORKSPACE_CONFIG": ":4096:8", "TOKENIZERS_PARALLELISM": "false",
}


def model_pins(root):
    binding = checked_json(root / BINDING, LAYOUT[BINDING])
    snapshot = checked_json(root / SNAPSHOT, LAYOUT[SNAPSHOT])
    require(binding["c1_authority"]["run_id"] == snapshot["run_id"] == "C1_OPTUNA_V2_20261115_234902_a582dece"
            and binding["c1_authority"]["scientific_baseline"] == "OWNER_APPROVED"
            and snapshot["inference_contract"] == binding["runtime"]["pinned_inference_numeric_contract"] == INFERENCE_CONTRACT
            and snapshot["preprocessing"] == binding["preprocessing"] == PREPROCESSING
            and binding["runtime"]["approved_checkpoint_reference_packages"]
            == {**snapshot["runtime_packages"], **snapshot["tokenizer_dependencies"]}, "C1 V2 contract mismatch")
    pins = binding["bundle_integrity"]["verified_files"]
    require(len(pins) == 74 and len(snapshot["files"]) == 23 and set(snapshot["models"]) == set(MODEL_IDS),
            "C1 V2 file/model inventory mismatch")
    for model in MODEL_IDS:
        key = "XLM_R" if model == "XLM-R" else model
        model_dir = f"{key}/best_model"
        row = binding["models"][model]
        require(binding["owner_confirmed_primary_directories"][model] == row["best_model_path"]
                and row["best_model_path"] == f"C:\\Users\\pc\\Downloads\\C1_V2_ACTUAL_BUNDLE\\{key}\\best_model"
                and snapshot["models"][model]["tokenizer_contract"]["use_fast"] is False,
                f"Unexpected {model} primary directory or tokenizer contract")
        expected = {f"{model_dir}/{n}": (v["bytes"], v["sha256"]) for n, v in row["components"].items()}
        snapshot_model = {r["relative_path"]: (r["bytes"], r["sha256"]) for r in snapshot["files"] if r["model"] == key}
        require(expected == snapshot_model == {n: (v["bytes"], v["sha256"]) for n, v in pins.items()
                                               if n.startswith(model_dir + "/")}, f"{model} component inventory mismatch")
    for name, spec in snapshot["evidence"].items():
        require(all(pins[name][k] == spec[k] for k in ("bytes", "sha256")), "Snapshot evidence hash mismatch")
    return binding, pins


def verify_model_root(root, pins):
    require(root.is_dir() and root.name == "C1_V2_ACTUAL_BUNDLE" and root.resolve() == root.absolute(),
            "An exact local C1_V2_ACTUAL_BUNDLE directory is required")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() or p.is_symlink()}
    require(actual == set(pins), "Extra or missing C1 V2 files")
    for name, spec in pins.items():
        pin(portable(root, name), spec["sha256"], spec["bytes"])
    for key in ("PhoBERT", "ViSoBERT", "XLM_R"):
        require(all(p.is_file() for p in (root / key / "best_model").iterdir()), "Unexpected best_model directory entry")


def explicit_root(path):
    require(path.is_absolute() and path.resolve() == path, f"Expected an explicit absolute, non-symlink path: {path}")
    return path


def compatibility(bundle_sha, model_root, state_root, batch_size, chunk_records):
    return {"bundle_manifest_sha256": bundle_sha, "baseline_id": BASELINE, "target": TARGET,
            "authority": LAYOUT, "model_root": str(model_root), "state_root": str(state_root),
            "model_ids": list(MODEL_IDS), "batch_size": batch_size, "chunk_records": chunk_records,
            "max_length": 128, "use_fast": False, "dtype": "float32", "autocast": False, "tf32": False,
            "exact_direct_text": True, "seed": 42}


def require_approval(path, approval_sha, mode, bundle_sha, model_root, state_root, bundle_root):
    approval = checked_json(path, approval_sha)
    require(approval["schema"] == "c5b-colab-execution-approval-v1" and approval["decision"] == "GO"
            and approval["owner"] == "Giang" and approval["mode"] == mode and approval["scope"] == "C5B_OFFICIAL_DEV"
            and isinstance(approval["run_id"], str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", approval["run_id"]),
            "A matching independent C5-B Owner GO is required")
    explicit_root(model_root)
    explicit_root(state_root)
    require(not any(a.is_relative_to(b) for a, b in ((state_root, bundle_root), (bundle_root, state_root), (state_root, model_root),
                                                    (model_root, state_root), (model_root, bundle_root), (bundle_root, model_root))),
            "Runtime state must be separate from immutable bundle and checkpoint trees")
    batch, chunk = approval["compatibility"]["batch_size"], approval["compatibility"]["chunk_records"]
    require(type(batch) is int and type(chunk) is int and 1 <= batch <= chunk and chunk % batch == 0,
            "Batch and chunk sizes must be positive integers, with chunks a multiple of batch size")
    expected = compatibility(bundle_sha, model_root, state_root, batch, chunk)
    require(json_bytes(approval["compatibility"]) == json_bytes(expected), "Execution compatibility pins changed")
    require(approval["storage_policy_acknowledged"] is True, "Owner storage and single-writer policy approval required")
    return approval


def dependency_inventory(names):
    installed = {d.metadata["Name"].lower().replace("_", "-"): d.version for d in distributions() if d.metadata["Name"]}
    return {"python": platform.python_version(), "packages": {n: installed.get(n) for n in sorted(names)},
            "installed_distributions_sha256": digest(json_bytes(installed))}


def inspect_gpu(binding):
    """Only call after a separately pinned C5-B Owner execution/preflight GO."""
    require(sys.platform == "linux", "C5-B execution requires the authorized Linux Colab GPU runtime")
    require(not any(n in sys.modules for n in ("torch", "transformers")), "Use a fresh one-shot Python process")
    packages = binding["runtime"]["approved_checkpoint_reference_packages"]
    require({n: version(n) for n in packages} == packages, "C1 V2 package pins differ; do not substitute dependencies")
    for key, value in ENV_FLAGS.items():
        os.environ[key] = value
    import torch

    require(torch.cuda.is_available() and torch.cuda.device_count() == 1, "Exactly one visible CUDA GPU is required")
    hardware = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                              check=True, capture_output=True, text=True, timeout=20).stdout.splitlines()
    require(len(hardware) == 1 and "," in hardware[0], "Expected one NVIDIA GPU identity")
    name, driver = (s.strip() for s in hardware[0].split(",", 1))
    device = torch.cuda.get_device_properties(0)
    require(name == device.name, "CUDA device and NVIDIA inventory disagree")
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    torch.use_deterministic_algorithms(True)
    torch.set_float32_matmul_precision("highest")
    torch.manual_seed(42)
    require(torch.__version__ == packages["torch"] and torch.version.cuda and torch.backends.cudnn.version(),
            "Torch CUDA build/runtime mismatch")
    return {**dependency_inventory(packages), "platform": platform.platform(),
            "interpreter": {"path": sys.executable, "sha256": sha256_file(sys.executable)},
            "torch_extension_sha256": sha256_file(torch._C.__file__), "env": ENV_FLAGS,
            "gpu": {"name": name, "driver": driver, "capability": [device.major, device.minor],
                    "memory_bytes": device.total_memory, "visible_count": 1},
            "cuda": torch.version.cuda, "cudnn": torch.backends.cudnn.version(),
            "cudnn_benchmark": torch.backends.cudnn.benchmark, "cudnn_deterministic": torch.backends.cudnn.deterministic,
            "deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
            "tf32": {"cuda_matmul": torch.backends.cuda.matmul.allow_tf32, "cudnn": torch.backends.cudnn.allow_tf32},
            "matmul_precision": torch.get_float32_matmul_precision()}


def probe_storage(state_root):
    """Test required filesystem operations without writing to immutable inputs."""
    require(state_root.is_dir(), "Approved output state root must already exist")
    probe = Path(tempfile.mkdtemp(prefix="c5b-storage-probe-", dir=state_root))
    with writer_lock(probe):
        try:
            with writer_lock(probe):
                acquired_twice = True
        except RuntimeError:
            acquired_twice = False
        require(not acquired_twice, "Storage did not enforce conflicting writer locks")
        publish_directory(probe, probe / "done", {"probe.txt": b"c5b-storage-v1\n"})
        require((probe / "done/probe.txt").read_bytes() == b"c5b-storage-v1\n", "Storage atomic rename/read-back probe failed")
    return {"status": "PASS", "probe_dir": str(probe), "free_bytes_observed": shutil.disk_usage(state_root).free,
            "semantics": "single-writer lock, exclusive write, fsync, rename, readback"}


def verify_runtime_approval(directory, approval):
    runtime = checked_json(directory / "runtime_approval.json", approval["runtime_approval_sha256"])
    require(runtime["schema"] == "c5b-colab-runtime-approval-v1" and runtime["owner"] == "Giang"
            and runtime["decision"] == "APPROVED" and runtime["compatibility"] == approval["compatibility"],
            "Unapproved C5-B target runtime")
    preflight = checked_json(directory / "preflight_report.json", runtime["preflight_report_sha256"])
    preflight_approval = checked_json(directory / "preflight_approval.json", preflight["preflight_approval_sha256"])
    require(preflight["schema"] == "c5b-colab-preflight-v1" and preflight["status"] == "OBSERVED"
            and preflight["compatibility"] == approval["compatibility"] and preflight["storage"]["status"] == "PASS"
            and preflight["target_identity"] == runtime["target_identity"]
            and preflight_approval["schema"] == "c5b-colab-execution-approval-v1" and preflight_approval["mode"] == "preflight"
            and preflight_approval["decision"] == "GO" and preflight_approval["owner"] == "Giang"
            and preflight_approval["compatibility"] == approval["compatibility"], "Mismatch with pinned C5-B preflight evidence")
    return runtime


def verify_parity(directory, approval):
    receipt = checked_json(directory / "smoke_parity_acceptance.json", approval["smoke_parity_acceptance_sha256"])
    require(receipt["schema"] == "c5b-colab-smoke-parity-acceptance-v1" and receipt["owner"] == "Giang"
            and receipt["decision"] == "ACCEPTED" and receipt["compatibility"] == approval["compatibility"]
            and receipt["runtime_approval_sha256"] == approval["runtime_approval_sha256"], "Independent C5-B smoke/parity acceptance required")
    audit = checked_json(directory / "smoke_parity_audit.json", receipt["parity_audit_sha256"])
    completion = checked_json(directory / "smoke_completion_manifest.json", receipt["smoke_completion_sha256"])
    smoke = checked_json(directory / "smoke_approval.json", receipt["smoke_approval_sha256"])
    pin(directory / "smoke_selection.json", receipt["smoke_selection_sha256"])
    require(smoke["schema"] == "c5b-colab-execution-approval-v1" and smoke["mode"] == "real-smoke" and smoke["decision"] == "GO"
            and smoke["owner"] == "Giang" and smoke["compatibility"] == approval["compatibility"]
            and smoke["runtime_approval_sha256"] == approval["runtime_approval_sha256"]
            and smoke["smoke_selection_sha256"] == receipt["smoke_selection_sha256"], "Invalid referenced bounded smoke approval")
    require(audit["schema"] == "c5b-colab-smoke-parity-audit-v1" and audit["status"] == "PASS"
            and audit["smoke_completion_sha256"] == receipt["smoke_completion_sha256"]
            and audit["approved_criteria_sha256"] == receipt["approved_criteria_sha256"], "Missing or mismatched passed parity audit")
    pin(directory / "smoke_parity_criteria.json", receipt["approved_criteria_sha256"])
    require(completion["schema"] == "c5b-colab-completion-v1" and completion["status"] == "COMPLETE"
            and completion["context"]["mode"] == "real-smoke"
            and completion["context"]["compatibility"] == approval["compatibility"]
            and completion["context"]["runtime_approval_sha256"] == approval["runtime_approval_sha256"]
            and completion["context"]["approval_sha256"] == receipt["smoke_approval_sha256"]
            and completion["context"]["smoke_selection_sha256"] == receipt["smoke_selection_sha256"]
            and all(completion["records_per_model"][part] > 0 for part in ("part1", "part2")), "Smoke completion scope differs")
