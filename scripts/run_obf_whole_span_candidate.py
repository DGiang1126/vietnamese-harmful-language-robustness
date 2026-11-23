"""Explicit PM001 technical smoke only; no benchmark, sampling or release mode."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eligibility.obf_whole_span_candidate import DEFAULT_CONFIG, detect_candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=["obf_pm001_v6_candidate"])
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    receipt = args.output.with_suffix(args.output.suffix+".candidate_receipt.json")
    overlaps = args.output.with_suffix(args.output.suffix+".overlaps.json")
    if any(p.exists() for p in (args.output, receipt, overlaps)):
        raise ValueError("Refusing to overwrite output, overlaps or receipt")
    frame = pd.read_csv(args.input, encoding="utf-8-sig")
    result = detect_candidates(frame, config_path=args.config)
    attrs = result.attrs
    exported = result.copy()
    for c in exported.columns:
        exported[c] = exported[c].map(lambda x: json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else x)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    exported.to_csv(args.output, index=False, encoding="utf-8-sig")
    overlaps.write_text(json.dumps(attrs["overlap_audit"], ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    active = result.loc[result.emitted] if not result.empty else result
    record = dict(mode=args.mode, scope="TECHNICAL_CANDIDATE_ONLY", provenance=attrs["provenance"],
        input_sha256=sha(args.input), output_sha256=sha(args.output), overlaps_sha256=sha(overlaps),
        code_sha256={str(p.relative_to(ROOT)).replace("\\", "/"): sha(p) for p in
                     [Path(__file__), ROOT/"src/eligibility/obf_whole_span_candidate.py",
                      ROOT/"src/eligibility/obf_whole_span_policy.py"]},
        input_sources=len(frame), occurrence_records=len(result), emitted_variants=len(active),
        active_physical_positions=int(active.physical_position_id.nunique()) if len(active) else 0,
        source_sampling=False, Stage_H_I_J=False, Part1_builder=False, release_authorized=False,
        default_runtime_authorized=False, human_contextual_approved=False, official_benchmark_eligible=False)
    receipt.write_text(json.dumps(record, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(json.dumps(dict(records=len(result), emitted=len(active), receipt=str(receipt))))


if __name__ == "__main__":
    main()
