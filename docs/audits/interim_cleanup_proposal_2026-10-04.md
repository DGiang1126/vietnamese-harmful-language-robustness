# `data/interim/` safe-cleanup proposal — 2026-10-04

**Phase 1 only. No file has been deleted, moved, renamed, regenerated, staged, committed, or pushed.** Every action below requires explicit Phase 2 approval and a fresh snapshot. See the [complete 58-file inventory](interim_inventory_2026-10-04.csv) and [dependency audit](interim_dependency_audit_2026-10-04.md).

## Current structure and classification

| Subtree | Files | Bytes | MiB |
| --- | ---: | ---: | ---: |
| `data/interim/` root | 23 | 8,771,935 | 8.366 |
| `canonical_evidence/` | 15 | 26,297,728 | 25.079 |
| `canonical_review/` | 1 | 45,695 | 0.044 |
| `obfuscation_coverage/` | 5 | 111,150 | 0.106 |
| `obfuscation_v2_pilot/` | 9 | 402,956 | 0.384 |
| `pilot/` | 5 | 5,821,975 | 5.552 |
| **Total** | **58** | **41,451,439** | **39.531** |

| Primary classification | Files |
| --- | ---: |
| KEEP_ACTIVE | 2 |
| KEEP_HISTORICAL | 12 |
| KEEP_HUMAN_REVIEW | 14 |
| KEEP_PROVENANCE | 21 |
| REGENERABLE | 1 |
| DUPLICATE_VERIFIED | 1 |
| SUPERSEDED_CANDIDATE | 2 |
| TEMPORARY_CANDIDATE | 5 |
| UNKNOWN_REVIEW_REQUIRED | 0 |

The 49 `KEEP_*` files are protected by current lineage, historical experiments, human annotations, or evidence provenance. `REGENERABLE`, `SUPERSEDED_CANDIDATE`, and `DUPLICATE_VERIFIED` describe audit findings, not permission to delete. One transient ignored Office `~$...xlsx` lock appeared and vanished during the scan; it is outside this persistent inventory and may signal an open workbook.

## Minimal proposed Phase 2 list

All five `*.inspect.ndjson` files contain spreadsheet-inspection objects (sheet/region/style/formula diagnostics), have their source XLSX present, and have no detected static repository reference. Their exact bytes may reflect an earlier display snapshot even if the workbook has since been edited. Before removal, close Office, verify the XLSX still opens, and copy the diagnostics to a dated archive if that presentation history matters. Do **not** use a wildcard or directory deletion.

| Exact relative path | Bytes | Class | Reproducible / authoritative replacement | Risk and backup |
| --- | ---: | --- | --- | --- |
| `data/interim/elongation_target_review.xlsx.inspect.ndjson` | 428,131 | TEMPORARY_CANDIDATE | Inspection can be rerun; `elongation_target_review.xlsx` contains the workbook data. | Low; archive the dump first if exact formatting diagnostics matter. |
| `data/interim/leet_char_mapping_review.xlsx.inspect.ndjson` | 589,151 | TEMPORARY_CANDIDATE | Inspection can be rerun; `leet_char_mapping_review.xlsx` is the source. | Low to moderate because the workbook was edited after dump creation; archive first. |
| `data/interim/spacing_target_review.xlsx.inspect.ndjson` | 143,547 | TEMPORARY_CANDIDATE | Inspection can be rerun; `spacing_target_review.xlsx` is the source. | Low to moderate because the workbook was edited after dump creation; archive first. |
| `data/interim/vilexnorm_mapping_vihsd_review.xlsx.inspect.ndjson` | 111,670 | TEMPORARY_CANDIDATE | Inspection can be rerun; `vilexnorm_mapping_vihsd_review.xlsx` is the source. | Low to moderate because the workbook was edited after dump creation; archive first. |
| `data/interim/vilexnorm_mapping_vihsd_review_suggested_draft.xlsx.inspect.ndjson` | 109,098 | TEMPORARY_CANDIDATE | Inspection can be rerun; `vilexnorm_mapping_vihsd_review_suggested_draft.xlsx` is the source. | Low; archive first if the exact diagnostic snapshot matters. |

**Conservative reclaim estimate:** 1,381,597 bytes (1.318 MiB), subject to the fresh Phase 2 check and approval.

One optional, separate duplicate decision: `data/interim/obfuscation_v2_pilot/obfuscation_variant_pre_review.csv` (73,377 bytes, `DUPLICATE_VERIFIED`) is byte-identical to `obfuscation_variant_pre_review_corrupted_backup_2026-10-02_e149b44426ac.csv` (SHA-256 `e149b44426ac3ed2b52bb917608376f2322b2fe5ff5496c4a3c8692cc53ba85c`). The dated backup is the authoritative copy of the **corrupted** original; the recovered XLSX is the most complete decision set. The undated file is also the preparation script's default output path, so removal could change rerun behavior. Propose removal only after workflow review and a verified backup; this adds 73,377 bytes (0.070 MiB), for a **conditional maximum** of 1,454,974 bytes (1.388 MiB). No optional deletion is included in the conservative estimate.

## Preserve and defer

- Preserve frozen M8B/M9C/M9C.1 files, even though M9C used the old unvalidated Canonical Draft: 26 matched sources, 37 physical positions, 107 records, 293 generated occurrences, and 132 lexical review items. The reviewed XLSX currently has 82 provisionally valid, 40 needs context, and 10 reject decisions. Its CSV peer has 30 blank decision triples; do not treat it as equivalent or replace the XLSX with it.
- Preserve both obfuscation target approval workbooks, the expansion pool, preliminary occurrence workbook, all initial/final elongation and spacing reviews, and the ViLexNorm review. Earlier review workbooks differ from final ones and may contain decision history.
- Preserve `pilot_review_sample.csv` as **human review**. It has 195 decisions, has non-UTF-8 text, and its SHA-256 differs from the manifest's original M8B output. Do not regenerate over it; reconcile the historical sample/encoding separately.
- Preserve the pinned NSW dictionary JSON and metadata; the NSW mapping CSV equals the XLSX `Full Mapping` sheet row-by-row across 14 fields, but the workbook also contains `Quick Review` and `Read Me`. Neither is a proposed deletion. Preserve ViSoLex metadata/checkpoint provenance and Small-LexNorm sentence/occurrence evidence.
- Defer `vilexnorm_mapping_classified_boundary_v2.csv` (495,420 bytes): v2/v3 have 3,520 changed cells and may matter for methodology history. Defer `vilexnorm_mapping_vihsd_review_suggested_draft.xlsx` (9,456 bytes): it precedes the 13-approved reviewed workbook but may preserve draft suggestions. Keep the 10-row ViLexNorm summary (353 bytes) despite being regenerable; saving it yields nothing meaningful.
- Preserve the 200 fixed pilot IDs. The only in-repo Secondary Validation workbook has 168 blank Giang statuses and 169 blank `final_canonical` cells, so the jointly agreed final 200-source artifact described in the task is **not verified in `data/interim/`**. Locate and hash its authoritative source before any Canonical consolidation or cleanup.

## Git tracking recommendation

Current Git state: 8 tracked, 30 untracked, 20 ignored files under `data/interim/`. Existing `.gitignore` covers root-level `*.csv`/`*.xlsx` and all of `pilot/`, but leaves the nested evidence/review/obfuscation directories untracked. Do not bulk-stage them. Make an explicit, reviewed choice for each subtree:

1. **Commit** small non-sensitive methodology/config/script/test/documentation changes and, where license/privacy permits, compact manifests/metadata with hashes and reviewed resource versions needed for reproducibility. Keep the tracked lineage/version files as-is until a separate retention decision.
2. **Keep locally or in controlled archive** ViHSD text-bearing CSVs, large lookup/evidence tables, human-reviewed workbooks, M8B/M9C historical outputs, and the anomalous sample. Back up reviewed files with hashes before changing tracking rules. External checkpoint and dictionary source details must remain pinned in metadata.
3. **Ignore only deliberately chosen generated/temporary outputs**, with explicit nested patterns if adopted later. Do not treat an untracked directory as disposable; do not alter `.gitignore` in this audit.

Keep the Canonical workbook and `pilot_review_sample.csv` outside any Phase 2 deletion list until the authority and hash/encoding questions are resolved. These are human-confirmation issues, not reasons to delete those files.
