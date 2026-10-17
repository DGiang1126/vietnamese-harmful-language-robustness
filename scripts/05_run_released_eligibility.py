"""Explicit future A2+A3 Stage F/G entrypoint. A1 never activates resources."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
import argparse
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eligibility.release_audit import CODE_FILES, run_fg
from src.eligibility.tc_abb_release import (
    ReleaseContractError, load_released_package, read_json, require, sha256,
)


def current_committed_code(root):
    """Read-only Git inspection, including raw index preservation per query."""
    root = Path(root)
    gitdir = root / ".git"
    if gitdir.is_file():
        value = gitdir.read_text(encoding="utf-8").strip()
        require(value.startswith("gitdir: "), "GIT_METADATA")
        gitdir = (root / value[8:]).resolve()
    index = gitdir / "index"
    require(index.is_file(), "GIT_INDEX_REQUIRED")
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    def query(args):
        before = sha256(index), index.stat().st_mtime_ns
        result = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
                                cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
        require(before == (sha256(index), index.stat().st_mtime_ns), "INDEX_DRIFT")
        require(result.returncode == 0, "CODE_NOT_COMMITTED", result.stderr.strip())
        return result.stdout
    commit = query(["rev-parse", "HEAD"]).strip()
    query(["ls-files", "--error-unmatch", "--", *CODE_FILES])
    require(not query(["status", "--porcelain=v1", "--untracked-files=no", "--", *CODE_FILES]),
            "CODE_WORKTREE_DIRTY")
    return commit


def main(argv=None):
    parser = argparse.ArgumentParser(description=(
        "Future released-v2 candidate/audit run: requires separate A2/A3 and explicit manual check. "
        "Fields/hashes do not authenticate Giang. No default released or synthetic official mode."))
    parser.add_argument("--mode", choices=["released_v2"])
    for name in ("package-manifest", "a2-record", "a3-record", "manual-check-record", "input", "output",
                 "verifier", "verification-date"):
        parser.add_argument("--" + name)
    parser.add_argument("--confirm-manual-approvals-checked", action="store_true")
    args = parser.parse_args(argv)
    require(args.mode == "released_v2", "EXPLICIT_RELEASED_V2_REQUIRED")
    require(args.confirm_manual_approvals_checked, "MANUAL_CONFIRMATION_REQUIRED")
    for name in ("package_manifest", "a2_record", "a3_record", "manual_check_record", "input", "output",
                 "verifier", "verification_date"):
        require(bool(getattr(args, name)), "EXPLICIT_ARGUMENT_REQUIRED", name)
    # Synthetic fixtures and proposed resources are rejected before any output or
    # Git-dependent activation checks, without a CLI switch to bypass this gate.
    load_released_package(args.package_manifest,args.a2_record)
    manual = read_json(args.manual_check_record)
    require(manual.get("verifier") == args.verifier and
            manual.get("verification_date") == args.verification_date, "OPERATOR_RECORD_MISMATCH")
    commit = current_committed_code(ROOT)
    return run_fg(args.package_manifest,args.a2_record,args.a3_record,args.manual_check_record,
                  operator_confirmed=True,code_root=ROOT,code_commit=commit,
                  input_path=args.input,output_dir=args.output)


if __name__ == "__main__":
    try:
        receipt = main()
        print(receipt["run_id"])
    except (ReleaseContractError, ValueError, OSError, KeyError, TypeError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2)
