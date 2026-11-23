# C3 Part2 severity inference runner

Engineering owner Giang. Future official executor Tín.

Task 4A implements and tests the runner. Task 4B.2 adds the opt-in [C1 V2 slow tokenizer compatibility adapter](c3_c1_v2_compatibility_adapter.md). Official C1 V2 checkpoint/tokenizer/preprocessing authority and real execution approvals remain pending. The repository contains schema definitions and automated test fixtures. Giang supplies the eventual real authority documents and their independent checksums.

## Public interfaces

```text
python -B scripts/c3_part2_severity_inference.py
  --mode {validate-only,synthetic,real-smoke,full}
  --benchmark-root PATH
  [--evidence-root PATH]
  --output-dir PATH
  [--durable-root PATH]
  [--resume]
  [--c1-authority PATH]
  [--c1-authority-sha256 HEX]
  [--owner-approval PATH]
  [--owner-approval-sha256 HEX]
  [--checkpoint-root PATH]
  [--device cpu|cuda:N]
  [--batch-size INTEGER]
```

`run(args, argv=None)` returns the final run-manifest dictionary. `main(argv=None)` returns 0 on success or 2 on a blocked run. Argparse reports invalid CLI syntax. The default device is CPU and default batch size is 8. Real modes require all four authority/approval arguments and a declared durable root. A checkpoint-root override relocates an unchanged snapshot.

`load_authority(path, sha256, approval_path, approval_sha256, *, mode, benchmark, execution, git_head, code_sha256, runner_version, checkpoint_root=None)` returns an `Authority`. `reverify_authority(authority)` rechecks evidence, checkpoint components and runtime. Both functions raise `InferenceError` on failed contracts. The existing checkpoint verifier and tokenizer verifier are reused. Part1 authority protections retain their existing behavior.

## Inputs and directory layout

`--benchmark-root` contains the eight exact official technical-freeze folder basenames listed in `docs/c3_part2_schema_mapping.md`. `--evidence-root` defaults to the same directory. It can point to a separate copy of the upstream OUTPUT tree, preserving source-freeze subfolder names. The reader checks 50 official package-local files and 19 source-manifest/MAIN/TC/ABB binding evidence files in this release.

```text
BENCHMARK_ROOT/
  PART2_TC_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1/
  PART2_ABB_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1/
  PART2_MISSING_DIACRITICS_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1/
  PART2_KEYBOARD_IME_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1/
  PART2_EL_PLUS3_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1/
  PART2_OBF_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1/
  PART2_SPACING_SPLIT_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1/
  PART2_MERGE_ANY_SPACE_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1/
EVIDENCE_ROOT/
  PART2_TC_K123_OFFICIAL_SOURCE_FREEZE_20261115_V1/
  PART2_ABB_K123_OFFICIAL_SOURCE_FREEZE_20261115_V1/
  PART2_MISSING_DIACRITICS_K123_OFFICIAL_SOURCE_FREEZE_20261114_V1/
  PART2_KEYBOARD_IME_K123_OFFICIAL_SOURCE_FREEZE_20261114_V1/
  PART2_EL_PLUS3_OFFICIAL_SOURCE_FREEZE_20261114_V1/
  PART2_OBF_OFFICIAL_SOURCE_FREEZE_20261114_V1/
  PART2_SPACING_SPLIT_K123_OFFICIAL_SOURCE_FREEZE_20261114_V1/
  PART2_MERGE_ANY_SPACE_OFFICIAL_SOURCE_FREEZE_20261114_V1/
CHECKPOINT_ROOT/
  PhoBERT/best_model/
  ViSoBERT/best_model/
  XLM_R/best_model/
AUTHORITY_DIRECTORY/
  owner-supplied C1 V2 authority
  owner-supplied mode-specific approval
  pinned Part1 C1 V2 authority and training-input evidence
  pinned checkpoint manifest
```

Output must be outside the benchmark root, evidence root, checkpoint root and Git internals. Frozen inputs are read without edits. Record and quartet identities remain those supplied by the Task 2 reader. TC/ABB k0 inputs use `clean_text`; other inputs follow the frozen field mapping. There is no runner normalization or segmentation step.

## Modes and expected counts

| Mode | Population | Predictions | Completed shards | Metrics artifact | Official metrics |
|---|---|---:|---:|---|---|
| validate-only | 8 packages, 18,000 records, 4,500 quartets | 0 | 0 | None | false |
| synthetic | Full frozen benchmark, three `SYNTHETIC_` model IDs | 54,000 mock | 30 × 1,800 | `synthetic_metrics.json` | false |
| real-smoke | One full quartet per condition × gold label | 360 real | 30 × 12 | None | false |
| full | Full frozen benchmark, three approved C1 V2 models | 54,000 real | 30 × 1,800 | `metrics.json` | true after complete QA |

Each official condition has 450 source quartets, 150 per original label. Full/synthetic scoring produces 30 model × condition groups, 120 Macro-F1 observations and 90 signed comparisons. OBF SEP/LEET/MASK stay separate. K123 describes applied counts and retains exact source-specific k/E.

Smoke selection chooses the lowest frozen MAIN rank within each condition/label, breaking ties by source ID then source-profile ID. All four levels are retained. The 120 exact record IDs, input hashes, source/quartet IDs, gold labels and k values are persisted in `smoke/selection_manifest.json` before classification. This selection is an execution check.

## Authority schemas

These are JSON schema descriptions, without approved C1 values. Every SHA-256 is lowercase hexadecimal with 64 characters. A reference is an object with required string properties `path` and `sha256`. Relative paths resolve against the containing authority document. All referenced evidence must exist and match its pin. The checkpoint manifest accepts the legacy `SNAPSHOT_COMPLETE` inventory or the explicit `c1-v2-slow-snapshot-v1` derived inventory. The latter reconciles all three final per-model packages and original evidence, verifies slow tokenizer resources/algorithm, pins SentencePiece/protobuf/safetensors versions, and supplies the shared contract used by authority, loader and resume checks. See the compatibility adapter document for the exact bundle and gates.

For a Windows-to-Colab handoff, Giang should approve a bundle using portable relative evidence paths. Keep the bundle layout when relocating it. `--checkpoint-root` relocates the checkpoint components independently of the manifest's historical `frozen_root`. Absolute Windows evidence paths embedded in an approved document require their original location; the runner does not rewrite that document during relocation.

The C1 authority has the following required properties.

| Property | Required schema or validation |
|---|---|
| `schema_version` | Constant `c3-part2-c1-authority-v1` |
| `owner`, `decision` | Constants `Giang`, `APPROVED` |
| `baseline_generation` | Constant `C1_V2` |
| `baseline_id` | Nonempty identity supplied by Giang for the completed C1 V2 baseline |
| `label_mapping` | Exact integer mapping CLEAN=0, OFFENSIVE=1, HATE=2 |
| `benchmark_packages` | Exactly the eight registry package IDs, each mapped to `csv_sha256` and `manifest_sha256` |
| `checkpoint_manifest` | Pinned reference to the approved frozen checkpoint manifest |
| `part1_c1_authority` | Pinned reference to the actual approved C1 V2 authority used for C3 Part1 |
| `runtime_packages` | Exactly `torch`, `transformers`, `tokenizers`, each with the approved installed-version string |
| `models` | Exactly `PhoBERT`, `ViSoBERT`, `XLM-R`, each with the model schema below |

The model schema is defined by the following JSON Schema fragment.

```json
{
  "type": "object",
  "required": ["input_contract", "external_segmentation", "max_length", "truncation", "padding", "use_fast", "tokenizer_class", "component_sha256", "train_time_input_evidence"],
  "properties": {
    "input_contract": {"const": "EXACT_TEXT_NO_EXTERNAL_PREPROCESSING"},
    "external_segmentation": {"const": "NONE"},
    "max_length": {"type": "integer", "const": 128},
    "truncation": {"const": true},
    "padding": {"const": "DYNAMIC_BATCH"},
    "use_fast": {"type": "boolean"},
    "tokenizer_class": {"type": "string", "minLength": 1},
    "component_sha256": {
      "type": "object", "minProperties": 1,
      "additionalProperties": {"type": "string", "pattern": "^[0-9a-f]{64}$"}
    },
    "train_time_input_evidence": {
      "type": "object", "required": ["path", "sha256"],
      "properties": {
        "path": {"type": "string", "minLength": 1},
        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}
      }
    }
  }
}
```

The raw-input/128-token requirements describe capabilities of the existing `FrozenClassifier` adapter. They assert no final C1 V2 preprocessing decision. Giang/Tín must establish the actual training-compatible contract first. If the approved C1 V2 contract requires other behavior, this adapter refuses execution and needs a reviewed engineering amendment.

The pinned Part1 document must expose the same approved `baseline_generation`, `baseline_id`, `checkpoint_manifest`, `label_mapping`, `runtime_packages`, `models` and Owner decision. For each model, all input/tokenizer/component fields and the training-input evidence hash must match. Both documents' evidence locations are hash-verified. The Part2 validator does not use the Part1 benchmark pin or call the Part1 benchmark-specific authority loader.

The separate Owner approval has the following required properties.

| Property | Required schema or validation |
|---|---|
| `schema_version` | Constant `c3-part2-owner-approval-v1` |
| `owner`, `decision` | Constants `Giang`, `APPROVED` |
| `mode` | Exactly one of `real-smoke`, `full`, matching the requested mode |
| `c1_authority_sha256` | Exact independently supplied C1 authority pin |
| `runner_version` | `c3-part2-severity-inference-v2` |
| `git_head` | Actual execution commit |
| `code_sha256` | Exact complete mapping for the runner's `CODE` tuple |
| `benchmark_packages` | Same independent eight-package CSV/manifest pins |
| `execution` | Exact object containing device, integer batch_size, seed=42 and deterministic_algorithms=true |

`--c1-authority-sha256` and `--owner-approval-sha256` must be received independently from Giang. Computing a file's own checksum establishes a comparison value, while approval comes from the separately received record/pin. Smoke-only approval cannot authorize full mode. The full approval is a distinct mode-bound record.

Giang can inspect current executable code pins with the following read-only command before issuing an approval.

```powershell
python -B -c "import json; from scripts.c3_part2_severity_inference import code_state; print(json.dumps(code_state(), indent=2))"
```

## Runtime and prediction contracts

Use the repository dependencies for reader/metrics support. Real execution additionally requires the exact Owner-approved torch/transformers/tokenizers versions and their compatible tokenizer dependencies, including SentencePiece/safetensors when used by the approved snapshot. Use the approved environment lock supplied with C1 V2. Version strings are recorded for all modes. Python version is also bound into resume context.

The model adapter loads verified local fine-tuned checkpoints only. Real modes verify tokenizer class and `use_fast` after loading, inspect the three-class head, require deterministic algorithms and prohibit CPU fallback. CUDA requires an available explicit `cuda:N` and `CUBLAS_WORKSPACE_CONFIG=:4096:8` or `:16:8`. The actual GPU name, CUDA/cuDNN versions and configuration are recorded. CPU thread count is recorded for CPU execution.

Every prediction JSONL object has exactly these eight fields.

```text
model_id, package_id, record_id, input_sha256,
pred_label_id, logit_0, logit_1, logit_2
```

Logits become finite native floats, labels become native integers, and argmax ties choose the lowest label ID. Task 3's strict prediction validator checks each shard without calculating partial metrics. Checkpoint/tokenizer/runtime/approval provenance is separate from prediction rows. The full scorer is called after all expected model × record identities pass merged coverage validation.

## Outputs, atomic publication and resume

```text
OUTPUT_DIR/
  .writer.lock
  .staging/                         temporary, uncommitted directories
  context/run_context.json          immutable context
  smoke/selection_manifest.json     real-smoke only
  shards/shard_<sha256>/
    predictions.jsonl
    completion_receipt.json
  complete/
    predictions.jsonl               modes with predictions
    metrics.json                    authorized full only
    synthetic_metrics.json          synthetic only
    run_manifest.json
```

The context binds runner version, Git HEAD/code hashes, benchmark and upstream file pins, execution settings, library/Python versions, observed hardware, model contracts, C1/approval pins, storage declaration and smoke selection digest. Git branch and original filesystem paths remain provenance in the run manifest. Input relocation preserves the folder/file identity and all byte pins. Changing context causes resume to fail.

A shard name is a stable SHA-256 over its model/condition pair. A completion receipt has schema `c3-part2-shard-v1`, status `COMPLETED`, mode/origin, model/condition, context digest, benchmark digest, checkpoint-manifest pin, digest of exact expected package/record/input-hash identities, row count, prediction-file SHA-256 and verified/observed model provenance. The eight-field predictions preserve every expected identity, including duplicate input texts.

Files are created exclusively, flushed and fsynced in a staging directory on the destination filesystem. A directory rename publishes the completed shard. Partially staged directories remain uncommitted. Resume ignores them and recomputes the missing shard. A directory under `shards/` is accepted only if both files, hashes, pins, provenance, exact record coverage, finite logits and labels pass revalidation. The runner never appends to completed predictions.

Resolved publication, context, shard and merged-output paths must stay inside the run directory. Symlinks escaping that boundary are rejected.

An OS advisory lock prevents a second active writer to the same run directory on supported storage. OS process exit releases the lock. The lock filename can remain after a crash. Recovery does not require deleting that file. Storage must implement the lock and atomic-rename operations correctly. Use a single executor for each run directory.

Completed shards merge in deterministic model/package/record order. Unknown, corrupted, incomplete or mixed-authority shards cause failure. Full scoring occurs after all 54,000 real records pass. Inputs, model evidence and code are checked before scoring and again before final publication. Final merged files and their checksums are published under `complete/`. A fully completed resume verifies existing shards, recomputes the deterministic merge/score and verifies final artifact hashes, retaining the existing completed files.

For a normal interruption, rerun the same command with `--resume`. For a rejected completed shard, preserve the suspect output for investigation and use a fresh versioned output directory or explicitly quarantine that shard before retrying. Do not edit completion receipts or run context to bypass checks. Owner-bound field changes require matching approval. A different runtime/hardware context requires a fresh run directory.

## Durable storage and Colab resets

Real modes require `--durable-root` and an output directory below that existing root. For Colab paths under `/content`, the accepted declaration must be beneath a mounted `/content/drive`. A plain `/content` output cannot be claimed as reset-recoverable. Synthetic/validation runs without a durable declaration are labeled recoverable only while their storage survives.

Staging directories are temporary even when hosted on persistent storage. Completed shards are the recovery units. Place the entire run directory on persistent mounted storage. Copying only a final JSONL file omits the context and receipts needed for resume.

Automated QA covers local filesystem publication, in-process restart, an actual child process terminated with `os._exit`, and cold-process resume. Cloud synchronization, Drive FUSE lock behavior and an actual Colab VM reset remain environment checks for Tín. The `durable-root` flag records a storage declaration and cannot prove remote synchronization. Confirm these filesystem properties on the chosen mount before a real run.

## Windows PowerShell commands

Run the common block first. `RunRoot` is outside the frozen OUTPUT tree.

```powershell
$Repo = 'D:\HK1_IUH_22646851_Final\KLTN\vietnamese-harmful-language-robustness-c3-part2'
Set-Location -LiteralPath $Repo
$DataRoot = 'C:\Users\pc\Downloads\task_11_11\DUAL_CANONICAL_STAGE_G\OUTPUT'
$EvidenceRoot = $DataRoot
$RunRoot = 'D:\C3_PART2_RUNS'
New-Item -ItemType Directory -Path $RunRoot -Force | Out-Null

python -B scripts/c3_part2_severity_inference.py --mode validate-only `
  --benchmark-root "$DataRoot" --evidence-root "$EvidenceRoot" `
  --output-dir "$RunRoot\validate_v1" --durable-root "$RunRoot"

python -B scripts/c3_part2_severity_inference.py --mode synthetic `
  --benchmark-root "$DataRoot" --evidence-root "$EvidenceRoot" `
  --output-dir "$RunRoot\synthetic_v1" --durable-root "$RunRoot"
```

The following block requires future approved C1 V2 evidence and Giang's independent mode-specific pins. Replace paths from the handoff. The checksums are prompted separately.

```powershell
$C1Authority = '<GIANG_PROVIDED_C1_V2_AUTHORITY_PATH>'
$SmokeApproval = '<GIANG_PROVIDED_SMOKE_APPROVAL_PATH>'
$FullApproval = '<GIANG_PROVIDED_FULL_APPROVAL_PATH>'
$CheckpointRoot = '<VERIFIED_C1_V2_CHECKPOINT_ROOT>'
$C1Sha = (Read-Host 'C1 authority SHA-256 independently received from Giang').ToLowerInvariant()
$SmokeSha = (Read-Host 'Smoke approval SHA-256 independently received from Giang').ToLowerInvariant()
$FullSha = (Read-Host 'Full approval SHA-256 independently received from Giang').ToLowerInvariant()
Get-FileHash -Algorithm SHA256 -LiteralPath $C1Authority
Get-FileHash -Algorithm SHA256 -LiteralPath $SmokeApproval
Get-FileHash -Algorithm SHA256 -LiteralPath $FullApproval
$env:CUBLAS_WORKSPACE_CONFIG = ':4096:8'

python -B scripts/c3_part2_severity_inference.py --mode real-smoke `
  --benchmark-root "$DataRoot" --evidence-root "$EvidenceRoot" `
  --output-dir "$RunRoot\smoke_v1" --durable-root "$RunRoot" `
  --c1-authority "$C1Authority" --c1-authority-sha256 "$C1Sha" `
  --owner-approval "$SmokeApproval" --owner-approval-sha256 "$SmokeSha" `
  --checkpoint-root "$CheckpointRoot" --device cuda:0 --batch-size 8

python -B scripts/c3_part2_severity_inference.py --mode full `
  --benchmark-root "$DataRoot" --evidence-root "$EvidenceRoot" `
  --output-dir "$RunRoot\full_v1" --durable-root "$RunRoot" `
  --c1-authority "$C1Authority" --c1-authority-sha256 "$C1Sha" `
  --owner-approval "$FullApproval" --owner-approval-sha256 "$FullSha" `
  --checkpoint-root "$CheckpointRoot" --device cuda:0 --batch-size 8

# Recovery of this exact approved full run
python -B scripts/c3_part2_severity_inference.py --mode full --resume `
  --benchmark-root "$DataRoot" --evidence-root "$EvidenceRoot" `
  --output-dir "$RunRoot\full_v1" --durable-root "$RunRoot" `
  --c1-authority "$C1Authority" --c1-authority-sha256 "$C1Sha" `
  --owner-approval "$FullApproval" --owner-approval-sha256 "$FullSha" `
  --checkpoint-root "$CheckpointRoot" --device cuda:0 --batch-size 8
```

Use CPU and a different batch size only when the mode-specific approval names those exact settings.

## Colab Bash commands

Mount Drive in a Python cell before the Bash session.

```python
from google.colab import drive
drive.mount('/content/drive')
```

Use one Bash session or repeat the variable block in each `%%bash` cell. Place the eight package directories and upstream evidence under the declared roots and check out the exact reviewed commit before requesting execution approval.

```bash
set -euo pipefail
REPO=/content/vietnamese-harmful-language-robustness-c3-part2
DATA_ROOT=/content/drive/MyDrive/C3_PART2/OUTPUT
EVIDENCE_ROOT="$DATA_ROOT"
RUN_ROOT=/content/drive/MyDrive/C3_PART2_RUNS
cd "$REPO"
mkdir -p "$RUN_ROOT"
python -B scripts/c3_part2_severity_inference.py --mode validate-only \
  --benchmark-root "$DATA_ROOT" --evidence-root "$EVIDENCE_ROOT" \
  --output-dir "$RUN_ROOT/validate_v1" --durable-root "$RUN_ROOT"
python -B scripts/c3_part2_severity_inference.py --mode synthetic \
  --benchmark-root "$DATA_ROOT" --evidence-root "$EVIDENCE_ROOT" \
  --output-dir "$RUN_ROOT/synthetic_v1" --durable-root "$RUN_ROOT"
```

The real-mode commands below require future approvals. Set the seven variables from Giang's actual handoff in the same Bash session. The `:?` checks reject absent values. They create no approval documents.

```bash
: "${C1_AUTHORITY:?Giang-provided C1 V2 authority path required}"
: "${C1_SHA:?Independent C1 authority SHA-256 required}"
: "${SMOKE_APPROVAL:?Giang-provided smoke approval path required}"
: "${SMOKE_SHA:?Independent smoke approval SHA-256 required}"
: "${FULL_APPROVAL:?Giang-provided full approval path required}"
: "${FULL_SHA:?Independent full approval SHA-256 required}"
: "${CHECKPOINT_ROOT:?Verified unchanged C1 V2 snapshot root required}"
sha256sum "$C1_AUTHORITY" "$SMOKE_APPROVAL" "$FULL_APPROVAL"
export CUBLAS_WORKSPACE_CONFIG=:4096:8

python -B scripts/c3_part2_severity_inference.py --mode real-smoke \
  --benchmark-root "$DATA_ROOT" --evidence-root "$EVIDENCE_ROOT" \
  --output-dir "$RUN_ROOT/smoke_v1" --durable-root "$RUN_ROOT" \
  --c1-authority "$C1_AUTHORITY" --c1-authority-sha256 "$C1_SHA" \
  --owner-approval "$SMOKE_APPROVAL" --owner-approval-sha256 "$SMOKE_SHA" \
  --checkpoint-root "$CHECKPOINT_ROOT" --device cuda:0 --batch-size 8

python -B scripts/c3_part2_severity_inference.py --mode full \
  --benchmark-root "$DATA_ROOT" --evidence-root "$EVIDENCE_ROOT" \
  --output-dir "$RUN_ROOT/full_v1" --durable-root "$RUN_ROOT" \
  --c1-authority "$C1_AUTHORITY" --c1-authority-sha256 "$C1_SHA" \
  --owner-approval "$FULL_APPROVAL" --owner-approval-sha256 "$FULL_SHA" \
  --checkpoint-root "$CHECKPOINT_ROOT" --device cuda:0 --batch-size 8

python -B scripts/c3_part2_severity_inference.py --mode full --resume \
  --benchmark-root "$DATA_ROOT" --evidence-root "$EVIDENCE_ROOT" \
  --output-dir "$RUN_ROOT/full_v1" --durable-root "$RUN_ROOT" \
  --c1-authority "$C1_AUTHORITY" --c1-authority-sha256 "$C1_SHA" \
  --owner-approval "$FULL_APPROVAL" --owner-approval-sha256 "$FULL_SHA" \
  --checkpoint-root "$CHECKPOINT_ROOT" --device cuda:0 --batch-size 8
```

## Handoff to Tín

1. Receive Giang's reviewed commit/code pins, the eight unchanged frozen packages and their upstream evidence. Run `validate-only` at the target location.
2. Receive the actual approved C1 V2 snapshot, its component manifest, training-input evidence, Part1 shared authority reference, Part2 C1 authority and independent checksum. Reconcile tokenizer class/backend, preprocessing, label order, runtime and adapter compatibility.
3. Confirm persistent mounted output storage, atomic publication/locking behavior and available device. Use the exact Owner-approved execution settings.
4. Obtain the separate smoke approval and pin, execute the 360-prediction smoke, and retain its selection manifest and run receipt for review.
5. Receive the distinct full approval. Run full into a fresh persistent directory. On interruption, reuse its exact context with `--resume`.
6. Review all 30 shard receipts, the merged 54,000-row coverage, input/model/code revalidation and final run manifest before treating full metrics as official results.

Task 4A engineering receipts report validation/synthetic runs and fixture-only real-path tests. Official real-smoke/full execution remains a subsequent authorized task.
