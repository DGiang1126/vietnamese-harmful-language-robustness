from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import unicodedata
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
from src.eligibility.elongation_detector import DEFAULT_TARGET_CONFIG, detect_elongation_candidates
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
            "Registered TC/ABB candidate configs enforce their recorded case/HOLD constraints; "
            "legacy frozen configs retain generic casing. Human context validation "
            "and external official-run approvals remain required."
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
        help=("Lexical configs (defaults: READY35 v4/candidate; archived v3, opt-in Consolidated147 v5, NSW128 v6 and TAXALIGN105 v7 supported); "
              "loading YAML alone does not activate Official A2/A3"),
    )
    parser.add_argument(
        "--detectors", nargs="+",
        choices=["teencode", "abbreviation", "missing_diacritics", "keyboard", "elongation", "obfuscation", "spacing"],
        default=["teencode", "abbreviation"],
        help=("Detectors to run; Missing Diacritics/Keyboard do not use YAML; "
              "Elongation uses EL51 v2/candidate; Obfuscation/Spacing use dedicated configs"),
    )
    parser.add_argument(
        "--elongation-config", default=str(DEFAULT_TARGET_CONFIG),
        help="Dedicated EL candidate YAML; default current EL51, or explicit archived EL20",
    )
    parser.add_argument(
        "--subtype-counts-output", default=None,
        help="Optional phenomenon x subtype x label candidate counts CSV",
    )
    parser.add_argument(
        "--obfuscation-mode", choices=["v1", "v2", "v3_candidate", "obf53_prerelease"], default="v1",
        help="Historical v1/v2, guarded OBF35 v3, or explicit unified OBF53 technical pre-release",
    )
    parser.add_argument(
        "--obfuscation-unified-config", default=None,
        help="Dedicated obfuscation_targets.yaml; only with obf53_prerelease; profiles resolved per origin",
    )
    parser.add_argument(
        "--obfuscation-candidate-config", default=None,
        help="OBF35 dedicated v3/candidate YAML; only valid with mode v3_candidate and explicit m9e_refined",
    )
    parser.add_argument(
        "--obfuscation-mask-policy", choices=["historical", "m9e_refined"], default="historical",
        help="Obfuscation MASK operator; explicit m9e_refined is supported for v2 and required for v3_candidate",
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
    if args.obfuscation_mode == "v3_candidate":
        if "obfuscation" not in args.detectors or args.obfuscation_mask_policy != "m9e_refined":
            raise ValueError("OBF35 v3_candidate requires selected obfuscation and explicit m9e_refined")
    elif args.obfuscation_candidate_config is not None:
        raise ValueError("OBF35 candidate config requires explicit v3_candidate mode")
    if args.obfuscation_mode == "obf53_prerelease":
        if "obfuscation" not in args.detectors or args.obfuscation_mask_policy != "historical":
            raise ValueError("OBF53 requires selected obfuscation; no global MASK override (profiles are per origin)")
    elif args.obfuscation_unified_config is not None:
        raise ValueError("Unified config requires explicit obf53_prerelease mode")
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
        if any(r.config_version == "v8" for r in rules):
            print("R4.1 v8 opt-in discovery preserves overlaps. Stage J and pre-freeze arbitration are separate gates.",
                  file=sys.stderr)
        print(
            "CANDIDATE_ONLY: v3/v4/v5/v6/v7 enforce recorded identity-specific case decisions "
            "and occurrence HOLDs; partly pending records can retain usable old alternatives. "
            "Explicit legacy configs retain their historical generic behavior; "
            "identity-specific case decisions and occurrence HOLDs are not enforced here for legacy configs. "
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
        el = detect_elongation_candidates(df, text_col=args.text_col, config_path=args.elongation_config)
        # Capture before concat, which need not preserve DataFrame attrs.
        el_provenance = dict(el.attrs["elongation_provenance"])
        frames.append(el)
    if "obfuscation" in args.detectors:
        if args.obfuscation_mode == "obf53_prerelease":
            from src.eligibility.obf53_prerelease import detect_obf53_candidates
            options = ({"config_path": args.obfuscation_unified_config}
                       if args.obfuscation_unified_config else {})
            obf = detect_obf53_candidates(df, text_col=args.text_col, **options)
            obf53_provenance = dict(obf.attrs["obf53_provenance"])
            frames.append(obf)
        elif args.obfuscation_mode == "v3_candidate":
            from src.eligibility.obf35_candidate import detect_obf35_candidates
            options = ({"config_path": args.obfuscation_candidate_config}
                       if args.obfuscation_candidate_config else {})
            obf = detect_obf35_candidates(df, text_col=args.text_col,
                mask_policy=args.obfuscation_mask_policy, **options)
            obf35_provenance = dict(obf.attrs["obf35_provenance"])
            frames.append(obf)
        else:
            frames.append(detect_obfuscation_candidates(
                df, text_col=args.text_col, mode=args.obfuscation_mode,
                mask_policy=args.obfuscation_mask_policy,
            ))
        print(f"Obfuscation mode: {args.obfuscation_mode}")
        print("Obfuscation MASK policy: " + ("OBF18=historical; OBF35=m9e_refined"
              if args.obfuscation_mode == "obf53_prerelease" else args.obfuscation_mask_policy))
    if "spacing" in args.detectors:
        frames.append(detect_spacing_candidates(df, text_col=args.text_col))
    candidates = pd.concat(frames, ignore_index=True)
    # In OBF53 pre-release mode only nonzero technical alternatives contribute
    # physical source-pool eligibility. HOLD traces remain in the primary CSV.
    count_input = (candidates.loc[(candidates.phenomenon != "obfuscation") |
                   candidates.num_candidate_variants.gt(0)]
                   if args.obfuscation_mode == "obf53_prerelease" else candidates)
    counts = audit_counts(count_input)

    output_path = Path(args.output)
    counts_path = Path(args.counts_output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    counts_path.parent.mkdir(parents=True, exist_ok=True)

    candidates.to_csv(output_path, index=False, encoding="utf-8-sig")
    counts.to_csv(counts_path, index=False, encoding="utf-8-sig")
    if args.subtype_counts_output:
        subtype_counts_path = Path(args.subtype_counts_output)
        subtype_counts_path.parent.mkdir(parents=True, exist_ok=True)
        audit_counts(count_input, by_subtype=True).to_csv(
            subtype_counts_path, index=False, encoding="utf-8-sig",
        )
        print(f"Saved subtype counts: {subtype_counts_path}")

    if "elongation" in args.detectors:
        sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        code_files = ["scripts/05_run_eligibility.py", "src/eligibility/elongation_detector.py",
                      "src/eligibility/candidate_utils.py", "src/perturbations/elongation.py",
                      "src/perturbations/keyboard.py"]
        # Hashes bind working bytes; HEAD alone does not describe dirty code.
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"), text=True).strip()
        receipt = dict(el_provenance, schema="g2-el-candidate-receipt-v1", purpose="candidate",
            config_path=str(Path(args.elongation_config).resolve()), code_revision=revision,
            code_sha256={p: sha(REPO_ROOT/p) for p in code_files},
            runtime={"python": platform.python_version(), "unicode": unicodedata.unidata_version,
                     "pandas": pd.__version__},
            input={"path": str(Path(args.input).resolve()), "sha256": sha(args.input)},
            outputs={str(p.resolve()): sha(p) for p in [output_path, counts_path]
                     + ([Path(args.subtype_counts_output)] if args.subtype_counts_output else [])})
        receipt_path = output_path.with_suffix(output_path.suffix + ".elongation_receipt.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Elongation candidate provenance: {receipt_path}")

    if "obfuscation" in args.detectors and args.obfuscation_mode == "v3_candidate":
        from src.eligibility.obf35_candidate import load_obf35_resource, DEFAULT_CONFIG
        _, authority, _ = load_obf35_resource(args.obfuscation_candidate_config or DEFAULT_CONFIG,
                                             mask_policy="m9e_refined")
        sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        code_files = ["scripts/05_run_eligibility.py", "src/eligibility/obf35_candidate.py"]
        receipt = dict(obf35_provenance, schema="g2-obf35-candidate-receipt-v3", purpose="candidate",
            operator_binding=authority["operator_binding"],
            code_sha256={p: sha(REPO_ROOT/p) for p in code_files},
            input={"path": str(Path(args.input).resolve()), "sha256": sha(args.input)},
            outputs={str(p.resolve()): sha(p) for p in [output_path, counts_path]
                     + ([Path(args.subtype_counts_output)] if args.subtype_counts_output else [])},
            official_benchmark_authorized=False)
        receipt_path = output_path.with_suffix(output_path.suffix + ".obf35_receipt.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"OBF35 candidate provenance: {receipt_path}")

    if "obfuscation" in args.detectors and args.obfuscation_mode == "obf53_prerelease":
        sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        receipt = dict(obf53_provenance, schema="g2-obf53-prerelease-receipt-v1",
            purpose="PRE_STAGE_H_TECHNICAL_POOL_NOT_HUMAN_APPROVED",
            count_scope="NONZERO_TECHNICAL_VARIANTS_ONLY; HOLD traces retained separately",
            code_sha256={p: sha(REPO_ROOT/p) for p in
                         ["scripts/05_run_eligibility.py", "src/eligibility/obf53_prerelease.py"]},
            input={"path": str(Path(args.input).resolve()), "sha256": sha(args.input)},
            outputs={str(p.resolve()): sha(p) for p in [output_path, counts_path]
                     + ([Path(args.subtype_counts_output)] if args.subtype_counts_output else [])},
            official_benchmark_authorized=False)
        receipt_path = output_path.with_suffix(output_path.suffix + ".obf53_receipt.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"OBF53 pre-release provenance: {receipt_path}")

    if lexical:
        sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        code_files = ["scripts/05_run_eligibility.py", "src/eligibility/mapping_detector.py",
                      "src/eligibility/candidate_utils.py", "src/eligibility/tc_abb_release.py"]
        if any(r.config_version in {"v5", "v6", "v7", "v8"} for r in rules):
            code_files.append("src/eligibility/tc_abb_consolidated147.py")
        if any(r.config_version in {"v6", "v7", "v8"} for r in rules):
            code_files.append("src/eligibility/tc_abb_nsw128.py")
        if any(r.config_version in {"v7", "v8"} for r in rules):
            code_files.append("src/eligibility/tc_abb_taxalign105.py")
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"), text=True).strip()
        resource_pins = [{"path": str(Path(p).resolve()), "sha256": sha(p),
            "version": next(r.config_version for r in rules if r.config_sha256 == sha(p)),
            "status": next(r.config_status for r in rules if r.config_sha256 == sha(p)),
            "mapping_count": sum(len(r.variants) for r in rules if r.config_sha256 == sha(p))}
            for p in configs]
        for pin in resource_pins:
            rule = next(r for r in rules if r.config_sha256 == pin["sha256"])
            if rule.authority_manifest_path:
                pin["authority_manifest"] = {"path": rule.authority_manifest_path,
                                             "sha256": rule.authority_manifest_sha256}
        receipt = dict(schema="g2-tc-abb-candidate-receipt-v1", purpose="candidate",
            resource_pins=resource_pins, code_revision=revision,
            code_sha256={p: sha(REPO_ROOT/p) for p in code_files},
            runtime={"python": platform.python_version(), "unicode": unicodedata.unidata_version,
                     "pandas": pd.__version__},
            input={"path": str(Path(args.input).resolve()), "sha256": sha(args.input)},
            outputs={str(p.resolve()): sha(p) for p in [output_path, counts_path]
                     + ([Path(args.subtype_counts_output)] if args.subtype_counts_output else [])},
            human_contextual_eligible=False, release_authorized=False, official_benchmark_authorized=False)
        if any(r.config_version in {"v7", "v8"} for r in rules):
            receipt.update(preview_scope="CANDIDATE_PREVIEW_ONLY", review_status="STAGE_J_PENDING",
                           contextual_eligibility=False, official_release=False,
                           C5_train_only_eligibility="NOT_ESTABLISHED")
        receipt_path = output_path.with_suffix(output_path.suffix + ".tc_abb_receipt.json")
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"TC/ABB candidate provenance: {receipt_path}")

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
