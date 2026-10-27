"""Explicit candidate-only v5 technical preview. No benchmark/sampling modes."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.eligibility.obf_post_lexical_candidate import DEFAULT_CONFIG, detect_candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=["obf_post_lexical_v5_candidate"])
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    receipt = args.output.with_suffix(args.output.suffix+".candidate_receipt.json")
    if args.output.exists() or receipt.exists():raise ValueError("Refusing to overwrite existing output/receipt")
    frame = pd.read_csv(args.input,encoding="utf-8-sig")
    result = detect_candidates(frame, config_path=args.config)
    provenance = result.attrs["provenance"]
    args.output.parent.mkdir(parents=True,exist_ok=True)
    result.to_csv(args.output,index=False,encoding="utf-8-sig")
    sha = lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    record = dict(mode=args.mode,scope="CANDIDATE_TECHNICAL_PREVIEW_ONLY",provenance=provenance,
        input_sha256=sha(args.input),output_sha256=sha(args.output),
        code_sha256={str(p.relative_to(ROOT)).replace('\\','/'):sha(p) for p in
            [Path(__file__),ROOT/'src/eligibility/obf_post_lexical_candidate.py',ROOT/'src/eligibility/obf_post_lexical_policy.py']},
        input_sources=len(frame),candidate_records=len(result),
        active_technical_physical_positions=int(result.loc[result.num_candidate_variants.gt(0),'position_id'].nunique()),
        occurrence_mappings=int(result.num_candidate_variants.sum()),
        contextual_approval=False,official_benchmark_eligible=False,release_authorized=False,
        default_runtime_authorized=False,source_sampling=False,Part1_builder=False,Stage_H_I_J=False)
    receipt.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(records=len(result),receipt=str(receipt)),ensure_ascii=False))


if __name__ == '__main__':main()
