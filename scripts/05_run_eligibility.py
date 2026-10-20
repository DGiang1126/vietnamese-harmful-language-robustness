from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd

from src.eligibility.mapping_detector import (
    build_candidate_counts,
    detect_mapping_candidates,
    load_mapping_rules,
)
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.elongation_detector import detect_elongation_candidates
from src.eligibility.obfuscation_detector import detect_obfuscation_candidates
from src.eligibility.spacing_detector import detect_spacing_candidates


DEFAULT_CONFIGS = [
    "configs/perturbations/teencode.yaml",
    "configs/perturbations/abbreviation.yaml",
]


def audit_counts(candidates: pd.DataFrame, *, by_subtype: bool = False) -> pd.DataFrame:
    """Keep physical counts and append record/variant volumes for the CLI audit."""
    counts = build_candidate_counts(candidates, by_subtype=by_subtype)
    if candidates.empty:
        return counts.assign(candidate_records=pd.Series(dtype="int64"),
                             candidate_variants=pd.Series(dtype="int64"))
    groups = ["phenomenon"] + (["subtype"] if by_subtype else []) + ["label"]
    volumes = candidates.groupby(groups, dropna=False).agg(
        candidate_records=("position_id", "size"),
        candidate_variants=("num_candidate_variants", "sum"),
    ).reset_index()
    return counts.merge(volumes, on=groups, validate="one_to_one")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run selected Stage A candidate detectors. "
            "Candidate-only: not Official A2 activation or A3 execution. "
            "Legacy generic casing does not enforce A2 identity-specific case "
            "decisions or occurrence HOLDs; external approvals remain required."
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
        default=None,
        help=("Frozen lexical candidate configs (current defaults: Wave1 v2 TC/ABB); "
              "loading YAML alone does not activate Official A2/A3"),
    )
    parser.add_argument(
        "--detectors", nargs="+",
        choices=["teencode", "abbreviation", "missing_diacritics", "keyboard", "elongation", "obfuscation", "spacing"],
        default=["teencode", "abbreviation"],
        help=("Detectors to run; Missing Diacritics/Keyboard do not use YAML; "
              "Elongation/Obfuscation/Spacing use their dedicated frozen configs"),
    )
    parser.add_argument(
        "--subtype-counts-output", default=None,
        help="Optional phenomenon x subtype x label candidate counts CSV",
    )
    parser.add_argument(
        "--obfuscation-mode", choices=["v1", "v2"], default="v1",
        help="Obfuscation target scope: historical open-vocabulary v1 or approved targets v2",
    )
    parser.add_argument(
        "--obfuscation-mask-policy", choices=["historical", "m9e_refined"], default="historical",
        help="Obfuscation MASK operator; m9e_refined requires --obfuscation-mode v2",
    )
    parser.add_argument(
        "--text-col",
        default="canonical_draft",
        help="Column containing canonical draft text",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if len(set(args.detectors)) != len(args.detectors):
        raise ValueError("Duplicate detector selection")
    df = pd.read_csv(args.input, dtype={"source_id": str})
    lexical = set(args.detectors) & {"teencode", "abbreviation"}
    frames = []
    if args.configs and not lexical:
        raise ValueError("--configs is only for selected lexical detectors")
    if lexical:
        configs = args.configs if args.configs is not None else [
            path for path in DEFAULT_CONFIGS if Path(path).stem in lexical
        ]
        rules = [rule for config in configs for rule in load_mapping_rules(config)]
        if {rule.phenomenon for rule in rules} != lexical:
            raise ValueError("Lexical configs must match the selected detectors")
        versions = sorted({f"{r.phenomenon}={r.config_version}/{r.config_status}" for r in rules})
        print("Stage A lexical candidate configuration: " + ", ".join(versions))
        print(
            "CANDIDATE_ONLY: legacy generic case adaptation; A2 identity-specific "
            "case decisions and occurrence HOLDs are not enforced here. "
            "Not Official A2 activation or A3 execution; use the released runner "
            "with the original external manifest, approvals and authority controls.",
            file=sys.stderr,
        )
        frames.append(detect_mapping_candidates(df, rules, text_col=args.text_col))
    if "missing_diacritics" in args.detectors:
        frames.append(detect_missing_diacritics_candidates(df, text_col=args.text_col))
    if "keyboard" in args.detectors:
        frames.append(detect_keyboard_candidates(df, text_col=args.text_col))
    if "elongation" in args.detectors:
        frames.append(detect_elongation_candidates(df, text_col=args.text_col))
    if "obfuscation" in args.detectors:
        frames.append(detect_obfuscation_candidates(
            df, text_col=args.text_col, mode=args.obfuscation_mode,
            mask_policy=args.obfuscation_mask_policy,
        ))
        print(f"Obfuscation mode: {args.obfuscation_mode}")
        print(f"Obfuscation MASK policy: {args.obfuscation_mask_policy}")
    if "spacing" in args.detectors:
        frames.append(detect_spacing_candidates(df, text_col=args.text_col))
    candidates = pd.concat(frames, ignore_index=True)
    counts = audit_counts(candidates)

    output_path = Path(args.output)
    counts_path = Path(args.counts_output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    counts_path.parent.mkdir(parents=True, exist_ok=True)

    candidates.to_csv(output_path, index=False, encoding="utf-8-sig")
    counts.to_csv(counts_path, index=False, encoding="utf-8-sig")
    if args.subtype_counts_output:
        subtype_counts_path = Path(args.subtype_counts_output)
        subtype_counts_path.parent.mkdir(parents=True, exist_ok=True)
        audit_counts(candidates, by_subtype=True).to_csv(
            subtype_counts_path, index=False, encoding="utf-8-sig",
        )
        print(f"Saved subtype counts: {subtype_counts_path}")

    print(f"Input rows: {len(df)}")
    print(f"Candidate records: {len(candidates)}")
    print(f"Candidate variants: {int(candidates.num_candidate_variants.sum())}")
    print(f"Unique candidate positions: {candidates.position_id.nunique()}")
    print(f"Unique candidate sources: {candidates.source_id.nunique()}")
    print(f"Saved candidates: {output_path}")
    print(f"Saved counts: {counts_path}")
    if not counts.empty:
        print("\nPhenomenon x label audit:")
        print(counts.to_string(index=False))


if __name__ == "__main__":
    main()
