> **HISTORICAL AUDIT — 2026-10-08**
>
> Nội dung gốc bên dưới được giữ nguyên làm historical evidence. Các mô tả
> OBF18/v2, `provisional`, F1/F2 remediation blockers, line numbers, readiness
> statuses và proposed next actions phản ánh ngày 08/10/2026, không phải current
> resource status hoặc yêu cầu chạy lại remediation. `PROJECT_STATE.md` là
> historical evidence locator của audit, không phải runtime dependency hiện tại.
>
> Current authority: [Obfuscation v7 Technical Candidate Freeze — 25/10/2026](../G2_OBF_V7_TECHNICAL_FREEZE_DECISION.md).
> V7 vẫn là technical candidate; Stage C PENDING, contextual PENDING_STAGE_J,
> full historical certification PIN_BLOCKED. Audit này không cấp Official
> Release, default activation hay quyền thực hiện Stage H/I/J/C3/C5.

---

# G2 — Obfuscation Technical Readiness Audit (08/10/2026)

**Project:** Vietnamese Harmful Language Robustness Evaluation  
**Reviewer / decision authority:** Giang  
**Milestone:** G2 — Resource Readiness  
**Status:** IN PROGRESS — technical audit findings confirmed; remediation and release QA pending.  
**Scope:** Reuse frozen M9E Obfuscation v2 for Pilot 200; assess readiness for **future new generation**. This audit is not a new Human Review, resource expansion, or official C3 benchmark freeze.

## 1. Confirmed evidence and preserved decisions

- **G2-D1 — CONFIRMED:** Prioritize valid, representative coverage under controlled perturbation constraints. Low candidate coverage alone neither invalidates a resource nor proves readiness. No arbitrary coverage threshold; investigate gaps before proposing expansion.
- **G2-OBF-D1 — CONFIRMED:** Reuse existing v2 resource (18 Human-Reviewed approved lexical targets) and frozen M9E final contextual set on Pilot 200. Do not rerun M9E, overwrite historical artifacts, or assert that 18 targets cover all 6,680 ViHSD test sources. Future resource expansion remains **PENDING**, evidence-driven and versioned.
- `configs/perturbations/obfuscation_targets_v2.yaml` declares `version: "v2"`, `status: "provisional"`, 18 approved lexical targets. This is target-level approval, not automatic contextual approval.
- M9D on Final Canonical Pilot 200: 27 target-bearing sources, 42 physical positions, 330 generated contextual candidate occurrences.
- M9E final: 271 `eligible` contextual occurrences (OBF_SEP 126; OBF_SUB_LEET 62; OBF_MASK 83), frozen at `data/interim/obfuscation_v2_m9e/final/m9e_final_eligible_contextual.csv`.
- Historical Generic C3 Part 1 Builder dry-run recorded in `PROJECT_STATE.md`: 271 input eligible rows -> 169 selected variant rows / 27 source groups; dry-run is not official benchmark freeze. Release status must be reverified before official use.

## 2. Technical findings — independently reproduced by Giang's local code inspection

### F1 — Historical MASK generator does not enforce M9E-refined rule

**Evidence:** `src/perturbations/obfuscation.py`, `mask_variants()`, lines 66–75, currently enumerates `for position in range(len(graphemes))`, including initial grapheme (`position = 0`), and has no minimum-length guard. Giang inspected via PowerShell `Select-String`.

**Authority:** `docs/rules/obfuscation.md` §21 (M9E-refined): replace exactly one **non-initial** grapheme with `*`; preserve the initial grapheme; leave at least 2 visible graphemes; do not change the rest of the sentence. Targets with fewer than 3 graphemes produce no OBF_MASK candidates. Final-grapheme MASK remains a candidate, subject to contextual review.

**Impact:** **BLOCKED for new official MASK generation** with the current helper. **Does not invalidate frozen M9E**: old artifacts were finalized by Human Review and expressly preserved as historical evidence. Never retroactively rewrite frozen files.

**Acceptance criteria before new generation:**
1. Implement and document the **refined** operator in a versioned/backward-compatible way, or explicitly isolate historical behavior used for reproduction; do not silently change historical experimental semantics.
2. Unit tests: `chửi` can propose `c*ửi`, `ch*i`, `chử*`, but not `*hửi`; a two-grapheme target such as `đĩ` must produce no MASK candidates under the refined operator.
3. Test grapheme/NFC handling, no changes outside the matched span, deterministic output and no unintended change to SEP/LEET behavior.
4. Preserve M9D/M9E frozen artifact hashes; proposed variants from a new run are **candidates**, not automatically eligible.

### F2 — Unified runner implicitly uses target-unrestricted Obfuscation mode v1

**Evidence:** `src/eligibility/obfuscation_detector.py` signature, lines 131–135: `mode: str = "v1"`. `scripts/05_run_eligibility.py` line 113: `detect_obfuscation_candidates(df, text_col=args.text_col)` passes no mode. Giang inspected both with PowerShell.

**Authority:** M9D/M9E used explicit `mode="v2"` with exact-token approved target matching. The default `v1` has historical/unrestricted scope and must not be silently treated as approved v2.

**Impact:** **BLOCKED for official unified Obfuscation v2 candidate generation** until mode is explicit and validated. Does not block using already frozen M9E eligible CSV as Part 1 Builder input.

**Acceptance criteria before official unified run:**
1. Make Obfuscation mode explicit for the intended run, preferably as a traceable CLI/config choice; preserve historical v1 behavior for reproduction.
2. Test that official v2 proposals match only the approved target list and that mode/resource/version metadata is traceable.
3. Ensure `text_col` points at the intended validated Final Canonical reference, not an unreviewed Canonical Draft.
4. Regression-test all enabled phenomena, source IDs, labels, positions, and immutable references; do not invoke Stable Hash before Human Validation.

## 3. Readiness gates

| Gate | Assessment | Status |
| --- | --- | --- |
| Reuse frozen M9E 271 eligible rows for the existing Pilot | Evidence established; builder output still requires official QA/freeze | **IN PROGRESS** |
| Freeze an official C3 Obfuscation Part 1 benchmark | Not yet established by this audit | **PENDING** |
| Start **new** official v2 Obfuscation candidate generation | Depends on F1 + F2 remediation and tests | **BLOCKED** |
| Promote provisional v2 target YAML to a formal frozen release | Separate explicit review/release decision | **PENDING** |
| Evaluate representativeness on full 6,680 / expand lexical targets | Requires scoped coverage evidence and separate approval; no full official run authorized by this audit | **PENDING** |

## 4. Recommended next actions and ownership

1. **Giang — audit documentation:** Keep this report on the work branch. Do not alter frozen YAML/CSV, M9D/M9E evidence, or classifier models. **DONE only for issue identification**, not for technical remediation.
2. **Giang — remediation planning (PROPOSED):** After current G2 review, authorize a separate, narrowly scoped code change for F1/F2 with the above acceptance tests. Confirm branch and ownership before implementation; avoid overlap with Tín's HIT/MISS Matrix and Human Review workbook tasks.
3. **Giang + Tín — later QA (PENDING):** Reverify published builder version and its frozen M9E input, assess source-balanced Part 1 output and hashes before declaring official C3 Pilot artifact frozen.
4. **Resource expansion (PENDING):** Wait for measured gaps/coverage evidence rather than modifying 18 approved targets now. Any expansion needs evidence, Human Review, explicit versioning, and an approved benchmark release boundary.

## 5. Audit boundary

No code was modified by this audit. No new variants or Human Review decisions were generated. No existing `DONE / FROZEN` historical milestone is reopened. **G2 remains IN PROGRESS** until readiness decisions and dependent QA are confirmed.
