# C3 Full-specific gate engineering — BLOCKED

This additive implementation provides Full-specific read-only contract validation,
bootstrap checks, transitive source inventory, resource policy checks and recovery
validation. **Production execution is unconditionally disabled in this version.**
`launch(request_execution=True)` checks a separate permit and then raises
`C3_FULL_GATE_ENGINEERING_BLOCKED`. There is no reachable production child launch,
fallback to the smoke gate, or document-controlled switch to bypass that stop.

The blockers are a verified lifetime namespace-exclusion backend and production
resource monitoring / durable authorization-attempt consumption. Existing-file
Windows read locks protect those files against writes/deletion, but do not prevent
creation of a new import-shadow file in their parent directory. An actual test
demonstrates that distinction. No weaker guarantee is substituted. The restricted
`synthetic_child_observation` probe accepts only exit0/7 of a literal TEST_ONLY
Python child; it accepts no runner path, checkpoint, arbitrary command or model.
Its timestamps/exit/log/resource receipts prove that probe only, not Full execution.

## Frozen scope

Windows CPU, FP32/no autocast, batch8, max128, seed42, deterministic algorithms,
slow tokenizers, exact strings, no external normalization/segmentation, sequential
models; baseline `C1_V2_20261115_234902_a582dece`. Part1 requires12,304 inputs/model,
36,912 predictions/8 tracks; Part2 requires18,000 inputs/model,54,000 predictions/
10 conditions/30 shards. No scientific settings or original source bytes change.

AST inventory follows all local and function-local imports, including Full metric
and Part2 resume dependencies, package initializers and the shared builder. It
rejects dynamic imports, ambiguous package/module identities, source omissions,
reparse paths and external module/package/legacy-pyc shadows. Common gate imports
both parts' read-only validators, so the closure can include dependencies beyond
one runner. Do not copy the smoke11/14 or120/144 counts: regenerate the actual
maps. Fresh bytecode isolation prevents trusting old repository cache files.

## Bootstrap before any repository import

The launcher initially imports standard library only. Its trust root is **external**:
Giang independently reviews/pins the launcher source and bootstrap manifest under a
trusted PowerShell/Python/runtime. Independently compare Get-FileHash on the exact
launcher and runtime executable with the values received outside the repository,
then invoke only that verified launcher using isolated Python, disabled bytecode
and a fresh empty external pycache prefix. Hashing a modified launcher from within
itself cannot authenticate it. This manual trusted step and a quiescent source
namespace remain required; lifetime exclusion is not solved by a pre-import hash.

The launcher requires an independently pinned `c3-full-bootstrap-v1` manifest with
ownerGiang/decisionAPPROVED, part, repository, python_executable and the complete
code_sha256/absent_paths map. Before changing sys.path/importing repository code,
it verifies that manifest's pin, all listed source hashes, package initializers,
absence guards, local and external shadow paths, interpreter and fresh isolated
startup. The imported gate recomputes its full inventory and checks equality.
Missing/wrong/DRAFT bootstrap, contaminated namespace or cache fails closed.
This is not protection against a hostile trusted interpreter, same-user/admin
replacement during an unprotected lifetime, or a malicious independent approval.

## Authority compatibility — no real records issued

F1 uses original `c3-part1-v2-c1-authority-v1`, a **new** Full record with approved_modes
equal to `["full"]` only after actual Owner review. F2 uses original Part2 C1 schema
and references finalized F1. F3 uses original `c3-part2-owner-approval-v1`, modefull,
finalF2 pin, original ten-file runner map, Git HEAD/version and the four-field
execution object. F4/F5 use new `c3-complete-code-full-launch-v1`; F4 references F1,
F5 references F2/F3. Both independently reference their bootstrap manifest and
bind baseline/run, part/population, complete closure/absence map, exact repository/
Git HEAD, interpreter/Python/seven package pins/runtime files, profile, roots,
resource_policy, c1_authority and exact runner_argv. F5 additionally supplies
owner_approval, expected_hardware and resume_runner_argv (initial argv plus resume).

Original production authority loaders and official frozen readers are called
read-only, without model construction or score(). Core runtime fields in F1/F2
remain the original three-key maps; extra dependencies stay in snapshot and the
supplemental runtime bindings. Supplemental runtime_files is partial explicit
fingerprinting, not a claimed full installed-runtime attestation. More comprehensive
runtime authentication remains a review prerequisite to enabling execution.

New final Full hashes are deliberately not issued here. All real F1–F5 records
remain absent/PROPOSED/DRAFT. Locally computed engineering source hashes are not
independent Owner pins. H1–H5 are immutable smoke-only records and fail Full checks.

## Permit, paths, resource and recovery boundary

A future independently pinned `c3-full-execution-permit-v1` must explicitly bind
C3_FULL_EXECUTION scope, part, final launch/bootstrap/C1/mode pins, complete code,
output, profile, initial/resume invocation, positive attempt identity and a supplied
validity window. Part1 retries require explicit fresh-attempt and separate-retry
fields. These fields are validation requirements, not invented Owner decisions.
Part2 additionally requires an independently pinned `c3-part1-full-independent-
acceptance-v1` with ACCEPTED/independent_review, correct baseline/count, hashes of
Part1 predictions, metrics, manifest and execution receipt, and a permit-bound audit
digest plus explicit Part2 stage clearance. A real independent audit's origin still
depends on independently receiving its pin. No record is created by the gate.

resource_policy requires explicit positive minimum_physical_bytes,
minimum_commit_bytes, minimum_disk_bytes and sampling_seconds (at most60). No RAM
minimum is supplied or asserted proven. GlobalMemoryStatusEx commit availability
is a point-in-time proxy, not physical headroom or measured peak memory. Current
check-only checks thresholds, but lifetime enforcement is an execution blocker.

Outputs must be below the approved durable root and outside repository/model/
benchmark/evidence roots with no traversing or reparse path. Part1 permits fresh
only, no resume or auto-retry. Part2 initial is fresh; resume requires an identical
original Full context and strict validation of every completed shard. The context
formula matches original source and uses reviewed expected_hardware without
importing Torch. It cannot measure effective Torch threads/kernel behavior now.
Corrupt/context-conflicting shards fail without edits, deletion, repair or score().
Existing complete artifacts require exact hashes/coverage and a matching merge;
the gate does not recompute official metrics. Part2 resume still needs its own
separate execution authorization, and execution remains unconditionally BLOCKED.

## QA interpretation

Synthetic tests use TEST_ONLY documents and mock the production reader/authority
boundary for positive contract cases; they are not approvals or a production
end-to-end PASS. Windows probes use disposable files and a literal no-model child
to verify existing-file deny-write/delete locks, duplicate executor rejection,
release/failure and exact numeric exit/resource/log receipts. A namespace-insertion
probe deliberately succeeds under file locks, supporting the execution BLOCKED
status. Relevant existing synthetic regression tests remain separate evidence.

C3_FULL_INFERENCE_NOT_AUTHORIZED
