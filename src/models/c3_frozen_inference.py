"""Hash-verified local fine-tuned C1 checkpoints; no pretrained/network fallback."""
from __future__ import annotations
from contextlib import nullcontext
import hashlib
import json
import math
from pathlib import Path

EXPECTED_LABELS = {0: "CLEAN", 1: "OFFENSIVE", 2: "HATE"}
MODEL_IDS = ("PhoBERT", "ViSoBERT", "XLM-R")


class InferenceError(ValueError):
    """Fail closed if checkpoint identity or model output cannot be verified."""


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _under(root, relative):
    p = (root / relative).resolve()
    if not p.is_relative_to(root.resolve()):
        raise InferenceError("Manifest path escapes frozen root")
    return p


def verify_checkpoint(manifest_path, model_id, frozen_root=None, *, tokenizer_contract=None):
    """Verify all component bytes in FINALIZE_CHECKPOINT_FREEZE manifest.

    Root override only relocates the frozen snapshot; hashes remain mandatory.
    Historical execution-time weight identity is not implied by current hashes.
    """
    if model_id not in MODEL_IDS:
        raise InferenceError("Unknown model ID")
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    # Explicit derived C1 V2 schema; the historical fast-tokenizer path below
    # remains unchanged. Import lazily to keep Part1 independent of this adapter.
    schema = manifest.get("schema_version")
    if isinstance(schema, str) and schema.startswith("c1-v2-slow-snapshot"):
        from src.models.c3_c1_v2_adapter import verify_snapshot, equal
        root = Path(frozen_root) if frozen_root else Path(manifest["frozen_root"])
        snapshot = verify_snapshot(manifest, root)
        contract = snapshot["models"][model_id]["tokenizer_contract"]
        if tokenizer_contract is not None and not equal(tokenizer_contract, contract):
            raise InferenceError("C1 V2 tokenizer contract differs from verified provenance")
        key = "XLM_R" if model_id == "XLM-R" else model_id
        return root / key / "best_model", {
            "model_id": model_id, "checkpoint_sha256_manifest": sha256_file(manifest_path),
            "component_hashes": {r["relative_path"]: r["sha256"] for r in snapshot["files"] if r["model"] == key},
            "baseline_approval": "PENDING_GIANG_CONFIRMATION", "snapshot_schema": snapshot["schema_version"],
            "tokenizer_contract": contract, "tokenizer_dependencies": snapshot["tokenizer_dependencies"],
            "runtime_packages": snapshot["runtime_packages"], "evidence_sha256": snapshot["evidence"],
            "inference_contract": snapshot["inference_contract"],
        }
    if tokenizer_contract is not None:
        raise InferenceError("Slow tokenizer contract requires the verified C1 V2 snapshot schema")
    if manifest.get("snapshot_status") != "SNAPSHOT_COMPLETE":
        raise InferenceError("Frozen snapshot is incomplete")
    root = Path(frozen_root) if frozen_root else Path(manifest["frozen_root"])
    key = "XLM_R" if model_id == "XLM-R" else model_id
    rows = [r for r in manifest.get("files", []) if r.get("model") == key]
    if not rows or len({r["relative_path"] for r in rows}) != len(rows):
        raise InferenceError("Missing or duplicate component manifest rows")
    folder = _under(root, f"{key}/best_model")
    if not folder.is_dir():
        raise InferenceError("Missing local fine-tuned checkpoint directory")
    listed = set()
    for r in rows:
        p = _under(root, r["relative_path"])
        if p.parent != folder or not p.is_file():
            raise InferenceError("Missing/misplaced checkpoint component")
        checksum = r.get("sha256", "")
        if len(checksum) != 64 or any(c not in "0123456789abcdef" for c in checksum):
            raise InferenceError("Missing/invalid SHA256")
        if p.stat().st_size != r["bytes"] or sha256_file(p) != checksum:
            raise InferenceError("Checkpoint size/hash mismatch")
        listed.add(p.name)
    actual = {p.name for p in folder.iterdir() if p.is_file()}
    if actual != listed or any(p.is_dir() for p in folder.iterdir()):
        raise InferenceError("Unmanifested checkpoint files/subdirectories")
    if not {"config.json", "tokenizer_config.json"} <= listed:
        raise InferenceError("Missing config/tokenizer config")
    if not ({"model.safetensors", "pytorch_model.bin"} & listed):
        raise InferenceError("No verified single-file fine-tuned weights; shards not supported by this snapshot adapter")
    if model_id == "PhoBERT":
        if not {"vocab.txt", "bpe.codes"} <= listed:
            raise InferenceError("Missing PhoBERT tokenizer vocabulary")
    elif "tokenizer.json" not in listed:
        raise InferenceError("Missing fast tokenizer JSON")
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    mapping = {int(k): v for k, v in config.get("id2label", {}).items()}
    if mapping != EXPECTED_LABELS or config.get("label2id") != {v: k for k, v in EXPECTED_LABELS.items()}:
        raise InferenceError("Checkpoint label mapping differs from C1")
    if config.get("num_labels", len(mapping)) != 3:
        raise InferenceError("Checkpoint num_labels must be 3")
    if not any("ForSequenceClassification" in c for c in config.get("architectures", [])):
        raise InferenceError("Not a sequence-classification checkpoint")
    return folder, {"model_id": model_id, "checkpoint_sha256_manifest": sha256_file(manifest_path),
                    "component_hashes": {r["relative_path"]: r["sha256"] for r in rows},
                    "baseline_approval": manifest.get("baseline_approval", "PENDING_GIANG_CONFIRMATION")}


def tokenizer_compat_kwargs(config):
    """v5 list-format extra_special_tokens -> v4 runtime kwargs, never edit files."""
    extra = config.get("extra_special_tokens")
    if not isinstance(extra, list):
        return {}
    tokens = []
    for token in (config.get("additional_special_tokens") or []) + extra:
        # Preserve AddedToken objects (serialized dict) using the tokenizers type.
        if isinstance(token, dict):
            from tokenizers import AddedToken
            content = token.get("content")
            if not isinstance(content, str):
                raise InferenceError("Invalid serialized special token")
            token = AddedToken(content, **{k: v for k, v in token.items() if k in {"single_word", "lstrip", "rstrip", "normalized", "special"}})
        if not isinstance(token, str) and not hasattr(token, "content"):
            raise InferenceError("Invalid special token")
        if str(token) not in {str(t) for t in tokens}:
            tokens.append(token)
    return {"extra_special_tokens": {}, "additional_special_tokens": tokens}


def validate_logits(logits, expected_rows):
    if len(logits) != expected_rows or any(len(r) != 3 for r in logits):
        raise InferenceError("Classifier logits must have shape [batch,3]")
    if any(not math.isfinite(float(x)) for row in logits for x in row):
        raise InferenceError("Nonfinite classifier logits")


class FrozenClassifier:
    def __init__(self, manifest_path, model_id, *, frozen_root=None, device="cpu", batch_size=16, max_length=128,
                 use_fast=None):
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise InferenceError("Positive integer batch size required")
        if max_length != 128:
            raise InferenceError("Historical C1 max_length=128 must be preserved")
        if use_fast is not None and type(use_fast) is not bool:
            raise InferenceError("use_fast must be an explicit boolean or None")
        folder, provenance = verify_checkpoint(manifest_path, model_id, frozen_root)
        contract = provenance.get("tokenizer_contract")
        if contract is not None:
            if use_fast not in (None, False):
                raise InferenceError("C1 V2 requires use_fast=False")
            use_fast = False
            from src.models.c3_c1_v2_adapter import verify_runtime
            verify_runtime(provenance)
        elif use_fast is None:
            use_fast = model_id != "PhoBERT"
        import torch
        from transformers import AutoTokenizer, AutoModelForSequenceClassification, set_seed
        set_seed(42)
        config = json.loads((folder / "tokenizer_config.json").read_text(encoding="utf-8"))
        self.tokenizer = AutoTokenizer.from_pretrained(str(folder), local_files_only=True,
                use_fast=use_fast, trust_remote_code=False, **tokenizer_compat_kwargs(config))
        if contract is not None:
            from src.models.c3_c1_v2_adapter import verify_loaded_tokenizer
            verify_loaded_tokenizer(self.tokenizer, contract)
        model, loading_info = AutoModelForSequenceClassification.from_pretrained(
            str(folder), local_files_only=True, trust_remote_code=False, output_loading_info=True)
        if any(loading_info.get(k) for k in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs")):
            raise InferenceError("Checkpoint load requires missing/unexpected/randomly initialized parameters")
        if model.config.num_labels != 3 or {int(k): v for k, v in model.config.id2label.items()} != EXPECTED_LABELS:
            raise InferenceError("Loaded classifier head/mapping mismatch")
        if len(self.tokenizer) > model.get_input_embeddings().num_embeddings:
            raise InferenceError("Tokenizer vocabulary exceeds embedding table")
        if contract is not None:
            model = model.float()  # C1 V2 FP32 inference, never autocast or resize.
        self.model = model.to(device).eval()
        self._c1_v2_slow = contract is not None
        self.torch = torch
        self.batch_size, self.max_length, self.device = batch_size, max_length, device
        self.provenance = {**provenance, "device": str(device), "batch_size": batch_size,
                           "max_length": max_length, "seed": 42, "model_class": type(model).__name__,
                           "tokenizer_class": type(self.tokenizer).__name__,
                           "preprocessing": "NONE; exact canonical/perturbed strings; no C2 normalizer or segmentation",
                           "tokenizer_compatibility_kwargs": sorted(tokenizer_compat_kwargs(config))}

    def predict(self, texts):
        if not texts or any(not isinstance(t, str) or not t.strip() for t in texts):
            raise InferenceError("Empty batch or blank/non-string text")
        output = []
        precision = (self.torch.autocast(device_type=str(self.device).split(":")[0], enabled=False)
                     if getattr(self, "_c1_v2_slow", False) else nullcontext())
        with self.torch.inference_mode(), precision:
            for start in range(0, len(texts), self.batch_size):
                batch = texts[start:start + self.batch_size]
                encoded = self.tokenizer(batch, padding=True, truncation=True,
                                         max_length=self.max_length, return_tensors="pt").to(self.device)
                logits = self.model(**encoded).logits.float().cpu().tolist()
                validate_logits(logits, len(batch))
                output.extend({"pred_label_id": max(range(3), key=lambda i: row[i]),
                               **{f"logit_{i}": float(row[i]) for i in range(3)}} for row in logits)
        return output
