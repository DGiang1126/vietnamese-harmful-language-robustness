"""Supplemental complete-code gate for separately Owner-authorized C3 smoke only."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.models.c3_smoke_code_gate import launch


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--launch-approval", type=Path, required=True)
    parser.add_argument("--launch-approval-sha256", required=True, help="Independently supplied by Giang")
    parser.add_argument("--c1-authority-sha256", required=True, help="Independently supplied by Giang")
    parser.add_argument("--owner-approval-sha256", help="Independent Part2 mode approval pin")
    parser.add_argument("--execute", action="store_true", help="Without this flag: checks only, never inference")
    args = parser.parse_args(argv)
    try:
        result = launch(ROOT, args.launch_approval, args.launch_approval_sha256,
                        args.c1_authority_sha256, args.owner_approval_sha256, execute=args.execute)
        print(json.dumps(result, indent=2))
        return 0
    except Exception as error:
        print(f"C3_COMPLETE_CODE_SMOKE_BLOCKED: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
