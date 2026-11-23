"""Verify one generation of six V2 smoke receipts, including Giang's C5-B runs."""
import argparse
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_build_shared_colab_v2 as build, c5_verify_colab_smoke_pairs_v1 as v1
from src.models import c5_colab_training_io as io


def verify_receipt(file, contract, distribution, lock):
    identity = io.read_json(file)["identity"]
    io.require(all(identity.get(key) == distribution[key] for key in ("notebook_sha256", "code_sha256", "environment_lock_sha256")),
               "Receipt fingerprint does not match V2. Preserve V1 as historical evidence and rerun this combination on V2.")
    return v1.verify_receipt(file, contract, distribution, lock, validate_controls=build.verify_controls)


def compare(root, contract, distribution, lock):
    executors = {}

    def collect(path, *authority):
        key, receipt = verify_receipt(path, *authority)
        executors["/".join(key)] = receipt["identity"]["owner"]
        return key, receipt

    report = v1.compare(root, contract, distribution, lock, receipt_verifier=collect)
    return {**report, "receipt_generation": "V2", "executors": executors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_root", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        io.require(args.evidence_root.is_dir(), "Evidence directory is missing")
        manifest = build.verify()
        lock = io.read_json(io.check(ROOT / "configs/models" / io.LOCK, manifest["environment_lock_sha256"]))
        contract = yaml.safe_load(io.check(build.v1.CONTRACT_DIR / io.CONTRACT, io.CONTRACT_SHA).read_bytes())
        report = compare(args.evidence_root, contract, manifest, lock)
        io.write_json(args.out, report)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"C5_COLAB_L4_SMOKE_QA_BLOCKED: {exc}") from exc
    print(report["status"], report["next_gate"])


if __name__ == "__main__":
    main()
