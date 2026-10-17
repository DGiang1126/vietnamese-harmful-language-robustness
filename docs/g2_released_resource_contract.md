# G2 released TC/ABB and Stage F/G contract v1 — A1 code support

This document specifies the human-governed contract authorized by
`G2-A1-FG-ONLY-CODE-SUPPORT-20261016-v2`. A1 adds support and synthetic QA.
It does not create a real frozen-v2 package, A2 approval or A3 run approval.
Resources remain NOT_RELEASED; Wave2 remains PAUSED.

## Separate A1, A2 and A3

- A1: code and isolated `SYNTHETIC_QA_ONLY` branch tests. Synthetic names,
  approval text and resources are invented fixtures, not human decisions.
- A2: Giang's separate Final Resource Release decision and versioned package.
  Tín's 101-resource scope sign-off is supporting evidence, not activation.
- A3: Giang's separately approved official F/G run against exact input,
  package, profile, committed code and output location; requires A2 first.

No Ed25519, PKI, signing keys, authentication service or new trust anchor is
introduced. SHA-256 checks bytes; Git SHA identifies code. Neither proves who
approved anything. The code cannot emit a claim that Giang's identity was
cryptographically verified. This contract targets reproducibility and accidental
misuse, not adversarial forgery prevention.

## JSON records and package

Every JSON object rejects duplicate keys. File descriptors are
`{"path":"relative/path","sha256":"64 lowercase hexadecimal characters"}`.
References are confined to their declared root, prohibit `..` and absolute
paths, and reject missing files, symlink escapes and mismatched hashes.

The package manifest schema is `g2-released-resource-v1`, version `v2`, status
`frozen`, execution_scope `OFFICIAL_F_G`, and a nonempty release_id. It contains:

- `lexical_configs`: exactly teencode and abbreviation descriptors, relative
  to the package root; each YAML is v2/frozen. Existing proposed files are never
  relabeled or accepted by the old production loader.
- `identities`: exactly 101 IDs, 25 TC/76 ABB, unique ID and exact
  `(phenomenon,canonical,variant)` triple. Fields are mapping_id, phenomenon,
  canonical, yaml_group, variant, origin and authority_ref. Origins are exactly
  13 FROZEN_V1 carryovers and 88 HUMAN_APPROVED_WAVE1 additions. Original spelling
  and case are retained independently from case-insensitive match groups.
- `case_decisions`: 21 unique mapping IDs with exact canonical/variant,
  DEFAULT_ADAPT, JOINT_CONFIRMED and nonempty reason; no fixed-case exception.
- `holds`: five distinct physical abbreviation occurrences, not mapping holds.
  Each has source_id, phenomenon, position_id, source_version, original and NFC
  text hashes, label, NFC start_char/end_char, original input_start_char/
  input_end_char, canonical_unit, HOLD_CASE_ONLY, JOINT_CONFIRMED and reason.
  Actual official scope uses test_001027/002361/002806/003663/003675; synthetic
  tests use explicitly different SYN source IDs.
- `exclusions`: 83 distinct IDs (4 HOLD, 58 rejected, 21 uncertain), disjoint
  from included identities. Excluded lexical units are never restored by casing.
- `profile`: a descriptor for the complete seven-phenomenon profile.
- `code`: git_commit and a list of code-file descriptors. CODE_FILES in
  release_audit.py defines mandatory execution dependencies. A1 code is
  uncommitted; future official CLI requires the selected code committed and clean.

The independently stored A2 JSON schema is `g2-a2-approval-v1`. Fields:
execution_scope, decision=APPROVE_RESOURCE_RELEASE, release_id, approver,
approval_date (ISO), manifest_sha256, approval_document, human_scope_signoff,
approved_scope and preservation_exception_disposition. Document/scope descriptors
are relative to the A2 record's parent. The approval document must be separate
from A2 and the manifest. approved_scope schema `g2-approved-lexical-scope-v1`
contains exact identities, case_decisions, holds and exclusions; package arrays
must equal this human-reviewed reference, not merely pass aggregate counts.
authority_ref on every lexical identity also resolves under the A2 record root.

The separate A3 schema is `g2-a3-approval-v1`. Fields:
execution_scope, decision=APPROVE_OFFICIAL_F_G_RUN, run_id, approver,
approval_date, release_id, a2_sha256, manifest_sha256, profile_sha256,
code_commit, input descriptor, source_count, population_ids_sha256,
source_version, split_id=TEST, text_column, canonical_policy=NFC_ONLY,
label_encoding=VIHSD_0_1_2_OR_NAMES, absolute output_dir and approval_document.
Input/document descriptors are relative to the A3 parent. Population ID hash is
SHA-256 of canonical JSON of sorted source IDs, plus a newline. Original CSV
bytes are separately hashed. The text column is explicitly selected; source_id
and label columns retain their names. Empty texts count in population denominators.

The separate manual record schema is `g2-manual-approval-check-v1`: execution_scope,
checked=true, verifier, verification_date (ISO), run_id, a2_sha256, a3_sha256,
a2_document_checked and a3_document_checked. Document references must match the
two approval records. This is an operator's recorded assertion, not independent
identity authentication. A2/A3 approval documents resolve to different files;
their ISO approval dates and manual-check date have nondecreasing calendar order.
Structurally consistent invented records cannot be
distinguished from real human approval by hashes alone.

## Manual operating procedure and explicit CLI

Before any future A3 run, Giang/operator checks the original separate approval
documents outside the manifest, confirms package/profile/input/code versions and
the historical exception disposition, and records who checked, when, the exact
A2/A3 hashes and both document references. Missing confirmation/record blocks.

The new CLI has no released default and no synthetic-official bypass:

```text
python scripts/05_run_released_eligibility.py --mode released_v2
  --package-manifest <manifest> --a2-record <a2> --a3-record <a3>
  --manual-check-record <manual> --confirm-manual-approvals-checked
  --verifier <recorded-name> --verification-date <recorded-ISO-date>
  --input <exact-approved-input> --output <exact-approved-output-dir>
```

All fields and references must agree. The CLI rejects SYNTHETIC_QA_ONLY before
output or activation. Only explicit qa_only=True unit-test API calls can exercise
synthetic positives, with fixture package/output outside the code repository.
The existing legacy CLI/loader remain frozen-v1 defaults. QA preview is not a
runtime dependency; its old RC manifest is never amended or bypassed.

## Seven-phenomenon profile and candidate lineage

Profile schema `g2-fg-profile-v1`, version v1, requires exactly these names:
teencode, abbreviation, missing_diacritics, keyboard_error, elongation,
obfuscation, spacing_manipulation. No aliases, duplicates or implicit families.
Each operator has explicit mode and config roles: lexical mapping; elongation
target; Obfuscation leet/target; spacing split/merge. Missing Diacritics and
Keyboard have no YAML and pin their deterministic rule_version and code.

Current Obfuscation selection is explicitly v2/m9e_refined, lifecycle provisional,
with provisional_scope={obfuscation:CANDIDATE_DETECTION_ONLY}. Its target config
remains provisional, never relabeled frozen. Approval of this profile authorizes
candidate detection only, not contextual validity or global authorization based
on the 271 historical M9E rows. A2/A3 must separately select and pin this profile.

Stage F retains CANDIDATE_COLUMNS, candidate status and physical IDs from the
existing utilities (source_id × phenomenon × half-open NFC span, not subtype).
Added lineage includes raw text/label, normalized label, original char/UTF-8-byte
offsets, source version, split, run ID, package/profile hash and code commit.
candidate_variants are proposals; emitted_variants are separate technical
surfaces. Neither is Builder-approved. Five HOLDs suppress exact occurrences
after checking complete source text/version/label, offsets and re-detection.
Missing/mismatched HOLD evidence fails closed, without migrating Draft offsets
to another canonical version. Other positions and phenomena on the source survive.

Only the 21 DEFAULT_ADAPT identities receive new reviewed lower/sentence-title/
upper adaptation. Other identities emit exact approved surfaces only at exact
approved canonical case; otherwise case remains pending. Multiword word-title
and unsupported mixed casing are not silently adapted or approved.

Stage G always emits 21 label cells, including zeros, with per-label population
denominators, unique matched/emitted sources and physical positions, and variants
deduplicated across subtypes at the same position. Global source union is counted
independently. human_contextual_eligible is NOT_ESTABLISHED; this implementation
does not accept a field that promotes candidate to human eligible.

## Publication, errors and remaining gates

No output is created until all preflight, detection and lineage validation pass.
Publication atomically reserves a new directory, writes files exclusively and
fsyncs them, and writes run_manifest.json last as commit marker. Runtime rejects
in-memory run/profile drift and validates raw offsets and derived sentences.
This is not a
claim of an atomic multi-file transaction: interrupted directories lacking a
valid manifest are incomplete and must not be consumed. Existing output is never
overwritten or removed by this code. CSV order, serialization and output hashes
are deterministic for the same approved inputs; no live timestamp is injected.

ReleaseContractError exposes specific codes for missing/schema/hash/scope errors,
manual confirmation, release/run/profile/code/split mismatch, HOLD source/offset
or re-detection mismatch, candidate lineage, and no-overwrite failures. Tests
perform setup before expected-exception blocks, observe real calls and assert
specific guard codes. Existing loader rejection of proposed YAML stays intact.

Historical RC has three known pre-PR#3 code pins; preserve those bytes and label
preview compatibility separately. Historical packet FAIL_PRESERVATION_QUALIFICATION
and accepted RC-limited exception remain qualified; A2 needs a separate release
disposition. Old 88/97/58 test scopes are not new A1 QA, and the known historical
global failures must not be described as global PASS.

After A1, Giang must review code/QA, authorize any commit/publication separately,
then decide A2 resources/exception/profile and A3 run approvals. No A1 result
activates A2/A3. F/G is followed by separate H sampling, I canonicalization and
re-detection, J contextual review/adjudication, then Builder. There is no J/Builder
bridge, position selection, inference, Wave2 or official dataset execution here.
