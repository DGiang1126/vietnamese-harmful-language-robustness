"""Part2 C1 V2 snapshot and separately pinned, mode-specific Owner approval.

The JSON contracts are documented in docs/c3_part2_severity_inference_runner.md.
No final C1 V2 authority values or approval files ship with this module.
"""
from dataclasses import dataclass
from importlib.metadata import version
import hashlib
import json
from pathlib import Path

from src.data.c3_part2_frozen import RELEASES
from src.models.c3_frozen_inference import InferenceError, MODEL_IDS, sha256_file, verify_checkpoint
from src.models.c3_part1_v2_authority import checked_sha, verify_tokenizer
from src.models.c3_c1_v2_adapter import SNAPSHOT_VERSION, verify_runtime, equal


AUTHORITY_VERSION = "c3-part2-c1-authority-v1"
APPROVAL_VERSION = "c3-part2-owner-approval-v1"
RUNTIME_PACKAGES = ("torch", "transformers", "tokenizers")
INPUT_KEYS = ("input_contract", "external_segmentation", "max_length", "truncation", "padding",
              "use_fast", "tokenizer_class", "component_sha256")


def require(ok, message):
    if not ok:
        raise InferenceError(message)


def registry_pins():
    return {key: {"csv_sha256": spec.csv_sha256, "manifest_sha256": spec.manifest_sha256}
            for key, spec in RELEASES.items()}


def benchmark_pins(benchmark):
    return {package.package_id: {"csv_sha256": package.csv_sha256, "manifest_sha256": package.manifest_sha256}
            for package in benchmark.packages}


def runtime_versions():
    return {package: version(package) for package in RUNTIME_PACKAGES}


@dataclass(frozen=True)
class Authority:
    document: dict
    approval: dict
    files: dict
    checkpoint_manifest: Path
    checkpoint_root: Path
    models: dict
    authority_sha256: str
    approval_sha256: str


def _pinned(path, expected, files):
    path = Path(path).resolve()
    checked_sha(expected, str(path))
    require(path.is_file() and sha256_file(path) == expected, f"Missing or mismatched authority/evidence SHA-256: {path}")
    require(path not in files or files[path] == expected, f"Conflicting evidence pin: {path}")
    files[path] = expected
    return path


def _approved(document, description):
    require(document.get("owner") == "Giang" and document.get("decision") == "APPROVED",
            f"Missing explicit Giang approval for {description}")


def _document(path, expected):
    payload = path.read_bytes()
    require(hashlib.sha256(payload).hexdigest() == expected, f"Authority/evidence changed before parsing: {path}")
    return json.loads(payload.decode("utf-8"))


def _model_contract(model, spec):
    # These are supported adapter capabilities, not asserted final C1 V2 values.
    require(spec.get("input_contract") == "EXACT_TEXT_NO_EXTERNAL_PREPROCESSING"
            and spec.get("external_segmentation") == "NONE" and type(spec.get("max_length")) is int
            and spec["max_length"] == 128 and spec.get("truncation") is True
            and spec.get("padding") == "DYNAMIC_BATCH" and type(spec.get("use_fast")) is bool
            and isinstance(spec.get("tokenizer_class"), str) and spec["tokenizer_class"].strip(),
            f"{model}: unsupported or unverified tokenizer/preprocessing contract")
    components = spec.get("component_sha256")
    require(isinstance(components, dict) and components, f"{model}: missing checkpoint/tokenizer component pins")
    for name, checksum in components.items():
        checked_sha(checksum, f"{model}/{name}")


def verify_model_files(document, files, manifest, root):
    """Same checkpoint verifier as the loader; legacy Part1 module is untouched."""
    for path, checksum in files.items():
        _pinned(path, checksum, {})
    snapshot = _document(manifest, files[manifest])
    slow = snapshot.get("schema_version") == SNAPSHOT_VERSION
    if slow:
        verify_runtime(snapshot)
        require(equal(document["runtime_packages"], snapshot["runtime_packages"]), "Authority/C1 runtime evidence mismatch")
    provenance = {}
    for model in MODEL_IDS:
        folder, proven = verify_checkpoint(manifest, model, root)
        spec = document["models"][model]
        require(proven["checkpoint_sha256_manifest"] == files[manifest]
                and equal(spec["component_sha256"], proven["component_hashes"]), f"{model}: checkpoint components differ from owner approval")
        if slow:
            contract = proven["tokenizer_contract"]
            require(spec["use_fast"] is False and spec["tokenizer_class"] == contract["tokenizer_class"],
                    f"{model}: authority contradicts final slow tokenizer provenance")
            require(spec["train_time_input_evidence"]["sha256"]
                    == snapshot["models"][model]["train_time_input_evidence"]["sha256"],
                    f"{model}: authority train-time provenance mismatch")
        provenance[model] = {"folder": str(folder), **proven}
    return provenance


def load_authority(path, sha256, approval_path, approval_sha256, *, mode, benchmark, execution,
                   git_head, code_sha256, runner_version, checkpoint_root=None):
    """Validate approvals, shared Part1 snapshot, runtime and all C1 components.

    Both independent digests must come from Giang. Path relocation changes only
    the location of byte-identical evidence/checkpoints. Real modes alone are
    accepted. This function does not instantiate a tokenizer or classifier.
    """
    require(mode in ("real-smoke", "full"), "C1 authority is only valid for real modes")
    require(path and sha256 and approval_path and approval_sha256,
            "C1 V2 authority and separate Owner approval with independent SHA-256 are required")
    files = {}
    try:
        path = _pinned(path, sha256, files)
        approval_path = _pinned(approval_path, approval_sha256, files)
        authority = _document(path, sha256)
        approval = _document(approval_path, approval_sha256)
        require(authority.get("schema_version") == AUTHORITY_VERSION, "Wrong Part2 C1 authority schema")
        require(approval.get("schema_version") == APPROVAL_VERSION, "Wrong Part2 Owner approval schema")
        _approved(authority, "C1 V2 snapshot")
        _approved(approval, mode)
        require(approval.get("mode") == mode, f"Separate Giang approval for {mode} is required")
        require(approval.get("c1_authority_sha256") == sha256, "Owner approval binds a different C1 authority")
        pins = benchmark_pins(benchmark)
        require(pins == registry_pins() == authority.get("benchmark_packages") == approval.get("benchmark_packages"),
                "Wrong frozen Part2 dataset CSV/manifest pins")
        require(approval.get("runner_version") == runner_version and approval.get("git_head") == git_head
                and approval.get("code_sha256") == code_sha256, "Owner approval Git/code/version mismatch")
        require(json.dumps(approval.get("execution"), sort_keys=True) == json.dumps(execution, sort_keys=True),
                "Owner-approved execution settings differ")
        require(authority.get("baseline_generation") == "C1_V2" and isinstance(authority.get("baseline_id"), str)
                and authority["baseline_id"].strip(), "Missing approved C1 V2 baseline identity")
        labels = {"CLEAN": 0, "OFFENSIVE": 1, "HATE": 2}
        require(authority.get("label_mapping") == labels
                and all(type(value) is int for value in authority["label_mapping"].values()), "C1 V2 label mapping mismatch")
        require(set(authority.get("models", {})) == set(MODEL_IDS), "Authority must cover all three models")

        def evidence(ref):
            return _pinned(path.parent / ref["path"], ref["sha256"], files)

        checkpoint_manifest = evidence(authority["checkpoint_manifest"])
        part1_path = evidence(authority["part1_c1_authority"])
        part1 = _document(part1_path, files[part1_path])
        _approved(part1, "shared C3 Part1 C1 V2 snapshot")
        require(part1.get("baseline_generation") == "C1_V2" and part1.get("baseline_id") == authority["baseline_id"]
                and part1.get("checkpoint_manifest", {}).get("sha256") == authority["checkpoint_manifest"]["sha256"]
                and part1.get("runtime_packages") == authority.get("runtime_packages")
                and part1.get("label_mapping") == labels
                and all(type(value) is int for value in part1["label_mapping"].values())
                and set(part1.get("models", {})) == set(MODEL_IDS),
                "Part1 and Part2 C1 V2 snapshot authorities differ")
        # No Part1 benchmark version or dataset pin is used as Part2 authority.
        shared_manifest = part1["checkpoint_manifest"]
        _pinned(part1_path.parent / shared_manifest["path"], shared_manifest["sha256"], files)
        for model in MODEL_IDS:
            spec, shared = authority["models"][model], part1["models"][model]
            _model_contract(model, spec)
            require(all(spec.get(key) == shared.get(key) for key in INPUT_KEYS), f"{model}: Part1 C1 contract mismatch")
            training = spec["train_time_input_evidence"]
            shared_training = shared["train_time_input_evidence"]
            require(training["sha256"] == shared_training["sha256"], f"{model}: training-time input evidence differs")
            evidence(training)
            _pinned(part1_path.parent / shared_training["path"], shared_training["sha256"], files)
        approved_runtime = authority.get("runtime_packages")
        require(isinstance(approved_runtime, dict) and set(approved_runtime) == set(RUNTIME_PACKAGES)
                and all(isinstance(value, str) and value for value in approved_runtime.values()),
                "Missing approved runtime versions")
        require(runtime_versions() == approved_runtime, "Incompatible torch/transformers/tokenizers runtime")
        root = checkpoint_root
        if root is None:
            root = _document(checkpoint_manifest, files[checkpoint_manifest])["frozen_root"]
        root = Path(root).resolve()
        models = verify_model_files(authority, files, checkpoint_manifest, root)
        return Authority(authority, approval, files, checkpoint_manifest, root, models, sha256, approval_sha256)
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, InferenceError):
            raise
        raise InferenceError(f"Malformed C1 V2 authority/evidence: {error}") from error


def reverify_authority(authority):
    """Rehash approvals/evidence/components and recheck installed runtime."""
    require(runtime_versions() == authority.document["runtime_packages"], "Runtime changed during execution")
    actual = verify_model_files(authority.document, authority.files, authority.checkpoint_manifest, authority.checkpoint_root)
    require(actual == authority.models, "C1 snapshot changed during execution")
    return actual
