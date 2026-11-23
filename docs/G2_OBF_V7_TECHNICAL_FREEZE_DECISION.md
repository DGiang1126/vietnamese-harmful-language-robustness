# G2 Obfuscation v7 — Technical Candidate Freeze Decision

Ngày quyết định: **2026-10-25**. Authority: **Giang, qua chỉ thị trực tiếp trong task
G2 Obfuscation — v7 Technical Candidate Freeze**.

Trạng thái: **CURRENT_TECHNICAL_CANDIDATE_FROZEN**. G2 Resource Closure vẫn
**IN_PROGRESS**. Đây là documentation freeze của technical candidate, không phải
Official Resource Release hoặc chuyển default runtime.

## 1. Chỉ định CURRENT duy nhất

Chỉ có **một YAML** được chỉ định là **CURRENT Obfuscation technical resource**:

`configs/perturbations/obfuscation_targets_v7_candidate.yaml`

Authority tương ứng, giữ nguyên sealed bytes:

`data/manifests/g2/obf_pm004_unicode_boundary_authority_v7.json`

| Binding | Exact value |
|---|---|
| Resource ID | `G2_OBF_PM004_UNICODE_BOUNDARY_V7_CANDIDATE_20261025` |
| YAML SHA-256 | `2455553b1fca8ad9d6761bb7ff8ac41c4f874bc7f6fd132e28bbde660f991c99` |
| Authority SHA-256 | `ac1c4e195cc4dcce13e96a47b8833e4e5f699d8679e682efbee878309770ddea` |
| Authority semantic seal | `71a4e35f0218a00e2819d7e72aeed9320a5a697380c6339efc38dd8bd2dd5455` |
| Existing YAML version/status | `v7` / `candidate`, unchanged |
| Existing explicit loader | `src/eligibility/obf_unicode_boundary_candidate.py` |
| Existing explicit CLI | `scripts/run_obf_unicode_boundary_candidate.py --mode obf_pm004_v7_candidate` |

Tài liệu này là designation hiện hành cho **technical-resource governance**.
Những descriptions của resource/version cũ trong historical docs vẫn là evidence
của scope/epoch đó, không phải designation CURRENT thứ hai. Các hằng
`DEFAULT_CONFIG` của module cũ chỉ là defaults trong mode cũ; chúng không bị sửa
hay chuyển sang v7 bởi quyết định này. Không tạo `current.yaml`, alias YAML,
symlink, bản gộp hoặc YAML thay thế.

## 2. Inventory và documented exclusions được giữ nguyên

- **245 canonical identities**: 86 single-token và 159 multi-token identities.
- **2.771 genuine mappings**: **2.518 ACTIVE / 224 HOLD / 29 DISABLED**.
- **23 NOT_APPLICABLE / NA no-form controls**, đếm riêng với mappings.
- Giữ nguyên target IDs, aliases, operator profiles, decisions, reasons, guards,
  source/evidence provenance và các inherited v6/v5/OBF53 payloads.

Giang chấp nhận giữ toàn bộ **224 HOLD / 29 DISABLED / 23 NA controls** làm
**documented exclusions** trong phạm vi freeze. Việc chấp nhận exclusions không
promote mappings, không làm mất restrictions và không biến lexical/technical
approval thành contextual approval.

| Dependency / decision | Frozen disposition |
|---|---|
| PM001 whole-span implementation | Preserved; one whole parent position, one component/operator per variant, longest-first, no nested fallback |
| PM004 v7 scoped Unicode remediation | `PM004_V7_SCOPED_UNICODE_REMEDIATION_PASS`, bounded technical scope |
| PM002 — historical `buồi` technical restriction | **DEFERRED_WITH_EXCLUSIONS**; 9 held forms remain HOLD, including guarded component use |
| PM003 — collision restrictions | **DEFERRED_WITH_EXCLUSIONS**; seven inherited collision HOLDs and all current related exclusions remain enforced |
| Stage C producer/binding and official preprocessing readiness | **PENDING**, not implemented or bound by this freeze |
| Human contextual meaning/label validation | **PENDING_STAGE_J**; no new Human decisions assigned |
| Full historical certification | **PIN_BLOCKED**; historical 3 FAIL / 15 test ERROR from one TC/ABB setup blocker remain disclosed |
| Official release / default runtime authorization | **NOT_AUTHORIZED**, existing flags remain false |

## 3. Exact Draft6680 coverage basis

Coverage QA: **TECHNICAL_SOURCE_COVERAGE_QA_PASS** on exactly **6.680 unique Test
source IDs**, `test_000001`–`test_006680`, using one Canonical Draft view per source.

| Coverage binding | Value |
|---|---|
| Input | `data/interim/canonical_draft_with_source_id.csv` |
| Input SHA-256 | `2e8fe7e9bed40efc1681ba2a77f0f3e5ffaf6b0bd8852546cc8eb77e4beffca8` |
| Text column/domain | `canonical_draft`; caller Draft with internal NFC coordinates only |
| Labels | Existing ViHSD `label`: 0=CLEAN, 1=OFFENSIVE, 2=HATE |
| Technical eligible sources | **1.259**: CLEAN **572**, OFFENSIVE **230**, HATE **457** |
| Eligible whole-parent positions | **1.796** |
| Distinct emitted occurrence variants | **12.479** |

Coverage includes 84 blank draft rows in the denominator; Raw Test was used only
for lineage/label verification, not appended as independent sources. These are
**technical eligible sources**, not Stage-J-approved sources, Final Canonical
References, a Stage H sample, or a frozen Part1 benchmark.

Exact stored evidence is in
`C:/Users/pc/Downloads/task_25_10/G2_OBF_V7_TECHNICAL_SOURCE_COVERAGE_20261025_v1/`:
`OBF_V7_TECHNICAL_SOURCE_COVERAGE_QA.json`, coverage report, per-source/per-label
CSVs, position/variant inventory, exclusion audit, version comparison and SHA
manifest. Freeze Integrity QA records exact evidence hashes; this external
evidence locator is not a runtime dependency.

## 4. Historical/default references remain intentional

| Existing resource path | Role after this decision; keep path/bytes |
|---|---|
| `configs/perturbations/obfuscation_targets_v6_candidate.yaml` | PM001 predecessor, sealed dependency and v6 reproduction |
| `configs/perturbations/obfuscation_targets_v5_candidate.yaml` | Post-lexical predecessor, sealed dependency and v5 reproduction |
| `configs/perturbations/obfuscation_targets.yaml` | Historical OBF53 v4/pre_release, prior scoped technical release and predecessor checks |
| `configs/perturbations/obfuscation_targets_v3_candidate.yaml` | Historical OBF35 candidate and inherited authority/profile validation |
| `configs/perturbations/obfuscation_targets_v2.yaml` | Historical OBF18/frozen M9/A2/A3 reproduction and explicit v2 execution |
| `configs/perturbations/obfuscation_substitution.yaml` | Shared frozen LEET operator mapping; not an alternative CURRENT lexical-target inventory |
| `tests/fixtures/obf53_legacy_20261024/` and `data/manifests/g2/snapshots/` | Immutable fixtures/snapshots and provenance, not competing current resources |

`scripts/05_run_eligibility.py` still defaults Obfuscation to `v1`; explicit v2,
v3_candidate and obf53_prerelease dispatch retain their original resources.
`scripts/05_run_released_eligibility.py` and `src/eligibility/release_audit.py`
retain their frozen authorization/profile contract and v2 dispatch. Dedicated
v5/v6 CLIs retain their mode-specific resources. No default, release record,
authority or runtime is redirected by this documentation freeze.

Some overview documents still name v2/v4 paths, notably `docs/master_pipeline.md`
§16 and `docs/project_structure.md`. Their preserved descriptions must be read
with the scope/version notes here. File Reference Inventory identifies direct
references, indirect imports/dispatch, sealed dependencies, frozen fixtures and
historical documentation. They were audited, not automatically edited.

## 5. Storage/presentation recommendation — no move authorized

Use this decision plus the reference inventory as a **logical catalog**: one
CURRENT v7 resource, followed by historical runtime dependencies, frozen snapshots
and shared operator configuration. Keep all physical paths unchanged now. The v7
loader still validates its predecessor chain; historical does not mean removable.

Before any future physical archival, relocation, rename, deletion or default
migration, obtain a separate approved impact analysis covering direct paths,
transitive imports, SHA/semantic-seal bindings, authority resolution, frozen
release/profile records, external evidence locators and regression/reproduction
entrypoints. Path moves may break integrity checks even when bytes stay equal.
Any future representation of history must preserve traceable original paths and
hashes. No archival copy, relocation, rename, deletion or alias was performed here.

## 6. Stop boundary

Only this new decision document and its audit deliverables are produced. YAMLs,
authorities, v7/v6/v5/OBF53 runtime, Human Review and frozen artifacts remain
unchanged. No Official Resource Release, default activation, Stage H/I/J/C3/C5,
model work, source sampling, Git add/commit/push/reset/clean or resource cleanup.
