# C1 V2 compatibility adapter — Task 4B.2

Engineering owner: Giang. This amendment prepares compatibility QA (Task 4B.3).
It does not authorize Original Test, real-smoke or full C3 execution.

## Verification paths

`verify_checkpoint()` recognizes the explicit `c1-v2-slow-snapshot-v1` schema.
For that schema it reconstructs the complete inventory from the original C1 V2
package evidence and compares every field, except the relocatable `frozen_root`.
It derives the tokenizer contract from the final train-time provenance, never
from an unverified caller override. Both Part2 authority verification and the
classifier loader use this function. Reverification repeats the evidence,
component and runtime checks.

Legacy snapshots keep the existing checks and default tokenizer selection.
Legacy ViSoBERT/XLM-R snapshots still require `tokenizer.json`. The Part1 authority
module, its runner, existing tests, frozen readers and metrics are unchanged.
The new schema is an opt-in inventory format; its presence cannot supply Owner
approval. The existing authority/approval schema identifiers are retained because
their fields remain unchanged. Owner approval must bind the new manifest hash,
runner version `c3-part2-severity-inference-v2` and complete updated code hashes.
Old resume contexts cannot authorize the amended executable code.

## Model contracts

| Model | Class | Backend | Required resources | Algorithm | Architecture |
|---|---|---|---|---|---|
| PhoBERT | PhobertTokenizer | slow, use_fast=False | vocab.txt, bpe.codes | BPE | RobertaForSequenceClassification |
| ViSoBERT | XLMRobertaTokenizer | slow, use_fast=False | sentencepiece.bpe.model | BPE | XLMRobertaForSequenceClassification |
| XLM-R | XLMRobertaTokenizer | slow, use_fast=False | sentencepiece.bpe.model | UNIGRAM | XLMRobertaForSequenceClassification |

For SentencePiece the algorithm is parsed from the hashed asset's ModelProto,
and must agree with the model-specific contract and final train-time provenance.
No fast JSON is required or generated. No tokenizer is trained or converted.
Each model also requires verified config.json, tokenizer_config.json,
special_tokens_map.json and single-file model.safetensors or pytorch_model.bin.
All other best_model files, including training_args.bin, remain in the exact
hashed inventory. The adapter never unpickles training_args.bin.

The final and train-time tokenizer resource/config hashes must agree. The special
token map may differ in serialization because save_pretrained expands strings
into AddedToken dictionaries. Both original hashes remain pinned; token names,
saved fixtures, special IDs and runtime observations must agree. The actual
loaded tokenizer is checked against exact fixture IDs and attention masks before
model loading. Padding/truncation sides and special tokens must match provenance.

## Required local bundle

Keep the original folder hierarchy, including `XLM_R` on disk:

```text
CHECKPOINT_ROOT/
  environment/
    RUNTIME_ENVIRONMENT.json
    requirements.lock
    SOURCE_PROVENANCE.json
    executed_script.py
  protocol/LABEL_PREPROCESSING_CONTRACT.json
  datasets/DATASET_MANIFEST.json
  PhoBERT/                 # same contents required under ViSoBERT/ and XLM_R/
    best_model/            # exact original complete file inventory
    MODEL_MANIFEST.json
    SHA256SUMS.txt
    TRAIN_TIME_TOKENIZER_PROVENANCE.json
    TOKENIZER_RELOAD_QA.json
    TRAINING_COMPLETE.json
    CHECKPOINT_SELECTION.json
    TrainingArguments.json
    freeze_child.json
    freeze_child.request.json
    freeze_reference_logits.npy
    freeze_child.logits.npy
```

The adapter reads the dataset manifest, not train/validation/test CSVs. It checks
the manifest pin, training code hash, source commit linkage, common run ID,
source/revision linkage, final selection and FREEZE_PASS completion. SHA256SUMS,
MODEL_MANIFEST.frozen_files and completion.best_model_files must match exactly.
File paths are portable and bounded to the frozen root; extra files, directories,
missing components, malformed hashes and escaping symlinks are refused.

The original manifest is embedded losslessly as a JSON object and also pinned by
its original file SHA-256. Every required evidence file retains its original
SHA-256 and byte length. Original files are never rewritten. Absolute historical
paths inside evidence remain unchanged and are not used to find relocated data.
To relocate, preserve the hierarchy and pass --checkpoint-root to inference.

## Inventory adapter interface

`src.models.c3_c1_v2_adapter.build_snapshot(root)` returns a dictionary only after
all three final packages pass. It raises on missing final XLM-R and never returns
a partial COMPLETE inventory. It creates no files and contains no Owner decision.

The separate CLI `scripts/c3_c1_v2_snapshot.py --checkpoint-root ROOT --output FILE`
publishes this derived inventory exclusively to a new file outside the frozen
root and Git workspace. The output parent must already exist. It refuses overwrite.
It does not generate an authority or APPROVED record. This CLI was exercised only
with synthetic test packages in Task 4B.2; no actual combined snapshot was produced.

Giang/Tin must separately supply the real shared Part1 authority, Part2 authority
and mode-specific Owner approval with independent SHA-256 pins. Per-model
train_time_input_evidence references must bind the exact final
TRAIN_TIME_TOKENIZER_PROVENANCE.json pinned in the snapshot. All existing input,
label, benchmark, code, execution and three-model gates remain mandatory.

## Runtime and inference semantics

The snapshot derives exact torch/transformers/tokenizers versions from the C1
lock and checks torch/transformers against recorded runtime. It additionally pins
sentencepiece, protobuf and safetensors. Authority loading, revalidation and the
new-schema classifier loader check the installed versions against these pins.
Training Python is recorded; current Python remains in the immutable run context.
Cross-runtime numerical compatibility still requires Task 4B.3 evidence.

For new-schema checkpoints, loading requires use_fast=False, verified local
files, trust_remote_code=False, a complete three-class head and adequate existing
embeddings. Explicit use_fast=True is refused. No missing/random head weights,
network fallback or embedding resize is permitted. The loader enforces FP32;
predict disables autocast. The Part2 runner disables CUDA/cuDNN TF32 for this
path. Legacy precision behavior is preserved.

Input remains exact canonical/perturbed strings, no external preprocessing or
segmentation, max_length=128, truncation=True and dynamic batch padding. No
reader, metric or frozen benchmark change is involved.

The saved reload token fixtures and FP32 logits are checked for consistency
(finite float32 [N,3], rtol=atol=1e-5). Reading these files is not fresh model
parity verification. Task 4B.3 must independently reload the actual packages.

## Provenance and resume

The immutable model/shard contract includes the snapshot schema, complete
tokenizer fixture contract, dependency versions, all evidence pins and FP32
inference contract. Observed provenance must match. The existing context digest
also binds model files, authority, approvals, benchmark, code, runtime, hardware
and execution settings. A change refuses resume; no receipt is rewritten to
make an older run compatible.

## Engineering QA and remaining gates

Run the unchanged Task 4A regression files together with
tests/test_c3_c1_v2_adapter.py. The additional QA dependencies are declared in
tests/requirements_c3_c1_v2_adapter.txt. This task installed SentencePiece 0.2.1
only in an external isolated QA directory; it did not change the project runtime
or install a substitute tokenizer asset. Tests use synthetic non-loadable
ModelProto/weight stand-ins and mock classifiers. Existing TEST_ONLY authority
fixtures are not real approval evidence and are never a deliverable authority.

The engineering report/receipt under
results/c3/part2_c1_v2_adapter_engineering_qa_20261116 records exact commands,
outcomes, code hashes and protected-file/input checks. Existing QA receipts and
Task 4A tests are preserved byte-for-byte.

Task 4B.3 needs Tin's complete final XLM-R evidence, all original packages and
supporting evidence, reviewed runtime lock/environment, offline reload/tensor
head/numerical parity checks, and verification of target storage semantics.
The Task 4B.1 remote observations are historical evidence, not a current claim
that XLM-R has or has not completed. No real package was loaded in Task 4B.2.
