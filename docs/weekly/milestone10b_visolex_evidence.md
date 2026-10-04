# M10B — ViSoLex evidence, 2026-10-03

This milestone collects external evidence only. Dictionary hits are
`PUBLISHED_DICTIONARY_LOOKUP`; model outputs are
`MODEL_SUGGESTION_UNREVIEWED`. Neither is an approved Canonical Reference.
No C1–C6 experiment, frozen perturbation rule, mapping, or human review file is changed.

## Exact fixed Pilot input

The authoritative selection is `data/interim/pilot/pilot_200_sources.csv`.
The loader reads only its `source_id` and `label` (label is used for validation).
It never loads `canonical_text` as inference input and never samples sources.

Before joining, the pipeline checks the Raw, lineage and Pilot SHA-256 values
against the frozen M8B manifest. It reruns the existing
`src/eligibility/vilexnorm_relevance.py::verify_sources` over all 6,680 rows:
6,523 exact preprocessing-text matches, 6,680 technical-text matches and
6,680 label matches. Existing `test_000001`–`test_006680` IDs must agree with
that verified ordering. Only after this check are original `free_text` values
associated with existing IDs. Pilot selection is an ID lookup, never suffix
indexing. The selected 200 IDs and labels must match the frozen manifest/order.

Canonical Draft is read by the existing verifier solely for lineage QA; its
content is never passed to either ViSoLex component. Original Raw text and
numeric labels (`0=CLEAN`, `1=OFFENSIVE`, `2=HATE`) are exported unchanged.

## Published resources and inference

- Official repository: <https://github.com/HaDung2002/visolex>.
- Inspected/pinned commit: `53c62c728eb07610fafdde25df86f0340069ec19`.
- Sibling checkout: `../visolex`, outside this thesis repository.
- Dictionary: `dict/dictionary.json`, 3,091 entries, including 82 phrase keys.
- Dictionary SHA-256: `caa0bca0d4eaaeb02ebf4f7477219a0a487c7f299944da8863732984e33ab690`.
- Author checkpoint listing: <https://drive.google.com/drive/folders/1soK6OtsJ5L2C0N1nJMaVDEfySZ7FDfil>.
- Selected model: `visobert/weakly_supervised_accent_0.0/student_best`.
- Checkpoint file: <https://drive.google.com/file/d/1IsXKODNyhXhDBVlhdOPdsDH69flbmaSV/view>.
- Downloaded size: 440,899,692 bytes.
- Checkpoint SHA-256: `b2309cb184b3361aea1c13583e6492bb76dd8a34b64b6e35569b233f9b9aa250`.

The selection follows the author's default no-accent-removal demo configuration;
there is no comparison or selection using Test performance. The checkpoint has
213 tensors, including the normalization head, mask-count head and NSW detector.
The loader requires those heads and strict state-dict loading. Base
`uitnlp/visobert` alone is never accepted as the normalization checkpoint.

The author demo passes user text directly to the tokenizer. This wrapper does
the same with original Raw text, without stripping, lowercasing, diacritic
changes, dictionary replacements or truncation. `lower_case=True` is retained
in the author's configuration; it is not applied as a preprocessing operation
by this inference path. Input is processed one sentence at a time, seed 42,
top-k 1. A smoke test uses the first three fixed Pilot rows and retains those
actual predictions for the 200-row run; it does not create another sample.

CPU compatibility adaptations are explicit and do not change the learned model:

1. Load the state dict with `map_location="cpu", weights_only=True`, then
   `load_state_dict(..., strict=True)` on the official Student model.
2. Initialize input tensors on CPU. Upstream `trainer_methods.inference` leaves
   them undefined when CUDA is unavailable. Forward computation, softmax, sort
   and NSW argmax follow the upstream implementation.

Only `nsw_detection` and `lexnorm` function definitions are extracted from the
pinned demo AST. The demo/app entry points, dictionary fallback and `chatgpt`
module are never imported or invoked. No OpenAI API is called.

**Interpretation limitations:** the official demo `post_process` applies
`capitalize()`, adjusts comma/period spacing and adds a final period. These
changes are retained in the complete model prediction, not applied to Raw text.
`text_changed` therefore includes cosmetic changes and is not a normalization
accuracy metric. NSW spans retain the demo's reconstructed-tokenizer-text
offsets, explicitly labeled in each span; these are not Raw character offsets.
Confidence is the actual token normalization softmax rounded to four decimal
places by the demo, not a calibrated NSW or sentence confidence. The demo's
span prediction association is preserved, not independently corrected or
claimed to be human-verified alignment.

## Dictionary matching contract

Lookup is literal and case-insensitive, with whole-word/phrase boundaries.
Letters, digits, underscores and Unicode combining marks count as word
characters. Phrase keys require their published internal whitespace; punctuation
is not bridged. No NFC transformation or other modification is made to Raw text.
Every overlapping/repeated match is retained, with original surface and
zero-based, half-open Python character offsets into Raw text. Each hit includes
the complete published payload, top-level normalized candidates and all
definitions/examples, including non-dict responses (90 strings and 10 lists).
No first-candidate selection or automatic abbreviation expansion occurs.

Coverage is candidate coverage, not the proportion of sentences needing
normalization. Ambiguous/common-word hits need contextual review.

## Reproduction

Clone the official repository outside the thesis checkout and check out the
commit above. Download the named author checkpoint into
`../visolex/experiments/visobert/weakly_supervised_accent_0.0/student_best/final_model.pt`.
The runner verifies the checkpoint hash and rejects changed upstream tracked files.

The local run uses a separate environment at `../visolex/.venv-m10b`, with
Python 3.12.4, PyTorch 2.9.0+cpu, Transformers 4.51.3, datasets 2.21.0,
huggingface-hub 0.30.2, sentencepiece 0.2.2, pandas 2.2.2 and NumPy 2.0.1.
The environment inherits the existing local Python packages; required extra
dependencies were installed only in that sibling environment. Full runtime
versions are recorded in metadata. No thesis requirements were changed.

From the thesis repository in PowerShell:

```powershell
../visolex/.venv-m10b/Scripts/python.exe scripts/run_visolex_evidence.py
python -m pytest -q
```

The default output directory is `data/interim/canonical_evidence/visolex/`.
Reruns must supply a new directory, e.g. `--output-dir
data/interim/canonical_evidence/visolex_run02`; existing files are never overwritten.
`--device cuda` uses the upstream Student inference path on a compatible GPU.
There is no full-Test lexical-normalization option.

Expected files are `visolex_dictionary_lookup_test6680.csv`,
`visolex_lexnorm_pilot200.csv`, `visolex_combined_evidence_pilot200.csv` and
`visolex_run_metadata.json`. Metadata records source/resource/output hashes,
configuration, smoke results, coverage, per-run success/failure counts and
completed versus blocked deliverables. A loading or smoke-test blocker leaves
Pipeline A available without fabricated B/C prediction CSVs. Individual errors
after the smoke test retain their source IDs and error messages in Pipeline B.

## Validation

The implementation tests cover repeated/overlapping phrase hits, substring
exclusion, combining marks, all dictionary interpretations, missing IDs,
duplicate IDs, label mismatches, opaque-ID joins, exact Raw inference input,
error preservation, independent combination and refusal to overwrite artifacts.
The local-data test verifies the full frozen lineage and fixed Pilot selection.

Dictionary output validation: 6,680 rows and unique IDs; exact Raw/label/order
preservation; valid JSON; every matched surface and boundary checked against
the original Raw string. Coverage: **5,536/6,680 (82.87%)**, with **20,741**
match occurrences and **1,144** `NO_MATCH` rows. Pilot dictionary coverage:
**166/200 (83%)**.

Lexical normalization: **200 attempted, 200 successful, 0 failed**. Exactly 200
rows in both model and combined CSVs, in fixed Pilot order; **198 changed texts**
and **373 model-reported NSW token spans**. Changed text is not evidence of
improvement, especially given the official cosmetic postprocessing.

Final independent artifact checks verified the 6,680/200/200 row and unique-ID
counts, Raw text and label equality, Pilot ordering, dictionary/model independence
in the combined CSV, JSON validity, confidence ranges, output and implementation
hashes, and unchanged protected input/resource hashes. Smoke test passed on the
first three fixed Pilot Raw sentences. Metadata status: `COMPLETE`.

Full repository suite: **291 tests passed**. Hardware: approximately 7.84 GiB
physical RAM, no CUDA. Sentence-by-sentence CPU inference completed successfully
with the documented compatibility adapter; no outstanding execution blocker.

## Files added

- `scripts/run_visolex_evidence.py`: reproducible, scope-limited entry point.
- `src/canonical/visolex_evidence.py`: verified input selection, lookup and joins.
- `src/canonical/visolex_model.py`: official checkpoint and inference adapter.
- `tests/test_visolex_evidence.py`: ten focused tests, including local lineage QA.
- This milestone report and the four named output artifacts above.

Existing thesis files were not modified. The branch remains `Giang`; no commit,
push, merge, reset or branch switch was performed. Previously untracked files
from other milestones were left untouched.

Stop at evidence collection. Do not automatically accept predictions, expand
lexical inference to Test 6680, or begin Human Canonical Validation.
