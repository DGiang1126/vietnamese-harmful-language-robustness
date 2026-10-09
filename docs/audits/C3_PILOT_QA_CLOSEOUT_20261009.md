# C3 Pilot QA Closeout — 2026-10-09

## Scope và quyết định closeout

**PILOT_QA_ONLY — NOT OFFICIAL HUMAN VALIDATION.**

Pilot Human Review Workflow QA đã được Giang nghiệm thu. Checkpoint này ghi nhận
tooling và kết quả kiểm tra để chuẩn bị publication; không công bố nội dung câu, review IDs,
reviewer reasons, workbook cá nhân hoặc machine-specific paths.

- Official Human Validation = **false**.
- Finalization status: `FINALIZED_PILOT_QA_ONLY`.
- Không tạo official benchmark; không chạy Stable Hash, Part 1 Builder hoặc inference.
- Không thay đổi frozen resources, canonical references, human decisions hoặc methodology.
- **Exact continuation point: G2 Resource Assessment.** Pilot QA closeout không
  chứng minh G2 Resource Readiness đã DONE và không cho phép bắt đầu official review.

## Provenance Recovery v2: PASS — Giang đã chấp thuận code publication

Giang đã phê duyệt versioned re-finalization v2. Reconciliation v2 và finalization
v2 đã chạy bằng CLI hiện có; không sửa runtime code hoặc tests trong recovery.

- **v1 historical discrepancy:** exact original adjudication workbook bytes có
  SHA-256 `2e96001a6981996c382ae73061e4c7b882f493f09eae87b804fa96f54f1f397d`
  không tìm thấy trong phạm vi đã điều tra. Nguyên nhân đổi bytes chưa xác định.
  Semantic audit của workbook hiện tại trước recovery PASS.
- **v2 completed input:** SHA-256
  `fdaea6e4655cd934cf477568ec602fab2b129681a32e1975ed59e34dc20fe884`.
  Không tuyên bố đã khôi phục original v1 workbook.
- Reconciliation v2 cần bundle riêng vì workbook Tín chuyển đường dẫn.
  Hash và nội dung independent reviews không đổi; kết quả vẫn 78 consensus /
  2 disagreements. Đường dẫn hiện tại được ghi trong v2 manifest.
- Finalization v2 PASS: 80 unique IDs, 14 immutable fields, 2/2 joint records,
  final partition 78 eligible / 1 uncertain / 1 rejected.
- v1/v2 so sánh theo review_id: tất cả immutable fields, independent decisions/
  reasons, final decisions/reasons, adjudicators/dates và eligible rows đều khớp.
  Cả hai final CSV cũng trùng binary SHA-256.
- 13 v1 artifacts được hash trước/sau recovery và giữ nguyên; 119 protected
  input/resource/canonical/runtime files cũng giữ nguyên. v1 manifest và historical
  paths/hashes không được cập nhật.
- Finalization manifests khác đúng ba leaf fields: relocated Tin input path,
  completed adjudication byte hash và reconciliation manifest hash. Không có
  timestamp fields trong finalization manifests; adjudication dates không đổi.
  Support template v2 có binary fingerprint riêng; không phải thay đổi review.
- **Provenance gate cho code publication đã được giải quyết bằng v2.** Chưa stage,
  commit, push hoặc merge trong recovery task. Giang đã chấp thuận publication
  sau recovery; final pre-publication audit và tests đã PASS. Chỉ sáu files được
  chỉ định thuộc commit; không merge vào Giang trong publication task.

Recovery evidence: `PROVENANCE_RECOVERY_REPORT_PILOT_QA_ONLY.md` và
`provenance_recovery_manifest_PILOT_QA_ONLY.json` thuộc local v2 bundle, không
đưa raw evidence hoặc machine-specific paths vào checkpoint.

| Recovery evidence | SHA-256 |
| --- | --- |
| Report | `6078a6ef895cef8aa89eeb741abc52ea40be978de0d929028d991287ca7afcd3` |
| Recovery manifest | `a5a2289c3c513e7712f3f27f1f534d56a21528303ec3b17b59d5f7c77be8fb9d` |
| Preserved v1 finalization manifest | `618f52cf103d6862101ac08307437140b174481fd5b551dc0655120babee0bbb` |

Checkpoint thuộc code-publication commit; evidence v1/v2 vẫn giữ local và không
được mặc định là đã chia sẻ qua Git. **Exact research continuation point:
G2 Resource Assessment**. Recovery v2 chỉ xử lý provenance của Pilot QA, không
chốt Official Human Validation hay G2 Resource Readiness.

Private local backup: `c3_pilot_qa_publication_evidence_20261009.zip`, SHA-256
`01c6378a13c23087b238684cab300af3d29539b88e675976f50b09a5e37768c4`.
Archive chứa v1/v2 artifacts, current inputs và exact runtime/protocol bytes;
40 payload entries được đối chiếu hashes cùng backup manifest và ZIP integrity
check PASS. Archive không được stage hoặc chia sẻ qua Git. Backup giữ nguyên
historical v1 discrepancy; không chứa bản original adjudication bytes đã mất.

## Kết quả Pilot QA đã nghiệm thu

| Stage | Kết quả |
| --- | --- |
| Sampler | 80 items, 32 sources, 49 phenomenon-level physical positions |
| Sampling policy | `c3-pilot-qa-v1`; seed 20261008; giữ nguyên cả nhóm physical position và alternatives |
| Independent Review | Giang + Tín; 80 items/người |
| Reconciliation | 78 consensus / 2 disagreements; raw agreement 97.5% |
| Joint Adjudication | 2/2 completed; bốn final fields được validate |
| Finalization | 80 total = 78 eligible + 1 uncertain + 1 rejected |
| Eligible subset | Chính xác 78 final eligible rows |
| Completeness | Mỗi review_id có đúng một final decision; không thiếu/duplicate/extra IDs |

Sample phục vụ workflow QA, có coverage chủ đích và giữ mọi Spacing position;
không suy rộng acceptance rate hoặc phân bố labels sang official population.
Sampler đọc review items hiện có, không chạy detectors hay tạo variants mới.

## Tooling và G1 protocol

| File | Chức năng / protocol evidence |
| --- | --- |
| `scripts/c3_prepare_pilot_qa.py` | `sample_groups()`, `coverage_report()`, `generate_qa()`: deterministic QA sampling, immutable IDs/references, complete physical-position groups; G1 §§3–4 |
| `src/data/c3_pilot_review.py` | `import_review()`: exact 18-column schema, 14 immutable fields, 4 reviewer fields, identities/dates, reject formulas; G1 §§4–5, 9 |
| `src/data/c3_pilot_review.py` | `reconcile()`: giữ hai decisions/reasons, consensus giữ cả eligible/uncertain/rejected; G1 §10 |
| `src/data/c3_pilot_review.py` | `import_adjudication()`: đúng disagreement IDs, đủ final fields và hai adjudicators; draft không phải sign-off; G1 §11 |
| `src/data/c3_pilot_review.py` | `finalize_rows()`: explicit consensus/completed joint only, full final evidence và eligible-only partition; G1 §12 |
| `scripts/c3_reconcile_pilot_qa.py` | Explicit CLI paths/identities, input/bundle/code hashes, atomic publication, no overwrite, scope guards |
| `tests/test_c3_prepare_pilot_qa.py` | Determinism, group coverage, immutable references, CSV/workbook integrity, failure/no-overwrite behavior |
| `tests/test_c3_pilot_review.py` | Import/reconciliation/adjudication/finalization, dates, incomplete/invalid evidence, partitions, hashes và no official leakage |

Pilot outputs giữ `validation_status=PILOT_QA_ONLY` và
`official_human_validation=false`. Eligible subset của QA không phải
Human-Approved input cho official builder. Code không dùng predictions,
confidence, model performance hoặc Stable Hash để chọn/duyệt items (G1 §13).

## Branch base, dependencies và historical provenance

- Publication branch: `giang-c3-pilot-qa`.
- Exact base và dependency commit: `92644063c646fc878f2e9ac3b089405199694bed`
  trên `tin-c3-review-tooling`.
- Merge base với `Giang` tại audit:
  `0b1cb73ba985f524b8082d066966c5e47e0d68e4`.
- Reuse `scripts/c3_prepare_review_preview.py` từ dependency commit:
  schema, review IDs, reconstruction, physical grouping và workbook backend.
  Relevant regression tests gồm preview và resource hit matrix.
- Verified environment: Python 3.12.4, openpyxl 3.1.5,
  pytest 8.3.2. Workbook/test dependencies đã có trong hướng dẫn
  export của dependency commit: `python -m pip install openpyxl pyyaml pytest`.
  `requirements.txt` chưa bao gồm openpyxl/pytest; setup cần bước này.
- Cả v1/v2 finalization manifests ghi export-time `head_commit=9264406...`; sampler manifest
  ghi code chưa được commit tại thời điểm export. Các file runtime đã đối chiếu
  exact hashes trước publication. Giữ nguyên historical metadata, không thay
  manifest/final artifacts để gán publication commit.
- Chỉnh sửa phục vụ publication chỉ chuyển integration test từ machine-specific
  path sang explicit environment configuration. Không thay runtime algorithms.
- Trong publication audit, independent workbook của Tín được Giang chuyển sang
  vị trí local mới. SHA-256 tại vị trí mới khớp exact input hash trong finalization
  manifest; independent decisions/reasons và saved reconciliation vẫn khớp.
  Historical paths trong manifests được giữ nguyên, không sửa frozen artifacts.
  CLI kiểm tra strict input paths: rerun bundle lịch sử cần khôi phục vị trí input
  đã ghi, hoặc xuất đợt artifacts mới riêng; không coi relocation là permission
  để bỏ qua provenance guards. v2 đã sử dụng phương án bundle mới và giữ nguyên v1.
  Checkpoint không công bố các local paths.
- SHA-256 là fingerprint của exact bytes tại audit. Line-ending conversion khi
  checkout có thể đổi source byte hashes; không tự sửa historical manifests để
  vượt validation. Đợt export mới phải có provenance và artifacts riêng.

## Input/output SHA-256 — active v2

Các giá trị dưới đây được lấy từ **finalization manifest v2 thực tế** và đối chiếu
với bytes của inputs/outputs hiện có. Chỉ ghi logical roles/portable filenames,
không đưa paths hoặc raw review evidence vào checkpoint.

### Inputs

| Logical role | SHA-256 |
| --- | --- |
| `clean_csv` | `793b8c0a71013c044bc1787d7df7e71a1584480999c0e5ded89f85e58e5fa2c8` |
| `completed_joint_adjudication` | `fdaea6e4655cd934cf477568ec602fab2b129681a32e1975ed59e34dc20fe884` |
| `giang_workbook` | `bbce1cfaa9880402566183b046e9e3c3787fb72db25565f28efd5b92d5778243` |
| `original_full_items` | `a0a31c083a7a2605956af7278124c6fec4124ce61217bf53bf8b3b019b9f10ea` |
| `sample_manifest` | `157694ed72b374d5dbb611d41716bc6642f2117d1ed3de4a46c28b38a7632034` |
| `tin_workbook` | `13fae024a042d573fcb93ba428b25d33dd669ea79b77f21b04cd561ee0cc7583` |

### Reconciliation evidence

| Logical role | SHA-256 |
| --- | --- |
| `reconciliation_manifest` | `75fe592b8fa0939f11bf8db2a1e3d7ebf4272f01c91ae68080391b3e135db2a7` |
| `reconciliation_state` | `196d706c12c55fe1ea3827535322c18d13adf28f37788df0753a2c9779da4352` |

### Final outputs

| Artifact | SHA-256 |
| --- | --- |
| `eligible_subset_PILOT_QA_ONLY.csv` | `2f7895dd644480103403c7e8670b83df286e60b5ace8d651a1b321de7211aafa` |
| `final_decisions_PILOT_QA_ONLY.csv` | `31418eaff38aeb923cc306a0548fa8670dc64721a085028f54a6b60dc0e80ead` |
| `finalization_QA_report_PILOT_QA_ONLY.md` | `58f29da810f2828b28d6e110d3acc1a728b05e8ba82f9463989c0321a64939c6` |
| `reconciliation_summary_PILOT_QA_ONLY.json` | `827db7c0adc5296ec4ecd27cbdec7a7ed1b77fbce0b48e01f7e8a7189265f5ba` |
| `finalization_manifest_PILOT_QA_ONLY.json` (hash kiểm tra riêng; không self-reference) | `0409616ffbbaac1414d0e693871f2af1521ff999e5e919721249c4ce38ad405e` |

### Runtime/protocol provenance từ manifest

| File | SHA-256 |
| --- | --- |
| `docs/c3_sixphenom_human_review_protocol.md` | `a210a723ca8e10f506d7fa83767a94919c0afba16cfbad78964b0d5071b24853` |
| `scripts/c3_prepare_pilot_qa.py` | `77f1e1555b77d4e5567362b625e3157fda28a675f2a52af2eaf32397c69f270e` |
| `scripts/c3_prepare_review_preview.py` | `0fe44f6099f00edd29f6dc7e512f70f25b95ccb4431935e6a4dd52879a137925` |
| `scripts/c3_reconcile_pilot_qa.py` | `303110e85abb215b307949ee3c74ab92c17af3a1377edc6a9178691d4d45e8b5` |
| `src/data/c3_pilot_review.py` | `4da1b206f12902d5130ba88c9e19362577c20d8c815cea04241fd6ba3118a61c` |

## Tests và limitation

Publication verification command:

```text
python -m pytest tests/test_c3_prepare_pilot_qa.py tests/test_c3_pilot_review.py tests/test_c3_prepare_review_preview.py tests/test_c3_resource_hit_matrix.py -q -rs
```

- **146 passed, 6 skipped, 0 failed** trong final pre-publication check sau recovery v2,
  với explicit local evidence configuration.
- 4 preview integration cases và 2 resource-matrix integration cases bị skip do
  thiếu supplied Pilot audit `candidates.csv`. Đây là limitation về input:
  không khẳng định các integration cases bị skip đã được kiểm thử.
- Không chạy lại detectors để bổ sung input và không đưa private fixtures vào Git.
- Real completed-review integration nhận bốn biến môi trường:
  `C3_PILOT_QA_GIANG_WORKBOOK`, `C3_PILOT_QA_TIN_WORKBOOK`,
  `C3_PILOT_QA_GIANG_REVIEWER`, `C3_PILOT_QA_TIN_REVIEWER`.
  Không có configuration thì test skip; nhánh này đã được kiểm tra riêng
  (**1 skipped, 0 failed**). Workbook paths và reviewer identities phải explicit.
- Real sampler integration cũng cần existing full review items/canonical inputs.
  Synthetic tests chạy độc lập với personal review workbooks.
- Recovery v2 đã đối chiếu independent evidence, reconciliation bundle, final
  partitions và SHA-256; v2 được xuất riêng. Không regenerate/overwrite v1 artifacts.
- `git diff --check` và staged whitespace/scope audit phải PASS trước commit.

## Publication boundary và continuation

Chỉ commit hai entry-point scripts, một reusable module, hai test files và
checkpoint này. Personal workbooks, raw/derived review evidence, finalization
artifacts, local intermediate data và caches giữ local; các files ngoài scope
không được stage.

Trước merge vào `Giang`, reviewer cần kiểm tra dependency `9264406` sẽ được
bao gồm, protocol alignment, explicit integration inputs và limitation của sáu
tests bị skip. Commit này không sửa G1 protocol, frozen rules hoặc methodology.

**Tiếp tục tại G2 Resource Assessment**: chốt coverage/resource assessment và
resource-version readiness theo pipeline hiện có trước official sampling/review.
Official full-population export, batching/completeness và official review gates
cần được kiểm tra riêng; không suy ra readiness từ Pilot QA 80 items.
