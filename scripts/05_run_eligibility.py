from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from src.eligibility.mapping_detector import (
    build_candidate_counts,
    detect_mapping_candidates,
    load_mapping_rules,
)


DEFAULT_CONFIGS = [
    "configs/perturbations/teencode.yaml",
    "configs/perturbations/abbreviation.yaml",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run mapping-based Candidate Detection. "
            "This does not perform final human eligibility validation."
        )
    )
    parser.add_argument("--input", required=True, help="Canonical draft CSV")
    parser.add_argument(
        "--output",
        default="data/interim/04_eligibility_candidates.csv",
        help="Candidate-level output CSV",
    )
    parser.add_argument(
        "--counts-output",
        default="data/interim/05_eligibility_counts.csv",
        help="Phenomenon x label audit CSV",
    )
    parser.add_argument(
        "--configs",
        nargs="+",
        default=DEFAULT_CONFIGS,
        help="Mapping YAML configs to load",
    )
    parser.add_argument(
        "--text-col",
        default="canonical_draft",
        help="Column containing canonical draft text",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    df = pd.read_csv(args.input)
    rules = []
    for config in args.configs:
        rules.extend(load_mapping_rules(config))

    candidates = detect_mapping_candidates(
        df,
        rules,
        text_col=args.text_col,
        source_id_col="source_id",
        label_col="label",
    )
    counts = build_candidate_counts(candidates)

    output_path = Path(args.output)
    counts_path = Path(args.counts_output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    counts_path.parent.mkdir(parents=True, exist_ok=True)

    candidates.to_csv(output_path, index=False, encoding="utf-8-sig")
    counts.to_csv(counts_path, index=False, encoding="utf-8-sig")

    print(f"Input rows: {len(df)}")
    print(f"Candidate positions: {len(candidates)}")
    print(f"Saved candidates: {output_path}")
    print(f"Saved counts: {counts_path}")
    if not counts.empty:
        print("\nPhenomenon x label audit:")
        print(counts.to_string(index=False))


if __name__ == "__main__":
    main()
