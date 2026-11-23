"""Protected C5-B Colab runner. Default operations never import model libraries."""
import argparse
from pathlib import Path
import subprocess
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data.c5b_colab_inputs import checked_json, json_bytes, load_official, require, verify_bundle
from src.models.c3_frozen_inference import FrozenClassifier, InferenceError, sha256_file
from src.models.c5b_colab_authority import (SNAPSHOT, dependency_inventory, inspect_gpu, model_pins, probe_storage,
                                           require_approval, verify_model_root, verify_parity, verify_runtime_approval)
from src.models.c5b_colab_predictions import COMPLETION, execute_grid, select_ids, verify_completion


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("validate-only", "verify-output", "preflight", "real-smoke", "full"):
        command = modes.add_parser(mode)
        command.add_argument("--bundle-manifest-sha256", required=True, help="Independent pin from the preparation handoff")
        if mode == "verify-output":
            command.add_argument("--completion", type=Path, required=True)
            command.add_argument("--completion-sha256", required=True)
            command.add_argument("--smoke-selection", type=Path)
        elif mode in ("preflight", "real-smoke", "full"):
            command.add_argument("--approval", type=Path, required=True)
            command.add_argument("--approval-sha256", required=True, help="Independent mode-specific C5-B Owner GO pin")
            command.add_argument("--model-root", type=Path, required=True)
            command.add_argument("--state-root", type=Path, required=True)
            if mode != "preflight":
                command.add_argument("--resume", action="store_true")
        else:
            command.add_argument("--model-root", type=Path, help="Optional exact C1 model tree, raw hashes only")
    return parser.parse_args()


def run(args, root):
    bundle_sha = args.bundle_manifest_sha256
    verify_bundle(root, bundle_sha)
    binding, pins = model_pins(root)
    populations = load_official(root)
    if args.mode == "validate-only":
        if args.model_root is not None:
            verify_model_root(args.model_root, pins)
        return {"status": "PASS", "scope": "NON_INFERENCE", "bundle_manifest_sha256": bundle_sha,
                "records_per_model": {p: len(v.offsets) for p, v in populations.items()},
                "groups": {p: len(v.groups) for p, v in populations.items()}, "model_components_pinned": 23,
                "model_files_rehashed": 74 if args.model_root is not None else 0,
                "local_inventory": dependency_inventory(binding["runtime"]["approved_checkpoint_reference_packages"])}
    if args.mode == "verify-output":
        final = verify_completion(args.completion, args.completion_sha256, bundle_sha, populations, args.smoke_selection)
        return {"status": "PASS", "scope": "OUTPUT_HASH_AND_GRID_READBACK", "prediction_rows": final["prediction_rows"],
                "records_per_model": final["records_per_model"], "completion_sha256": args.completion_sha256}

    def approved():
        return require_approval(args.approval, args.approval_sha256, args.mode, bundle_sha, args.model_root, args.state_root, root)

    approval = approved()
    verify_model_root(args.model_root, pins)
    if args.mode == "preflight":
        target = inspect_gpu(binding)
        storage = probe_storage(args.state_root)
        return {"schema": "c5b-colab-preflight-v1", "status": "OBSERVED", "compatibility": approval["compatibility"],
                "preflight_approval_sha256": args.approval_sha256, "target_identity": target, "storage": storage}

    directory = args.approval.parent

    def approved_population():
        runtime = verify_runtime_approval(directory, approval)
        if args.mode == "full":
            verify_parity(directory, approval)
            return runtime, None
        return runtime, checked_json(directory / "smoke_selection.json", approval["smoke_selection_sha256"])

    runtime, selection = approved_population()
    ids = select_ids(populations, selection)
    target = inspect_gpu(binding)
    require(json_bytes(target) == json_bytes(runtime["target_identity"]), "Observed Colab GPU runtime differs from approved identity")
    output = args.state_root / approval["run_id"]
    require(output.resolve() == output, "Run path escapes approved output state root")
    probe_storage(args.state_root)
    context = {"schema": "c5b-colab-inference-context-v1", "run_id": approval["run_id"], "mode": args.mode,
               "compatibility": approval["compatibility"], "approval_sha256": args.approval_sha256,
               "runtime_approval_sha256": approval["runtime_approval_sha256"], "observed_target_identity": target,
               "preflight_report_sha256": runtime["preflight_report_sha256"],
               "smoke_selection_sha256": approval.get("smoke_selection_sha256"),
               "smoke_parity_acceptance_sha256": approval.get("smoke_parity_acceptance_sha256")}

    def reverify():
        verify_bundle(root, bundle_sha)
        verify_model_root(args.model_root, pins)
        require(approved() == approval and approved_population() == (runtime, selection), "Bound execution evidence changed")

    def factory(model):
        return FrozenClassifier(root / SNAPSHOT, model, frozen_root=args.model_root, device="cuda:0",
                                batch_size=approval["compatibility"]["batch_size"], max_length=128, use_fast=False)

    final = execute_grid(output, context, populations, ids, factory, resume=args.resume, reverify=reverify)
    return {"status": "COMPLETE", "prediction_rows": final["prediction_rows"], "completion": str(output / "complete"),
            "completion_sha256": sha256_file(output / "complete" / COMPLETION)}


if __name__ == "__main__":
    try:
        outcome = run(arguments(), Path(__file__).resolve().parents[1])
    except (InferenceError, KeyError, TypeError, ValueError, OSError, RuntimeError, ImportError, subprocess.SubprocessError) as error:
        sys.exit(f"BLOCKED: {error}")
    sys.stdout.buffer.write(json_bytes(outcome))
