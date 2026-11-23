# Supplemental complete-code gate for C3 Real Smoke

This additive entrypoint addresses code-pin gaps without modifying the protected
Part1/Part2 runners, authority schemas, readers, metrics, classifier or slow adapter.
It grants no execution permission. All real launch records remain Owner-controlled.

The original Part1 six-file CODE tuple omits both the function-local slow adapter
and `src/data/c3_part1_builder.py`, imported by the shared metrics module. The
Part2 ten-file tuple also omits that builder. Adding a filename to a result hash
map alone would not bind Part1 code to a prospective Owner decision.

Use `scripts/c3_verified_smoke_launch.py` as the proposed launch entrypoint for
either part. A new, separately pinned `c3-complete-code-smoke-launch-v1` record
supplements the existing authority; it does not reinterpret or replace it. The
original runner's real mode still validates all existing model/data/runtime/mode
authority gates. Direct invocation of the original runner does not acquire this
supplemental guarantee and is outside the proposed approved launch procedure.

## Reviewed contract

The supplemental JSON must contain `owner=Giang`, `decision=APPROVED`,
`mode=real-smoke`, `part=part1|part2`, exact run, repository, Git HEAD,
`code_sha256`, `absent_paths`, `execution`, Python version/interpreter, numeric
runtime package pins, original authority references/pins, input/output/durable
roots and the exact `runner_argv`. A Part2 record additionally references its
separate mode-specific Owner approval. The independent CLI pins must agree with
the referenced documents. DRAFT, missing pins, full mode or profile changes fail.

The fixed candidate profile is CPU, batch8, seed42, deterministic algorithms,
FP32/no autocast, slow tokenizer, max128, exact strings without external
normalization/segmentation and sequential model execution. It does not add
normalization, change tokenization, alter sampling or enable official metrics.

`executable_inventory()` statically traverses all repository imports, including
function-local imports. It includes the launcher/gate and package initializers.
Absent namespace initializers and local paths that could shadow external imports
are recorded and checked. Missing local dependencies, new/unpinned dependencies,
changed source or an unsupported relative/dynamic import fail closed. This is a
reviewed Python source closure, not a hash of the Python interpreter or all
installed third-party binaries; those remain under the approved runtime lock.

The executable closure currently contains 11 files for Part1 and 14 for Part2,
including the additive gate/launcher and conservative package initializer pin.
The exact maps must be regenerated and reviewed after any source change. Test
fixtures marked TEST_ONLY never constitute Owner approval.

## Launch lifecycle

Without `--execute`, the CLI checks the supplemental binding only and never
imports a runner/classifier. Its PASS is not a claim that all original runner
authority gates have been executed. The current task produces DRAFT records,
which must fail even this approval check.

For a separately approved future execution, verify the launcher/gate bootstrap
hashes against Giang's independently received record before running it. Start
the launcher with `-I -B -X pycache_prefix=<fresh external cache path>` so source
verification does not rely on existing repository bytecode. Use the exact
reviewed pinned interpreter. The gate's child always uses an isolated process,
`-B`, and a new empty pycache prefix; it passes offline HF flags and keeps the
original script/arguments and authority gates intact.

Execution is reviewed for Windows only. Read handles deny write/delete sharing
for every pinned source and launch/authority document during the child lifetime.
The gate rechecks after acquiring handles and after child completion. It refuses
other operating systems rather than claiming equivalent locks. Keep a single
executor and a quiescent reviewed source tree; do not add package/import-shadow
paths during the run. Runtime packages, hardware, model/data artifacts and
external storage retain their separate prelaunch and original runner gates.

Both parts require a new output below an existing declared durable root and
outside repository/model/benchmark roots. The supplemental gate checks free
disk; the executor still must confirm available commit/RAM and storage semantics.
Part2 retains its existing locks/shards/resume context and durable-root checks.
Part1 retains atomic final publication, one writer and no resume. Source-lock or
original-runner failure stops the attempt; preserve outputs/logs for review.

## Owner actions

Review this new supplemental launch contract and source hashes explicitly before
issuing its final record and independently distributing its SHA-256. Separately
finalize/pin the original Part1 authority, Part2 C1 authority and Part2 real-smoke
mode approval. Bind all final document hashes after their bytes are finalized;
locally computed DRAFT hashes cannot be substituted for independent approval.

Scientific C1 acceptance remains distinct. Full Test Reproduction is supplementary
and PENDING. C3 Real Smoke and Full Inference remain NOT AUTHORIZED until their
specific approvals are actually supplied. This gate supports smoke only; full
inference would require a separately reviewed complete-code execution procedure.
