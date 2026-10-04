# M10C — Vietnamese NSW Dictionary evidence

Completed 2026-10-03 on branch `Giang`. This milestone performs published
dictionary lookup on original Raw ViHSD Test, not normalization inference or
Human Validation.

## Resource and provenance

The JSON was automatically downloaded from the requested pinned resource:

<https://raw.githubusercontent.com/AnhHoang0529/vn-nsw-dictionary/118724860f1f4aedc80b38b7ada5d88533e1a8ab/vi-nsw-dict.json>

- Commit: `118724860f1f4aedc80b38b7ada5d88533e1a8ab`.
- SHA-256: `8b7b19a6af39f88b5ed07c307c7b3b6a64664dbf69e06e13a930ed5da9d90524`.
- Size: 95,629 bytes, retained exactly as downloaded.
- 3,506 keys and 3,748 candidate mappings, verified against the JSON.
- 1,120 multiword keys; three symbol-only keys: `#`, `+`, `=`.

The [official repository](https://github.com/AnhHoang0529/vn-nsw-dictionary)
states that the dictionary is extracted from ViLexNorm. It is **DERIVED FROM
VILEXNORM**, not an independent annotation source. Do not treat agreement with
existing ViLexNorm evidence as two independent confirmations.

The exporter downloads the JSON if absent. An existing copy is verified against
the pinned SHA-256 and schema without being overwritten. The final run metadata
says `VERIFIED_EXISTING` because the task's initial download was already present
when the complete exporter ran. No repository clone was needed.

## Input and matching contract

`data/raw/test.csv::free_text` is the only matching text. The loader checks its
hash and the established lineage file hash against the frozen M8B manifest,
then reuses `verify_sources` over all 6,680 rows. It verifies 6,680 technical-text
matches, 6,680 label matches and the existing official-order source IDs.
The lineage file is used for verification only; Canonical Draft does not enter
matching. Original Raw strings and numeric labels are preserved, including
embedded CRLF. The output has 6,680 unique IDs in original Test order.

Matching is Unicode-aware and case-insensitive. A separate NFC projection is
used to match canonically equivalent Vietnamese characters. Its character
positions are mapped back to exact zero-based, half-open Raw offsets. Raw is
never rewritten. Letters, digits, underscores and combining marks block an
outer lexical boundary, preventing substring hits within words.

Dictionary boundary whitespace is ignored for matching only. Internal phrase
whitespace matches one or more Unicode whitespace characters. Internal
punctuation is literal: a phrase does not bridge missing/extra punctuation.
Repeated and overlapping key hits are retained. Symbol-only keys require
whitespace or sentence boundaries on both sides; this excludes hashtags,
unspaced arithmetic and longer symbol strings. This explicit conservative
policy can miss symbol uses adjacent to punctuation.

`variant_core` and `canonical_core` retain **verbatim published strings** rather
than applying the older mapping classifier's semantic or punctuation cleanup.
This is intentional for evidence preservation: 18 keys and seven candidate
strings have NFC or outer-whitespace differences. Visually similar source
entries remain distinct when their original strings differ. `dictionary_key`
and `all_candidates_json` retain exact source provenance. Matching aliases can
therefore yield separate key hits at the same Raw span; counts are key-match
counts, not counts of disjoint linguistic errors.

Every candidate is exported; none is selected or automatically applied.
Each relevant mapping row has `review_status=needs_review` and
`evidence_type=PUBLISHED_DICTIONARY_LOOKUP_DERIVED_FROM_VILEXNORM`.

## Results

| Measure | Result |
|---|---:|
| Original Test lookup rows / unique IDs | 6,680 / 6,680 |
| Sentences with at least one hit | 4,916 |
| Sentences without a hit | 1,764 |
| Sentence coverage | 73.59% |
| Key-match occurrences | 14,941 |
| Distinct matched dictionary keys | 952 |
| Matched multiword keys | 85 |
| Distinct relevant variant/candidate pairs | 1,135 |
| Standalone `#` / `+` / `=` occurrences | 1 / 4 / 11 |

Each candidate row repeats the source/position/class counts for its key.
These counts measure key occurrence, not confirmed correctness of that candidate.
Do not sum mapping rows to compute corpus coverage. Some dictionary keys are
ordinary words in valid contexts, so the 73.59% coverage is not a normalization
need or error rate. It is also not directly comparable to M10B coverage without
accounting for the different dictionaries and matching contracts.

## Deliverables and implementation

All five deliverables are under `data/interim/canonical_evidence/nsw_dictionary/`:

1. `vi-nsw-dict.json` — exact downloaded source.
2. `nsw_dictionary_lookup_test6680.csv` — 6,680 sentence rows.
3. `nsw_dictionary_mapping_vihsd_relevant.csv` — 1,135 distinct published pairs.
4. `nsw_dictionary_mapping_vihsd_relevant.xlsx` — Quick Review, Full Mapping,
   Read Me, in that order.
5. `nsw_dictionary_run_metadata.json` — source/input/output/implementation
   hashes, provenance, matching rules, coverage and validation results.

New code and tests:

- `src/canonical/nsw_dictionary.py`: verified download, matcher and aggregations.
- `scripts/export_nsw_dictionary.py`: reproducible pipeline and readback validation.
- `scripts/export_nsw_workbook.mjs`: workbook export using bundled Artifact Tool.
- `tests/test_nsw_dictionary.py`: 15 focused tests.
- This report. Existing project files were not modified.

CSV outputs are UTF-8 with BOM and quote every field. The workbook has typed
counts, literal text, filters, frozen headers, wrapped examples and Unicode
fonts. Quick Review presents a compact subset with readable headers; Full
Mapping retains the exact CSV column names and all records.

Readback found a carriage-return loss in the initial Artifact Tool XLSX export.
The exporter now preserves CR explicitly in two serialized worksheet cells
using OOXML character references. This is a serialization repair, not a change
to the source text. A regression test covers both shared-string and direct-string
storage. CSV and final workbook values, including the CRLF example, match exactly.

## Validation

- **306 repository tests passed**, including 15 M10C tests.
- Exactly 6,680 lookup rows and unique source IDs.
- Raw text, labels and source ordering preserved.
- Every hit's Raw slice, lexical/symbol boundary and normalized key match checked.
- All candidates originate from the downloaded dictionary; all candidate lists retained.
- Mapping pair uniqueness and source/position/per-class counts independently reconciled.
- Every data cell in both workbook tables agrees with the corresponding CSV data.
- Literal text fields are not executable formulas, including the `=` dictionary key.
- All three sheets visually reviewed. Filters, frozen headers and hidden gridlines
  checked in the saved XLSX. No formula errors in the scan.
- Dictionary and all **69 pre-existing data/config artifacts** retained their
  hashes. ViLexNorm, ViSoLex, Small-LexNormViHSD, Raw splits and Human Review
  resources were not changed. Implementation/output hashes were rechecked.

Native WPS was not opened in this environment. The artifact uses standard XLSX
features and passed serialized readback and rendered-layout checks; native WPS
behavior is not claimed as tested. There are no unresolved data/export blockers.

## Reproduction and next step

The Python exporter uses pandas for the existing lineage verifier and openpyxl
only for read-only XLSX validation. Workbook authoring uses bundled Node and
`@oai/artifact-tool`. The local run used the Codex bundled Python executable:

```powershell
& "$env:USERPROFILE/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe" scripts/export_nsw_dictionary.py
python -m pytest -q
```

The existing final output is never overwritten. To rerun, choose a new directory
with `--output-dir`; `--node` and `--node-modules` allow explicit runtime paths.
Temporary rendering/inspection files are kept under ignored `tmp/m10c/` and are
not deliverables. Prior failed serialization attempts were retained there rather
than mixed with the final five files.

Recommended next step: contextual Human Validation in a separately authorized
milestone, accounting for ViLexNorm source dependence and ambiguous mappings.
No inference, GPT/OpenAI API call, Human Validation, commit, push, merge, reset
or branch switch was performed.
