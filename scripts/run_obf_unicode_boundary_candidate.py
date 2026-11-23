"""Explicit v7 technical preview; no Stage C, sampling, benchmark or release."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eligibility.obf_unicode_boundary_candidate import DEFAULT_CONFIG, detect_candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=["obf_pm004_v7_candidate"])
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    paths = {name:args.output.with_suffix(args.output.suffix+suffix) for name,suffix in
        [("receipt", ".candidate_receipt.json"), ("holds", ".local_holds.json"),
         ("overlaps", ".overlaps.json"), ("blocked", ".blocked_sources.json")]}
    if args.output.exists() or any(p.exists() for p in paths.values()):
        raise ValueError("Refusing to overwrite output/diagnostics/receipt")
    source = pd.read_csv(args.input, encoding="utf-8-sig")
    result = detect_candidates(source, config_path=args.config)
    attrs = result.attrs
    exported = result.copy()
    for c in exported.columns:
        exported[c] = exported[c].map(lambda x:json.dumps(x,ensure_ascii=False) if isinstance(x,(dict,list)) else x)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    exported.to_csv(args.output, index=False, encoding="utf-8-sig")
    for name,key in [("holds","local_hold_audit"),("overlaps","overlap_audit"),("blocked","blocked_sources")]:
        paths[name].write_text(json.dumps(attrs[key],ensure_ascii=True,indent=2)+"\n",encoding="utf8")
    sha = lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    active = result.loc[result.emitted] if not result.empty else result
    record = dict(mode=args.mode,provenance=attrs["provenance"],input_sha256=sha(args.input),
        output_sha256=sha(args.output),diagnostic_sha256={k:sha(paths[k]) for k in ("holds","overlaps","blocked")},
        code_sha256={str(p.relative_to(ROOT)).replace("\\","/"):sha(p) for p in
            [Path(__file__),ROOT/"src/eligibility/obf_unicode_boundary_candidate.py",ROOT/"src/eligibility/obf_unicode_boundary_policy.py"]},
        input_sources=len(source),occurrence_records=len(result),emitted_variants=len(active),
        active_parent_positions=int(active.physical_position_id.nunique()) if len(active) else 0,
        local_hold_records=len(attrs["local_hold_audit"]),blocked_sources=len(attrs["blocked_sources"]),
        default_runtime_authorized=False,release_authorized=False,human_contextual_approved=False,
        Stage_C_bound=False,Stage_H_I_J=False,source_sampling=False,Part1_builder=False,C3_C5=False)
    paths["receipt"].write_text(json.dumps(record,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(dict(records=len(result),emitted=len(active),local_holds=len(attrs["local_hold_audit"]),receipt=str(paths["receipt"]))))


if __name__ == "__main__":
    main()
