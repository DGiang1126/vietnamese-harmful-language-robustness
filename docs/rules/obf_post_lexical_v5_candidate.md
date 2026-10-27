# Obfuscation post-lexical v5 candidate — 2026-10-25

Giang authorizes integrating all 193 final lexical APPROVE records from the
287-row FINAL reason-filled workbook. Selection uses W and exact sheet/Target_ID;
U/V and all historical decisions remain unchanged. Final reasons are AI-authored
text authorized for writeback, not an independent operator/context approval.

## Resource and authority

`configs/perturbations/obfuscation_targets_v5_candidate.yaml` is a separate compact
v5/candidate inventory. Its ordered 245 canonical identities resolve through the
sealed `data/manifests/g2/obf_post_lexical_authority_v5.json`, pinned by
`src/eligibility/obf_post_lexical_candidate.py`. YAML comments never supply origin
or operator policy. The loader rejects duplicate keys, inventory/order changes,
authority byte/seal drift, dependency/snapshot drift and lifecycle promotion.

The union is 53 OBF53 + 191 newly approved identity groups + historical `buồi`.
The 193 review records include two explicit spelling aliases: bắc kì → bắc kỳ,
nam kì → nam kỳ. Both original records/reasons remain in authority; spelling aliases
do not create extra lexical identities or merge unrelated senses. 92 UNCERTAIN
and two REJECT records are retained as history, not added as approvals. `đồ bỏ`
stays UNCERTAIN; intentional W≠U cases are preserved.

The existing `obfuscation_targets.yaml` remains exact v4/pre_release: its loader
has a strict 53-target/SHA contract and its technical release binds 17 code files.
Neither that entrypoint nor any legacy code/profile/pin is edited here. New
byte-exact v4 YAML/authority snapshots are under
`data/manifests/g2/snapshots/obf_v5_candidate_20261025/`. Existing snapshots, frozen
A2/A3, Pilot200, M9E and old v2/v3 resources remain in place.

## Technical scope and guards

V4 carries the original 391 disposition rows unchanged: 257 active mappings,
100 held mappings, 27 disabled mappings and seven nonapplicable controls. Its
historical source-specific negative guards still execute through the v4 detector.

The 33 additional single-token identities (32 from final review + buồi) use the
existing full-boundary SEP, frozen single-grapheme LEET and explicit m9e_refined
MASK operators. Shape checks independently verify one changed grapheme, retained
marks, allowed symbols, full separator boundaries and non-initial/min-length MASK.
NFD and uppercase probes must reproduce corresponding NFC forms.

New variants colliding with any bounded generated form, canonical surface or
different-canonical TC/ABB mapping HOLD. Protected v4 dispositions retain their
original status; newly competing mappings do not displace them. This is bounded
collision screening, not a global uniqueness/certification claim. Buồi remains
lexical APPROVE with all nine generated variants HOLD pending its historical
technical restriction; structural success alone does not clear that restriction.

All 159 multi-token identity groups are retained in YAML/authority. They have three
HOLD controls each, with no generated surface or candidate output sentence. These
are policy controls, not 477 certified variants. Published word-segmentation
hypotheses, atomic expressions and compositional phrases are preserved separately
in original review metadata; none supplies an approved whole-span operator.

For new single-token occurrences, a conservative negative-only lexicon blocks
known components inside approved multi-token entries and published ViHOS lexical
units. A small, evidenced collocation addendum also blocks dâm inside mại dâm,
dâm dục, thông dâm, dâm đãng, gian dâm, khiêu dâm, bán dâm, dâm chủ and dâm lợn viên.
These negative guards are not new lexical approvals, a positive segmentation
method or a phrase perturbation policy. They do not establish global word unity
or semantic/label preservation. Unknown word-unit ambiguity remains a technical
limitation; Stage J cannot substitute for resolving a word/span/operator defect.
V4 boundary policy is explicitly unchanged rather than silently reclassified.

## Explicit technical preview

```powershell
python -B -X utf8 scripts/run_obf_post_lexical_candidate.py --mode obf_post_lexical_v5_candidate --input <small-real-evidence.csv> --output <candidate.csv>
```

Input uses the existing source_id/canonical_draft/label contract and retains
actual source IDs. Raw Test and derived Draft representations must not be pooled
as independent sources or disguised by renaming IDs to bypass historical guards.
Offsets and replacement outputs refer to NFC Python codepoints; original raw
bytes have a separate hash. Special URLs/mentions/hashtags/placeholders are
excluded. Each subtype shares the same physical position ID for a single span.

CSV common v4 fields remain compatible, with diagnostic-only/boundary metadata.
Multi-token diagnostic matches have zero variants and cannot become positive
Part1 positions. If a future whole-span policy is authorized, one approved atomic
span must be one physical position; this task neither selects positions nor runs
Part1, Stage H/I/J, benchmark generation, inference or training.

Receipts bind input/output/resource/authority and new code hashes. All release,
default, contextual and official-benchmark permission flags remain false.
Candidate integration is functioning; full historical certification stays
PIN_BLOCKED. Existing two M9E failures and the TC/ABB historical pin setup blocker
remain disclosed, together with any additional regression findings. Expanded
technical release, whole-span methodology and source closure require later work.
