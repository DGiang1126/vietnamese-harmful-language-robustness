"""Explicit C3-aligned C5 coverage and DEV generation preflight entrypoint."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def sealed_obf_worker(snapshot, request, output):
    """Isolate the sealed C3 import tree and transport exact v7 routes and shields."""
    from bisect import bisect_left, bisect_right
    from unicodedata import normalize

    sys.path.insert(0, str(snapshot))
    import pandas as pd
    from src.eligibility import obf_unicode_boundary_candidate as v7
    from src.eligibility.obf_whole_span_policy import exact_matches

    entries = json.loads(request.read_bytes())
    ids = [r[0] for r in entries]
    if len(ids) != len(set(ids)) or any(not sid.startswith(("train_", "dev_")) for sid in ids):
        raise ValueError("Sealed C5 worker accepts only distinct TRAIN or DEV sources")
    config, authority, base, info = v7.load_resource()
    if (config["version"], info["resource_sha256"]) != (
            "v7", "2455553b1fca8ad9d6761bb7ff8ac41c4f874bc7f6fd132e28bbde660f991c99"):
        raise ValueError("Sealed OBF v7 resource drift")
    frame = pd.DataFrame(entries, columns=("source_id", "canonical_draft", "label"))
    result = v7.detect_candidates(frame, enabled=True)
    if result.attrs["Stage_C_applied"]:
        raise ValueError("Unexpected OBF Stage C promotion")
    records = []
    for row in result.itertuples(index=False):
        if (row.config_version != "v7" or row.human_contextual_approved
                or row.official_benchmark_eligible or row.release_authorized):
            raise ValueError("Sealed OBF lifecycle drift")
        records.append(dict(source_id=row.source_id, status=row.technical_disposition, reasons=row.reasons,
                            emitted=bool(row.emitted), version=row.config_version, mapping_id=row.mapping_id,
                            original_span_text=row.original_whole_span, replacements=json.loads(row.candidate_variants),
                            position_id=row.physical_position_id, raw_span=[row.parent_raw_start_char, row.parent_raw_end_char],
                            input_sha256=row.original_input_sha256, routes=row.generation_routes))

    negative = [dict(target_id=f"negative:{i}", surface_aliases=[value])
                for i, value in enumerate(base["negative_component_lexicon"])]
    blocked = {r["source_id"]: r["reason"] for r in result.attrs["blocked_sources"]}
    shadows = {}
    for sid, text, _ in entries:
        plan = v7.safety.source_plan(text, authority["targets"])
        if plan["blocked_reason"]:
            shadows[sid] = [(0, len(text))]
            blocked[sid] = plan["blocked_reason"]
            continue
        bounds = plan["bounds"]
        edges = sorted(bounds)
        hits = plan["hits"] + exact_matches(plan["text"], negative)
        shadows[sid] = sorted({(bounds[edges[bisect_right(edges, hit["start"]) - 1]],
                                bounds[edges[bisect_left(edges, hit["end"])]]) for hit in hits})
    reserved = sorted({normalize("NFC", alias.casefold()) for target in authority["targets"]
                       for alias in target["surface_aliases"]})
    leet = dict(v7.load_obfuscation_leet_config().symbol_mappings)
    output.write_text(json.dumps(dict(rows=records, blocked=blocked, shadows=shadows, reserved=reserved, leet=leet),
                                 ensure_ascii=False), encoding="utf8")


def main():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from src.data import c5_c3_aligned_io as io

    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    coverage = modes.add_parser("coverage")
    coverage.add_argument("--split", required=True, choices=("TRAIN", "DEV"))
    coverage.add_argument("--output", type=Path, required=True)
    coverage.add_argument("--obf-snapshot", type=Path)
    coverage.add_argument("--solver-edge-limit", type=int, default=64,
                          help="Maximum solver-indexed rendered hashes per TRAIN source/cell. Omission yields a lower bound.")
    replay = modes.add_parser("verify-dev")
    replay.add_argument("--manifest", type=Path, required=True)
    replay.add_argument("--manifest-sha256", required=True)
    replay.add_argument("--obf-snapshot", type=Path)
    args = parser.parse_args()
    if args.mode == "coverage":
        info = io.run_coverage(ROOT, args.split, args.output.resolve(), snapshot=args.obf_snapshot,
                               solver_edge_limit=args.solver_edge_limit)
        print(f"Aligned {args.split} coverage evidence written for {info['source_count']} sources")
    else:
        count = io.verify_generation_readback(ROOT, args.manifest.resolve(), args.manifest_sha256, snapshot=args.obf_snapshot)
        print(f"Aligned DEV generation preflight verified {count} profile records")


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--sealed-obf-worker":
        sealed_obf_worker(*(Path(arg).resolve() for arg in sys.argv[2:]))
    else:
        main()
