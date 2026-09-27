from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

# Allow direct execution via python scripts/04_classify_vilexnorm_mappings.py.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.eligibility.vilexnorm_mapping_classifier import classify_dataframe


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Pre-classify raw ViLexNorm mapping candidates according to "
            "Operational Rules v1. This script does NOT perform human approval."
        )
    )
    parser.add_argument(
        "--input",
        default="data/interim/vilexnorm_raw_mapping_candidates.csv",
        help="Raw mapping CSV extracted from ViLexNorm",
    )
    parser.add_argument(
        "--output",
        default="data/interim/vilexnorm_mapping_classified.csv",
        help="Classified mapping CSV",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    df = pd.read_csv(args.input)
    classified = classify_dataframe(df)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    classified.to_csv(output_path, index=False, encoding="utf-8-sig")

    summary = (
        classified.groupby(
            ["proposed_phenomenon", "auto_confidence"],
            dropna=False,
        )
        .size()
        .reset_index(name="num_unique_mappings")
        .sort_values(
            ["proposed_phenomenon", "auto_confidence"],
            ascending=[True, True],
        )
    )

    print(f"Input unique mappings : {len(df)}")
    print(f"Output unique mappings: {len(classified)}")
    print(f"Saved: {output_path}")
    print("\nAutomatic pre-classification summary:")
    print(summary.to_string(index=False))

    print(
        "\nIMPORTANT: proposed_phenomenon is only an automatic proposal. "
        "review_status remains 'unreviewed' until human review."
    )


if __name__ == "__main__":
    main()
