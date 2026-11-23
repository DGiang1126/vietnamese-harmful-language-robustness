"""Write a versioned C5 preliminary review bundle from verified C1 V2 TRAIN."""

from __future__ import annotations

import argparse
import csv
import json
import platform
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import pandas as pd
import regex
import yaml

from src.data import c5_train_candidates as discovery


OUTPUTS = {
    "pool": "c5_train_candidate_pool.csv",
    "audit": "c5_preliminary_eligibility_audit.csv",
    "queue": "c5_candidate_review_queue.csv",
    "summary": "c5_candidate_summary.md",
    "manifest": "c5_input_manifest.json",
}
RULEBOOKS = ("teencode.md", "abbreviation.md", "keyboard_error.md", "elongation.md",
             "elongation_v2.md", "missing_diacritics.md", "obfuscation.md", "spacing.md",
             "tc_abb_wave2_candidate.md", "obf_pm004_unicode_boundary_v7_candidate.md",
             "spacing_structural_v2.md")
CODE_FILES = (
    "scripts/c5_train_candidate_discovery.py", "src/data/c5_train_candidates.py",
    "src/eligibility/candidate_utils.py", "src/eligibility/mapping_detector.py",
    "src/eligibility/tc_abb_release.py", "src/eligibility/keyboard_detector.py",
    "src/eligibility/elongation_detector.py", "src/eligibility/missing_diacritics_detector.py",
    "src/eligibility/obfuscation_detector.py", "src/eligibility/spacing_detector.py",
    "src/eligibility/spacing_structural_v2.py", "src/perturbations/keyboard.py",
    "src/perturbations/elongation.py", "src/perturbations/obfuscation.py",
    "src/perturbations/spacing.py", "src/perturbations/spacing_structural_v2.py",
)


def report(inputs, sources, pool, audit, queue, reason_counts, subtype_counts, context):
    labels = tuple(discovery.LABELS.values())
    splits = inputs["splits"]
    audit_lookup = {(row["phenomenon"], row["label_id"]): row for row in audit}
    candidate_sources = {row["source_id"] for row in pool}
    structural_clean = {row["source_id"] for row in queue
                        if row["structural_phenomena"] != "[]" and row["split_overlap"] == "{}"}
    scan_changed = sum(row["original_text"] != row["scan_text"] for row in sources.values())
    lines = [
        "# C5 preliminary TRAIN candidate discovery",
        "",
        f"**DONE** · Verified C1 V2 inputs and screened all **{len(sources):,} TRAIN rows**. "
        f"Recorded **{len(pool):,} source × phenomenon hits** across **{len(candidate_sources):,} unique sources**. "
        f"The review queue has **{len(queue):,} unique TRAIN sources**, including **{len(queue) - len(candidate_sources):,}** "
        "with source-level flags and no detector hits.",
        "",
        "**IN PROGRESS** · Tín is preparing the Small-LexNormViHSD reconciliation in parallel, per the task handoff. "
        "This run used the frozen ViHSD TRAIN split as its sole source population.",
        "",
        "**BLOCKED** · Independent C5 lexical resource provenance is unverified for Teencode, Abbreviation, Elongation, "
        "Obfuscation and the historical Spacing MERGE allowlist. Their counts are diagnostic. Current structural "
        "MERGE-intra-word coverage requires a separately verified TRAIN segmentation/alignment run.",
        "",
        "**PENDING** · Review split overlaps and label conflicts, reconcile with verified Small-LexNormViHSD TRAIN "
        "rows, establish reviewed canonicals and re-run eligible C5 detectors on the reviewed text. "
        "Meaning preservation, label preservation, official coverage, augmentation budget, generation and fine-tuning are pending.",
        "",
        "## Input verification",
        "",
        f"C1 run `{inputs['run_id']}`. All three model manifests bind the same pinned dataset manifest, "
        "executed script and source commit. The source repo is `uitnlp/vihsd` at "
        f"`{splits['train']['revision']}`. The original fit contract filled null text with an empty string and retained duplicates.",
        "",
        "| Split | Rows | CLEAN | OFFENSIVE | HATE | Frozen CSV SHA-256 |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, spec in splits.items():
        counts = " | ".join(f"{spec['label_counts'][str(i)]:,}" for i in discovery.LABELS)
        lines.append(f"| {name.upper()} | {spec['rows']:,} | {counts} | `{spec['csv_sha256']}` |")
    lines += [
        "",
        "DEV is the C1 `validation` split. The workspace TRAIN/DEV exports have different file bytes from C1. "
        "Reading with universal newlines and serializing with the original C1 index and LF yields byte-identical "
        "TRAIN and DEV CSVs and raw JSONLs. All three splits also match the pinned ordered row digests. "
        "DEV and Original TEST contributed only ephemeral exact-text and technical-text indexes for overlap checks.",
        "",
        "## Actual counts by phenomenon and label",
        "",
        "Each cell counts distinct TRAIN source IDs with a detector hit. Diagnostic lexical matches, technical HOLDs "
        "and observed split overlaps remain visible. These counts are preliminary coverage. The audit CSV records "
        "physical positions, held-only sources, split overlaps and structural counts by stratum.",
        "",
        f"| Phenomenon | {' | '.join(labels)} |",
        "| --- | ---: | ---: | ---: |",
    ]
    for phenomenon in discovery.PHENOMENA:
        counts = " | ".join(f"{audit_lookup[phenomenon, i]['candidate_sources']:,}" for i in discovery.LABELS)
        lines.append(f"| {phenomenon} | {counts} |")
    lines += [
        "",
        f"**{len(structural_clean):,} unique TRAIN sources** have a resource-independent structural hit and no "
        "DEV/TEST overlap under the implemented comparison. Every source still requires review.",
        "",
        "### Spacing by subtype",
        "",
        f"| Subtype | {' | '.join(labels)} |",
        "| --- | ---: | ---: | ---: |",
    ]
    for subtype in ("SPLIT", "MERGE"):
        counts = " | ".join(f"{subtype_counts[subtype].get(i, 0):,}" for i in discovery.LABELS)
        lines.append(f"| {subtype} | {counts} |")
    lines += [
        "",
        "## Duplicate and overlap review",
        "",
        f"The C1 manifest retains **{splits['train']['duplicates_retained']:,} extra duplicate TRAIN rows** "
        "under exact (text, label) equality. Counts below count TRAIN source rows associated with each flag. "
        "A source may carry multiple flags.",
        "",
        "| Review flag | TRAIN source rows |",
        "| --- | ---: |",
    ]
    for reason, count in sorted(reason_counts.items()):
        lines.append(f"| `{reason}` | {count:,} |")
    lines += [
        "",
        "Inspect [the review queue](c5_candidate_review_queue.csv), one row per TRAIN source. "
        "Prioritize `TEST_TEXT_OVERLAP`, `DEV_TEXT_OVERLAP` and `TRAIN_TEXT_LABEL_CONFLICT`. "
        "Overlap fields include match counts and label disagreement counts. Technical matching compares case-sensitive "
        "NFC text after limited technical cleanup. This audit establishes exact/technical equality only. "
        "Near-duplicate detection and comparison against future canonicals remain pending.",
        "",
        "## C3 code and artifact inventory",
        "",
        "| Phenomenon | Reusable detector and operator | Scope used here |",
        "| --- | --- | --- |",
        "| Teencode | `mapping_detector.py` whole-unit matcher, case adaptation and mapping substitutions. "
        "`tc_abb_release.py` and v8 helpers handle bound identity and occurrence restrictions. | Stage A v4 lexical diagnostic. |",
        "| Abbreviation | Same matcher/operator with abbreviation-specific IDs and token/phrase spans. "
        "`tc_abb_v8_part1.py` adds reviewed Part 1 arbitration. | Stage A v4 lexical diagnostic. |",
        "| Keyboard Error | `keyboard_detector.py` and `perturbations/keyboard.py` final duplication / canonical raw Telex. "
        "| KEY_DUP / KEY_IME structural TRAIN screens. |",
        "| Elongation | `elongation_detector.py` and `perturbations/elongation.py` terminal +3. | EL51 v2 diagnostic. |",
        "| Missing Diacritics | `missing_diacritics_detector.py` whole-token detector and `strip_vietnamese_diacritics`. "
        "| Structural TRAIN screen. |",
        "| Obfuscation | `obfuscation_detector.py` and `perturbations/obfuscation.py` SEP, LEET, MASK. "
        "`obf_unicode_boundary_candidate.py` adds v7 whole-span, inherited guards and coordinate handling. "
        "| OBF v2 lexical diagnostic with M9E-refined MASK. v7 coverage is outside this run. |",
        "| Spacing | `spacing_detector.py`, `spacing_structural_v2.py` and corresponding operator modules. "
        "| Structural v2 SPLIT and historical v1 cohesive MERGE diagnostic. |",
        "",
        f"**Preprocessing.** `candidate_utils.normalize_nfc` and shared offset/special-token guards are reusable. "
        f"The evidence helper in `scripts/build_small_lexnorm_mapping.py` has broader format-control removal. "
        f"This run changed the scan view for **{scan_changed:,}** sources with NFC, edge trim, CR/LF/tab → space, "
        "and removal of U+200B/U+FEFF. It retained joiners, emoji, case, diacritics, punctuation and unusual internal spacing. "
        "The exported original text is the exact C1 string. Position offsets are half-open Python code-point offsets in `scan_text`.",
        "",
        "**Position selection.** `c3_part1_builder.selection_for` is the historical stable-hash selector. Part1-v2 "
        "ranks by hash of source, track and position. `src/data/spacing_structural_v2.py` has single-position and nested "
        "severity helpers. The frozen readers `c3_part1_v2_frozen.py` and `c3_part2_frozen.py` validate Test-bound "
        "cohorts and exact identities. This scan retained all hit spans and applied zero position, source, or severity sampling.",
        "",
        "**Frozen C3 assets.** Stage H ranks and reserves, Stage I Final Canonical text, Part1-v2/Part2 cohorts, "
        "selected positions and mapping alternatives, Test-grounded contextual decisions and predictions/metrics belong "
        "to C3. This run used Stage A diagnostic resources as indicated above and excluded all frozen C3 source, "
        "benchmark and prediction artifacts from detector inputs. No alternatives or perturbed sentences were exported.",
        "",
        "## Artifact and review contract",
        "",
        "- Pool rows use unique `(source_id, phenomenon)` keys. The JSON `candidate_positions` field contains "
        "`spans` as `[start_char,end_char,rule_indices]` and a per-row `rules` table. Rule indices are zero-based. "
        "Each rule is `[rule_id,subtype,scope,reason_code,has_mechanical_alternative]`. The last field is a detector diagnostic. "
        "Context, interpretation and original label need human review.",
        "- `source_id` is `train_` plus the zero-based C1 row index padded to six digits. `source_hash` hashes compact UTF-8 "
        "JSON `[source_row_index,original_text,label_id]`. Text-only duplicates are checked independently of that row digest.",
        "- Every exported review status is `REVIEW_REQUIRED`. Rows with overlap and diagnostic-only evidence are retained for "
        "triage. Compare `structural_phenomena` and pool scopes before selecting canonical sources.",
        "- The CSVs are UTF-8 BOM with JSON nested fields. Import text and IDs as literal values when reviewing in a spreadsheet.",
        "",
        "## Context consulted",
        "",
    ]
    lines.extend(f"- `{item['path']}` · `{item['sha256']}`" for item in context)
    return "\n".join(lines) + "\n"


def output_bundle(output, inputs, sources, pool, audit, queue, pins, context):
    reason_counts = Counter(reason for row in queue for reason in json.loads(row["review_reasons"]))
    subtype_counts = {key: Counter() for key in ("SPLIT", "MERGE")}
    for row in pool:
        if row["phenomenon"] == "spacing_manipulation":
            subtypes = {rule[1] for rule in json.loads(row["candidate_positions"])["rules"]}
            for subtype in subtypes:
                subtype_counts[subtype][row["label_id"]] += 1

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".c5-") as temp:
        staging = Path(temp) / output.name
        staging.mkdir()
        for name, rows, fields in (("pool", pool, discovery.POOL_FIELDS),
                                   ("audit", audit, discovery.AUDIT_FIELDS),
                                   ("queue", queue, discovery.QUEUE_FIELDS)):
            with (staging / OUTPUTS[name]).open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
        summary = report(inputs, sources, pool, audit, queue, reason_counts, subtype_counts, context)
        (staging / OUTPUTS["summary"]).write_text(summary, encoding="utf-8", newline="\n")
        manifest = {
            "schema": "c5-preliminary-train-discovery-v1",
            "scope": "PRELIMINARY_REVIEW",
            "c1_v2": inputs,
            "repo_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
            "runtime": {"python": platform.python_version(), "pandas": pd.__version__,
                        "yaml": yaml.__version__, "regex": regex.__version__, "unicode": unicodedata.unidata_version},
            "context": context,
            "repo_file_pins": pins,
            "coordinate_basis": "half-open Python code-point indices in scan_text",
            "candidate_position_schema": {"spans": discovery.POSITION_FIELDS,
                                          "rules": discovery.RULE_FIELDS,
                                          "rule_indices": "zero-based into this row's rules table"},
            "preprocessing": "NFC, strip edges, CRLF/CR/LF/TAB -> U+0020, remove U+200B and U+FEFF",
            "split_overlap_method": "nonempty case-sensitive exact original or technical scan text, labels ignored for matching",
            "source_hash_basis": "SHA-256 of compact UTF-8 JSON [source_row_index,original_text,label_id]",
            "counts": {
                "train_source_rows": len(sources), "source_phenomenon_rows": len(pool),
                "unique_candidate_sources": len({row["source_id"] for row in pool}),
                "review_queue_sources": len(queue), "review_reasons": dict(reason_counts),
                "spacing_subtypes": subtype_counts,
            },
            "training_data_authorized": False,
            "outputs": {
                filename: {"sha256": discovery.sha((staging / filename).read_bytes()),
                           "bytes": (staging / filename).stat().st_size}
                for key, filename in OUTPUTS.items() if key != "manifest"
            },
        }
        (staging / OUTPUTS["manifest"]).write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
        if output.exists():
            raise FileExistsError(f"Output directory already exists: {output}")
        staging.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--c1-bundle", required=True, type=Path)
    parser.add_argument("--train", type=Path, default=REPO / "data/raw/train.csv")
    parser.add_argument("--dev", type=Path, default=REPO / "data/raw/dev.csv")
    parser.add_argument("--context", nargs="*", type=Path, default=[])
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"Output directory already exists: {output}")
    paths = [*CODE_FILES, *(f"configs/perturbations/{file}" for file in discovery.RESOURCES),
             "data/manifests/g2/tc_abb_candidate_authority_v4.json", "configs/labels.yaml",
             "AGENTS.md", "docs/project_structure.md", "docs/master_pipeline.md",
             "docs/master_pipeline_part1_v2_20261113.md", "docs/eligibility.md",
             *(f"docs/rules/{file}" for file in RULEBOOKS)]
    pins = {file: discovery.sha((REPO / file).read_bytes()) for file in paths}
    context = [discovery.descriptor(path) for path in args.context]
    train, dev, test, inputs = discovery.verify_inputs(args.c1_bundle, args.train, args.dev)
    print(f"Verified {len(train)} TRAIN, {len(dev)} DEV and {len(test)} audit-only TEST rows", flush=True)
    sources = discovery.prepare_train(train, dev, test, inputs)
    positions = discovery.detect_positions(sources)
    pool, audit, queue = discovery.review_rows(sources, positions)
    if pins != {file: discovery.sha((REPO / file).read_bytes()) for file in paths}:
        raise RuntimeError("A pinned source or resource changed during discovery")
    for split in inputs["splits"].values():
        source = split["local_input"]
        if discovery.sha(Path(source["path"]).read_bytes()) != source["sha256"]:
            raise RuntimeError("A split input changed during discovery")
    output_bundle(output, inputs, sources, pool, audit, queue, pins, context)
    print(f"Saved {len(pool)} pool rows and {len(queue)} review sources to {output}", flush=True)


if __name__ == "__main__":
    main()
