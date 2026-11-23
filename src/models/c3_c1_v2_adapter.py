"""Read-only C1 V2 package reconciliation. A complete inventory is NOT approval.

No checkpoint/tokenizer writes, network access, training or model execution.
The original per-model evidence remains authoritative and is rehashed on use.
"""
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path, PurePosixPath
import re

from src.models.c3_frozen_inference import InferenceError, MODEL_IDS, sha256_file

SNAPSHOT_VERSION = "c1-v2-slow-snapshot-v1"
DEPENDENCIES = ("sentencepiece", "protobuf", "safetensors")
CORE_PACKAGES = ("torch", "transformers", "tokenizers")
MODEL_SPECS = {
    "PhoBERT": ("PhobertTokenizer", "BPE", ("vocab.txt", "bpe.codes"), "RobertaForSequenceClassification"),
    "ViSoBERT": ("XLMRobertaTokenizer", "BPE", ("sentencepiece.bpe.model",), "XLMRobertaForSequenceClassification"),
    "XLM-R": ("XLMRobertaTokenizer", "UNIGRAM", ("sentencepiece.bpe.model",), "XLMRobertaForSequenceClassification"),
}
COMMON_EVIDENCE = (
    "environment/RUNTIME_ENVIRONMENT.json", "environment/requirements.lock",
    "environment/SOURCE_PROVENANCE.json", "environment/executed_script.py",
    "protocol/LABEL_PREPROCESSING_CONTRACT.json", "datasets/DATASET_MANIFEST.json",
)
MODEL_EVIDENCE = (
    "MODEL_MANIFEST.json", "SHA256SUMS.txt", "TRAIN_TIME_TOKENIZER_PROVENANCE.json",
    "TOKENIZER_RELOAD_QA.json", "TRAINING_COMPLETE.json", "CHECKPOINT_SELECTION.json",
    "TrainingArguments.json", "freeze_child.json", "freeze_child.request.json",
    "freeze_reference_logits.npy", "freeze_child.logits.npy",
)
LABELS = {"0": "CLEAN", "1": "OFFENSIVE", "2": "HATE"}
INFERENCE_CONTRACT = {"dtype": "float32", "autocast": False, "tf32": False}
PREPROCESSING = {"labels": LABELS, "text": 'fillna("").astype(str)', "duplicates": "keep",
                 "word_segmentation": False, "normalization": False, "max_length": 128}


def require(ok, message):
    if not ok:
        raise InferenceError(message)


def equal(a, b):
    """JSON comparison also distinguishes booleans from integer IDs/settings."""
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def key(model):
    return "XLM_R" if model == "XLM-R" else model


def under(root, relative):
    require(isinstance(relative, str) and relative and "\\" not in relative,
            "Invalid portable package path")
    rel = PurePosixPath(relative)
    require(not rel.is_absolute() and all(p not in ("", ".", "..") and ":" not in p for p in relative.split("/")),
            "Package path escapes frozen root")
    path = root / relative
    require(path.resolve().is_relative_to(root.resolve()) and not any(p.is_symlink() for p in (path, *path.parents)),
            "Package symlink/path escapes frozen root")
    return path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def component_map(value):
    require(isinstance(value, dict) and value, "Missing frozen component hashes")
    for name, checksum in value.items():
        require(isinstance(name, str) and name not in ("", ".", "..") and not any(c in name for c in "/\\:"),
                "Invalid component basename")
        require(isinstance(checksum, str) and re.fullmatch(r"[0-9a-f]{64}", checksum), "Invalid component SHA-256")
    return value


def sentencepiece_algorithm(path):
    try:
        from sentencepiece import sentencepiece_model_pb2
    except ImportError as error:
        raise InferenceError("Slow tokenizer requires SentencePiece and its protobuf dependency") from error
    try:
        proto = sentencepiece_model_pb2.ModelProto()
        proto.ParseFromString(path.read_bytes())
        require(proto.HasField("trainer_spec") and proto.trainer_spec.HasField("model_type"),
                "Missing SentencePiece algorithm provenance in asset")
        return sentencepiece_model_pb2.TrainerSpec.ModelType.Name(proto.trainer_spec.model_type)
    except InferenceError:
        raise
    except Exception as error:
        raise InferenceError("Invalid SentencePiece asset") from error


def dependency_versions():
    try:
        return {name: version(name) for name in DEPENDENCIES}
    except PackageNotFoundError as error:
        raise InferenceError(f"Missing C1 V2 tokenizer/weights dependency: {error.name}") from error


def verify_runtime(snapshot):
    require(equal(dependency_versions(), snapshot["tokenizer_dependencies"]), "Incompatible tokenizer/weights dependency runtime")
    require(equal({name: version(name) for name in CORE_PACKAGES}, snapshot["runtime_packages"]),
            "Incompatible C1 V2 core runtime")


def _fixture(fixture, cls, special_ids):
    require(fixture.get("class") == cls and fixture.get("is_fast") is False
            and equal(fixture.get("special_ids"), special_ids), "Tokenizer fixture identity mismatch")
    ids, masks = fixture.get("input_ids"), fixture.get("attention_mask")
    require(isinstance(ids, list) and ids and isinstance(masks, list) and len(ids) == len(masks), "Invalid tokenizer fixture rows")
    for row, mask in zip(ids, masks):
        require(isinstance(row, list) and isinstance(mask, list) and 0 < len(row) <= 128 and len(row) == len(mask)
                and all(type(i) is int and i >= 0 for i in row)
                and all(type(i) is int and i in (0, 1) for i in mask), "Invalid tokenizer fixture encoding")


def _model(root, model, evidence):
    folder_key = key(model)
    base = root / folder_key
    docs = {name: read_json(base / name) for name in MODEL_EVIDENCE if name.endswith(".json")}
    manifest, completion = docs["MODEL_MANIFEST.json"], docs["TRAINING_COMPLETE.json"]
    require(completion.get("status") == "FREEZE_PASS", f"{model}: final FREEZE_PASS required")
    require(manifest.get("selection") == "best_validation_macro_f1", f"{model}: trial/non-final checkpoint refused")
    selection = docs["CHECKPOINT_SELECTION.json"]
    require(selection.get("rule") == "best Validation Macro-F1 epoch"
            and isinstance(selection.get("best_checkpoint"), str) and selection["best_checkpoint"].strip(),
            f"{model}: missing final checkpoint selection evidence")
    hashes = component_map(manifest.get("frozen_files"))
    require(equal(hashes, completion.get("best_model_files")), f"{model}: completion/manifest mismatch")
    sums = {}
    for line in (base / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        require(len(parts) == 2 and parts[1].startswith("best_model/"), "Invalid SHA256SUMS entry")
        name = parts[1][len("best_model/"):]
        require(name not in sums, "Duplicate SHA256SUMS entry")
        sums[name] = parts[0]
    require(equal(hashes, sums), f"{model}: SHA256SUMS/manifest mismatch")
    folder = under(root, f"{folder_key}/best_model")
    require(folder.is_dir() and {p.name for p in folder.iterdir()} == set(hashes), f"{model}: checkpoint inventory mismatch")
    rows = []
    for name, checksum in sorted(hashes.items()):
        relative = f"{folder_key}/best_model/{name}"
        p = under(root, relative)
        require(p.is_file() and sha256_file(p) == checksum, f"{model}: component hash mismatch: {name}")
        rows.append({"model": folder_key, "relative_path": relative, "bytes": p.stat().st_size, "sha256": checksum})
    cls, algorithm, resources, architecture = MODEL_SPECS[model]
    require({"config.json", "tokenizer_config.json", "special_tokens_map.json", *resources} <= set(hashes)
            and bool({"model.safetensors", "pytorch_model.bin"} & set(hashes)), f"{model}: missing slow tokenizer/weights resources")
    config, tc = read_json(folder / "config.json"), read_json(folder / "tokenizer_config.json")
    require(equal(config.get("id2label"), LABELS) and equal(config.get("label2id"), {v: int(k) for k, v in LABELS.items()})
            and type(config.get("num_labels", 3)) is int and config.get("num_labels", 3) == 3
            and config.get("architectures") == [architecture], f"{model}: classification architecture/labels mismatch")
    require(tc.get("tokenizer_class") == cls and not isinstance(tc.get("extra_special_tokens"), list),
            f"{model}: unsupported slow tokenizer config")
    if model != "PhoBERT":
        require(sentencepiece_algorithm(folder / resources[0]) == algorithm, f"{model}: SentencePiece algorithm mismatch")
    provenance = docs["TRAIN_TIME_TOKENIZER_PROVENANCE.json"]
    runtime = provenance.get("runtime", {})
    params = provenance.get("params")
    require(isinstance(params, dict) and params and equal(params, completion.get("params"))
            and equal(params, selection.get("params")), f"{model}: training parameter provenance mismatch")
    require(manifest.get("tokenizer_provenance_sha256") == evidence[f"{folder_key}/TRAIN_TIME_TOKENIZER_PROVENANCE.json"]["sha256"],
            f"{model}: tokenizer provenance pin mismatch")
    require(provenance.get("stage") == "immediately_before_tokenize_train"
            and provenance.get("run_id") == manifest.get("run_id")
            and provenance.get("model_source") == manifest.get("pretrained_source")
            and isinstance(manifest.get("pretrained_source"), str) and manifest["pretrained_source"].strip()
            and provenance.get("model_revision") == provenance.get("tokenizer_revision") == manifest.get("revision")
            and isinstance(manifest.get("revision"), str) and re.fullmatch(r"[0-9a-f]{40}", manifest["revision"])
            and provenance.get("algorithm") == algorithm, f"{model}: train-time provenance mismatch")
    require(runtime.get("requested_use_fast") is False and runtime.get("actual_is_fast") is False
            and runtime.get("actual_class") == cls and type(runtime.get("max_length")) is int and runtime["max_length"] == 128
            and runtime.get("padding_side") == runtime.get("truncation_side") == "right", f"{model}: slow tokenizer runtime contract mismatch")
    assets = component_map(provenance.get("asset_hashes"))
    require({"tokenizer_config.json", "special_tokens_map.json", *resources} <= set(assets)
            and all(name in hashes and (name == "special_tokens_map.json" or checksum == hashes[name])
                                               for name, checksum in assets.items()), f"{model}: train/final tokenizer resources mismatch")
    # save_pretrained expands strings to AddedToken dictionaries in the special map.
    # tokenizer_config is byte-identical; the saved encoding fixture must also match.
    special_ids, special_tokens = runtime.get("special_ids"), runtime.get("special_tokens_map")
    require(isinstance(special_ids, dict) and set(special_ids) == {"bos_token", "eos_token", "pad_token", "unk_token", "mask_token", "cls_token", "sep_token"}
            and all(type(i) is int and i >= 0 for i in special_ids.values())
            and isinstance(special_tokens, dict) and set(special_tokens) == set(special_ids), "Invalid special token provenance")
    special_map = read_json(folder / "special_tokens_map.json")
    for name, token in special_tokens.items():
        value = special_map.get(name)
        require(isinstance(token, str) and tc.get(name) == token
                and (value.get("content") if isinstance(value, dict) else value) == token, "Special token names mismatch")
    fixture = provenance.get("fixture", {})
    _fixture(fixture, cls, special_ids)
    require(equal(fixture, docs["freeze_child.json"].get("fixture")) and docs["freeze_child.json"].get("offline") is True,
            f"{model}: offline tokenizer fixture mismatch")
    request = docs["freeze_child.request.json"]
    texts = request.get("fixture")
    require(request.get("with_model") is True and isinstance(texts, list) and len(texts) == len(fixture["input_ids"])
            and all(isinstance(t, str) for t in texts), "Missing exact reload fixture texts")
    qa = docs["TOKENIZER_RELOAD_QA.json"]
    require(qa.get("status") == "PASS" and all(qa.get(n) is True for n in ("fresh_process", "offline", "fixture_exact", "fp32_logits_allclose"))
            and type(qa.get("rtol")) in (int, float) and type(qa.get("atol")) in (int, float)
            and qa["rtol"] == qa["atol"] == 1e-5, f"{model}: reload QA missing or incompatible")
    import numpy as np
    ref, actual = (np.load(base / name, allow_pickle=False) for name in ("freeze_reference_logits.npy", "freeze_child.logits.npy"))
    require(ref.shape == actual.shape == (len(texts), 3) and ref.dtype == actual.dtype == np.dtype("float32")
            and np.isfinite(ref).all() and np.isfinite(actual).all() and np.allclose(ref, actual, rtol=1e-5, atol=1e-5), "Saved FP32 reload logits mismatch")
    contract = {"model_id": model, "tokenizer_class": cls, "use_fast": False, "algorithm": algorithm,
                "resource_files": list(resources), "padding_side": "right", "truncation_side": "right",
                "max_length": 128, "special_ids": special_ids, "special_tokens_map": special_tokens,
                "fixture": fixture, "fixture_texts": texts}
    return rows, {"manifest": manifest, "tokenizer_contract": contract,
                  "train_time_input_evidence": {"relative_path": f"{folder_key}/TRAIN_TIME_TOKENIZER_PROVENANCE.json",
                                                **evidence[f"{folder_key}/TRAIN_TIME_TOKENIZER_PROVENANCE.json"]}}


def build_snapshot(frozen_root):
    """Return a derived complete index only after validating all three FINAL packages.

    Caller may publish this inventory outside the frozen root. No Owner decision
    or authority is generated. Missing XLM-R raises before any index is returned.
    """
    root = Path(frozen_root).resolve()
    evidence = {}
    for relative in (*COMMON_EVIDENCE, *(f"{key(m)}/{n}" for m in MODEL_IDS for n in MODEL_EVIDENCE)):
        p = under(root, relative)
        require(p.is_file(), f"Missing final C1 V2 evidence: {relative}")
        evidence[relative] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    preprocessing = read_json(root / "protocol/LABEL_PREPROCESSING_CONTRACT.json")
    require(equal(preprocessing, PREPROCESSING), "C1 V2 preprocessing contract mismatch")
    env = read_json(root / "environment/RUNTIME_ENVIRONMENT.json")
    lock = {}
    for line in (root / "environment/requirements.lock").read_text(encoding="utf-8").splitlines():
        if "==" in line and not line.startswith("#"):
            name, ver = line.strip().split("==", 1)
            require(name not in lock, "Duplicate environment lock package")
            lock[name] = ver
    require(all(isinstance(lock.get(n), str) and lock[n] for n in (*CORE_PACKAGES, *DEPENDENCIES)), "Incomplete C1 V2 dependency lock")
    require(all(env.get(n) == lock[n] for n in ("torch", "transformers")) and env.get("tf32") is False
            and env.get("test_precision") == "fp32" and isinstance(env.get("python"), str), "C1 V2 environment mismatch")
    code_sha = evidence["environment/executed_script.py"]["sha256"]
    source = read_json(root / "environment/SOURCE_PROVENANCE.json")
    require(source.get("executed_script_sha256") == code_sha
            and isinstance(source.get("base_commit"), str) and re.fullmatch(r"[0-9a-f]{40}", source["base_commit"]),
            "Executed training source pin/commit mismatch")
    rows, models = [], {}
    for model in MODEL_IDS:
        components, spec = _model(root, model, evidence)
        manifest = spec["manifest"]
        require(manifest.get("code_sha256") == code_sha and manifest.get("base_git_commit") == source.get("base_commit")
                and manifest.get("dataset_manifest_sha256") == evidence["datasets/DATASET_MANIFEST.json"]["sha256"],
                f"{model}: source/dataset provenance mismatch")
        rows.extend(components)
        models[model] = spec
    run_ids = {spec["manifest"].get("run_id") for spec in models.values()}
    require(len(run_ids) == 1 and all(isinstance(r, str) and r for r in run_ids), "Mixed C1 V2 training runs")
    return {"schema_version": SNAPSHOT_VERSION, "snapshot_status": "SNAPSHOT_COMPLETE", "frozen_root": str(root),
            "run_id": next(iter(run_ids)), "files": rows, "models": models, "evidence": evidence,
            "runtime_packages": {n: lock[n] for n in CORE_PACKAGES}, "tokenizer_dependencies": {n: lock[n] for n in DEPENDENCIES},
            "training_python": env["python"], "preprocessing": preprocessing, "inference_contract": INFERENCE_CONTRACT.copy()}


def verify_snapshot(snapshot, frozen_root):
    require(snapshot.get("schema_version") == SNAPSHOT_VERSION and snapshot.get("snapshot_status") == "SNAPSHOT_COMPLETE",
            "Unsupported/incomplete C1 V2 slow snapshot")
    expected = build_snapshot(frozen_root)
    require(equal({k: v for k, v in snapshot.items() if k != "frozen_root"},
                  {k: v for k, v in expected.items() if k != "frozen_root"}), "Derived snapshot/source manifest mismatch")
    return expected


def verify_loaded_tokenizer(tokenizer, contract):
    require(type(tokenizer).__name__ == contract["tokenizer_class"] and tokenizer.is_fast is False,
            "Loaded slow tokenizer class/backend mismatch")
    require(tokenizer.padding_side == contract["padding_side"] and tokenizer.truncation_side == contract["truncation_side"]
            and equal({name: getattr(tokenizer, name + "_id", None) for name in contract["special_ids"]}, contract["special_ids"])
            and equal(tokenizer.special_tokens_map, contract["special_tokens_map"]), "Loaded tokenizer special tokens/sides mismatch")
    encoded = tokenizer(contract["fixture_texts"], truncation=True, max_length=128, padding=True)
    require(equal(encoded["input_ids"], contract["fixture"]["input_ids"])
            and equal(encoded["attention_mask"], contract["fixture"]["attention_mask"]), "Loaded tokenizer fixture encoding mismatch")
