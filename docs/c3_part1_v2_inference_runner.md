# C3 Part1-v2 inference runner

## Local handoff · 2026-11-15

The runner and synthetic QA passed on branch `Giang` at HEAD `503f7870f455536d830cafb18e93987e19521bac`. Real-model smoke and official inference remain blocked by C1 input and Owner authority. No model weights were loaded for inference.

| Gate | Observed result |
|---|---|
| Frozen benchmark access and transfer | PASS locally. The eight-file package is outside Git and must be transferred intact for another host. The reader resolves the exact filenames from the supplied directory and authenticates their bytes, independent of the original absolute manifest paths. |
| C1 checkpoint files | PASS for local snapshot byte identity and three-label classifier configuration. All 17 component hashes matched (7 PhoBERT, 5 ViSoBERT, 5 XLM-R). The manifest is `65aa8b46bdcfa103c631e9ba2c7d6916325479c50941d7e02d68f03dfbc97cd9`. The snapshot documents raw-trained best-hyperparameter classifiers used for C2 and recovered C1 inference. Historical Optuna execution hashes are unavailable. |
| Preprocessing and segmentation authority | PENDING. At local `origin/Tin` `69f6905c8c757851f03354b2959294ce29939d13`, the raw C1 notebook explicitly bypasses external word segmentation and normalization. The fresh-run notebook points to `ViHSD_Canonical_Test_FreshRun`, passes text directly with dynamic padding and max length 128, and requests `use_fast=False`, including for ViSoBERT and XLM-R. The W4 notebook uses a default tokenizer flag. This evidence does not bind the exact executed notebook/config and effective tokenizer to each exported checkpoint. Tín should identify the exact run and effective tokenizer for each approved component set, explicitly confirming PhoBERT’s segmentation path. |
| Owner approval | PENDING. The local snapshot records `PENDING_GIANG_CONFIRMATION`. Giang’s corrected benchmark checksum applies to the benchmark. A separate acceptance is needed for the C1 snapshot, preprocessing contract and intended execution mode. |
| Real smoke and official metrics | Real smoke preflight exited 2 with missing C1 approval and no output directory. Official inference was not run. |

[Official freeze manifest](<C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/PART1_V2_BENCHMARK_FREEZE_20261113_V1/PART1_V2_BENCHMARK_FREEZE_MANIFEST.json>) · [Scoring protocol](<C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/PART1_V2_BENCHMARK_FREEZE_20261113_V1/PART1_V2_AUTOMATED_EVALUATION_PROTOCOL.md>) · [Local C1 snapshot manifest](<D:/HK1_IUH_22646851_Final/KLTN/C3_models/FROZEN_CHECKPOINT_MANIFEST.json>) · [Historical C1 readiness audit](audits/C3_INFERENCE_EVALUATION_READINESS_REPORT.md)

## Freeze verification

The supplied manifest digest had `…c4c5caed9e…`. PowerShell `Get-FileHash`, an independent Python read and the earlier Part2 feasibility receipt confirmed `b7b950f275092c4c5ca5ed9ed47f4e50d6501e89f5336bbaf35653ec138269d0`. Giang explicitly approved that corrected pin on 2026-11-15. No frozen bytes changed. All seven companion SHA-256 values match the manifest, including these CSVs. [Prior feasibility receipt](<C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/PART1_V2_BENCHMARK_FREEZE_20261113_V1/../PART2_K123_FEASIBILITY_20261113_V1/PART2_K123_FEASIBILITY_REPORT.md>)

| CSV | Records | Fields | SHA-256 |
|---|---:|---:|---|
| CLEAN | 3,600 | 43 | `2e3d92575a7e4812aca5d7f4e1c268ff64782713608530b58980d6e589bb392b` |
| PERTURBED | 8,704 | 57 | `d0cc446aad10e34530903c350a576084b9f70a6259222deb3500591ddbe567f3` |
| COHORT | 3,600 | 45 | `53e443503c6b2f14a4e6c49af5380fe1dc5141fb393249dcb2a1f74e2b031b8e` |
| RESERVE_REPLACEMENT_LEDGER | 47 | 21 | `f1b9d11c65abd93c44a9066f8ab0f4cb01e94e0dbe2f6d22c61e66a79b5914e0` |

Every track has 450 clean pairs, 150 per gold label. Perturbed counts in frozen track order are 1,816 teencode, 803 abbreviation, 450 missing diacritics, 809 keyboard, 450 EL51, 3,026 OBF, 900 Spacing SPLIT and 450 Spacing MERGE. The cohort has 44 activated reserves and the ledger has three scanned technical-NO reserves. The run manifest records stratum-level counts and variant multiplicities. Validation preserved 11 CLEAN and 26 PERTURBED exact-text groups spanning different original sources.

## Implementation

- `src/data/c3_part1_v2_frozen.py` authenticates all eight release files, validates frozen CSV headers and schema versions, and joins CLEAN, PERTURBED and COHORT by `benchmark_source_track_id`. Clean input is `model_input_text`. Perturbed input is `perturbed_sentence`. The reader checks declared source identities, original labels, positions, per-branch text hashes, exact selected spans, distinct frozen alternatives and rational weights. CSV parsing preserves embedded line endings and exact Unicode. The pair ID is the clean record ID. The frozen `variant_id` is the perturbed record ID.
- `src/evaluation/c3_part1_v2_metrics.py` checks complete one-prediction-per-model/record coverage and exact prediction lineage. It reuses `confusion_metrics` for fixed-label confusion matrices and scores the matched clean and weighted perturbed observations separately. It reports signed Clean minus Perturbed Robustness Drop, its negated delta, source-balanced flip rate and the conditional clean-correct transition with its source denominator. A zero denominator is serialized as null. No across-track aggregate is produced. Results are conditional on the frozen benchmark’s inherited-label assumption.
- `src/models/c3_part1_v2_authority.py` verifies the independently pinned Giang approval, C1 component manifest and accepted per-model preprocessing evidence. It checks the effective tokenizer class and fast/slow setting before passing text through the local classifier. This version supports the explicitly approved direct-text contract only. If the exact historical pipeline requires an external segmenter, establish its pinned implementation and resources before extending the runner.
- `src/models/c3_frozen_inference.py` adds an optional `use_fast` selector for the v2 authority. Existing caller defaults are preserved. The loader still verifies local files and the classification head, and uses local-only model and tokenizer loading with no pretrained fallback.
- `scripts/c3_part1_v2_inference.py` supplies validate-only, synthetic, real-smoke and full modes with a new output directory per invocation. Predictions preserve exact input text, original Final Canonical, source identity, track, variant identity, gold label and rational weight. The run manifest records hashes, commands, versions, model authority, Git HEAD and the benchmark strata. Prediction artifacts are UTF-8 JSON Lines to preserve literal strings and avoid modifying the frozen CSV representation.
- `tests/test_c3_part1_v2_inference.py` covers synthetic goldens, shuffle invariance, negative robustness drop, fixed three-class behavior, exact textual identity and collision retention, SHA tampering, missing or duplicate rows, cross-source pairing, label and weight errors, wrong versions, incomplete predictions, and C1 input/Owner gates.

The inference path has no detector, P1 reselection, sampling, builder call, C2 preprocessing or training step.

## Commands

Run from the existing repository root. Validate-only and synthetic require Python 3.10+ and Git. Tests also require pytest. Real modes require a verified local model environment with PyTorch, Transformers, Tokenizers and the dependencies needed for each accepted tokenizer. Depending on the approved tokenizer and Transformers version, this can include SentencePiece and Protobuf. The local technical QA used Python 3.12.4 and pytest 8.3.2. The locally installed torch 2.9.0, transformers 4.51.3 and tokenizers 0.21.1 are environment inventory only.

```powershell
$benchmark = 'C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/PART1_V2_BENCHMARK_FREEZE_20261113_V1'
$runRoot = Join-Path $env:TEMP 'vihsd-part1-v2-20261115'

python -B scripts/c3_part1_v2_inference.py --mode validate-only --benchmark-dir $benchmark --output-dir "$runRoot/validate"
python -B scripts/c3_part1_v2_inference.py --mode synthetic --benchmark-dir $benchmark --output-dir "$runRoot/synthetic"
python -B -m pytest -p no:cacheprovider -q tests/test_c3_part1_v2_inference.py tests/test_c3_frozen_inference.py tests/test_c3_source_balanced_metrics.py tests/test_c3_smoke_readiness.py tests/test_c3_part1_builder.py
```

Use fresh output paths if rerunning. A smoke preview takes the first effective frozen MAIN slot in each track and label and includes every variant for those 24 pairs. For this release it is 24 clean plus 56 perturbed inputs per model. That fixed preview tests runtime coverage and emits no benchmark metrics. Full uses all frozen rows and all three models.

Once Tín supplies the exact C1 evidence and Giang approves the requested mode, set `$approvedC1` to the received JSON and `$approvedSha` to its independently received SHA-256. The `--checkpoint-root` option only relocates the exact component files. For CUDA use an explicit device such as `cuda:0` and set `CUBLAS_WORKSPACE_CONFIG=:4096:8` before launch. The documented CPU invocation has no device fallback.

```powershell
$modelRoot = 'D:/HK1_IUH_22646851_Final/KLTN/C3_models'
python -B scripts/c3_part1_v2_inference.py --mode real-smoke --benchmark-dir $benchmark --output-dir "$runRoot/real-smoke" --c1-authority $approvedC1 --c1-authority-sha256 $approvedSha --checkpoint-root $modelRoot --device cpu --batch-size 8

# Only with explicit full-run authority
python -B scripts/c3_part1_v2_inference.py --mode full --benchmark-dir $benchmark --output-dir "$runRoot/full" --c1-authority $approvedC1 --c1-authority-sha256 $approvedSha --checkpoint-root $modelRoot --device cpu --batch-size 8
```

### Owner authority format

Use `schema_version` = `c3-part1-v2-c1-authority-v1`, `benchmark_version` = `part1-v2-automated-benchmark-20261113-v1`, `benchmark_manifest_sha256` = the corrected release pin, `owner` = `Giang` and `decision` = `APPROVED`. `approved_modes` contains only modes actually authorized. `checkpoint_manifest` is a `{path, sha256}` reference. `runtime_packages` maps `torch`, `transformers` and `tokenizers` to the accepted exact inference versions. `models` has exact keys `PhoBERT`, `ViSoBERT` and `XLM-R`.

Each model object contains:

- `component_sha256` mapping the snapshot’s exact relative file paths to SHA-256 values.
- `train_time_input_evidence` as `{path, sha256}`, with evidence linking the exact snapshot to its run and input pipeline. Relative paths resolve from the approval JSON.
- `input_contract` = `EXACT_TEXT_NO_EXTERNAL_PREPROCESSING`, `external_segmentation` = `NONE`, `max_length` = 128, `truncation` = true, and `padding` = `DYNAMIC_BATCH` when supported by the actual evidence.
- `use_fast` as the approved boolean and `tokenizer_class` as the exact effective class.

The SHA-256 passed on the command line identifies the approval Giang actually issued. Calculating a digest for a locally drafted JSON establishes byte identity alone. The historical C1 manifest remains unchanged.

## QA receipts

- **PASS** · Validate-only verified all eight freeze files, 24 strata and all 12,304 input records. [Validation manifest](<C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/.work/c3_part1_v2_inference_20261115/validate_only_delivery/run_manifest.json>)
- **PASS** · Synthetic CLI produced 36,912 mock predictions and 24 model–track comparisons. Independent rational-weight readback reproduced all 48 matrices and both sets of Macro-F1, and the repeated prediction and metric files matched byte for byte. [Synthetic manifest](<C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/.work/c3_part1_v2_inference_20261115/synthetic_delivery/run_manifest.json>) · [Independent QA log](<C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/.work/c3_part1_v2_inference_20261115/independent_synthetic_audit.log>)
- **PASS** · 171 focused tests. The golden fixture verified Clean Macro-F1 5/9, Perturbed Macro-F1 37/45, signed Robustness Drop −4/15 and flip rate 1/6. [Pytest log](<C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/.work/c3_part1_v2_inference_20261115/targeted_tests_delivery.log>)
- **BLOCKED as intended** · Real smoke without approval exited 2 and left the requested output path absent. C1 component checking was read-only. The working branch, index and pre-existing diff were preserved.
- **PASS for changed paths** · Repository-wide `git diff --check` still flags whitespace in the pre-existing `scripts/05_run_eligibility.py` diff. The seven paths in this handoff passed the scoped whitespace checks.

## Suggested review-only staging

```powershell
git add -- scripts/c3_part1_v2_inference.py src/data/c3_part1_v2_frozen.py src/evaluation/c3_part1_v2_metrics.py src/models/c3_part1_v2_authority.py src/models/c3_frozen_inference.py tests/test_c3_part1_v2_inference.py docs/c3_part1_v2_inference_runner.md
git diff --cached --check
git diff --cached --stat
git commit -m "feat(c3): add frozen Part1-v2 inference runner"
```

Only apply after reviewing the staged path list. No staging, commit or push was performed.
