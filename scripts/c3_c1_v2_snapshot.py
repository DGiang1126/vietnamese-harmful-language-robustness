"""Build a verified C1 V2 inventory outside frozen inputs; never issue approval."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.models.c3_c1_v2_adapter import build_snapshot, require


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        root, output = args.checkpoint_root.resolve(), args.output.resolve()
        require(not output.is_relative_to(root), "Snapshot output must be outside frozen checkpoint root")
        require(not output.is_relative_to(ROOT), "Actual C1 snapshot inventories must remain outside Git workspace")
        require(output.parent.is_dir() and not output.exists(), "Existing output or missing output parent")
        snapshot = build_snapshot(root)  # Missing final XLM-R returns no COMPLETE document.
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n")
        print(f"C1_V2_SNAPSHOT_INVENTORY_VERIFIED_NOT_APPROVAL: {output}")
        return 0
    except Exception as error:
        print(f"C1_V2_SNAPSHOT_BLOCKED: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
