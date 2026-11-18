# NSW128 — opt-in TC/ABB v6 technical candidate

Date: 2026-11-01. Status: **IMPLEMENTED_UNACCEPTED_TECHNICAL_CANDIDATE**.
Owner acceptance and official release remain false. Default selection stays v4.
G2 RESOURCE CLOSURE remains IN PROGRESS.

The historical blocked integration run is preserved separately. Its internal
rule-ID collision (`ti-vi -> tv` versus `ti vi -> tvi`) is addressed by a v6-only
strategy: retain every inherited v5 ID and every non-colliding new parent ID;
new parents in slug-collision groups receive `__V6_PARENT_` plus full SHA-256
of compact UTF-8 JSON `["v6-parent-rule-v1", phenomenon, exact_parent_key]`.
Punctuation/whitespace are not normalized in that digest. New/new collisions
suffix every colliding new parent; inherited/inherited collisions fail closed.
The uniqueness assertion remains. No mapping/parent/guard is merged or changed.
Executed runtime, regression and Windows evidence is recorded in the separate
TC_ABB_V6_RULE_ID_COLLISION_NARROW_FIX/run_01 external run; only its completed
QA report may establish readiness. Owner acceptance and release stay false.

V6 inherits every v5 identity and authority object unchanged (TC32+ABB282) and
adds exactly128 NSW356 Joint Human APPROVE original identities. Result:
TC32+ABB410=442 exact identities,333 ABB YAML groups. No REJECT, UNCERTAIN,
compositional defer or TC scope defer is admitted. All57 component-bearing
phrase approvals stay at their original full-phrase parent; no extracted global
component or additional case permission is created.

Use both explicit configs with scripts/05_run_eligibility.py --configs:

- configs/perturbations/teencode_v6_candidate.yaml
- configs/perturbations/abbreviation_v6_candidate.yaml

The compact YAMLs reference the sealed local manifest
data/manifests/g2/tc_abb_candidate_authority_v6.json. The independent source
oracles in tests/fixtures/tc_abb_nsw128/oracles.json were frozen before resource
construction. No external workbook or Downloads path is a runtime dependency.

Joint Final authority is the pinned NSW356_JOINT_HUMAN_FINAL_356.xlsx, JOINT_356
columns AB–AF. Exact source rows, reasons, restrictions, reported reviewer
acknowledgement, original proposed phenomenon and Joint confirmed ABB remain
attached. Earlier reviewer/AI taxonomy notes remain history. C5_TEST_INFORMED
and C5_PROVENANCE_UNKNOWN never establish train-only independence.

The shared projector keeps128 new identities exact reviewed NFC base and
internal spacing only. The separate NSW128 helper adds metadata, not a linguistic
transformation or semantic guard. All current physical parents, overlaps and
repeated positions remain independent. Each preview changes only one raw parent
span. This is not official Part1 Stable Hash position selection.

Version dispatch carries the original v5 Consolidated147 constraints into v6:
the21 original DEFAULT_ADAPT decisions, separate water scoped policy, two
numeric-prefix guards,83 historical excluded IDs and five source-specific HOLDs.
Historical v3/v4/v5 YAMLs/manifests remain byte-exact and independently loadable.
Shared-output collisions and ambiguity remain context metadata for Stage J;
technical candidate generation never asserts meaning/target/intensity/label
preservation or Human contextual ELIGIBLE status.

Giang's v5 technical-baseline ACCEPT decision on2026-11-01 is recorded separately
in V5_OWNER_TECHNICAL_BASELINE_ACCEPTANCE_RECORD.json in the external integration
run. Earlier acceptance-review receipts that said PENDING remain history and
are not rewritten. V5 is not made an official release or the default resource.

External run:
C:/Users/pc/Downloads/task_01_11/TC_ABB_V6_NSW128_CANDIDATE_INTEGRATION/run_01

Only executed technical QA may establish readiness for owner review. Preserve
INDEX_SEMANTICALLY_STABLE_CAUSE_UNCONFIRMED; no explanation of old index drift
is inferred. No coverage, official H/I/J, C3/C4/C5/C6, model work, acceptance,
default switch, commit or push is authorized by this candidate document.
