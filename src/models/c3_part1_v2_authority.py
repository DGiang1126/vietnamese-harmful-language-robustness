"""Fail-closed C1 approval and runtime contract for the Part1-v2 runner."""
from importlib.metadata import version
import json
from pathlib import Path
import re

from src.data.c3_part1_v2_frozen import OFFICIAL_MANIFEST_SHA256, VERSION, pinned_bytes
from src.models.c3_frozen_inference import InferenceError, MODEL_IDS, verify_checkpoint

AUTHORITY_VERSION = "c3-part1-v2-c1-authority-v1"
RAW_CONTRACT = "EXACT_TEXT_NO_EXTERNAL_PREPROCESSING"
PACKAGES = ("torch", "transformers", "tokenizers")


def checked_sha(value, description):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise InferenceError(f"Invalid SHA-256 for {description}")
    return value


def load_authority(path, sha256, mode, checkpoint_root):
    """The caller supplies the digest of Giang's separately received approval."""
    path = Path(path).resolve()
    checked_sha(sha256, "Giang C1/run authority")
    a = json.loads(pinned_bytes(path, sha256))
    if (a.get("schema_version") != AUTHORITY_VERSION or a.get("benchmark_version") != VERSION
            or a.get("benchmark_manifest_sha256") != OFFICIAL_MANIFEST_SHA256):
        raise InferenceError("Unsupported or wrong-benchmark C1 authority")
    modes = a.get("approved_modes")
    if (a.get("owner") != "Giang" or a.get("decision") != "APPROVED" or not isinstance(modes, list)
            or mode not in ("real-smoke", "full") or mode not in modes
            or any(m not in ("real-smoke", "full") for m in modes)):
        raise InferenceError(f"Giang approval for {mode} and the exact checkpoints is required")
    if set(a.get("models", {})) != set(MODEL_IDS):
        raise InferenceError("Approval must cover all three official models")
    files = {path: sha256}

    def evidence(ref, description):
        p = (path.parent / ref["path"]).resolve()
        expected = checked_sha(ref["sha256"], description)
        pinned_bytes(p, expected)
        if p in files and expected != files[p]:
            raise InferenceError(f"Conflicting authority pin on {p}")
        files[p] = expected
        return p

    checkpoint_manifest = evidence(a["checkpoint_manifest"], "C1 checkpoint manifest")
    if checkpoint_root is None:
        checkpoint_root = Path(json.loads(checkpoint_manifest.read_bytes())["frozen_root"])
    checkpoint_root = Path(checkpoint_root).resolve()
    for model in MODEL_IDS:
        spec = a["models"][model]
        if (spec.get("input_contract") != RAW_CONTRACT or spec.get("external_segmentation") != "NONE"
                or spec.get("max_length") != 128 or spec.get("truncation") is not True
                or spec.get("padding") != "DYNAMIC_BATCH" or type(spec.get("use_fast")) is not bool
                or not isinstance(spec.get("tokenizer_class"), str) or not spec["tokenizer_class"].strip()):
            raise InferenceError(f"{model}: unsupported or unverified C1 input contract; exact preprocessing is required")
        evidence(spec["train_time_input_evidence"], f"{model} train-time input evidence")
    approved_packages = a.get("runtime_packages", {})
    if set(approved_packages) != set(PACKAGES):
        raise InferenceError(f"Exact approved runtime versions required for {', '.join(PACKAGES)}")
    for package, expected in approved_packages.items():
        actual = version(package)
        if actual != expected:
            raise InferenceError(f"{package}: approved runtime {expected}, installed {actual}")
    provenance = verify_model_files(a, files, checkpoint_manifest, checkpoint_root)
    return a, files, checkpoint_manifest, checkpoint_root, provenance


def verify_model_files(a, files, manifest, root):
    for path, expected in files.items():
        pinned_bytes(path, expected)
    provenance = {}
    for model in MODEL_IDS:
        folder, proven = verify_checkpoint(manifest, model, root)
        if (proven["checkpoint_sha256_manifest"] != files[manifest]
                or a["models"][model]["component_sha256"] != proven["component_hashes"]):
            raise InferenceError(f"{model}: checkpoint components differ from owner approval")
        provenance[model] = {"folder": str(folder), **proven}
    return provenance


def verify_tokenizer(classifier, model, spec):
    cls = type(classifier.tokenizer).__name__
    is_fast = classifier.tokenizer.is_fast
    if cls != spec["tokenizer_class"] or is_fast != spec["use_fast"]:
        raise InferenceError(f"{model}: loaded tokenizer {cls}/is_fast={is_fast}, "
                             f"approved {spec['tokenizer_class']}/use_fast={spec['use_fast']}")
