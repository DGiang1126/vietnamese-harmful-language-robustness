"""Publish or independently verify the byte-pinned C5 Joint Training Contract V1."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

ROOT = Path(__file__).resolve().parents[1]
DRAFT = ROOT / "configs/models/c5_joint_training_contract_v1_draft.yaml"
RELEASE = DRAFT.parent / "20261121_c5_joint_training_contract_v1_accepted"
AUDIT = ROOT / "docs/audits/20261121_c5_joint_training_contract_v1"
DOWNLOADS = Path("C:/Users/pc/Downloads")
BINDING = ROOT / "results/c5/20261120_c5b_c1_v2_authority_binding_v1/c5b_c1_v2_authority_binding_manifest.json"
BINDING_SHA = "63d85df510d6e2ad6ac03aec3feda86600ed41d3f2b3b96b127d11052ac2d789"
APPROVED_SHA = "62bcec05181f3569ad563320ef31cb2c36f853e31de6214e962c372a7d5a58e5"
ACCEPTED = "C5_JOINT_TRAINING_CONTRACT_V1_ACCEPTED"
PASS = "C5_TRAINING_CONTRACT_PIN_QA_PASS"
BLOCKED = "C5_TRAINING_CONTRACT_ACCEPTANCE_BLOCKED"
SNAPSHOT = "c5_joint_training_contract_v1_accepted.yaml"
MANIFEST = "acceptance_manifest.json"
OWNER = "owner_acceptance_decision.md"
SUMS = "SHA256SUMS.txt"
COMMAND = "python -B -X utf8 scripts/c5_pin_joint_training_contract_v1.py --verify"
DECISIONS = (
    "Original TRAIN follows verified C1 source order. Augmentation follows original_train_row_index, then allocation_ordinal.",
    "Keep selected C1 V2 model-specific hyperparameters and epochs. Plan 7,520 PhoBERT steps and 7,516 ViSoBERT/XLM-R steps per run, pending smoke verification.",
    "Save checkpoints by epoch, verify Drive backups, retain best and latest, and resume within the same run.",
    "Use Google Colab NVIDIA L4 and FP16, with one shared notebook and mirrored Drive structures for Giang and Tín.",
    "Select best checkpoints using Original DEV Macro-F1. TEST is excluded from training tuning and checkpoint selection.",
    f"Pin the accepted YAML to exact SHA-256 {APPROVED_SHA}.",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check(path, expected, expected_size=None):
    observed = sha(path)
    require(observed == expected, f"SHA-256 mismatch for {path}: expected {expected}, observed {observed}")
    require(expected_size is None or path.stat().st_size == expected_size, f"File size mismatch for {path}")


def verify_frozen_authorities(contract):
    authority, datasets = contract["authority"], contract["datasets"]
    bundle = DOWNLOADS / authority["transfer_bundle"]
    transfer_path = bundle / "TRANSFER_MANIFEST.json"
    check(transfer_path, authority["transfer_manifest_sha256"])
    transfer = json.loads(transfer_path.read_bytes())
    verifier = next(row for row in transfer["files"] if row["package_path"] == "VERIFY_PACKAGE.py")
    check(bundle / "VERIFY_PACKAGE.py", verifier["sha256"], verifier["bytes"])
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(bundle / "VERIFY_PACKAGE.py"),
                             "--root", str(bundle), "--expected-manifest-sha256", authority["transfer_manifest_sha256"]],
                            cwd=ROOT, capture_output=True, encoding="utf-8")
    require(result.returncode == 0, f"C1 transfer integrity check failed: {result.stderr.strip()}")
    verified_c1 = json.loads(result.stdout)
    require(verified_c1["status"] == "PASS" and verified_c1["run_id"] == authority["c1_run_id"], "C1 transfer authority changed")
    check(DOWNLOADS / authority["notebook_filename"], authority["notebook_sha256"])
    check(bundle / "models/environment/executed_script.py", authority["executed_script_sha256"])
    check(bundle / "models/environment/requirements.lock", contract["runtime"]["c1_historical_requirements_lock_sha256"])
    for name, digest in authority["evidence_sha256"].items():
        check(bundle / name, digest)
    for name in ("original_train", "original_dev"):
        spec = datasets[name]
        check(ROOT / spec["source_projection_path"], spec["source_projection_sha256"])

    check(BINDING, BINDING_SHA)
    binding = json.loads(BINDING.read_bytes())
    bound_files = binding["bundle_integrity"]["verified_files"]
    require(binding["c1_authority"]["run_id"] == authority["c1_run_id"] and len(bound_files) == 74, "C1 owner-bound checkpoint inventory changed")
    for spec in bound_files.values():
        check(Path(spec["path"]), spec["sha256"], spec["bytes"])
    for model in binding["models"].values():
        directory = Path(model["best_model_path"])
        owned = {Path(entry["path"]).name for entry in bound_files.values() if Path(entry["path"]).parent == directory}
        require(owned == {p.name for p in directory.iterdir()}, f"C1 checkpoint component set changed in {directory}")

    verified = {"C1": {"status": "PASS", "run_id": verified_c1["run_id"], "transfer_files": verified_c1["file_count"],
                       "owner_bound_bundle_files": len(bound_files), "transfer_manifest_sha256": authority["transfer_manifest_sha256"],
                       "binding_manifest_sha256": BINDING_SHA}}
    for strategy, release in datasets["frozen_augmentation"].items():
        files = release["files"]
        for spec in files.values():
            check(ROOT / spec["path"], spec["sha256"])
        manifest_path = ROOT / files["manifest"]["path"]
        manifest = json.loads(manifest_path.read_bytes())
        members = manifest["release_files"]
        require(manifest["release_id"] == release["release_id"]
                and set(members) | {"frozen_release_manifest.json", "SHA256SUMS.txt"} == {p.name for p in manifest_path.parent.iterdir()},
                f"Frozen {strategy} member inventory changed")
        for name, item in members.items():
            check(manifest_path.parent / name, item["sha256"], item["bytes"])
        verified[strategy] = {"status": "PASS", "release_id": release["release_id"], "files": len(members) + 2,
                              "manifest_sha256": files["manifest"]["sha256"]}
    return verified


def inventory(folder):
    return "".join(f"{sha(folder / name)}  {name}\n" for name in sorted((SNAPSHOT, MANIFEST, OWNER))).encode("utf-8")


def verify_snapshot(folder):
    require({p.name for p in folder.iterdir()} == {SNAPSHOT, MANIFEST, OWNER, SUMS}, "Acceptance snapshot inventory changed")
    check(folder / SNAPSHOT, APPROVED_SHA)
    require((folder / SUMS).read_bytes() == inventory(folder), "Acceptance SHA256SUMS mismatch")
    manifest = json.loads((folder / MANIFEST).read_bytes())
    require(manifest["status"] == ACCEPTED and manifest["qa_status"] == PASS
            and manifest["approval"] == approval_record() and manifest["approved_yaml_sha256"] == APPROVED_SHA
            and manifest["accepted_yaml"] == SNAPSHOT and manifest["verification_command"] == COMMAND
            and manifest["execution_authorized"] is False, "Acceptance record differs from Owner GO")
    return manifest


def approval_record():
    return {"approver": "Giang", "date": "2026-11-21", "decision": "GO — C5 Joint Training Contract V1",
            "evidence": "Owner confirmation in the current request", "approved_methodology": list(DECISIONS)}


def publish(payload, contract, authorities):
    require(not RELEASE.exists(), "Accepted snapshot already exists. Use --verify.")
    for name in ("C5_JOINT_TRAINING_CONTRACT_V1_DRAFT.md", "C5_ORIGINAL_TRAIN_IDENTITY_AUDIT.md", "C5_FROZEN_DATASET_INPUT_AUDIT.md",
                 "C5_JOINT_TRAINING_FAIRNESS_QA.md", "C5_CONTRACT_OWNER_REVIEW.md", "C5_SHARED_COLAB_L4_DRIVE_CONTRACT.md",
                 "C5_PER_MODEL_HYPERPARAMETERS_V1.csv"):
        require((AUDIT / name).is_file(), f"Supporting design artifact missing: {name}")
    require(sha256(payload).hexdigest() == APPROVED_SHA, "Approved YAML changed before publication")
    with TemporaryDirectory(dir=RELEASE.parent, prefix=".c5-contract-pin-") as temp:
        stage = Path(temp) / "accepted"
        stage.mkdir()
        (stage / SNAPSHOT).write_bytes(payload)
        manifest = {"schema": "c5-joint-training-contract-v1-acceptance", "status": ACCEPTED, "qa_status": PASS,
                    "approval": approval_record(), "approved_yaml_sha256": APPROVED_SHA, "accepted_yaml": SNAPSHOT,
                    "source_draft": DRAFT.relative_to(ROOT).as_posix(), "design_evidence": AUDIT.relative_to(ROOT).as_posix(),
                    "historical_yaml_owner_field": contract["owner_acceptance"], "execution_authorized": False,
                    "frozen_authority_verification": authorities, "verification_command": COMMAND}
        (stage / MANIFEST).write_bytes((json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        note = ["# C5 Joint Training Contract V1 · Owner acceptance", "", "Giang xác nhận **GO — C5 Joint Training Contract V1** ngày **21/11/2026**.", "",
                *(f"{i}. {decision}" for i, decision in enumerate(DECISIONS, 1)), "",
                "Snapshot giữ nguyên bytes của YAML draft. Trạng thái accepted có thẩm quyền nằm trong acceptance manifest đi kèm.", "",
                "Phạm vi GO gồm duyệt phương pháp và pin hợp đồng. Smoke, Combined TRAIN và training chạy qua các gate riêng.", "",
                f"Xác minh bằng `{COMMAND}`."]
        (stage / OWNER).write_bytes(("\n".join(note) + "\n").encode("utf-8"))
        (stage / SUMS).write_bytes(inventory(stage))
        verify_snapshot(stage)
        check(DRAFT, APPROVED_SHA)
        require(not RELEASE.exists(), "Accepted snapshot appeared while staging")
        stage.rename(RELEASE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Check the accepted snapshot and frozen authorities without writing")
    verify_only = parser.parse_args().verify
    try:
        source = RELEASE / SNAPSHOT if verify_only else DRAFT
        payload = source.read_bytes()
        observed = sha256(payload).hexdigest()
        require(observed == APPROVED_SHA, f"YAML SHA-256 mismatch: expected {APPROVED_SHA}, observed {observed}")
        if not verify_only:
            require(not RELEASE.exists(), "Accepted snapshot already exists. Use --verify.")
        contract = yaml.safe_load(payload)
        authorities = verify_frozen_authorities(contract)
        if not verify_only:
            publish(payload, contract, authorities)
        manifest = verify_snapshot(RELEASE)
        require(manifest["frozen_authority_verification"] == authorities, "Frozen authority verification differs from acceptance manifest")
    except (OSError, ValueError, KeyError, yaml.YAMLError) as exc:
        raise SystemExit(f"{BLOCKED}: {exc}") from exc
    print(f"{ACCEPTED}\n{PASS}\nYAML SHA-256 {APPROVED_SHA}\nManifest SHA-256 {sha(RELEASE / MANIFEST)}")
    print(json.dumps(authorities, ensure_ascii=False))


if __name__ == "__main__":
    main()
