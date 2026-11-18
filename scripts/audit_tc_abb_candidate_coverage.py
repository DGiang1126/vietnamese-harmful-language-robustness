"""Explicit, audit-only comparison on a pinned source population."""
from __future__ import annotations

import argparse
import hashlib
import platform
from pathlib import Path
import subprocess
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd
import yaml
from src.analysis.tc_abb_candidate_coverage import (
    SCOPE, audit_profile, canonical_json, dump_json, sha256, source_sets,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--population-sha256", required=True)
    parser.add_argument("--baseline-configs", nargs=2, required=True)
    parser.add_argument("--candidate-configs", nargs=2, required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    if sha256(args.input) != args.input_sha256:
        raise ValueError("Pinned input SHA mismatch")
    sources = pd.read_csv(args.input, dtype={"source_id": str}, keep_default_na=False)
    population_sha = hashlib.sha256((canonical_json(sorted(sources.source_id))+"\n").encode()).hexdigest()
    if population_sha != args.population_sha256:
        raise ValueError("Pinned population SHA mismatch")
    output = Path(args.output_dir); output.mkdir(parents=True, exist_ok=False)
    profiles = {}; frames = {}
    for scenario, configs in [("baseline_v3", args.baseline_configs), ("candidate_v4", args.candidate_configs)]:
        counts, candidates, previews = audit_profile(sources, configs, scenario, output/scenario)
        profiles[scenario] = counts; frames[scenario] = (candidates, previews)
    deltas = {}
    for layer in ["lexical", "admissible", "serialized"]:
        sets = {}
        for scenario, (c, p) in frames.items():
            sets[scenario] = source_sets(p if layer == "serialized" else c[c.num_candidate_variants>0] if layer == "admissible" else c)
            sets[scenario]["union"] = sets[scenario]["teencode"] | sets[scenario]["abbreviation"]
        deltas[layer] = {}
        for ph in ["teencode", "abbreviation", "union"]:
            b, v = sets['baseline_v3'][ph], sets['candidate_v4'][ph]
            deltas[layer][ph] = dict(baseline=len(b),candidate=len(v),delta=len(v)-len(b),
                gained=sorted(v-b),lost=sorted(b-v),intersection=sorted(b&v))
    dump_json(output/"comparison.json", dict(scope=SCOPE,profiles=profiles,deltas=deltas,
        labels_by_source={r.source_id:r.label for r in sources.itertuples()},
        population_sha256=population_sha,contextual_validation="NOT_ASSESSED"))
    code_files=["src/analysis/tc_abb_candidate_coverage.py", "scripts/audit_tc_abb_candidate_coverage.py",
                "src/eligibility/mapping_detector.py", "src/eligibility/candidate_utils.py", "src/eligibility/tc_abb_release.py"]
    receipt=dict(scope=SCOPE,input=dict(path=str(Path(args.input).resolve()),sha256=sha256(args.input)),
        population_sha256=population_sha,population=len(sources),text_col="canonical_draft",
        runtime=dict(python=platform.python_version(),pandas=pd.__version__,pyyaml=yaml.__version__,unicode=unicodedata.unidata_version),
        HEAD=subprocess.check_output(["git","--no-optional-locks","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        code_sha256={p:sha256(ROOT/p) for p in code_files},
        outputs={str(p.relative_to(output)):sha256(p) for p in sorted(output.rglob('*')) if p.is_file()},
        argv=sys.argv,human_contextual_eligible=False,release_authorized=False,official_benchmark_authorized=False)
    dump_json(output/"receipt.json",receipt)
    print("Audit-only comparison validated: " + str(output))


if __name__ == "__main__":
    main()
