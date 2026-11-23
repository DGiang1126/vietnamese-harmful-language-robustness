# Task 4B.2 — C1 V2 adapter Engineering QA

Status: `C1_V2_COMPATIBILITY_ADAPTER_ENGINEERING_QA_PASS`.

Engineering decision: **GO for Giang's review and Task 4B.3 compatibility QA**.
Real execution decision: **NO-GO**. This report is engineering evidence, not
C1 authority, Owner approval or permission for real-smoke/full inference.

## Scope and changes

| File | Change |
|---|---|
| src/models/c3_frozen_inference.py | Opt-in slow-snapshot verification; derives slow backend from verified provenance; offline tokenizer fixture check; FP32/no-autocast enforcement; unchanged legacy path. |
| src/models/c3_c1_v2_adapter.py | New read-only reconciliation of original per-model manifests, exact best_model inventories, final completion, training/source/input/runtime evidence, tokenizer resource algorithms and recorded reload fixtures/logits. |
| src/models/c3_part2_authority.py | Part2-specific verification wrapper uses the same checkpoint contract as the loader and revalidation; checks actual final tokenizer/provenance and exact runtime/dependency pins. |
| scripts/c3_part2_severity_inference.py | Runner v2; hashes the new executable module; binds added evidence/dependency/tokenizer/precision fields; disables TF32 on the new slow path. |
| src/models/c3_part2_shards.py | Rejects observed provenance or resume context that differs on the new fields. |
| scripts/c3_c1_v2_snapshot.py | Separate inventory-only CLI, exclusive output outside frozen root/Git, no approval generation, no partial COMPLETE index. |
| tests/test_c3_c1_v2_adapter.py | 83 new synthetic/mock cases. |
| tests/requirements_c3_c1_v2_adapter.txt | Declares additional synthetic ModelProto QA dependencies. |
| docs/c3_c1_v2_compatibility_adapter.md; docs/c3_part2_severity_inference_runner.md | New schema/bundle/verification/limitations documentation; runner-version update. |

No existing Task 4A tests were edited. The Part1 authority/runner, Part1/Part2
readers, metrics, schema mapping, PROJECT_STATE.md and prior QA receipts were
preserved. Git HEAD/branch remain those recorded in before.json. No commit/push.

## Final regression result

**363 passed, 0 failed, 0 skipped**, including all **280 unchanged Task 4A
regression cases** and **83 new adapter cases**. Final log:
`pytest_regression_v3.log`; exact command/exit/time: `pytest_regression_v3.json`.
The earlier 356- and 360-case successful runs are retained as historical engineering evidence. The final 363-case v3 run covers the current code. Three dependency deprecation warnings were reported; they do not establish compatibility with the actual C1 runtime.

The final command runs these files together, with Python -B and pytest cache
disabled, writing temporary artifacts only under the separate external QA root:

```text
tests/test_c3_c1_v2_adapter.py
tests/test_c3_part2_authority.py
tests/test_c3_part2_inference.py
tests/test_c3_part2_frozen.py
tests/test_c3_part2_metrics.py
tests/test_c3_part1_v2_inference.py
tests/test_c3_frozen_inference.py
tests/test_c3_source_balanced_metrics.py
```

Additional tests cover all three slow resource layouts, explicit/default slow
selection, missing/tampered weights/resources/evidence, missing final XLM-R,
source/index/manifest/completion mismatches, trial selection, mixed provenance,
SentencePiece BPE versus UNIGRAM parsed from bytes, exact loaded token fixture,
special IDs/sides/backend, dependency failures before model loading, authority/
loader/reverification agreement, FP32/no-autocast, relocation, path escapes,
CLI refusal to overwrite and changed shard/resume provenance. Unchanged Task 4A
tests cover invalid/missing approvals and independent pins, smoke/full mode
separation, input coverage, model-head checks, interrupts, cold restart and
corrupted/mixed shards.

## Evidence limits

Tests use synthetic non-loadable ModelProto and weight stand-ins plus mocked
classifier/tokenizer loaders. No new usable tokenizer was created or trained.
No actual C1 checkpoint was loaded or copied. No actual combined snapshot was
created, and actual XLM-R final evidence was not assumed complete. The COMPLETE
indexes created by tests describe only clearly identified temporary synthetic
fixtures. Existing TEST_ONLY approval fixtures are not real approval evidence.

SentencePiece 0.2.1 was installed only into
`C:/Users/pc/Downloads/C3_PART2_ADAPTER_ENGINEERING_QA_20261116/test_dependencies`
for protobuf parsing tests. No checkpoint/tokenizer resource was downloaded or
substituted. This isolated engineering setup is not the C1 execution environment.
Other installed QA versions and code pins are recorded in validation_receipt_v2.json.

No Original Test, real C3 model inference, real-smoke or full inference was run.
Mock-only tests exercising runner real-mode branches remain synthetic tests.
No actual C1 authority or APPROVED Owner record was generated or delivered.

## Compatibility matrix after amendment

| Model/contract | Engineering result | Actual-package gate for 4B.3 |
|---|---|---|
| PhoBERT / PhobertTokenizer / vocab.txt+bpe.codes / BPE | PASS in synthetic/mock QA; no fast asset required | Rehash original final package; offline tokenizer/head/logit parity on approved runtime. |
| ViSoBERT / XLMRobertaTokenizer / sentencepiece.bpe.model / BPE | PASS; tokenizer.json no longer required on explicit slow schema | Same actual-package checks; exact SentencePiece/runtime dependency lock required. |
| XLM-R / XLMRobertaTokenizer / sentencepiece.bpe.model / UNIGRAM | PASS in synthetic/mock QA; missing final package refuses COMPLETE | Obtain and independently verify final completion, manifest, train-time tokenizer provenance and reload artifacts. |
| Per-model to combined manifest | PASS: exact hashes/sizes, embedded originals, evidence closure and common run; no Owner decision | All three actual final packages required before producing a real COMPLETE inventory. |
| Authority and approval | PASS: unchanged independent pin/mode/Owner/code/benchmark gates plus final slow-contract consistency | Real shared Part1/Part2 authorities and independently delivered Owner pins remain external requirements. |
| Runtime/dependencies | PASS: exact core and SentencePiece/protobuf/safetensors version gates | QA runtime differs from C1; actual runtime compatibility is not established here. |
| Input semantics | Preserved: exact strings, no segmentation/normalization, max 128, truncation, dynamic padding | Validate actual token fixture and loader parity without changing semantics. |
| Resume/shards | PASS: changed new provenance fields refuse reuse; old contexts remain incompatible with changed code | Target durable storage/locking/atomic publication checks remain for executor. |
| Legacy Part1 | All existing regression cases PASS; legacy snapshot branch preserved | No historical Part1 results or approval records were rewritten. |

## Frozen and historical protection

All 69 frozen input paths, sizes and SHA-256 values match Task 4A pins before
and after engineering QA. All 25 protected files captured at task start match
their original SHA-256 values, including existing C3 tests and old QA receipts.
The receipt contains these comparisons and the changed/new executable hashes.
SHA256SUMS_v2.txt inventories the current final deliverables and validation_receipt_v2.json. The earlier report/receipt/checksum files remain unchanged and describe the preceding code revision.

## Dependencies still required from Tin / Giang

1. Complete original C1 V2 bundles for all three models with the hierarchy in
   docs/c3_c1_v2_compatibility_adapter.md, including final XLM-R completion and
   provenance. Task 4B.1 Drive observations are historical, not a current training
   status claim. No actual bundle is certified by this engineering report.
2. The exact runtime/requirements.lock and environment usable at the executor.
   The audited C1 evidence recorded torch 2.14.1+cu130, transformers 4.53.3,
   tokenizers 0.21.2, SentencePiece 0.2.1, protobuf 5.29.5 and safetensors 0.6.2;
   the received final bundle must independently confirm its actual pins.
3. Independent byte rehash of all checkpoint/resources/evidence and fresh offline
   reload verification of actual architecture/head/labels/token IDs/masks/special
   tokens and FP32 logits. Saved C1 QA receipts alone are insufficient.
4. Genuine shared Part1 C1 V2 authority and Part2 authority consistent with the
   final inventory, plus Owner-delivered independent SHA-256 pins and reviewed
   executable code/version. This task creates none of these records.
5. Verified target device and durable storage semantics. Separate real-smoke and
   full approvals remain mandatory after review; engineering GO is not execution
   approval.

Stop after this engineering handoff. Do not automatically begin Task 4B.3 or
real execution.

## Final schema_version review

The final amendment first checks whether schema_version is a string before
using the c1-v2-slow-snapshot prefix. Legacy metadata values None, integer and
dictionary retain their previous opaque treatment. Three new regression cases
cover these values. A string selecting the new schema is still validated against
the exact supported SNAPSHOT_VERSION; unknown suffixed versions are refused by
the existing negative test. This prevents a new AttributeError on legacy
metadata without relaxing the slow snapshot gate.

The final regression command completed with exit 0. No executable code changed
after that run. protection_verification_v2.json records the final independent
rehash of all 69 frozen input files and 25 protected files. This report and
validation_receipt_v2.json supersede the earlier Task 4B.2 code revision; no prior
Engineering QA receipt was overwritten. Stop for Giang review.
