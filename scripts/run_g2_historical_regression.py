"""Run pinned G2 historical regression tests in isolated Git worktrees."""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RC_PATH = "tmp/g2_resource_rc_integration_v1/rc_candidate_manifest.json"
RC_SHA = "8a84bbdd58624cca49b345139d65cf76361d27aedd8efef3ddf2187bb94c2494"
V5_AUTHORITY = "data/manifests/g2/obf_post_lexical_authority_v5.json"
V5_SHA = "a7fee826c0ed4bc87e35ace5aa2e3e4376df79cb5c29febcefee9f6887acd9b7"
V5_COMMIT = "308f4d4936"

PRESERVED = (
    ROOT / "tmp/g2_resource_review_wave1_v3"
    / "reconciliation_verified"
    / "baseline_provenance_remediation_v1"
    / "preserved_inputs"
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_path(relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise RuntimeError(f"Unsafe evidence path: {relative}")
    return path


def copy_pinned(work, relative, expected, sources):
    path = safe_path(relative)
    target = work / path

    for source in [target, *sources]:
        if source.is_file():
            data = source.read_bytes()
            if digest(data) == expected:
                if source.resolve() != target.resolve():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                return

    raise RuntimeError(f"Pinned bytes unavailable: {relative}")


def setup_rc(work):
    manifest = ROOT / RC_PATH
    raw = manifest.read_bytes()
    if digest(raw) != RC_SHA:
        raise RuntimeError("RC manifest SHA mismatch")

    rc = json.loads(raw)

    for item in rc["immutable_input_pins"]:
        relative = item["path"]
        copy_pinned(
            work, relative, item["sha256_after"],
            [ROOT / relative, PRESERVED / relative]
        )

    for item in rc["candidates"]:
        relative = item["path"]
        copy_pinned(
            work, relative, item["sha256"],
            [ROOT / relative, PRESERVED / relative]
        )

    target = work / RC_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)

    helpers = [
        "tmp/g2_resource_wave1_versioned_proposal_v1/teencode_wave1_proposed_v2.yaml",
        "tmp/g2_resource_wave1_versioned_proposal_v1/abbreviation_wave1_proposed_v2.yaml",
        "tmp/g2_case_aware_policy_v2_qa/case_policy_prototype.py",
    ]

    for relative in helpers:
        source = ROOT / relative
        target = work / relative
        if not target.exists():
            if not source.is_file():
                raise RuntimeError(f"Missing QA helper: {relative}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def setup_v5(work):
    authority_path = work / V5_AUTHORITY
    raw = authority_path.read_bytes()

    if digest(raw) != V5_SHA:
        raise RuntimeError("V5 authority SHA mismatch")

    authority = json.loads(raw)

    for relative, expected in authority["dependencies_sha256"].items():
        target = work / safe_path(relative)

        if target.is_file() and digest(target.read_bytes()) == expected:
            continue

        data = subprocess.check_output(
            ["git", "show", f"{V5_COMMIT}:{relative}"],
            cwd=ROOT
        )

        if digest(data) != expected:
            raise RuntimeError(f"V5 dependency SHA mismatch: {relative}")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    for item in authority["baseline_snapshots"]:
        target = work / safe_path(item["path"])
        if not target.is_file() or digest(target.read_bytes()) != item["sha256"]:
            raise RuntimeError(f"V5 baseline snapshot mismatch: {item['path']}")


def run_tests(work, pattern, expected_count):
    result = subprocess.run(
        [
            sys.executable, "-m", "unittest", "discover",
            "-s", "tests", "-p", pattern, "-v"
        ],
        cwd=work, capture_output=True, text=True
    )

    output = result.stdout + result.stderr
    print(output, flush=True)

    match = re.search(r"Ran (\d+) tests in", output)
    count = int(match.group(1)) if match else -1

    if result.returncode != 0 or count != expected_count or re.search(
        r"\bskipped=\d+\b", output
    ):
        raise RuntimeError(f"Regression failed: {pattern}")

    print(f"PASS: {count}/{expected_count} tests", flush=True)


def main():
    groups = [
        ("G2 RC", setup_rc, "test_g2_tc_abb_v2_integration.py", 25),
        ("G2 V5", setup_v5, "test_obf_post_lexical_candidate.py", 18),
    ]

    for title, setup, pattern, count in groups:
        print(f"\n=== {title} ===", flush=True)

        with tempfile.TemporaryDirectory(prefix="klt_g2_regression_") as td:
            work = Path(td) / "snapshot"

            subprocess.run(
                ["git", "worktree", "add", "--detach", str(work), "HEAD"],
                cwd=ROOT, check=True
            )

            try:
                setup(work)
                run_tests(work, pattern, count)
            finally:
                subprocess.run(
                    ["git", "worktree", "remove", "--force", str(work)],
                    cwd=ROOT, check=True
                )

    print("\nG2 HISTORICAL REGRESSION: 43/43 PASS", flush=True)


if __name__ == "__main__":
    main()
