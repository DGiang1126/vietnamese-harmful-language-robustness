"""Synthetic protocol/weight bytes only. No real checkpoints or approvals created.

SentencePiece ModelProto fixtures record an algorithm; they are deliberately
non-loadable tokenizer stand-ins, never trained or used as tokenizer assets.
Existing Task4A fixtures alone provide TEST_ONLY approval paths for regression.
"""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import numpy as np
import pytest
from sentencepiece import sentencepiece_model_pb2 as sp

from src.models import c3_c1_v2_adapter as adapter
from src.models import c3_part2_authority as authority
from src.models.c3_frozen_inference import FrozenClassifier, InferenceError, MODEL_IDS, sha256_file, verify_checkpoint
from tests.test_c3_part2_authority import approved_inputs


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def hashes(folder):
    return {p.name: sha256_file(p) for p in sorted(folder.iterdir())}


def make_package(root):
    core = dict.fromkeys(adapter.CORE_PACKAGES, "TEST_ONLY")
    dependencies = {n: adapter.version(n) for n in adapter.DEPENDENCIES}
    put(root / "environment/RUNTIME_ENVIRONMENT.json", {**core, "python": "TEST_ONLY", "tf32": False, "test_precision": "fp32"})
    (root / "environment/requirements.lock").write_text("\n".join(f"{n}=={v}" for n, v in {**core, **dependencies}.items()) + "\n")
    code = root / "environment/executed_script.py"
    code.write_text("# SYNTHETIC_TEST_ONLY_NOT_TRAINING_CODE\n")
    put(root / "environment/SOURCE_PROVENANCE.json", {"executed_script_sha256": sha256_file(code), "base_commit": "a" * 40})
    put(root / "protocol/LABEL_PREPROCESSING_CONTRACT.json", adapter.PREPROCESSING)
    put(root / "datasets/DATASET_MANIFEST.json", {"SYNTHETIC_TEST_ONLY": True})
    for model in MODEL_IDS:
        cls, algorithm, resources, arch = adapter.MODEL_SPECS[model]
        base = root / adapter.key(model)
        folder = base / "best_model"
        folder.mkdir(parents=True)
        ids = {"bos_token": 0, "eos_token": 2, "pad_token": 1, "unk_token": 3, "mask_token": 5, "cls_token": 0, "sep_token": 2}
        tokens = dict(zip(ids, ["<s>", "</s>", "<pad>", "<unk>", "<mask>", "<s>", "</s>"]))
        put(folder / "config.json", {"architectures": [arch], "id2label": adapter.LABELS,
                                     "label2id": {v: int(k) for k, v in adapter.LABELS.items()}})
        put(folder / "tokenizer_config.json", {"tokenizer_class": cls, "extra_special_tokens": {}, **tokens})
        put(folder / "special_tokens_map.json", tokens)
        (folder / "model.safetensors").write_bytes(b"SYNTHETIC_NOT_REAL_WEIGHTS")
        (folder / "training_args.bin").write_bytes(b"NEVER_UNPICKLE_THIS_TEST_FILE")
        for name in resources:
            if name.endswith(".model"):
                proto = sp.ModelProto(); proto.trainer_spec.model_type = sp.TrainerSpec.ModelType.Value(algorithm)
                (folder / name).write_bytes(proto.SerializeToString())
            else:
                (folder / name).write_bytes(b"NOT_REAL_VOCAB_OR_BPE")
        fixture = {"input_ids": [[0, 4, 2], [0, 2, 1]], "attention_mask": [[1, 1, 1], [1, 1, 0]],
                   "class": cls, "is_fast": False, "special_ids": ids}
        provenance = {"stage": "immediately_before_tokenize_train", "run_id": "SYNTHETIC_TEST_ONLY_RUN",
                      "model_source": "SYNTHETIC_TEST_ONLY_SOURCE", "model_revision": "b" * 40, "tokenizer_revision": "b" * 40,
                      "algorithm": algorithm, "asset_hashes": {n: sha256_file(folder / n) for n in (*resources, "tokenizer_config.json", "special_tokens_map.json")},
                      "runtime": {"requested_use_fast": False, "actual_is_fast": False, "actual_class": cls,
                                  "max_length": 128, "padding_side": "right", "truncation_side": "right", "special_ids": ids, "special_tokens_map": tokens},
                      "fixture": fixture, "params": {"SYNTHETIC_TEST_ONLY": True}}
        put(base / "TRAIN_TIME_TOKENIZER_PROVENANCE.json", provenance)
        put(base / "freeze_child.json", {"fixture": fixture, "offline": True})
        put(base / "freeze_child.request.json", {"with_model": True, "fixture": ["GIỮ  nguyên 😃", "Dấu\t!"]})
        put(base / "TOKENIZER_RELOAD_QA.json", {"status": "PASS", "fresh_process": True, "offline": True, "fixture_exact": True,
                                              "fp32_logits_allclose": True, "rtol": 1e-5, "atol": 1e-5})
        np.save(base / "freeze_reference_logits.npy", np.zeros((2, 3), dtype=np.float32))
        np.save(base / "freeze_child.logits.npy", np.zeros((2, 3), dtype=np.float32))
        put(base / "TrainingArguments.json", {"SYNTHETIC_TEST_ONLY": True})
        put(base / "CHECKPOINT_SELECTION.json", {"rule": "best Validation Macro-F1 epoch",
                                               "best_checkpoint": "SYNTHETIC_TEST_ONLY_SELECTED_CHECKPOINT", "params": provenance["params"]})
        frozen = hashes(folder)
        put(base / "TRAINING_COMPLETE.json", {"status": "FREEZE_PASS", "best_model_files": frozen, "params": provenance["params"]})
        put(base / "MODEL_MANIFEST.json", {"selection": "best_validation_macro_f1", "frozen_files": frozen,
                                          "run_id": provenance["run_id"], "pretrained_source": provenance["model_source"], "revision": "b" * 40,
                                          "code_sha256": sha256_file(code), "base_git_commit": "a" * 40,
                                          "dataset_manifest_sha256": sha256_file(root / "datasets/DATASET_MANIFEST.json"),
                                          "tokenizer_provenance_sha256": sha256_file(base / "TRAIN_TIME_TOKENIZER_PROVENANCE.json")})
        (base / "SHA256SUMS.txt").write_text("".join(f"{h}  best_model/{n}\n" for n, h in frozen.items()))
    return root


@pytest.fixture
def package(tmp_path):
    return make_package(tmp_path / "SYNTHETIC_TEST_ONLY_PACKAGES")


def save_snapshot(root, path):
    snapshot = adapter.build_snapshot(root)
    put(path, snapshot)
    return snapshot


@pytest.mark.parametrize("model", MODEL_IDS)
def test_exact_slow_inventory_and_provenance(package, tmp_path, model):
    path = tmp_path / "snapshot.json"
    snapshot = save_snapshot(package, path)
    folder, proven = verify_checkpoint(path, model)
    assert folder == package / adapter.key(model) / "best_model"
    assert not (folder / "tokenizer.json").exists()
    assert proven["tokenizer_contract"] == snapshot["models"][model]["tokenizer_contract"]
    assert all(sha256_file(package / n) == v["sha256"] for n, v in snapshot["evidence"].items())
    assert "decision" not in snapshot and "owner" not in snapshot


@pytest.mark.parametrize("missing", ["TRAINING_COMPLETE.json", "MODEL_MANIFEST.json", "best_model/model.safetensors"])
def test_missing_final_xlmr_cannot_be_complete(package, missing):
    (package / "XLM_R" / missing).unlink()
    with pytest.raises(InferenceError): adapter.build_snapshot(package)


@pytest.mark.parametrize("file", ["ViSoBERT/best_model/sentencepiece.bpe.model", "PhoBERT/best_model/vocab.txt", "PhoBERT/best_model/bpe.codes",
                                 "XLM_R/best_model/model.safetensors", "environment/executed_script.py", "ViSoBERT/freeze_child.logits.npy"])
@pytest.mark.parametrize("action", ["missing", "tamper"])
def test_missing_tampered_files_refused(package, tmp_path, file, action):
    path = tmp_path / "snapshot.json"; save_snapshot(package, path)
    target = package / file
    if action == "missing": target.unlink()
    else: target.write_bytes(target.read_bytes() + b"TAMPERED")
    with pytest.raises((InferenceError, FileNotFoundError, ValueError)): verify_checkpoint(path, "PhoBERT")


@pytest.mark.parametrize("mutation", ["sums", "duplicate_sum", "completion", "trial", "algorithm", "backend", "stage", "run", "revision", "source", "fixture", "qa", "logits", "preprocessing", "code", "dependency", "special_ids"])
def test_inconsistent_source_evidence_refused(package, mutation):
    base = package / "ViSoBERT"
    target = base / "MODEL_MANIFEST.json"; d = json.loads(target.read_text())
    if mutation in ("sums", "duplicate_sum"):
        p = base / "SHA256SUMS.txt"
        p.write_text(("0" + p.read_text()[1:]) if mutation == "sums" else p.read_text() * 2)
    elif mutation == "completion":
        p = base / "TRAINING_COMPLETE.json"; c = json.loads(p.read_text()); c["best_model_files"] = {}; put(p, c)
    elif mutation == "trial": d["selection"] = "last_epoch_for_optuna"; put(target, d)
    elif mutation in ("algorithm", "backend", "stage", "revision", "fixture", "special_ids"):
        p = base / "TRAIN_TIME_TOKENIZER_PROVENANCE.json"; v = json.loads(p.read_text())
        if mutation == "algorithm": v["algorithm"] = "UNIGRAM"
        if mutation == "backend": v["runtime"]["requested_use_fast"] = True
        if mutation == "stage": v["stage"] = "after_training"
        if mutation == "revision": v["tokenizer_revision"] = "c" * 40
        if mutation == "fixture": v["fixture"]["input_ids"][0][1] = 9
        if mutation == "special_ids": v["runtime"]["special_ids"]["bos_token"] = False
        put(p, v); d["tokenizer_provenance_sha256"] = sha256_file(p); put(target, d)
    elif mutation == "run": d["run_id"] = "ANOTHER_RUN"; put(target, d)
    elif mutation == "source": d["pretrained_source"] = "other"; put(target, d)
    elif mutation == "qa":
        p = base / "TOKENIZER_RELOAD_QA.json"; q = json.loads(p.read_text()); q["offline"] = False; put(p, q)
    elif mutation == "logits": np.save(base / "freeze_child.logits.npy", np.ones((2, 3), dtype=np.float32))
    elif mutation == "preprocessing":
        p = package / "protocol/LABEL_PREPROCESSING_CONTRACT.json"; q = deepcopy(adapter.PREPROCESSING); q["normalization"] = True; put(p, q)
    elif mutation == "code": d["code_sha256"] = "0" * 64; put(target, d)
    else: (package / "environment/requirements.lock").write_text("torch==TEST_ONLY\n")
    with pytest.raises(InferenceError): adapter.build_snapshot(package)


@pytest.mark.parametrize("model,wrong", [("ViSoBERT", "UNIGRAM"), ("XLM-R", "BPE")])
def test_sentencepiece_algorithm_comes_from_bytes(package, model, wrong):
    # Keep all declared hashes consistent: the algorithm still has to match.
    base = package / adapter.key(model); folder = base / "best_model"
    proto = sp.ModelProto(); proto.trainer_spec.model_type = sp.TrainerSpec.ModelType.Value(wrong)
    (folder / "sentencepiece.bpe.model").write_bytes(proto.SerializeToString())
    h = hashes(folder)
    p = base / "MODEL_MANIFEST.json"; d = json.loads(p.read_text()); d["frozen_files"] = h; put(p, d)
    p = base / "TRAINING_COMPLETE.json"; d = json.loads(p.read_text()); d["best_model_files"] = h; put(p, d)
    (base / "SHA256SUMS.txt").write_text("".join(f"{v}  best_model/{n}\n" for n, v in h.items()))
    with pytest.raises(InferenceError, match="algorithm"): adapter.build_snapshot(package)


@pytest.mark.parametrize("change", ["contract", "component", "evidence", "status", "schema", "extra"])
def test_derived_index_cannot_override_sources(package, tmp_path, change):
    path = tmp_path / "snapshot.json"; s = save_snapshot(package, path)
    if change == "contract": s["models"]["ViSoBERT"]["tokenizer_contract"]["use_fast"] = True
    if change == "component": s["files"][0]["sha256"] = "0" * 64
    if change == "evidence": s["evidence"] = {}
    if change == "status": s["snapshot_status"] = "PENDING"
    if change == "schema": s["schema_version"] += "-unknown"
    if change == "extra": s["decision"] = "TEST_ONLY_UNSUPPORTED_DECISION"
    put(path, s)
    with pytest.raises(InferenceError): verify_checkpoint(path, "ViSoBERT")


def test_byte_identical_relocation(package, tmp_path):
    path = tmp_path / "snapshot.json"; save_snapshot(package, path)
    other = tmp_path / "RELOCATED"; shutil.copytree(package, other)
    assert verify_checkpoint(path, "XLM-R", other)[0] == other / "XLM_R/best_model"


@pytest.mark.parametrize("relative", ["../escape", "C:/escape", "/escape", "a\\b", "a//b"])
def test_portable_evidence_paths(package, relative):
    with pytest.raises(InferenceError): adapter.under(package, relative)


def fake_tokenizer(contract):
    def call(self, texts, **kwargs):
        assert texts == contract["fixture_texts"]
        assert kwargs == {"truncation": True, "max_length": 128, "padding": True}
        return deepcopy(contract["fixture"])
    return type(contract["tokenizer_class"], (), {"is_fast": False, "padding_side": "right", "truncation_side": "right",
        "special_tokens_map": contract["special_tokens_map"], **{n + "_id": v for n, v in contract["special_ids"].items()},
        "__call__": call, "__len__": lambda self: 8})()


@pytest.mark.parametrize("change", [None, "backend", "sides", "ids", "encoding"])
def test_loaded_tokenizer_fixture(package, change):
    contract = adapter.build_snapshot(package)["models"]["ViSoBERT"]["tokenizer_contract"]
    tok = fake_tokenizer(contract)
    if change == "backend": tok.is_fast = True
    if change == "sides": tok.padding_side = "left"
    if change == "ids": tok.mask_token_id = 6
    if change == "encoding": contract["fixture"]["input_ids"][0][1] = 99; tok = fake_tokenizer(contract); contract = deepcopy(contract); contract["fixture"]["input_ids"][0][1] = 4
    if change:
        with pytest.raises(InferenceError): adapter.verify_loaded_tokenizer(tok, contract)
    else: adapter.verify_loaded_tokenizer(tok, contract)


@pytest.mark.parametrize("model", MODEL_IDS)
@pytest.mark.parametrize("requested", [False, None])
def test_loader_uses_false_offline_fp32_no_resize(package, tmp_path, monkeypatch, model, requested):
    path = tmp_path / "snapshot.json"; s = save_snapshot(package, path)
    contract = s["models"][model]["tokenizer_contract"]; calls = []
    monkeypatch.setattr(adapter, "verify_runtime", lambda s: None)
    class Model:
        config = SimpleNamespace(num_labels=3, id2label={int(k): v for k, v in adapter.LABELS.items()})
        def get_input_embeddings(self): return SimpleNamespace(num_embeddings=8)
        def float(self): calls.append("float32"); return self
        def to(self, device): calls.append(device); return self
        def eval(self): return self
    class AutoTok:
        @staticmethod
        def from_pretrained(location, **kw):
            assert kw["use_fast"] is False and kw["local_files_only"] and kw["trust_remote_code"] is False
            return fake_tokenizer(contract)
    class AutoModel:
        @staticmethod
        def from_pretrained(location, **kw):
            assert kw == {"local_files_only": True, "trust_remote_code": False, "output_loading_info": True}
            return Model(), {}
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(AutoTokenizer=AutoTok, AutoModelForSequenceClassification=AutoModel, set_seed=lambda seed: None))
    obj = FrozenClassifier(path, model, use_fast=requested)
    assert obj.provenance["tokenizer_contract"] == contract and calls == ["float32", "cpu"]
    with pytest.raises(InferenceError, match="use_fast=False"): FrozenClassifier(path, model, use_fast=True)


def test_dependency_gate_and_missing_dependency(package, monkeypatch):
    snapshot = adapter.build_snapshot(package)
    monkeypatch.setattr(adapter, "version", lambda name: ({**snapshot["runtime_packages"], **snapshot["tokenizer_dependencies"]})[name])
    adapter.verify_runtime(snapshot)
    monkeypatch.setattr(adapter, "version", lambda name: "WRONG")
    with pytest.raises(InferenceError, match="runtime"): adapter.verify_runtime(snapshot)
    def missing(name): raise adapter.PackageNotFoundError(name)
    monkeypatch.setattr(adapter, "version", missing)
    with pytest.raises(InferenceError, match="Missing"): adapter.dependency_versions()


def test_authority_and_reverify_share_loader_contract(package, approved_inputs, monkeypatch):
    a = approved_inputs; snapshot = save_snapshot(package, a.checkpoint_manifest)
    monkeypatch.setattr(adapter, "verify_runtime", lambda s: None)
    monkeypatch.setattr(authority, "verify_runtime", lambda s: None)
    for document in (a.document, a.shared):
        document["checkpoint_manifest"]["sha256"] = sha256_file(a.checkpoint_manifest)
        for model in MODEL_IDS:
            spec = document["models"][model]
            spec["tokenizer_class"] = snapshot["models"][model]["tokenizer_contract"]["tokenizer_class"]
            spec["component_sha256"] = {r["relative_path"]: r["sha256"] for r in snapshot["files"] if r["model"] == adapter.key(model)}
            p = package / adapter.key(model) / "TRAIN_TIME_TOKENIZER_PROVENANCE.json"
            spec["train_time_input_evidence"] = {"path": str(p), "sha256": sha256_file(p)}
    accepted = a.check(checkpoint_root=package)
    assert authority.reverify_authority(accepted) == accepted.models
    for model in MODEL_IDS:
        assert verify_checkpoint(a.checkpoint_manifest, model, package)[1] == {k: v for k, v in accepted.models[model].items() if k != "folder"}
    a.document["models"]["ViSoBERT"]["use_fast"] = True
    a.shared["models"]["ViSoBERT"]["use_fast"] = True
    with pytest.raises(InferenceError, match="contradicts"): a.check(checkpoint_root=package)


def test_runtime_failure_precedes_any_model_load(package, tmp_path, monkeypatch):
    path = tmp_path / "snapshot.json"; save_snapshot(package, path)
    def missing(name): raise adapter.PackageNotFoundError(name)
    monkeypatch.setattr(adapter, "version", missing)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace())
    with pytest.raises(InferenceError, match="Missing"): FrozenClassifier(path, "ViSoBERT", use_fast=False)


@pytest.mark.parametrize("model", MODEL_IDS)
def test_explicit_contract_cannot_override_manifest(package, tmp_path, model):
    path = tmp_path / "snapshot.json"; s = save_snapshot(package, path)
    c = deepcopy(s["models"][model]["tokenizer_contract"]); c["use_fast"] = True
    with pytest.raises(InferenceError, match="differs"):
        verify_checkpoint(path, model, tokenizer_contract=c)


def test_actual_dependency_gate_used_during_authority_reverification(package, approved_inputs, monkeypatch):
    # Exercise the authority wrapper without manufacturing an Owner record.
    a = approved_inputs; s = save_snapshot(package, a.checkpoint_manifest)
    a.document["runtime_packages"] = s["runtime_packages"]
    files = {a.checkpoint_manifest: sha256_file(a.checkpoint_manifest)}
    monkeypatch.setattr(adapter, "version", lambda name: "WRONG_DEPENDENCY")
    with pytest.raises(InferenceError, match="dependency runtime"):
        authority.verify_model_files(a.document, files, a.checkpoint_manifest, package)


def test_legacy_manifest_does_not_accept_injected_slow_contract(tmp_path):
    from tests.test_c3_frozen_inference import mock_snapshot
    path, _ = mock_snapshot(tmp_path)
    with pytest.raises(InferenceError, match="requires"):
        verify_checkpoint(path, "ViSoBERT", tokenizer_contract={"use_fast": False})


def test_snapshot_cli_success_and_no_overwrite(package, tmp_path):
    from scripts.c3_c1_v2_snapshot import main
    output = tmp_path / "inventory.json"
    assert main(["--checkpoint-root", str(package), "--output", str(output)]) == 0
    before = output.read_bytes()
    assert main(["--checkpoint-root", str(package), "--output", str(output)]) == 2
    assert output.read_bytes() == before
    verify_checkpoint(output, "XLM-R")


def test_snapshot_cli_missing_xlmr_publishes_nothing(package, tmp_path):
    from scripts.c3_c1_v2_snapshot import main
    (package / "XLM_R/TRAINING_COMPLETE.json").unlink()
    output = tmp_path / "inventory.json"
    assert main(["--checkpoint-root", str(package), "--output", str(output)]) == 2
    assert not output.exists()


@pytest.mark.parametrize("field", ["tokenizer_contract", "tokenizer_dependencies", "evidence_sha256", "snapshot_schema", "inference_contract"])
def test_new_provenance_bound_to_shards_and_resume(package, tmp_path, field):
    from scripts import c3_part2_severity_inference as runner
    from src.models import c3_part2_shards as shards
    path = tmp_path / "snapshot.json"; snapshot = save_snapshot(package, path)
    model = "ViSoBERT"
    _, proven = verify_checkpoint(path, model)
    spec = {"tokenizer_class": proven["tokenizer_contract"]["tokenizer_class"], "use_fast": False,
            "input_contract": "EXACT_TEXT_NO_EXTERNAL_PREPROCESSING", "max_length": 128}
    a = SimpleNamespace(files={path: sha256_file(path)}, checkpoint_manifest=path,
                        models={model: proven}, document={"models": {model: spec}})
    contract = runner._model_contracts(a, (model,))[model]
    context = {"model_contracts": {model: contract}, "mode": "real-smoke", "execution": {"device": "cpu"}}
    observed = {**proven, "tokenizer_class": spec["tokenizer_class"], "tokenizer_is_fast": False, "device": "cpu"}
    shards._validate_provenance(context, model, {"verified_contract": contract, "observed": observed})
    output = tmp_path / "TEST_ONLY_RESUME"; output.mkdir()
    shards.bind_context(output, context, False)
    changed = deepcopy(context); changed["model_contracts"][model][field] = "CHANGED_TEST_ONLY"
    with pytest.raises(InferenceError, match="changed"): shards.bind_context(output, changed, True)
    observed[field] = "CHANGED_TEST_ONLY"
    with pytest.raises(InferenceError, match="mismatch"):
        shards._validate_provenance(context, model, {"verified_contract": contract, "observed": observed})


def test_slow_predict_disables_autocast_without_touching_input():
    from contextlib import nullcontext
    calls = []
    class Encoded(dict):
        def to(self, device): return self
    class Tensor:
        def float(self): return self
        def cpu(self): return self
        def tolist(self): return [[1., 0., 0.]]
    def tok(texts, **kwargs): calls.append((texts, kwargs)); return Encoded()
    obj = FrozenClassifier.__new__(FrozenClassifier)
    obj.tokenizer = tok; obj.model = lambda **kw: SimpleNamespace(logits=Tensor())
    def autocast(**kwargs): calls.append(kwargs); return nullcontext()
    obj.torch = SimpleNamespace(inference_mode=nullcontext, autocast=autocast)
    obj.batch_size = 1; obj.max_length = 128; obj.device = "cpu"; obj._c1_v2_slow = True
    assert obj.predict(["GIỮ  😃\t!"])[0]["pred_label_id"] == 0
    assert calls[0] == {"device_type": "cpu", "enabled": False}
    assert calls[1][0] == ["GIỮ  😃\t!"]


@pytest.mark.parametrize("change", ["source_commit", "params", "selection", "missing_tokenizer_config_pin"])
def test_final_provenance_cannot_be_incomplete(package, change):
    base = package / "PhoBERT"
    if change == "source_commit":
        p = package / "environment/SOURCE_PROVENANCE.json"; d = json.loads(p.read_text()); d.pop("base_commit"); put(p, d)
    elif change in ("params", "selection"):
        p = base / "CHECKPOINT_SELECTION.json"; d = json.loads(p.read_text()); d.pop("params" if change == "params" else "rule"); put(p, d)
    else:
        p = base / "TRAIN_TIME_TOKENIZER_PROVENANCE.json"; d = json.loads(p.read_text()); d["asset_hashes"].pop("tokenizer_config.json"); put(p, d)
        p = base / "MODEL_MANIFEST.json"; d = json.loads(p.read_text()); d["tokenizer_provenance_sha256"] = sha256_file(base / "TRAIN_TIME_TOKENIZER_PROVENANCE.json"); put(p, d)
    with pytest.raises(InferenceError): adapter.build_snapshot(package)


@pytest.mark.parametrize("metadata", [None, 1, {"historical": 1}])
def test_legacy_schema_metadata_remains_opaque(tmp_path, metadata):
    from tests.test_c3_frozen_inference import mock_snapshot
    path, folder = mock_snapshot(tmp_path)
    snapshot = json.loads(path.read_text()); snapshot["schema_version"] = metadata; put(path, snapshot)
    assert verify_checkpoint(path, "ViSoBERT")[0] == folder
