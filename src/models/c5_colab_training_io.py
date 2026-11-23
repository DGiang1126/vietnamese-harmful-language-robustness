"""CPU-safe authority, input staging and checkpoint storage for C5 Colab V1."""
from collections import Counter
import csv
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import shutil
from uuid import uuid4

RUN = "20261121_c5_combined_train_v1"
STRATEGY_OWNER = {"C5_A": "Giang", "C5_B": "Tín"}
MODELS = ("phobert", "visobert", "xlm_roberta")
LABELS = {0: "CLEAN", 1: "OFFENSIVE", 2: "HATE"}
CONTRACT_SHA = "62bcec05181f3569ad563320ef31cb2c36f853e31de6214e962c372a7d5a58e5"
CONTRACT = "c5_joint_training_contract_v1_accepted.yaml"
ACCEPTANCE_SHA = "80baf2d9e8a7806a2ffde73abd5766518420605ac607b93dbf310905bec2b602"
PREPARATION_SHA = "9e897956e950e6712b592d74935f22ad6a014353243c54a99f93264647b806b5"
TRAIN_PINS = {"C5_A": ("e37efe9478737848c90714164bb10449acd79202d543ba581628856780dd54a6", 11348973,
                        "a56f0d84239c55c67ce692670b3231813ae2f432aca76f6a00890692f13ab37d"),
              "C5_B": ("e54d783d105a33c7a97e85de1098727197275b43fed8a135a8f22092c113fd6e", 11369820,
                        "16ca4adcb53e92eb11ae333cf3a88b047de14432f61f1f5a43d61c888df551db")}
DEV_SHA = "91e4ab66a712e52f89d3f6d6d8ae2c6a5ef088837ebd86e3659e4c5ee1e2157f"
DEV_ORDERED_SHA = "d68f42027dc0ef6267286e0a45a78453ed3c77825a5f33f5fa3a8188ddfe5b55"
NOTEBOOK = "C5_SHARED_FINETUNING_L4_V1.ipynb"
LOCK = "c5_colab_l4_runtime_v1_proposal.json"
MARKER = "CHECKPOINT_COMPLETE.json"
SUMS = "SHA256SUMS.txt"
CHECKPOINT_PATTERN = re.compile(r"checkpoint-(\d+)(?:__[a-z0-9]+)?\Z")

# A later reviewed runner must embed the content hash of the separately granted GO.
# No CLI/notebook variable or uploaded file can provide the trust anchor in V1.
FULL_GO_SHA256 = None


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def digest(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    payload = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    with path.open("xb") as handle:
        handle.write(payload)
    require(path.read_bytes() == payload, f"JSON readback failed: {path.name}")


def check(path, expected, size=None):
    require(path.is_file() and not path.is_symlink(), f"Missing or symlinked pinned file: {path}")
    require(size is None or path.stat().st_size == size, f"File size mismatch: {path}")
    require(sha(path) == expected, f"SHA-256 mismatch: {path}")
    return path


def safe_relative(root, rel):
    require(isinstance(rel, str) and "\\" not in rel and ":" not in rel
            and all(part not in ("", ".", "..") for part in rel.split("/")), f"Unsafe relative path: {rel}")
    path = root.joinpath(*rel.split("/"))
    require(path.resolve().is_relative_to(root.resolve()) and not any(p.is_symlink() for p in (path, *path.parents) if p != root and p.is_relative_to(root)),
            f"Path escapes root or uses symlink: {rel}")
    return path


def validate_controls(strategy, model, mode, owner, run_id):
    require(strategy in STRATEGY_OWNER and STRATEGY_OWNER[strategy] == owner, "Owner and strategy do not match")
    require(model in MODELS and mode in ("preflight", "smoke", "full"), "Unexpected model or run mode")
    require(isinstance(run_id, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", run_id), "Unsafe run ID")
    require(mode != "smoke" or run_id.startswith("smoke-"), "Smoke run ID must start with smoke-")
    require(mode != "full" or not run_id.startswith("smoke-"), "Full mode cannot reuse a smoke run ID")


def verify_full_go(root, scope):
    require(FULL_GO_SHA256 is not None, "FULL_TRAINING_OWNER_GO_PENDING: V1 has no approved full-training trust anchor")
    path = check(safe_relative(root, "configs/FULL_TRAINING_OWNER_GO.json"), FULL_GO_SHA256)
    record = read_json(path)
    require(record["schema"] == "c5-full-training-owner-go-v1" and record["decision"] == "GO"
            and record["contract_sha256"] == CONTRACT_SHA and scope in record["approved_run_identities"], "Full GO scope mismatch")


def bootstrap(root):
    for rel in ("notebooks", "configs", f"datasets/{RUN}/C5_A", f"datasets/{RUN}/C5_B", "datasets/original_dev",
                "reports/preflight", "reports/smoke", "reports/aggregation",
                *(f"runs/{s}/{m}" for s in STRATEGY_OWNER for m in MODELS)):
        safe_relative(root, rel).mkdir(parents=True, exist_ok=True)


def stage_file(source, target, expected, size=None):
    check(source, expected, size)
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as a, target.open("xb") as b:
        shutil.copyfileobj(a, b)
    check(target, expected, size)
    return target


def training_profile(contract, model):
    joint = contract["paired_training"]
    model_cfg = contract["models"][model]
    require(set(contract["models"]) == set(MODELS) and {(r["model"], r["strategy"]) for r in contract["runs"]}
            == {(m, s) for m in MODELS for s in STRATEGY_OWNER}, "Unexpected contract run matrix")
    model_args = model_cfg["training"]
    args = {**joint["training_arguments"], **{k: model_args[k] for k in ("learning_rate", "num_train_epochs", "gradient_accumulation_steps")}}
    require(args["fp16"] and not args["bf16"] and not args["tf32"] and args["seed"] == args["data_seed"] == 42
            and args["eval_strategy"] == args["save_strategy"] == "epoch" and args["metric_for_best_model"] == "macro_f1"
            and args["per_device_train_batch_size"] * args["gradient_accumulation_steps"] == model_args["effective_batch_size"],
            "Contract training invariants failed")
    profile = {k: joint[k] for k in ("training_arguments", "preprocess", "checkpoint_selection")}
    return args, model_cfg, digest({**profile, "model": model_cfg})


def rows_from_csv(path, kind, strategy=None, fieldnames=None):
    """Match C1's audited DEV read and preserve embedded newlines in prepared TRAIN."""
    with path.open(encoding="utf-8-sig" if kind == "dev" else "utf-8", newline=None if kind == "dev" else "") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames == (["free_text", "label_id"] if kind == "dev" else fieldnames), f"Wrong {kind} CSV schema")
        rows, ids, usage = [], set(), Counter()
        labels = Counter()
        previous = (-1, -1)
        for i, row in enumerate(reader):
            require(None not in row and None not in row.values() and row["label_id"] in ("0", "1", "2"), f"Malformed {kind} row {i}")
            text, y = row["free_text"], int(row["label_id"])
            rows.append((text, y))
            labels[y] += 1
            if kind == "train":
                original = i < 24048
                idx = int(row["source_row_index"])
                require(0 <= idx < 24048 and row["source_id"] == f"train_{idx:06d}" and row["record_id"] not in ids
                        and sha256(text.encode()).hexdigest() == row["text_sha256"], f"TRAIN source or text mismatch at row {i}")
                if original:
                    require(row["strategy"] == "SHARED" and row["record_type"] == "ORIGINAL" and idx == i
                            and row["record_id"] == "c1_v2:" + row["source_id"], f"Original TRAIN ordering differs at row {i}")
                else:
                    ordinal = int(row["allocation_ordinal"])
                    require(row["strategy"] == strategy and row["record_type"] == "AUGMENTED" and (idx, ordinal) > previous
                            and y == rows[idx][1] and row["recipe_id"] and row["record_id"] == row["augmented_row_id"], f"Wrong strategy or augmented identity at row {i}")
                    previous = idx, ordinal
                    usage[idx] += 1
                ids.add(row["record_id"])
    if kind == "dev":
        require(len(rows) == 2672 and labels == {0: 2190, 1: 212, 2: 270}
                and digest([[i, *r] for i, r in enumerate(rows)]) == DEV_ORDERED_SHA, "Original DEV counts or input projection changed")
    else:
        require(len(rows) == 30060 and labels == {0: 24858, 1: 2007, 2: 3195} and Counter(usage.values()) == {1: 8, 2: 3002}
                and [i for i, (text, _) in enumerate(rows) if text == ""] == [10950, 20880], "TRAIN counts, source usage or empty inputs changed")
    return rows


def preflight(root, local, strategy):
    import yaml

    train_sha, size, manifest_sha = TRAIN_PINS[strategy]
    pins = {f"configs/{CONTRACT}": (CONTRACT_SHA, None), "configs/acceptance_manifest.json": (ACCEPTANCE_SHA, None),
            f"datasets/{RUN}/preparation_manifest.json": (PREPARATION_SHA, None), "datasets/original_dev/dev.csv": (DEV_SHA, 176836),
            f"datasets/{RUN}/{strategy}/combined_train.csv": (train_sha, size),
            f"datasets/{RUN}/{strategy}/combined_train_manifest.json": (manifest_sha, None)}
    staged = {name: stage_file(safe_relative(root, name), safe_relative(local, name), digest_, size_)
              for name, (digest_, size_) in pins.items()}
    contract = yaml.safe_load(staged[f"configs/{CONTRACT}"].read_bytes())
    acceptance = read_json(staged["configs/acceptance_manifest.json"])
    preparation = read_json(staged[f"datasets/{RUN}/preparation_manifest.json"])
    require(acceptance["status"] == "C5_JOINT_TRAINING_CONTRACT_V1_ACCEPTED" and acceptance["approved_yaml_sha256"] == CONTRACT_SHA
            and preparation["accepted_yaml_sha256"] == CONTRACT_SHA
            and "C5_COMBINED_TRAIN_PREPARED_RELEASES_PUBLISHED" in preparation["status"], "Contract or preparation receipt mismatch")
    prefix = f"datasets/{RUN}/{strategy}"
    manifest = read_json(staged[f"{prefix}/combined_train_manifest.json"])
    require(manifest["strategy"] == strategy and manifest["accepted_contract_sha256"] == CONTRACT_SHA
            and manifest["files"]["combined_train.csv"] == {"sha256": train_sha, "bytes": size}, "Prepared dataset strategy/contract binding mismatch")
    schema_ref = manifest["files"]["combined_train_schema.json"]
    rel = f"{prefix}/combined_train_schema.json"
    schema = read_json(stage_file(safe_relative(root, rel), safe_relative(local, rel), schema_ref["sha256"], schema_ref["bytes"]))
    require(schema == manifest["prepared_schema"] and schema["model_input"] == {"text": "free_text", "label": "label_id"}, "Prepared schema mismatch")
    train = rows_from_csv(staged[f"{prefix}/combined_train.csv"], "train", strategy, [f["name"] for f in schema["columns"]])
    dev = rows_from_csv(staged["datasets/original_dev/dev.csv"], "dev")
    return contract, train, dev, {"dataset_sha256": train_sha, "original_dev_sha256": DEV_SHA, "train_rows": len(train), "dev_rows": len(dev)}


def tree_files(folder, exclude=()):
    result = {}
    for path in sorted(folder.rglob("*")):
        require(not path.is_symlink(), f"Symlink in checkpoint or evidence: {path}")
        rel = path.relative_to(folder).as_posix()
        if path.is_file() and rel not in exclude:
            result[rel] = {"sha256": sha(path), "bytes": path.stat().st_size}
    return result


def checksum_text(files):
    return "".join(f"{files[name]['sha256']}  {name}\n" for name in sorted(files)).encode()


def checkpoint_state(folder, step, files):
    required = {"model.safetensors", "config.json", "trainer_state.json", "optimizer.pt", "scheduler.pt", "rng_state.pth", "scaler.pt", "training_args.bin"}
    require(required <= set(files), "Checkpoint lacks model, Trainer, optimizer, scheduler, RNG or FP16 scaler state")
    state = read_json(folder / "trainer_state.json")
    require(type(state["global_step"]) is int and state["global_step"] == step > 0, "Checkpoint global step mismatch")
    best = state.get("best_model_checkpoint")
    require(isinstance(best, str) and re.fullmatch(r"checkpoint-\d+", Path(best).name)
            and 0 < int(Path(best).name.split("-")[1]) <= step, "Checkpoint best-model reference missing or invalid")
    return state


def verify_checkpoint(folder, identity):
    marker = read_json(folder / MARKER)
    require(marker["schema"] == "c5-colab-checkpoint-v1" and marker["identity"] == identity, "Checkpoint run identity mismatch")
    match = CHECKPOINT_PATTERN.fullmatch(folder.name)
    require(match and marker["step"] == int(match[1]), "Checkpoint path/step mismatch")
    files = tree_files(folder, (MARKER, SUMS))
    require(files == marker["files"] and (folder / SUMS).read_bytes() == checksum_text(files) and marker["inventory_sha256"] == sha(folder / SUMS),
            "Checkpoint file inventory or checksum mismatch")
    checkpoint_state(folder, marker["step"], files)
    return marker


def backup_checkpoint(source, backup_root, identity, step):
    files = tree_files(source)
    checkpoint_state(source, step, files)
    target = backup_root / f"checkpoint-{step}__{uuid4().hex}"
    target.mkdir(parents=True, exist_ok=False)
    for rel, spec in files.items():
        stage_file(safe_relative(source, rel), safe_relative(target, rel), spec["sha256"], spec["bytes"])
    (target / SUMS).write_bytes(checksum_text(files))
    require(tree_files(target, (SUMS,)) == files and (target / SUMS).read_bytes() == checksum_text(files), "Checkpoint Drive readback failed")
    marker = {"schema": "c5-colab-checkpoint-v1", "identity": identity, "step": step, "files": files, "inventory_sha256": sha(target / SUMS)}
    write_json(target / MARKER, marker)
    require(verify_checkpoint(target, identity) == marker, "Checkpoint marker readback failed")
    return target


def completed_checkpoints(root, identity):
    verified, rejected = {}, []
    for path in sorted(root.glob("checkpoint-*")):
        if not (path / MARKER).is_file():
            rejected.append({"path": path.name, "reason": "incomplete"})
            continue
        # Do not fall back to an older run on a completed checkpoint with a different identity.
        require(read_json(path / MARKER)["identity"] == identity, "Checkpoint run identity mismatch")
        try:
            marker = verify_checkpoint(path, identity)
        except (OSError, ValueError, KeyError) as exc:
            rejected.append({"path": path.name, "reason": str(exc)})
            continue
        step = marker["step"]
        require(step not in verified or verified[step][1] == marker, f"Conflicting complete checkpoints at step {step}")
        verified[step] = path, marker
    return verified, rejected


def restore_latest(root, local, identity):
    candidates, rejected = completed_checkpoints(root, identity)
    for step in sorted(candidates, reverse=True):
        remote, marker = candidates[step]
        state = read_json(remote / "trainer_state.json")
        best_step = int(Path(state["best_model_checkpoint"]).name.split("-")[1])
        if best_step not in candidates:
            rejected.append({"path": remote.name, "reason": "best checkpoint missing or incomplete"})
            continue
        require(Path(state["best_model_checkpoint"]) == local / f"checkpoint-{best_step}", "Checkpoint local working path changed")
        for target_step in {step, best_step}:
            path, receipt = candidates[target_step]
            target = local / f"checkpoint-{target_step}"
            target.mkdir(parents=True, exist_ok=False)
            for rel, spec in receipt["files"].items():
                stage_file(safe_relative(path, rel), safe_relative(target, rel), spec["sha256"], spec["bytes"])
            require(tree_files(target) == receipt["files"], "Restored checkpoint readback mismatch")
        return local / f"checkpoint-{step}", marker, rejected
    return None, None, rejected
