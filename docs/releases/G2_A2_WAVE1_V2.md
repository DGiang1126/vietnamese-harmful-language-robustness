# G2 Wave1 A2 frozen-v2 lexical configs

Release **G2_RESOURCES_V2_20261018_R1** was approved on **2026-10-18**. On 2026-10-20 Giang approved promoting its exact YAML bytes to the current paths below. This relocates the existing release in Git; it does not create a new A2 release.

| Current path | Identities | Original A2 SHA-256 |
| --- | --- | --- |
| configs/perturbations/teencode.yaml | 25 | 924bd6f03338fc558f20223736e2dc684d89282edb6ab8180f05cb03ff2e70f8 |
| configs/perturbations/abbreviation.yaml | 76 | 100c847644794dadd9fec0a99bb88b6bd167225138c4dd8055e902c34c576a38 |

Total: **25 TC + 76 ABB = 101 identities**, version=v2, status=frozen. There is one current YAML copy per phenomenon. configs/perturbations/.gitattributes disables text conversion for these files, preserving approved bytes on Windows. Historical staging/proposal comments inside the approved YAML are retained verbatim to preserve the release SHA; separate A2 authority establishes the approved status.

## Candidate configuration and official authority

scripts/05_run_eligibility.py loads these paths by default. It now uses v2 lexical candidates and keeps the Stage A candidate schema, candidate status and generic case adaptation. Detection includes expanded mappings and can therefore add overlapping candidate positions. Generic casing can emit surfaces beyond identity-specific reviewed casing; Stage A also does not apply the five occurrence-level HOLD controls. CLI help and runtime messages identify these limitations. These are proposals for review, never Official A2 activation or A3 results.

Full A2 validation still requires the external research_evidence_archive/g2_a2_final_release_preparation_20261018/G2_RESOURCES_V2_20261018_R1 archive: original manifest, separate A2 approval, Human Review authority, 21 DEFAULT_ADAPT decisions, five HOLD_CASE_ONLY occurrences and 83 exclusions. No text-bearing workbooks, Raw/Draft data or approval evidence are distributed here. YAML integrity checks do not replace load_released_package() or independently authorize an official experiment. The released runner and its authority gates are unchanged.

Original A2 manifest SHA-256: c7b83a537957b3581d8ec6f7afd29e275a04d810e4220bbb289a9fee0d38d215.

Original A2 approval SHA-256: a0599adfb40804fe8a2824a7f1df3aa59d9a0f60197cc2000fc1519e74d94d5b.

## Verify current bytes

From the repository root in PowerShell, with the project dependency PyYAML installed:

```powershell
@'
from pathlib import Path
import hashlib
import yaml
pins = {
    "teencode": (25, "924bd6f03338fc558f20223736e2dc684d89282edb6ab8180f05cb03ff2e70f8"),
    "abbreviation": (76, "100c847644794dadd9fec0a99bb88b6bd167225138c4dd8055e902c34c576a38"),
}
for ph, (count, digest) in pins.items():
    p = Path("configs/perturbations") / (ph + ".yaml")
    raw = p.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest
    cfg = yaml.safe_load(raw.decode("utf-8"))
    assert (cfg["phenomenon"], cfg["version"], cfg["status"]) == (ph, "v2", "frozen")
    pairs = [(c, v) for c, vs in cfg["mappings"].items() for v in vs]
    assert len(pairs) == len(set(pairs)) == count
    print(ph, count, digest)
print("YAML integrity only; full A2 authority remains external.")
'@ | python -B -
```

No pipeline, sampling, Builder or classifier job is needed for this check.

## Historical reproducibility

Both frozen-v1 configs remain in Git at **7d9e0d08e9b1c93aba30848cdd4eac734452482d**. That is also the immutable historical A3 code pin. Current config promotion does not rewrite A3 approval/input/output or make this new commit the code used for A3. Historical A1 documents remain unchanged. To recover v1 bytes into a separate temporary directory, avoiding shell text encoding/line-ending conversion:

```powershell
@'
import subprocess, tempfile
from pathlib import Path
root = Path(tempfile.mkdtemp(prefix="g2_historical_v1_"))
subprocess.run(["git", "cat-file", "-e", "7d9e0d08e9b1c93aba30848cdd4eac734452482d:configs/perturbations/teencode.yaml"], check=True)
subprocess.run(["git", "cat-file", "-e", "7d9e0d08e9b1c93aba30848cdd4eac734452482d:configs/perturbations/abbreviation.yaml"], check=True)
for ph in ("teencode", "abbreviation"):
    raw = subprocess.check_output(["git", "show", "7d9e0d08e9b1c93aba30848cdd4eac734452482d:configs/perturbations/" + ph + ".yaml"])
    (root / (ph + ".yaml")).write_bytes(raw)
print(root)
'@ | python -B -
```

Historical v1 Git-blob SHA-256 (byte output of git show, before any Windows checkout conversion):

- teencode: 26a08ae7b34b04c0084f4c271f8b203edae706b4db89e63674a828107aaba2bf.
- abbreviation: b289a6d7384c129eb28c066ea60c7d5dbaa38b59da3719cf817bddb4affa2830.

Historical v1 audits/results must use their pinned historical config snapshot, rather than interpreting current v2 configs as v1. A3 may intentionally reject the new HEAD against its old code pin; never rewrite that pin or bypass the check.

Future resource changes require separate Human Review, approval and a new version. Do not edit the current approved bytes in place to expand Wave2. Wave2 and Official Stage H remain PENDING / NOT_AUTHORIZED.

Relevant QA: the four previous regression suites plus tests/test_current_lexical_configs.py, which checks v2 defaults, candidate-only CLI messaging and historical-v1 recovery.
