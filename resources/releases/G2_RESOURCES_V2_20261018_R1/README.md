# G2 Wave1 A2 lexical YAML distribution

Original A2 Research Resource Release **G2_RESOURCES_V2_20261018_R1** was completed on **2026-10-18**. Giang approved this limited Git distribution on 2026-10-20 (Option A). The two YAML files are byte-for-byte copies of that approved frozen-v2 release: **25 Teencode + 76 Abbreviation = 101 mapping identities**.

## Scope and authority

This directory distributes lexical YAML and integrity metadata only. It is **not a self-contained A2 approval package** and cannot be passed to load_released_package() as an original package. release_reference.json is new distribution metadata, not the original manifest or approval record.

The official complete A2 authority remains in the externally managed research_evidence_archive/g2_a2_final_release_preparation_20261018/G2_RESOURCES_V2_20261018_R1 archive. Its package_manifest.json, separate A2 approval, Human Review workbooks and full dependency closure are required for full A2 validation. Text-bearing evidence, Raw ViHSD/Canonical Draft data and A3 outputs are intentionally absent here; no authority file was redacted or replaced.

YAML groups are lexical mapping groups, not a replacement for identity-specific canonical casing or reviewed case policy. The original manifest preserves exact canonical/variant forms, 21 DEFAULT_ADAPT mapping decisions, five occurrence-level HOLD_CASE_ONLY records and 83 exclusions. These remain external. Inspecting or loading YAML must not be interpreted as approving new case adaptation, lifting HOLDs or authorizing an official run.

## Inspect and verify

Read the YAML mappings directly and use release_reference.json for filenames and SHA-256 pins. From the repository root in PowerShell, with the project dependency PyYAML installed, run:

```powershell
@'
import hashlib
import json
from pathlib import Path
import yaml

root = Path("resources/releases/G2_RESOURCES_V2_20261018_R1")
ref = json.loads((root / "release_reference.json").read_text("utf-8"))
assert ref["release_id"] == "G2_RESOURCES_V2_20261018_R1"
assert ref["distribution_scope"] == "LEXICAL_YAML_ONLY"
assert ref["external_authority_required"] is True
pins = {
    "teencode_v2_frozen.yaml": ("teencode", 25, "924bd6f03338fc558f20223736e2dc684d89282edb6ab8180f05cb03ff2e70f8"),
    "abbreviation_v2_frozen.yaml": ("abbreviation", 76, "100c847644794dadd9fec0a99bb88b6bd167225138c4dd8055e902c34c576a38"),
}
entries = ref["distributed_resource_files"]
assert len(entries) == 2 and {e["path"] for e in entries} == set(pins)
for entry in entries:
    name = entry["path"]
    phenomenon, count, expected = pins[name]
    raw = (root / name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == entry["sha256"] == expected, name
    cfg = yaml.safe_load(raw.decode("utf-8"))
    assert cfg["version"] == entry["version"] == "v2", name
    assert cfg["status"] == entry["status"] == "frozen", name
    assert cfg["phenomenon"] == entry["phenomenon"] == phenomenon, name
    pairs = [(c, v) for c, variants in cfg["mappings"].items() for v in variants]
    assert len(pairs) == len(set(pairs)) == entry["mapping_identity_count"] == count, name
    print(f"PASS {name}: {count} mapping pairs; SHA-256 {expected}")
assert ref["total_mapping_identities"] == 101
print("YAML bytes/schema/counts verified; external A2 authority NOT validated.")
'@ | python -B -
```

This command checks exact YAML bytes, version/status, phenomena, uniqueness and mapping counts. Its pins identify the already approved snapshot; it does not authenticate a reviewer or replace load_released_package(), the separate A2 approval, external case/HOLD authorities or A3 run authorization. The local .gitattributes disables text conversion for the two immutable YAML files so their bytes also survive a fresh checkout with core.autocrlf=true.

## Original pins and historical behavior

| Original artifact | SHA-256 |
| --- | --- |
| release_package/package_manifest.json | c7b83a537957b3581d8ec6f7afd29e275a04d810e4220bbb289a9fee0d38d215 |
| G2_A2_APPROVAL_20261018_v1.json | a0599adfb40804fe8a2824a7f1df3aa59d9a0f60197cc2000fc1519e74d94d5b |
| release_package/resources/teencode_v2_frozen.yaml | 924bd6f03338fc558f20223736e2dc684d89282edb6ab8180f05cb03ff2e70f8 |
| release_package/resources/abbreviation_v2_frozen.yaml | 100c847644794dadd9fec0a99bb88b6bd167225138c4dd8055e902c34c576a38 |

Original A3 code commit: 7d9e0d08e9b1c93aba30848cdd4eac734452482d. A later Git distribution commit does not retroactively become A3 code provenance. A clone containing these YAML files alone is not independently authorized to rerun Official A3; the full external approval, input, profile and code checks still apply.

Historical configs/perturbations/teencode.yaml and abbreviation.yaml stay frozen-v1. This distribution changes no runtime defaults, detector behavior or production resource-loading code. Historical A1 documents retain their original time-specific NOT_RELEASED statements.

Future Wave2 mappings require separate Human Review, approval and a new release version; never edit these immutable YAML files in place. Wave2 and Official Stage H remain PENDING / NOT_AUTHORIZED. No F–G, Stage H, Builder or inference job is authorized by this directory.
