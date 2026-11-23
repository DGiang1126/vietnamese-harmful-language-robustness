# G2 candidate Git byte portability and scoped runtime

Reference date: 2026-10-27. Scope: TC32/ABB100 v3 candidate, EL51 v2 candidate,
and the existing sealed Obfuscation v7 technical candidate. This is a Git
representation/environment fix, not a resource release or new certification.

## Byte contract

The root `.gitattributes` lists **71 exact paths** with `-text`. Git must
store and check out their existing bytes without newline conversion. This keeps
LF, CRLF and mixed-ending files intact. Do not apply blanket `eol=lf`, format
files, edit SHA constants/seals, or use `core.autocrlf=false` as a substitute
for this repository contract.

The list covers the sealed OBF v7 -> v6 -> v5 -> OBF53/OBF35 chain, its enforced
code/rule/snapshot dependencies, TC/ABB and EL candidate resources/authority,
independent test fixtures, exact Draft6680, and the five already-tracked M9E
finalized evidence artifacts. Unrelated raw/review/generated files are not
authorized for staging by these attributes. The existing nested
`configs/perturbations/.gitattributes` remains unchanged.

Some preexisting tracked files have Git HEAD blob bytes different from their
pinned working bytes even though their status was previously clean. After
attributes take effect, Git can display these byte differences as modifications.
They require explicit path staging to preserve current bytes in the next tree;
attributes alone do not rewrite existing objects. Ordinary `git add` can reuse
the old stat cache: QA reproduced this for all 11 representation-only repairs
(five shared runtime/rule paths, exact Draft6680, five finalized M9E artifacts).
The reviewed proposal therefore uses `git add --renormalize --` on exactly those
tracked paths, followed by comparison of each index blob SHA-256 with its existing
pin. This re-reads the current bytes under `-text`; it does not rewrite working
files or normalize their content. Do not stage by directory/glob or rewrite
historical commits. The implementation QA uses an isolated index/object store and
empty checkouts, leaving the real index unchanged.

QA and the updated exact allowlists are retained outside the repository at:
`C:/Users/pc/Downloads/task_27_10/G2_MINIMAL_GIT_REPRODUCIBILITY_FIX_20261027_v1/`.
Read `G2_MINIMAL_REPRODUCIBILITY_QA.md` and `G2_EXACT_STAGING_PROPOSAL.md` there
before any future staging. These evidence locations are not runtime dependencies.

## Candidate-only runtime

Reference interpreter: **CPython 3.12.4, 64 bit**, Unicode database **15.0.0**.
Other Python/Unicode versions are not certified by this portability QA.

Install the bounded direct dependencies with:

```powershell
python -m pip install -r requirements-g2-candidate.txt
python -B -X utf8 -c "import sys, unicodedata; print(sys.version); print(unicodedata.unidata_version)"
```

The file pins numpy, pandas, PyYAML, regex (extended grapheme processing), pytest
and openpyxl (scoped tests/review tooling). Existing `requirements.txt` remains
the separate broad model/project list. This is not a complete transitive
dependency lock or a claim of full historical environment certification.
Use an isolated environment rather than changing an inference/training environment.

Candidate/scoped tests can run with `python -B -X utf8 -m pytest
-p no:cacheprovider -o pythonpath=tests` and the exact scoped paths in the dated
QA/staging proposal. The explicit test import path supports the existing sibling
import in `test_released_eligibility_audit.py`; without it the clean environment
reports a collection error. No test assertions or historical pins are changed.
Tests may write temporary outputs; they are not read-only production operations.
No full historical suite, official F/G/H/I/J, source coverage rerun, source
sampling, Part1 generation, C3/C5 or model operation is required by this fix.

## Unchanged authority and remaining limits

The CURRENT OBF technical YAML is still
`configs/perturbations/obfuscation_targets_v7_candidate.yaml`, bound to
`data/manifests/g2/obf_pm004_unicode_boundary_authority_v7.json`.
Its exact pins, mappings, whole-span/Unicode guards, default opt-in mode and
permission flags remain unchanged. TC/ABB and EL candidate lifecycle and
contextual restrictions also remain unchanged.

PM002/PM003 stay DEFERRED_WITH_EXCLUSIONS; Stage C stays PENDING; contextual
validation stays PENDING_STAGE_J; full historical certification stays PIN_BLOCKED.
Historical FAIL/ERROR evidence is retained. External 112-case oracle/runners and
archive certification inputs remain external evidence, not newly portable Git
assets. This task does not resolve those scientific/history limitations or
authorize Official Release, default v7 activation, commit or push.
