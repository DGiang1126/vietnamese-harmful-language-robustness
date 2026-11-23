"""Build Part 1 from approved generic CSV or explicitly selected frozen M9E input."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.data.c3_part1_builder import BuildValidationError, build_part1


def read_input(path: Path, input_format: str) -> tuple[list[dict], str]:
    payload = path.read_bytes()
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""))
    headers = reader.fieldnames
    if not headers or len(headers) != len(set(headers)):
        raise BuildValidationError("Missing or duplicate CSV headers")
    rows = list(reader)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise BuildValidationError("CSV row width differs from header")
    if input_format == "m9e-obfuscation":
        required = {"occurrence_id", "final_canonical", "final_decision", "source_id", "label",
                    "variant", "generated_variant_sentence", "position_id", "start_char", "end_char", "subtype"}
        if not required.issubset(headers):
            raise BuildValidationError(f"Missing M9E columns: {sorted(required - set(headers))}")
        for row in rows:
            if row["final_decision"] != "eligible":
                raise BuildValidationError("M9E input must contain only final eligible rows")
            if "phenomenon" in row and row["phenomenon"] != "obfuscation":
                raise BuildValidationError("Conflicting M9E phenomenon")
            if "canonical_text" in row and row["canonical_text"] != row["final_canonical"]:
                raise BuildValidationError("Conflicting canonical columns")
            row["phenomenon"] = "obfuscation"
            row["canonical_text"] = row["final_canonical"]
    return rows, hashlib.sha256(payload).hexdigest()


def write_csv(path: Path, rows: list[dict]) -> None:
    columns = sorted({column for row in rows for column in row})
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--input-format", choices=("generic", "m9e-obfuscation"), default="generic")
    args = parser.parse_args(argv)
    staging = None
    try:
        output = args.output_dir.resolve()
        if output.exists():
            raise BuildValidationError("Output directory already exists; choose a new versioned directory")
        if any(a.name == "final" and a.parent.name == "obfuscation_v2_m9e"
               for a in (output, *output.parents)):
            raise BuildValidationError("Cannot write inside frozen M9E final directory")
        rows, digest = read_input(args.input, args.input_format)
        build = build_part1(rows, input_sha256=digest)
        metadata = {**build.metadata, "input_format": args.input_format,
                    "input_columns": sorted({k for row in rows for k in row})}
        # Publish the complete directory only after successful validation and serialization.
        output.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".part1-build-", dir=output.parent))
        write_csv(staging / "part1_variants.csv", build.variants)
        write_csv(staging / "part1_selection_manifest.csv", build.manifest)
        (staging / "part1_build_metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        staging.rename(output)
        staging = None
        print(f"PASS: {len(rows)} input rows -> {len(build.variants)} variants; {len(build.manifest)} groups")
        print(f"Output: {output}")
        return 0
    except (BuildValidationError, OSError, UnicodeError, csv.Error) as error:
        print(f"Build failed: {error}", file=sys.stderr)
        return 2
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
