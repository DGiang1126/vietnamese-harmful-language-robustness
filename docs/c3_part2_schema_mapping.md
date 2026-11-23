# C3 Part2 official severity schema mapping

Inspection date 2026-11-16, Asia/Saigon. Engineering owner Giang.

**PART2_SCHEMA_MAPPING_READY**

The official dataset release is `C3_PART2_SEVERITY_DATASET_FREEZE_COMPLETE`. Direct readback confirms 8 packages, 10 conditions, 18,000 records, 4,500 matched source × condition quartets, and 1,796 distinct original source IDs. Every condition contains 450 sources, with 150 sources per original label and 150 rows in each original-label × severity cell. This document proposes an engineering adapter for Giang's review.

The workspace inspected was `D:\HK1_IUH_22646851_Final\KLTN\vietnamese-harmful-language-robustness-c3-part2`, on `giang-c3-part2-engineering`, at HEAD `f13b54d291ea5628b6adea91aefac5c5f6a3f61d`, with an initially clean working tree.

## Evidence and verification scope

The audit authority is the following file.

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_SEVERITY_FREEZE_AUDIT_20261116\PART2_SEVERITY_FREEZE_AUDIT_REPORT.md
```

Its inspection-time SHA-256 is `176262e841e7a03ce6089b5ed2bc94565169d2c3180bd7870befa00fac524907`.

All eight official manifests and inference handoffs were read. All official CSVs were parsed with exact UTF-8 and newline handling. The 16 CSV/manifest SHA-256 values match the independently published audit pins. All 42 package-local artifacts referenced by the manifests, including the eight CSVs, match their manifest references and byte sizes where supplied. Together with the eight manifests, these cover all 50 package-local files.

Direct inspection also checked exact ordered headers against manifest declarations, row widths, record uniqueness, identity formulas, label/severity counts, complete quartets, text hashes, unchanged k0 text, source-role membership, constant quartet metadata and E, three selected IDs, applied ID prefixes, exact rational equality, decimal agreement within eight-place rounding precision, and within-condition duplicate text disposition. Whole source/position generation and the audit's upstream reconstruction were outside this inspection. Upstream source-freeze and generation pins remain available through the official manifests.

Repository context read includes `docs/project_structure.md`, `docs/master_pipeline.md`, the relevant operational rules for all seven phenomena, and all six Part1 modules requested in Task 1.

## Official packages and field mapping

The package catalogue later in this document gives all eight absolute directories, filenames, byte pins, versions, auxiliary artifacts, and complete ordered CSV headers. The CSV files remain external runtime inputs.

All packages share `record_id`, `source_profile_id`, `source_id`, `original_gold_label`, `severity`, `clean_text`, `perturbed_text`, `canonical_sha256_utf8`, `output_sha256_utf8`, `source_role`, `source_rank`, `source_rank_sha256`, `generation_policy_version`, and `gold_label_basis`.

| Package            | Condition column and value             | Raw subtype        | k column | E column | Decimal ratio column | Exact ratio column   | CSV columns | Records |
| ------------------ | -------------------------------------- | ------------------ | -------- | -------- | -------------------- | -------------------- | ----------: | ------: |
| Teencode           | `profile = TEENCODE_K123_v1`           | Absent             | `k`      | `E`      | `k_over_E`           | `k_over_E_exact`     |          49 |   1,800 |
| Abbreviation       | `profile_id = ABBREVIATION_K123_v1`    | Absent             | `k`      | `E`      | Absent               | `k_over_E_exact`     |          57 |   1,800 |
| Missing Diacritics | `profile = MISSING_DIACRITICS_K123_v1` | Absent             | `k`      | `E`      | `k_over_E`           | `k_over_E_exact`     |          51 |   1,800 |
| Keyboard IME       | `profile = KEYBOARD_IME_K123_v1`       | `KEY_IME`          | `k_ime`  | `E_ime`  | `k_over_E_ime`       | `k_over_E_ime_exact` |          58 |   1,800 |
| Elongation         | `profile = EL_GENERAL_PLUS3_v1`        | Absent             | `k`      | `E`      | `k_over_E`           | `k_over_E_exact`     |          49 |   1,800 |
| OBF combined       | `profile` has three values below       | Three values below | `k`      | `E`      | `k_over_E`           | Absent               |          37 |   5,400 |
| Spacing SPLIT      | `profile = SPACING_SPLIT_K123_v1`      | Absent             | `k`      | `E`      | `k_over_E`           | `k_over_E_exact`     |          42 |   1,800 |
| Spacing MERGE      | `profile = MERGE_ANY_SPACE_v1`         | Absent             | `k`      | `E`      | `k_over_E`           | `k_over_E_exact`     |          49 |   1,800 |

### Exact model input and original labels

| Package                | Input at k=0     | Input at k=1/2/3 | Input hash                                                    |
| ---------------------- | ---------------- | ---------------- | ------------------------------------------------------------- |
| Teencode, Abbreviation | `clean_text`     | `perturbed_text` | `canonical_sha256_utf8` at k0, `output_sha256_utf8` otherwise |
| Other six packages     | `perturbed_text` | `perturbed_text` | `output_sha256_utf8`                                          |

Every k0 `perturbed_text` equals `clean_text` byte for byte. The adapter should follow the package's declared column selection and verify this equality. Hash each decoded field by encoding it directly as UTF-8. Preserve whitespace, embedded newlines, punctuation, case, decomposed Unicode, and all other stored characters.

Gold is always `original_gold_label`, with CLEAN=0, OFFENSIVE=1, HATE=2. Severity `CLEAN` means k=0 and is independent of the gold label. A HATE source has its own CLEAN-severity row.

The exact inherited-label qualifications differ across packages.

| Package            | Exact `gold_label_basis`                                            |
| ------------------ | ------------------------------------------------------------------- |
| Teencode           | `ORIGINAL_VIHSD_GOLD_UNDER_LABEL_PRESERVATION_ASSUMPTION`           |
| Abbreviation       | `INHERITED_ORIGINAL_VIHSD_GOLD_UNDER_LABEL_PRESERVATION_ASSUMPTION` |
| Other six packages | `VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED`                        |

Preserve these strings in provenance. The accepted release uses technical-only inherited ViHSD labels under the label-preservation assumption. Per-sentence human semantic/label invariance is unverified in the handoffs.

### Severity representation

| Ordinal k | TC/ABB raw `severity` | Other raw `severity` | Interpretation                      |
| --------: | --------------------- | -------------------- | ----------------------------------- |
|         0 | `k0`                  | `CLEAN`              | Exact matched canonical baseline    |
|         1 | `k1`                  | `LOW`                | First frozen position               |
|         2 | `k2`                  | `MEDIUM`             | First two frozen positions          |
|         3 | `k3`                  | `HIGH`               | All three selected frozen positions |

The official design fixes applied counts at 0/1/2/3 across every condition. E counts the full admitted compatible position population for that source/profile. The selected triple has length three even when E is larger. Actual severity is the exact rational k/E. For example, E=12 gives 1/12, 2/12, and 3/12. HIGH reaches 1 only on E=3 sources.

`docs/master_pipeline.md` Stage M and older operational rules describe percentage targets of approximately 25%, 50%, and 100%. The official package contracts establish the frozen K123 design for this runner. Preserve their counts and ratios. This difference should be visible in reporting and Giang's review. Curve labels should expose k and actual k/E, with raw severity names retained.

TC and ABB store reduced rational strings, including `0` and `1`. TC also has a numeric `k_over_E` serialization. EL, MD, KEY_IME, SPLIT, and MERGE store literal unreduced `k/E` strings such as `0/8` and `3/3`, with eight-place decimal fields. OBF supplies a rounded decimal alone, with variable printed precision such as `0.0`, `0.02`, and `0.01515152`. Its exact fraction can be derived from integer k and E. Preserve raw ratio strings alongside the derived rational. Validate OBF precision numerically under its rounding contract.

### Quartet and record identities

The official quartet key is `source_profile_id`. Each quartet has one row per k=0/1/2/3 and constant source ID, condition, original gold label, canonical text/hash, E, frozen selected order, source rank, and generation policy. The natural condition/source key is `(condition_id, source_id)`.

The proposed internal quartet key is `(package_id, source_profile_id)`, where `package_id` is the exact official folder basename. The record key is `(package_id, record_id)` and a future prediction key adds `model_id`. Validate that every quartet maps to exactly one condition/source pair. All 18,000 current record IDs and all 4,500 current source-profile IDs are globally unique in this release. Keeping the package namespace also binds them to the selected release.

TC/ABB source-profile IDs are literal `<profile>|<source_id>`, and record IDs append `|k<k>`. The other six packages use compact JSON SHA-256 identities. Source-profile IDs hash `[generation_policy_version, profile, source_id]`, and record IDs hash `[generation_policy_version, source_profile_id, k]`, with k encoded as a JSON integer. Serialization uses UTF-8, `ensure_ascii=False`, separators `(',', ':')`, and no trailing newline.

| Package | Source-profile prefix | Record prefix  |
| ------- | --------------------- | -------------- |
| EL      | `p2elsrc_`            | `p2elsev_`     |
| KEY_IME | `p2keyimesrc_`        | `p2keyimesev_` |
| MD      | `p2mdsrc_`            | `p2mdsev_`     |
| OBF     | `p2obfsrc_`           | `p2obfsev_`    |
| SPLIT   | `p2splitsrc_`         | `p2splitsev_`  |
| MERGE   | `p2mergesrc_`         | `p2mergesev_`  |

The ID formula uses the embedded generation policy version. Publication versions and generation versions have distinct roles. OBF has no row-level `dataset_version` column. Its row-level `generation_policy_version` and manifest-level generation/publication versions provide those bindings.

### OBF conditions

| Exact `profile`  | Exact `subtype` | Records | Quartets |
| ---------------- | --------------- | ------: | -------: |
| `OBF_FF_GF_SEP`  | `OBF_SEP`       |   1,800 |      450 |
| `OBF_FF_GF_LEET` | `OBF_SUB_LEET`  |   1,800 |      450 |
| `OBF_FF_GF_MASK` | `OBF_MASK`      |   1,800 |      450 |

Read the shared OBF CSV once and validate this exact profile/subtype bijection. Evaluate each profile independently, retaining its own baseline quartet assignments. The combined package has 1,350 quartets from 1,018 distinct sources. Cross-profile overlap is accepted. Retain separate records when the same canonical source appears in several profiles.

### Position, lineage, and diagnostic differences

| Package | Position/provenance fields and diagnostics requiring dedicated handling                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| TC      | `selected_position_ids`, `applied_position_ids`, `original_position_intervals`, `applied_original_position_intervals`, `selected_positions_json`, `applied_protected_footprints_json`, `applied_replacement_sha256_utf8_json`, `applied_emitting_mapping_ids_json`, and `semantic_risk_flags_json`. Selected bindings use `exact_literal`, `original_span`, `protected_footprint`, native detector coordinates and mapping/route evidence. Atomic phrase edits count as one position. E is the maximum compatible physical-footprint count. `qa_status` is `TECHNICAL_ONLY`.   |
| ABB     | `selected_position_ids_json`, `applied_position_ids_json`, `applied_original_spans_json`, `applied_protected_footprints_json`, `selected_frozen_bindings_json`, `applied_literal_sha256_utf8_json`, and `applied_emitting_mapping_ids_json`. Full selected spans come from binding objects' `original_span`; literals use `literal`. E is the maximum compatible admitted physical-position count. The 57-column CSV has no `qa_status` column. `admission_policy` is `abb-part2-k123-technical-only-v1`. Preserve splice-burden counters separately from physical edit count. |
| MD      | Full `selected_positions_json` and applied `operator_or_route_provenance`, native versus original offsets, `semantic_risk_flags_json`, `modified_accented_graphemes`, per-token code-point/byte edit distances, full-output length deltas, and NFC flags. Operator `MD_STRIP_TOKEN`.                                                                                                                                                                                                                                                                                           |
| KEY_IME | Subtype-specific `k_ime`, `E_ime`, both ratios, `selected_positions_json`, applied provenance/replacement hashes, encoder/detector/guard/offset-projector pins, `semantic_risk_json`, `uppercase_and_mixed_case_diagnostics_json`, grapheme/code-point/byte edit distances and length deltas. Operator `KEY_IME_TELEX_CANONICAL_RAW`. Accepted casing includes `NGƯỜI → NGUOWIf`, `Ô → OO`, `Đ → DD`. KEY_DUP remains deferred.                                                                                                                                                |
| EL      | `selected_parent_ids`, `applied_parent_ids`, selected/applied replacement hashes and full selected binding objects. `frozen_generalized_composition`, applied F/G counts, `net_grapheme_delta`, `copied_codepoints_before_nfc`, `codepoints_removed_by_parent_nfc`, `net_codepoint_delta`, NFC flags, `unicode_drift_flag` and witness JSON distinguish literal +3 from accepted parent-local composition. Five rows have accepted Unicode drift flags.                                                                                                                        |
| OBF     | Selected/applied position IDs and alternative IDs, original/applied intervals, F/G composition/counts, `operator_or_route_provenance`, grapheme/code-point change counts, Unicode drift and witness JSON. There is no `selected_positions_json`, exact-ratio column, row dataset-version column, or pair of NFC flags. Selected literals/complete binding evidence are accessible through the pinned upstream ledgers. Twelve rows have accepted Unicode drift flags.                                                                                                          |
| SPLIT   | Full selected binding objects, applied provenance, `applied_variant_ids_json`, `applied_insertion_offsets_json`, replacement hashes, inserted bytes/code points and net grapheme delta. Keep the historical selector `part2-spacing-structural-v2`, accepted adapter and native priority-1 rightmost alternative. Offsets refer to the original canonical text.                                                                                                                                                                                                                |
| MERGE   | `scenario_id = CONSERVATIVE_GUARDS`, guard version, full selected binding objects, applied provenance, `deleted_original_codepoints_json`, empty replacement hashes, generalized count, historical geometric overlap diagnostics, deleted byte/code-point/grapheme burden and reconstruction method. Profile `MERGE_ANY_SPACE_v1` deletes original U+0020 boundaries under Scenario B. Preserve the dedicated Part2 authority. The CSV has no `qa_status` field.                                                                                                               |

All original spans are zero-based half-open Unicode code-point coordinates into exact `clean_text`. JSON fields are structured arrays/objects even when their names lack `_json`. Preserve their raw serialization and expose parsed views only where validation needs them.

Lineage aliases also require explicit mapping. ABB uses `source_freeze_manifest_sha256`, `source_cohort_sha256`, `position_bindings_sha256`, `alternative_bindings_sha256`, `stage_i_manifest_sha256`, and `frozen_profile_sha256`. Most other packages use `official_source_freeze_manifest_sha256`, `official_main_csv_sha256`, and `stage_i_freeze_manifest_sha256`. TC adds `frozen_position_bindings_csv_sha256`, `stage_h_profile_sha256`, and `mapping_authority_sha256`. OBF carries source-freeze and Stage I pins without an `official_main_csv_sha256` column. Preserve every raw lineage field.

ABB NFC flags are `clean_is_nfc` and `output_is_nfc`, serialized `0`/`1`. Other packages with NFC flags use `canonical_is_nfc` and `output_is_nfc`, serialized `true`/`false`. OBF exposes Unicode drift evidence instead. NFC=false is an observed frozen representation. The reader must retain the original text. The observation table below counts non-NFC outputs directly and does not infer corruption from them.

## Proposed internal sample schema

The following is an in-memory adapter proposal. It normalizes field names and numeric interpretation while preserving the official values and row identity.

| Internal field                                              | Type                     | Mapping or derivation                                          |
| ----------------------------------------------------------- | ------------------------ | -------------------------------------------------------------- |
| `package_id`                                                | string                   | Exact official folder basename                                 |
| `dataset_path`, `manifest_path`                             | paths                    | Resolved external package locations                            |
| `dataset_sha256`, `manifest_sha256`                         | strings                  | Verified audit pins                                            |
| `publication_version`                                       | string                   | Explicit per-package manifest key in the catalogue             |
| `row_dataset_version`                                       | string or null           | Raw `dataset_version`, null for OBF                            |
| `generation_policy_version`                                 | string                   | Exact raw field                                                |
| `record_id`, `source_profile_id`, `source_id`               | strings                  | Exact raw IDs                                                  |
| `record_key`, `quartet_key`                                 | string tuples            | Namespaced keys defined above                                  |
| `condition_id`                                              | string                   | ABB `profile_id`, otherwise `profile`                          |
| `subtype`                                                   | string or null           | Raw subtype when present                                       |
| `track_id`                                                  | string or null           | Raw `track_id`, present in TC/ABB                              |
| `original_gold_label`, `gold_label_id`                      | string, integer          | Raw gold and verified ViHSD 0/1/2 mapping                      |
| `gold_label_basis`                                          | string                   | Exact raw qualification                                        |
| `severity_raw`                                              | string                   | Exact raw `severity`                                           |
| `severity_index`                                            | integer                  | 0/1/2/3, checked against k and raw severity                    |
| `k`, `E`                                                    | integers                 | KEY_IME aliases its subtype-specific columns                   |
| `severity_numerator`, `severity_denominator`                | integers                 | Raw k and E, retaining the unreduced source ratio              |
| `severity_fraction`                                         | rational                 | `Fraction(k, E)` for exact calculations                        |
| `severity_exact_raw`, `severity_decimal_raw`                | strings or null          | Package-specific ratio columns, null when absent               |
| `input_column`, `input_text`, `input_sha256`                | strings                  | Package-specific exact input rule above                        |
| `clean_text`, `canonical_sha256_utf8`, `output_sha256_utf8` | strings                  | Exact raw values and witnesses                                 |
| `source_role`, `source_rank`, `source_rank_sha256`          | string, integer, string  | Raw MAIN assignment and parsed rank                            |
| `weight_numerator`, `weight_denominator`                    | integers                 | Proposed 1/1 per source per severity level                     |
| `raw_row`                                                   | read-only string mapping | Complete original record, including diagnostics and provenance |

Using `severity_index` as the common ordinal avoids assigning new percentage targets. Any display alias from k1/k2/k3 to LOW/MEDIUM/HIGH is presentation metadata subject to Giang's review. The raw severity and actual ratio remain available.

## Reader and validator recommendation

1. Define a fixed release registry with the eight package identities, exact manifest and CSV basenames, independent audit pins, ordered headers, expected versions/statuses, and field mappings. Accept an external OUTPUT root or explicit relocated package paths. Verify the release by byte identity after relocation.
2. Verify manifest bytes against the independent pin before trusting its fields. Use a dedicated adapter for each manifest family. ABB uses `dataset`, `dataset_schema.columns`, `freeze_version`, and `record_counts`; TC uses `canonical_dataset`, `csv.field_names`, `publication_version`, and `counts`. EL uses `dataset_schema.ordered_csv_columns`; OBF uses `ordered_csv_schema`; KEY_IME/MD/SPLIT/MERGE carry their own `schema` structures. Bind package-local QA/schema/handoff artifacts through the verified manifest.
3. Read the pinned CSV in binary, hash it, then decode strict UTF-8 without newline translation. For a file stream use `open(encoding='utf-8', newline='')` with `csv.DictReader(strict=True)`. Require the exact ordered header and reject missing/extra cells, blank IDs and invalid numeric fields. All eight CSVs use UTF-8 without BOM and CRLF record separators. Embedded field newlines require CSV-aware parsing.
4. Map fields explicitly and validate label, profile/subtype, severity ordinal, k/E and package-specific flags/versions. For reduced fractions compare rational values. For unreduced fraction fields also check the literal `k/E` contract. For decimals apply the pinned package rounding convention. Preserve all raw ratio strings. Derive the exact ratio from integers when a field is absent.
5. Verify canonical/output text hashes and k0 equality. Check official ID formulas, duplicate record keys, one quartet per condition/source, constant quartet metadata/E/selection, three selected positions and exact nested applied prefixes. Validate 450 sources per condition, 150 per label, four complete levels and all expected 150-row label/level cells. Validate membership against frozen MAIN evidence when that evidence is included in the chosen runtime verification contract.
6. Preserve exact text duplicate rows and cross-condition source overlap. Report accepted collision groups by condition, label, k, source and record IDs. Keep the original frozen order for batching. Any later cache must bind exact input bytes to the same verified model/tokenizer/preprocessing/runtime contract and expand predictions to every original record key.
7. Keep model loading outside the dataset reader. A future validate-only command should be usable without checkpoints or GPU initialization. Any future real inference must bind the Part2 release to the separately established C1 checkpoint/tokenizer/preprocessing authority and execution approval described in the handoffs.
8. In future prediction QA, require exactly one prediction per `(model_id, package_id, record_id)`, with matching quartet, condition, severity, label, exact input hash and model provenance. Evaluate each condition at each level on the same 450 sources. The proposed per-level weight is 1 per source. Use k0-relative Macro-F1 drop and source-paired flip rate at each k. Giang should review the final metric/output contract before implementation.

For per-level scoring, each source has one observation at that level. Applying Part1's 1/n alternative weighting over all three perturbed levels would combine distinct intensity conditions. Keep per-level comparisons explicit. Potential aggregate curves, cross-condition pooled scores and uncertainty estimates require a separate agreed reporting definition if requested.

For a future implementation, a dedicated `src/data/c3_part2_frozen.py` reader, a Part2 evaluation adapter and a `scripts/` entry point would follow the repository responsibilities. This task produces the mapping document only.

## Part1 reuse assessment

| Inspected module                               | Reusable component or pattern                                                                                                                                                                                               | Part1-specific contract requiring a Part2 adapter                                                                                                                                                                                                                                                                 |
| ---------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scripts/c3_part1_v2_inference.py`             | Validation before model load, deterministic model loop, logits/argmax checks, per-record provenance, code/input pins checked again at completion, staged output publication and run-manifest pattern                        | CLI release assumptions, `RUNNER_VERSION`/`CODE`, `load_official`, prediction serializer, synthetic serializer, `smoke_rows`, 24 smoke strata, eight TRACKS, CLEAN/PERTURBED aggregation and official status strings                                                                                              |
| `src/data/c3_part1_v2_frozen.py`               | Hash-before-parse, strict CSV/row-width checks, explicit field mapping, immutable sample container pattern, exact rational validation and complete coverage checks                                                          | Manifest pin/version/status, filenames, headers, 3,600 clean/8,704 perturbed rows, 47-row reserve ledger, eight tracks, `benchmark_source_track_id`, hashed Part1 IDs, one selected position, enumerated alternatives, `COMMON`, label-basis constant and 1/n weights                                             |
| `src/models/c3_frozen_inference.py`            | `sha256_file`, `MODEL_IDS`, `EXPECTED_LABELS`, `validate_logits`, checkpoint component verification, local tokenizer compatibility handling, `FrozenClassifier` and raw text batching when the approved C1 contract matches | `FrozenClassifier` enforces max_length=128, assumes exact strings without external segmentation/normalization, defaults slow PhoBERT and fast other tokenizers, and supports the existing single-file snapshot layout. Confirm these constraints against the designated Part2 C1 authority before selecting it    |
| `src/models/c3_part1_v2_authority.py`          | Checkpoint/evidence pinning, tokenizer class/backend checks and approved runtime-package verification patterns. `verify_tokenizer` and `verify_model_files` contain broadly applicable checks                               | `load_authority` imports and enforces the Part1 benchmark version/pin and `c3-part1-v2-c1-authority-v1`. It cannot accept a Part2 release as written. Existing real-mode approval applies to the bound Part1 record. The fixed raw-input/max_length/backend contract needs the actual approved Part2 C1 authority |
| `src/evaluation/c3_part1_v2_metrics.py`        | Complete model × record coverage, prediction-lineage validation, confusion metrics calls, matched baseline comparison, flip-rate and degradation-rate calculation patterns                                                  | `score` imports Part1 TRACKS/PAIR, reads Part1 sample/row keys and weights, and combines all `PERTURBED` alternatives per track. Part2 needs per-condition × k groups and quartet-relative baseline joins                                                                                                         |
| `src/evaluation/c3_source_balanced_metrics.py` | `confusion_metrics` and `label_id` provide fixed three-class weighted confusion/F1 logic and label validation. Unit weights suit one observation per source per Part2 level                                                 | `validate_benchmark`, `make_samples`, and `evaluate_predictions` expect the older Part1 builder, approval/selection fields, multiple alternatives at one selected position, `sample_id` identities and 1/n weighting. The old diagnostic flip-rate status belongs to that workflow                                |

For generic hashing and metric primitives, prefer the existing model/metric utilities where their behavior matches. Treat Part1 data/authority classes and generic-looking helpers imported from those modules as release-coupled. Preserve existing modules and callers when adding the later Part2 adapters.

## Technical questions remaining for subsequent work

The dataset schema has no unresolved blocker. Giang's review is still required before starting the full runner requested in the next task.

The handoffs leave the authoritative C1 snapshot choice, effective Slow/Fast tokenizer backend, train/inference input preprocessing including PhoBERT segmentation, component/runtime pins, and execution approval pending. Those affect future model integration and real execution. This schema inspection establishes dataset readiness only.

Giang should also review the proposed normalized sample fields, namespaced keys, per-level metric contract and display of the frozen K123 design alongside the older percentage-target documentation. The frozen package definitions supply enough information to implement a reader once that review is complete.

## Observed condition census

The following table is generated from direct official CSV readback. Duplicate groups are exact output-text groups within one condition. Their members have distinct source/record IDs, the same original gold label and the same k. Across all conditions there are 13 such groups containing 26 records. Cross-profile OBF baseline reuse is additional accepted overlap.

| Condition                  | E range | E=3 sources | Exact duplicate groups | Duplicate records | Non-NFC output rows | Unicode drift=true rows |
| -------------------------- | ------: | ----------: | ---------------------: | ----------------: | ------------------: | ----------------------: |
| ABBREVIATION_K123_v1       |    3–23 |         123 |                      0 |                 0 |                  20 |                       0 |
| EL_GENERAL_PLUS3_v1        |   3–148 |          52 |                      4 |                 8 |                   8 |                       5 |
| KEYBOARD_IME_K123_v1       |    3–84 |          47 |                      4 |                 8 |                   0 |                       0 |
| MERGE_ANY_SPACE_v1         |    3–94 |          49 |                      1 |                 2 |                   4 |                       0 |
| MISSING_DIACRITICS_K123_v1 |   3–150 |          44 |                      2 |                 4 |                   3 |                       0 |
| OBF_FF_GF_LEET             |    3–66 |          57 |                      1 |                 2 |                   4 |                       3 |
| OBF_FF_GF_MASK             |    3–69 |          52 |                      0 |                 0 |                  16 |                       6 |
| OBF_FF_GF_SEP              |    3–66 |          48 |                      0 |                 0 |                   4 |                       3 |
| SPACING_SPLIT_K123_v1      |    3–67 |          54 |                      1 |                 2 |                   4 |                       0 |
| TEENCODE_K123_v1           |    3–54 |          82 |                      0 |                 0 |                  12 |                       0 |

## Exact package catalogue

The following catalogue transcribes the actual headers and versions from the official files. Each listed CSV and manifest hash was recalculated and compared to the audit pin. Auxiliary files listed under each package were recalculated and compared to manifest references.

### ABBREVIATION_K123_v1

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_ABB_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1
```

| Item                               | Exact value                                                       |
| ---------------------------------- | ----------------------------------------------------------------- |
| CSV filename                       | PART2_ABB_K123_SEVERITY_DATASET.csv                               |
| Freeze manifest filename           | PART2_ABB_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json              |
| Expected and observed CSV records  | 1800                                                              |
| Ordered CSV column count           | 57                                                                |
| CSV SHA-256, audit match PASS      | b711fabfe39953263a351d6d8d0e6f460873bac0c541b94f3cee2daa2f1aaca6  |
| Manifest SHA-256, audit match PASS | 4ff11be41c7bd684e1e7a60a8a9536d8742fb19f366bb4bca36e2d7f97c53b89  |
| Official manifest status           | ABB_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY                  |
| Manifest freeze_version            | PART2_ABB_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1      |
| Row dataset_version                | 20261115_V1                                                       |
| Row generation_policy_version      | abb-part2-k123-severity-generation-v1                             |
| Row gold_label_basis               | INHERITED_ORIGINAL_VIHSD_GOLD_UNDER_LABEL_PRESERVATION_ASSUMPTION |
| Row clean_is_nfc                   | 0, 1                                                              |
| Row output_is_nfc                  | 0, 1                                                              |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile_id,track_id,original_gold_label,source_role,source_rank,source_rank_sha256,severity,k,E,k_over_E_exact,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,raw_text_sha256_utf8,source_freeze_manifest_sha256,source_cohort_sha256,position_bindings_sha256,alternative_bindings_sha256,stage_i_manifest_sha256,frozen_profile_sha256,admission_policy,generation_policy_version,dataset_version,gold_label_basis,selected_position_ids_json,applied_position_ids_json,applied_original_spans_json,applied_protected_footprints_json,selected_frozen_bindings_json,applied_literal_sha256_utf8_json,applied_emitting_mapping_ids_json,clean_is_nfc,output_is_nfc,original_code_points,output_code_points,original_graphemes,output_graphemes,original_utf8_bytes,output_utf8_bytes,grapheme_original_units_replaced,grapheme_replacement_units_inserted_by_splice,grapheme_original_units_deleted_by_splice,grapheme_substitutions,grapheme_insertions,grapheme_deletions,grapheme_net_length_delta,utf8_byte_original_units_replaced,utf8_byte_replacement_units_inserted_by_splice,utf8_byte_original_units_deleted_by_splice,utf8_byte_substitutions,utf8_byte_insertions,utf8_byte_deletions,utf8_byte_net_length_delta
```

| Package-local artifact                           | Verified SHA-256                                                 |
| ------------------------------------------------ | ---------------------------------------------------------------- |
| PART2_ABB_K123_NEXT_INFERENCE_HANDOFF.md         | 75f14a9fe2f66dcf1ffb62986a4d9c4beb6de15057eb0eddad997ecfa16f8b06 |
| PART2_ABB_K123_OFFICIAL_DATASET_FREEZE_QA.json   | e1ddbb3567f2869542ea31dd505425cc0838df2dd4b40edd9266ce976c3bfc32 |
| PART2_ABB_K123_OFFICIAL_DATASET_FREEZE_REPORT.md | 74db698a6cbdd204a7820f6db8a3610af98bf7ee8a1633b329325771283ba33f |

### EL_GENERAL_PLUS3_v1

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_EL_PLUS3_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1
```

| Item                               | Exact value                                                      |
| ---------------------------------- | ---------------------------------------------------------------- |
| CSV filename                       | PART2_EL_PLUS3_SEVERITY_DATASET.csv                              |
| Freeze manifest filename           | PART2_EL_PLUS3_OFFICIAL_DATASET_FREEZE_MANIFEST.json             |
| Expected and observed CSV records  | 1800                                                             |
| Ordered CSV column count           | 49                                                               |
| CSV SHA-256, audit match PASS      | 273591737189f36825965a9261979132b90436261131ea958a0b37aa8b4e76d0 |
| Manifest SHA-256, audit match PASS | 891da2006418c25b2eaca40c67d7da482cd6ab435cb1f68ab77660a57312cf65 |
| Official manifest status           | PART2_EL_PLUS3_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY           |
| Manifest dataset_version           | part2-el-plus3-official-technical-dataset-freeze-20261114-v1     |
| Manifest schema_version            | part2-el-plus3-technical-dataset-freeze-manifest-20261114-v1     |
| Row dataset_version                | part2-el-plus3-severity-generation-20261114-v1                   |
| Row generation_policy_version      | part2-el-plus3-severity-generation-20261114-v1                   |
| Row gold_label_basis               | VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED                       |
| Row qa_status                      | TECHNICAL_PASS                                                   |
| Row canonical_is_nfc               | false, true                                                      |
| Row output_is_nfc                  | false, true                                                      |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile,original_gold_label,severity,k,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,source_rank,source_role,source_rank_sha256,official_source_freeze_manifest_sha256,official_main_csv_sha256,stage_i_freeze_manifest_sha256,selector_version,selector_evidence_file,selector_evidence_sha256,el51_frozen_profile_sha256,selected_position_ids,applied_position_ids,selected_parent_ids,applied_parent_ids,original_position_intervals,applied_original_position_intervals,selected_replacement_sha256_utf8_json,applied_replacement_sha256_utf8_json,selected_positions_json,operator_or_route_provenance,frozen_generalized_composition,applied_frozen_count,applied_generalized_count,E,k_over_E,k_over_E_exact,net_grapheme_delta,copied_codepoints_before_nfc,codepoints_removed_by_parent_nfc,net_codepoint_delta,canonical_is_nfc,output_is_nfc,unicode_drift_flag,unicode_witness_evidence_json,dataset_version,generation_policy_version,qa_status,gold_label_basis
```

| Package-local artifact                           | Verified SHA-256                                                 |
| ------------------------------------------------ | ---------------------------------------------------------------- |
| PART2_EL_PLUS3_NEXT_INFERENCE_HANDOFF.md         | 8e4250fc69a7b91d67299650b48e93beb6d01b2dead53b8f1a96a2b334fd3fc9 |
| PART2_EL_PLUS3_OFFICIAL_DATASET_FREEZE_QA.json   | b12d3d6d753cedc4942a839f5041ceb2a567bcb8aa620f5600897f289036438e |
| PART2_EL_PLUS3_OFFICIAL_DATASET_FREEZE_REPORT.md | a0f2d498ba0f2ef3c8a59bae19dc435b3da6f21bf6d805d11b3d4ad27faab9d8 |
| PART2_EL_PLUS3_OFFICIAL_DATASET_SCHEMA.md        | 16afcb3a422285fb5048750beade29adf4881fd05905939cac6dc81ee527eb82 |

### KEYBOARD_IME_K123_v1

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_KEYBOARD_IME_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1
```

| Item                               | Exact value                                                           |
| ---------------------------------- | --------------------------------------------------------------------- |
| CSV filename                       | PART2_KEY_IME_K123_SEVERITY_DATASET.csv                               |
| Freeze manifest filename           | PART2_KEY_IME_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json              |
| Expected and observed CSV records  | 1800                                                                  |
| Ordered CSV column count           | 58                                                                    |
| CSV SHA-256, audit match PASS      | 6fb28c3d0cdf26540578a243a418fad043d903b17eecd4f9a88292d2c7056de9      |
| Manifest SHA-256, audit match PASS | 9eff853a69ca00370b937ae956272afe8b939331a20bf6fd886c8833b6ef7d73      |
| Official manifest status           | PART2_KEY_IME_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY            |
| Manifest publication_version       | part2-keyboard-ime-k123-official-technical-dataset-freeze-20261114-v1 |
| Manifest schema_version            | part2-key-ime-k123-official-dataset-freeze-manifest-v1                |
| Row dataset_version                | part2-keyboard-ime-k123-severity-generation-20261114-v1               |
| Row generation_policy_version      | part2-keyboard-ime-k123-severity-policy-v1                            |
| Row gold_label_basis               | VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED                            |
| Row qa_status                      | TECHNICAL_PASS                                                        |
| Row canonical_is_nfc               | true                                                                  |
| Row output_is_nfc                  | true                                                                  |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile,original_gold_label,severity,k_ime,E_ime,k_over_E_ime,k_over_E_ime_exact,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,subtype,operator,operator_version,source_role,source_rank,source_rank_sha256,official_source_freeze_manifest_sha256,official_main_csv_sha256,stage_i_freeze_manifest_sha256,preflight_manifest_sha256,position_selector,position_ranking_authority_sha256,encoder_sha256,detector_sha256,guard_sha256,offset_projector_sha256,selected_position_ids,applied_position_ids,original_position_intervals,applied_original_position_intervals,selected_positions_json,operator_or_route_provenance,applied_replacement_sha256_utf8_json,semantic_risk_json,uppercase_and_mixed_case_diagnostics_json,canonical_is_nfc,dataset_version,generation_policy_version,gold_label_basis,qa_status,output_is_nfc,grapheme_edit_distance,modified_original_graphemes,codepoint_edit_distance,utf8_byte_edit_distance,original_code_points,output_code_points,original_utf8_bytes,output_utf8_bytes,original_graphemes,output_graphemes,net_utf8_byte_delta,net_codepoint_delta,net_grapheme_delta
```

| Package-local artifact                                    | Verified SHA-256                                                 |
| --------------------------------------------------------- | ---------------------------------------------------------------- |
| PART2_KEY_IME_K123_COLLISION_AND_UNICODE_DIAGNOSTICS.json | a9dbd76afaa8cc339bc196a57e7346c3cb35b2a0bd63e75493f113f45d73ee6c |
| PART2_KEY_IME_K123_NEXT_INFERENCE_HANDOFF.md              | 5a112ddc6d1ffec3da8f5b0cdcc492e3b5502f59eccdcd4cf3d3817a4d4bbefd |
| PART2_KEY_IME_K123_OFFICIAL_DATASET_FREEZE_QA.json        | 578b02b34261bb5821589464b47b26185abc0e119e60c97ed8165ed6f5f587e4 |
| PART2_KEY_IME_K123_OFFICIAL_DATASET_FREEZE_REPORT.md      | 95a7333a6a7145589e67ab8b003c6f6e9469a10a7de43ad91119f8b6caf86cd1 |
| PART2_KEY_IME_K123_OFFICIAL_DATASET_SCHEMA.md             | 7189ecc92ebe865492829ead3e35148c8e3e9e9a0f6f41cd028f6fa285f6689c |

### MERGE_ANY_SPACE_v1

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_MERGE_ANY_SPACE_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1
```

| Item                               | Exact value                                                         |
| ---------------------------------- | ------------------------------------------------------------------- |
| CSV filename                       | PART2_MERGE_ANY_SPACE_SEVERITY_DATASET.csv                          |
| Freeze manifest filename           | PART2_MERGE_ANY_SPACE_OFFICIAL_DATASET_FREEZE_MANIFEST.json         |
| Expected and observed CSV records  | 1800                                                                |
| Ordered CSV column count           | 49                                                                  |
| CSV SHA-256, audit match PASS      | 8309a1f0964dfa3e4495e50a870eb12146aa3a3501f2c231eac222c554ece21d    |
| Manifest SHA-256, audit match PASS | f2f7ef8a523742e29be4df8112a4e2501d303a518c32264d5d90bcff75474a09    |
| Official manifest status           | PART2_MERGE_ANY_SPACE_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY       |
| Manifest dataset_version           | part2-merge-any-space-official-technical-dataset-freeze-20261114-v1 |
| Manifest schema_version            | part2-merge-any-space-dataset-freeze-manifest-20261114-v1           |
| Row dataset_version                | part2-merge-any-space-severity-generation-20261114-v1               |
| Row generation_policy_version      | part2-merge-any-space-severity-generation-20261114-v1               |
| Row gold_label_basis               | VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED                          |
| Row canonical_is_nfc               | false, true                                                         |
| Row output_is_nfc                  | false, true                                                         |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile,scenario_id,guard_version,original_gold_label,severity,k,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,source_rank,source_role,source_rank_sha256,official_source_freeze_manifest_sha256,official_main_csv_sha256,stage_i_freeze_manifest_sha256,preflight_manifest_sha256,acceptance_manifest_sha256,selector_evidence_sha256,selector_version,selected_position_ids,applied_position_ids,original_position_intervals,applied_original_position_intervals,selected_positions_json,operator_or_route_provenance,deleted_original_codepoints_json,applied_replacement_sha256_utf8_json,position_authority,operator,applied_generalized_count,historical_frozen_status,selected_frozen_geometric_overlap,applied_frozen_geometric_overlap,E,k_over_E,k_over_E_exact,deleted_utf8_bytes,deleted_code_points,net_removed_graphemes,canonical_is_nfc,output_is_nfc,reconstruction_method,dataset_version,generation_policy_version,gold_label_basis
```

| Package-local artifact                                  | Verified SHA-256                                                 |
| ------------------------------------------------------- | ---------------------------------------------------------------- |
| PART2_MERGE_ANY_SPACE_NEXT_INFERENCE_HANDOFF.md         | e3c8b673a8f2f2f2db9ff0facaed403e4f2063c7308da2767546ba4e1882a7c6 |
| PART2_MERGE_ANY_SPACE_OFFICIAL_DATASET_FREEZE_QA.json   | 6dbaa5b770310c90338e3d3734a88d7f06c03edb6f96208a9e9db3df8f0ac5a7 |
| PART2_MERGE_ANY_SPACE_OFFICIAL_DATASET_FREEZE_REPORT.md | ae216fce1f8d8ae2685a55e88e65be2683562e63249dd5340cdef35e6c753464 |
| PART2_MERGE_ANY_SPACE_OFFICIAL_DATASET_SCHEMA.md        | e6e977ad27d00a04638e9a67d8b8f8c193a6e7494870a73e6c6a5359d6e589b1 |

### MISSING_DIACRITICS_K123_v1

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_MISSING_DIACRITICS_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1
```

| Item                               | Exact value                                                                 |
| ---------------------------------- | --------------------------------------------------------------------------- |
| CSV filename                       | PART2_MD_K123_SEVERITY_DATASET.csv                                          |
| Freeze manifest filename           | PART2_MD_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json                         |
| Expected and observed CSV records  | 1800                                                                        |
| Ordered CSV column count           | 51                                                                          |
| CSV SHA-256, audit match PASS      | 5bb718cd948511b22f22f0d18a522ac52be6b588e7945c009522c423e7417d51            |
| Manifest SHA-256, audit match PASS | b0f30ba2d39533278d75462fc8cbf81f20f4f770a02b2c08773d881b38a234f3            |
| Official manifest status           | PART2_MD_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY                       |
| Manifest publication_version       | part2-missing-diacritics-k123-official-technical-dataset-freeze-20261114-v1 |
| Manifest schema_version            | part2-md-k123-official-dataset-freeze-manifest-v1                           |
| Row dataset_version                | part2-missing-diacritics-k123-severity-generation-20261114-v1               |
| Row generation_policy_version      | part2-missing-diacritics-k123-severity-policy-v1                            |
| Row gold_label_basis               | VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED                                  |
| Row qa_status                      | TECHNICAL_PASS                                                              |
| Row canonical_is_nfc               | false, true                                                                 |
| Row output_is_nfc                  | false, true                                                                 |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile,operator,operator_version,original_gold_label,severity,k,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,source_rank,source_role,source_rank_sha256,official_source_freeze_manifest_sha256,official_main_csv_sha256,stage_i_freeze_manifest_sha256,preflight_manifest_sha256,position_selector,position_ranking_authority_sha256,selected_position_ids,applied_position_ids,original_position_intervals,applied_original_position_intervals,selected_positions_json,operator_or_route_provenance,applied_replacement_sha256_utf8_json,semantic_risk_flags_json,E,k_over_E,k_over_E_exact,original_code_points,output_code_points,original_utf8_bytes,output_utf8_bytes,original_graphemes,output_graphemes,modified_accented_graphemes,modified_codepoint_edit_distance,modified_utf8_byte_edit_distance,net_codepoint_delta,net_utf8_byte_delta,net_grapheme_delta,canonical_is_nfc,output_is_nfc,dataset_version,generation_policy_version,gold_label_basis,qa_status
```

| Package-local artifact                               | Verified SHA-256                                                 |
| ---------------------------------------------------- | ---------------------------------------------------------------- |
| PART2_MD_K123_COLLISION_AND_UNICODE_DIAGNOSTICS.json | ad22982e46b55c55708dadf0ce175c97323fd458333225b8ab520a46441d8cee |
| PART2_MD_K123_NEXT_INFERENCE_HANDOFF.md              | 8b6f8088c1ad62da82a25be13b1d22681c651453a71a958fd4235d34988d7579 |
| PART2_MD_K123_OFFICIAL_DATASET_FREEZE_QA.json        | 3cb90aefebe92fc51e15b69e4ac1dc9fb5c7119b65c6799f9c37ceb1abf6b13e |
| PART2_MD_K123_OFFICIAL_DATASET_FREEZE_REPORT.md      | f4fab9b5d073ea9546a96add9f2d1bbc2d761f88a59a48fb9e815440fd6aed98 |
| PART2_MD_K123_OFFICIAL_DATASET_SCHEMA.md             | b78ba3f73eb489c178663125c73bae2f0cca5eaf8940c6f7cd7c93955ead84b4 |

### OBF_FF_GF_LEET / OBF_FF_GF_MASK / OBF_FF_GF_SEP

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_OBF_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1
```

| Item                               | Exact value                                                      |
| ---------------------------------- | ---------------------------------------------------------------- |
| CSV filename                       | PART2_OBF_SEVERITY_DATASET.csv                                   |
| Freeze manifest filename           | PART2_OBF_OFFICIAL_DATASET_FREEZE_MANIFEST.json                  |
| Expected and observed CSV records  | 5400                                                             |
| Ordered CSV column count           | 37                                                               |
| CSV SHA-256, audit match PASS      | 6258f01079476df4e32ff85f5185aa2a5bfc3796286d98126d0d396347259004 |
| Manifest SHA-256, audit match PASS | 2b79459372c07228f4567c9be8edab12032cf7bcddc10079ee97b3639074a1a2 |
| Official manifest status           | PART2_OBF_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY                |
| Manifest dataset_version           | part2-obf-official-technical-dataset-freeze-20261114-v1          |
| Row generation_policy_version      | part2-obf-severity-generation-20261114-v1                        |
| Row gold_label_basis               | VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED                       |
| Row qa_status                      | TECHNICAL_PASS                                                   |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile,subtype,original_gold_label,severity,k,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,source_rank,source_role,source_rank_sha256,official_source_freeze_manifest_sha256,stage_i_freeze_manifest_sha256,selector_version,selected_position_ids,applied_position_ids,selected_alternative_ids,applied_alternative_ids,original_position_intervals,applied_original_position_intervals,frozen_generalized_composition,applied_frozen_count,applied_generalized_count,E,k_over_E,operator_or_route_provenance,grapheme_change_count,codepoint_change_count,unicode_drift_flag,unicode_witness_evidence_json,generation_policy_version,qa_status,gold_label_basis
```

| Package-local artifact                      | Verified SHA-256                                                 |
| ------------------------------------------- | ---------------------------------------------------------------- |
| PART2_OBF_NEXT_INFERENCE_HANDOFF.md         | 250935ef0ac360d0b76d373fa93deedc37206e0ec4282d5d2c45b85c536e1030 |
| PART2_OBF_OFFICIAL_DATASET_FREEZE_QA.json   | acbee30d861a5c1c396510acbdbc9f12e02bbbe089492f72af654d0b963ebc55 |
| PART2_OBF_OFFICIAL_DATASET_FREEZE_REPORT.md | 7d50390098d90a68dab0374bacbc32c086414ee2b2a6430ddee1b7eb1d299aa8 |
| PART2_OBF_OFFICIAL_DATASET_SCHEMA.md        | bf481abd905677a4b9759febd9956cb715ad5cae98b753460d9d1bc7769f6231 |

### SPACING_SPLIT_K123_v1

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_SPACING_SPLIT_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1
```

| Item                               | Exact value                                                            |
| ---------------------------------- | ---------------------------------------------------------------------- |
| CSV filename                       | PART2_SPLIT_K123_SEVERITY_DATASET.csv                                  |
| Freeze manifest filename           | PART2_SPLIT_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json                 |
| Expected and observed CSV records  | 1800                                                                   |
| Ordered CSV column count           | 42                                                                     |
| CSV SHA-256, audit match PASS      | 20bcd0dd962c54f2f45f9edf1cc9803259f6f41b33699234126a0c667dc714ff       |
| Manifest SHA-256, audit match PASS | 91709cee0647199e01e690055aa66bbd0417b73bb09d5e67676c886a77c09484       |
| Official manifest status           | PART2_SPLIT_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY               |
| Manifest publication_version       | part2-spacing-split-k123-official-technical-dataset-freeze-20261114-v1 |
| Manifest schema_version            | part2-split-k123-official-dataset-freeze-manifest-v1                   |
| Row dataset_version                | part2-spacing-split-k123-severity-generation-20261114-v1               |
| Row generation_policy_version      | part2-spacing-split-k123-severity-policy-v1                            |
| Row gold_label_basis               | VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED                             |
| Row qa_status                      | TECHNICAL_PASS                                                         |
| Row canonical_is_nfc               | false, true                                                            |
| Row output_is_nfc                  | false, true                                                            |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile,operator_version,original_gold_label,severity,k,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,source_rank,source_role,source_rank_sha256,official_source_freeze_manifest_sha256,official_main_csv_sha256,stage_i_freeze_manifest_sha256,selector_evidence_sha256,selector_version,selector_adapter_version,selected_position_ids,applied_position_ids,original_position_intervals,applied_original_position_intervals,selected_positions_json,operator_or_route_provenance,applied_variant_ids_json,applied_insertion_offsets_json,applied_replacement_sha256_utf8_json,E,k_over_E,k_over_E_exact,inserted_utf8_bytes,inserted_code_points,net_grapheme_delta,canonical_is_nfc,output_is_nfc,dataset_version,generation_policy_version,qa_status,gold_label_basis
```

| Package-local artifact                                  | Verified SHA-256                                                 |
| ------------------------------------------------------- | ---------------------------------------------------------------- |
| PART2_SPLIT_K123_COLLISION_AND_UNICODE_DIAGNOSTICS.json | fad974c7e1092c21fb1f14865bcbdd90029fc6672f1fbd9125d3ce114d949c40 |
| PART2_SPLIT_K123_NEXT_INFERENCE_HANDOFF.md              | 307379fe8dc9c9a4679d7c0cf526559462ee4e16ad2c1ac87fe134edeacfafdb |
| PART2_SPLIT_K123_OFFICIAL_DATASET_FREEZE_QA.json        | 7ff2004b5692535c2ec4c69494ee393ccee35aac237b753204e38ba1d64532e4 |
| PART2_SPLIT_K123_OFFICIAL_DATASET_FREEZE_REPORT.md      | b0eb39a10db93ccce518958856799e1da5b6dadc2eb46a26c1d77bb429c2491c |
| PART2_SPLIT_K123_OFFICIAL_DATASET_SCHEMA.md             | 22caa542c117eca807020a0a0f2601a6d5242a6eac070dd050c34481a59355d6 |

### TEENCODE_K123_v1

```text
C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT\PART2_TC_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1
```

| Item                               | Exact value                                                      |
| ---------------------------------- | ---------------------------------------------------------------- |
| CSV filename                       | PART2_TC_K123_SEVERITY_DATASET.csv                               |
| Freeze manifest filename           | PART2_TC_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json              |
| Expected and observed CSV records  | 1800                                                             |
| Ordered CSV column count           | 49                                                               |
| CSV SHA-256, audit match PASS      | ce9512357980c81ae6e46186ad6da689e38058cca2ad620f1c6c5155b35d592c |
| Manifest SHA-256, audit match PASS | d4c30f2d1356d13efeca867b700b719e36c675386a4483d94e8804d1090ae8ca |
| Official manifest status           | PART2_TC_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY            |
| Manifest publication_version       | 20261115_V1                                                      |
| Manifest schema_version            | part2-teencode-k123-official-technical-dataset-freeze-v1         |
| Row dataset_version                | 20261115_V1                                                      |
| Row generation_policy_version      | part2-teencode-k123-generation-v1                                |
| Row gold_label_basis               | ORIGINAL_VIHSD_GOLD_UNDER_LABEL_PRESERVATION_ASSUMPTION          |
| Row qa_status                      | TECHNICAL_ONLY                                                   |
| Row canonical_is_nfc               | false, true                                                      |
| Row output_is_nfc                  | false, true                                                      |

The exact ordered CSV header follows.

```csv
record_id,source_profile_id,source_id,profile,track_id,original_gold_label,severity,k,E,k_over_E,k_over_E_exact,clean_text,perturbed_text,canonical_sha256_utf8,output_sha256_utf8,raw_text_sha256_utf8,source_role,source_rank,source_rank_sha256,official_source_freeze_manifest_sha256,official_main_csv_sha256,frozen_position_bindings_csv_sha256,stage_i_freeze_manifest_sha256,stage_h_profile_sha256,preflight_manifest_sha256,mapping_authority_sha256,operator,operator_version,position_selector,position_ranking_authority_sha256,selected_position_ids,applied_position_ids,original_position_intervals,applied_original_position_intervals,applied_protected_footprints_json,selected_positions_json,applied_replacement_sha256_utf8_json,applied_emitting_mapping_ids_json,semantic_risk_flags_json,canonical_is_nfc,output_is_nfc,original_code_points,output_code_points,original_utf8_bytes,output_utf8_bytes,dataset_version,generation_policy_version,gold_label_basis,qa_status
```

| Package-local artifact                      | Verified SHA-256                                                 |
| ------------------------------------------- | ---------------------------------------------------------------- |
| PART2_TC_K123_COLLISION_LEDGER.csv          | 860f0c5ce445cffbcced479b7c11955ab0e161918c415839aa80b2c990db0166 |
| PART2_TC_K123_INDEPENDENT_VERIFICATION.json | 9e89594e9d6bbd69c47bb1414abf49f33ee29fc04ec4c813cd804c31e8369411 |
| PART2_TC_K123_NEXT_INFERENCE_HANDOFF.md     | b965bbd550c364d3d31f3ddd3ea95d696cf5cc354a2cc8de898ef223b283183c |
| PART2_TC_K123_OFFICIAL_FREEZE_QA.md         | 1887f4143b4b56be4da6b8051f3ea49bf2eda9ce40e319f09e1b4bc143624158 |
