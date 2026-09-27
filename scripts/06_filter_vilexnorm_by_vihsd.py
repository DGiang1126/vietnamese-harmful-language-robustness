"""Audit relevance against a draft after verifying reference test row order."""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.eligibility.vilexnorm_relevance import relevance_audit, verify_sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mappings", required=True, type=Path)
    parser.add_argument("--canonical-draft", required=True, type=Path)
    parser.add_argument("--reference-test", type=Path, default=Path("data/raw/test.csv"), help="Trusted official-order test reference")
    parser.add_argument("--reference-text-column", default="free_text")
    parser.add_argument("--reference-label-column", default="label_id")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--summary-output", required=True, type=Path)
    args = parser.parse_args()
    inputs = [args.mappings, args.canonical_draft, args.reference_test]
    for path in inputs:
        if not path.is_file():
            parser.error(f"Missing input/reference: {path}")
    outputs = [args.output.resolve(), args.summary_output.resolve()]
    if len(set(outputs)) != 2 or any(p in [i.resolve() for i in inputs] for p in outputs):
        parser.error("Outputs must be distinct from each other and inputs")
    draft = pd.read_csv(args.canonical_draft, keep_default_na=False)
    reference = pd.read_csv(args.reference_test, keep_default_na=False)
    try:
        sources, report = verify_sources(draft, reference, text_column=args.reference_text_column, label_column=args.reference_label_column)
    except ValueError as exc:
        parser.error(str(exc))
    mappings = pd.read_csv(args.mappings, keep_default_na=False)
    lexical, relevant, summary = relevance_audit(mappings, sources)
    for path, frame in [(args.output, relevant), (args.summary_output, summary)]:
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False, encoding="utf-8-sig")
    print(json.dumps({**report, "reference": str(args.reference_test.resolve()),
                      "classified_rows": len(mappings), "lexical_mappings": len(lexical),
                      "relevant_mappings": len(relevant), "unique_canonical_core": relevant.canonical_core.nunique()}, indent=2))
    print(summary.to_string(index=False))
    print("Exploratory relevance only; all mappings remain unreviewed.")


if __name__ == "__main__":
    main()
