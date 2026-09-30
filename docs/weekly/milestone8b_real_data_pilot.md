# Milestone 8B — Deterministic Real-data Pilot

Ngày thực hiện: 2026-09-29. Branch: `Giang`. Đây là Stage A pipeline QA trên
200 canonical-draft source rows. Candidate quality chưa được Human Review.

## A. Canonical input lineage

Nguồn duy nhất dùng để sampling:
`data/interim/canonical_draft_with_source_id.csv`.

- Absolute path: `D:/HK1_IUH_22646851_Final/KLTN/vietnamese-harmful-language-robustness/data/interim/canonical_draft_with_source_id.csv`.
- SHA-256: `2e8fe7e9bed40efc1681ba2a77f0f3e5ffaf6b0bd8852546cc8eb77e4beffca8`.
- 6,680 rows; columns: `preprocessing_text`, `canonical_draft`, `label`, `source_id`.
- Text input: `canonical_draft`; label: `label`; ID: `source_id`.
- Source IDs non-null, non-empty, unique; đúng thứ tự `test_000001`–`test_006680`.
- `src/eligibility/vilexnorm_relevance.py::verify_sources()` đối chiếu với official-order
  reference `data/raw/test.csv` (`free_text`, `label_id`): 6,523 exact-text matches,
  **6,680 technical-text matches**, zero mismatches và **6,680 label matches**.
- Reference SHA-256: `864346267ca58d2ab1ea22399704a383d15962002254d5b09bf00cc05ee2ac4e`.
- Source universe có 84 blank canonical texts, không có literal NA-like strings.

Lineage verification đọc universe để xác minh order/labels. Không chạy detectors
trên 6,680 rows. Canonical Draft vẫn là draft, không thay thế Final Canonical
Reference hoặc Human Review về meaning/label.

## B. Pilot sampling method

Sampling unit: **source row**. N = **200**, seed = **42**, không replacement.

```python
selected = source.sample(n=200, replace=False, random_state=42).sort_index()
```

Random membership được chọn từ toàn bộ 6,680 source rows, không lọc theo label,
harmful words, target, mapping, phenomenon hoặc candidate count. `sort_index()`
chỉ giữ original source order sau khi chọn, không thay đổi membership.

Environment: Python 3.12.4, pandas 2.2.2, NumPy 2.0.1. Manifest lưu selected
source IDs, original row numbers, algorithm, seed và runtime versions.

## C. Frozen pilot source count

Đã freeze `data/interim/pilot/pilot_200_sources.csv`: **200 unique source rows**,
đúng ba columns `source_id`, `canonical_text`, `label`. `canonical_text` sao chép
từ `canonical_draft`; không tự lower-case hoặc sửa internal spacing/punctuation.
Detector thực hiện NFC theo contract hiện tại.

Hai lần runner execution chỉ đọc frozen pilot CSV này. Không resample. Pilot
label counts là 169 CLEAN / 8 OFFENSIVE / 23 HATE, là kết quả random sampling,
không phải balanced benchmark design.

Output files:

```text
data/interim/pilot/
├── pilot_manifest.json
├── pilot_200_sources.csv
├── pilot_candidates.csv
├── pilot_summary.csv
└── pilot_review_sample.csv
```

Manifest lưu frozen-source/output hashes. Không overwrite full-audit outputs.

## D. Empty/NaN source behavior

Ba blank canonical-text sources được chọn và giữ nguyên trong frozen list:
`test_001583`, `test_003044`, `test_005400`. Existing runner đọc blank CSV fields
thành NaN; cả ba có zero candidates, không exception và không bị xóa khỏi 200 sources.

Có tổng **4 sources không có candidate**. Source còn lại là `test_000335`, text
`B52 😄`, không trigger frozen technical rules. Zero candidates không phải một
automatic Human Review rejection hoặc final eligibility decision.

## E–H. Combined candidate totals

| Measure | Pilot result |
|---|---:|
| Frozen source rows | 200 |
| Candidate records | **13,109** |
| Candidate variants | **24,661** |
| Unique candidate position IDs | **6,777** |
| Unique candidate sources | **196** |

Position identity có phenomenon, nên tổng 6,777 là số IDs trong các phenomenon
pools, không phải 6,777 disjoint spans hoặc final eligible E. Không cộng subtype
position counts để suy ra phenomenon-level positions. Variants không làm tăng E.

Mọi record dùng đúng common 16-column schema và `eligibility_status=candidate`.
Không có automatic `eligible`, `rejected`, `needs_review`. JSON list lengths,
unique alternatives, offsets, source/label lineage, special-span overlap và record
keys `(position_id, subtype, rule_id)` đã được kiểm tra trên toàn bộ pilot output.

## I–J. Summary and pilot coverage by phenomenon

Coverage = unique candidate sources / **200**, kể cả blank rows trong denominator.
Volume labels chỉ so sánh descriptively trong pilot này: các pools 10–50 positions
được gọi sparse, pool 144 positions moderate, các pools 1,908–2,318 positions high.
Đây không phải threshold/rule eligibility hoặc recommendation thay đổi resource.

| Phenomenon | Sources | Pilot coverage | Positions | Records | Variants | Relative volume |
|---|---:|---:|---:|---:|---:|---|
| Teencode | 29 | 14.5% | 36 | 36 | 117 | sparse |
| Abbreviation | 38 | 19.0% | 50 | 50 | 126 | sparse |
| Missing Diacritics | 192 | 96.0% | 1,908 | 1,908 | 1,908 | high |
| Keyboard Error | 196 | 98.0% | 2,311 | 4,217 | 4,217 | high |
| Elongation | 102 | 51.0% | 144 | 144 | 144 | moderate |
| Obfuscation | 196 | 98.0% | 2,318 | 6,744 | 18,131 | high |
| Spacing Manipulation | 8 | 4.0% | 10 | 10 | 18 | sparse |

| Phenomenon | Subtype | Sources | Coverage | Positions | Records | Variants |
|---|---|---:|---:|---:|---:|---:|
| Keyboard | KEY_DUP | 196 | 98.0% | 2,309 | 2,309 | 2,309 |
| Keyboard | KEY_IME | 192 | 96.0% | 1,908 | 1,908 | 1,908 |
| Obfuscation | OBF_SEP | 196 | 98.0% | 2,287 | 2,287 | 6,861 |
| Obfuscation | OBF_SUB_LEET | 195 | 97.5% | 2,139 | 2,139 | 3,715 |
| Obfuscation | OBF_MASK | 196 | 98.0% | 2,318 | 2,318 | 7,555 |
| Spacing | SPLIT | 7 | 3.5% | 8 | 8 | 16 |
| Spacing | MERGE | 2 | 1.0% | 2 | 2 | 2 |

`pilot_summary.csv` chứa cả rollups và subtype rows. `summary_level` phân biệt
`phenomenon`/`subtype`; blank subtype ở rollup không phải subtype mới.

## K. Candidate density

Các ratios dùng candidate sources/physical positions của đúng pool, không dùng
200 làm denominator của density. CSV giữ 6 decimal places, bảng làm tròn 3.

| Pool | Records/candidate source | Positions/candidate source | Variants/position |
|---|---:|---:|---:|
| Teencode | 1.241 | 1.241 | 3.250 |
| Abbreviation | 1.316 | 1.316 | 2.520 |
| Missing Diacritics | 9.938 | 9.938 | 1.000 |
| Keyboard rollup | 21.515 | 11.791 | 1.825 |
| KEY_DUP | 11.781 | 11.781 | 1.000 |
| KEY_IME | 9.938 | 9.938 | 1.000 |
| Elongation | 1.412 | 1.412 | 1.000 |
| Obfuscation rollup | 34.408 | 11.827 | 7.822 |
| OBF_SEP | 11.668 | 11.668 | 3.000 |
| OBF_SUB_LEET | 10.969 | 10.969 | 1.737 |
| OBF_MASK | 11.827 | 11.827 | 3.259 |
| Spacing rollup | 1.250 | 1.250 | 1.800 |
| SPLIT | 1.143 | 1.143 | 2.000 |
| MERGE | 1.000 | 1.000 | 1.000 |

Obfuscation có volume variants lớn nhất do SEP/LEET/MASK alternatives tại cùng
token. Keyboard records lớn hơn positions do subtype sharing. Missing Diacritics
và các character-level rules có candidate-source coverage cao. Spacing có pool
nhỏ và chỉ đúng frozen targets/spans. Các quan sát này chỉ mô tả workload QA;
không đo robustness performance, semantic validity hoặc model behavior.

## L. Source-level phenomenon overlap

Mỗi source được đếm theo số distinct phenomena có ít nhất một candidate.

| Distinct phenomena | Source count |
|---|---:|
| 0 | 4 |
| 1 | 0 |
| 2 | 4 |
| 3 | 76 |
| 4+ | 116 |
| Total | 200 |

Common exact combinations:

| Combination | Sources |
|---|---:|
| Keyboard + Missing Diacritics + Obfuscation | 76 |
| Elongation + Keyboard + Missing Diacritics + Obfuscation | 69 |
| Abbreviation + Elongation + Keyboard + Missing Diacritics + Obfuscation + Teencode | 16 |
| Abbreviation + Elongation + Keyboard + Missing Diacritics + Obfuscation | 7 |
| Abbreviation + Keyboard + Missing Diacritics + Obfuscation | 6 |
| Abbreviation + Keyboard + Missing Diacritics + Obfuscation + Teencode | 5 |
| Elongation + Keyboard + Missing Diacritics + Obfuscation + Teencode | 5 |

Manifest lưu đủ 14 combinations, gồm zero-phenomenon group. Hai sources trigger
đủ 7 phenomena. Không resolve cross-phenomenon/position overlap ở bước này.

## M. Manual-review sample

Sampling physical positions riêng theo phenomenon, tối đa 20 positions. Seed
42 với `random.Random`, position pool sort theo ID. Trước hết giữ representation
cho available subtypes (ưu tiên subtype có ít supporting positions); sau đó fill
uniformly without replacement tới 20. Đây là review sampling, không thay đổi
unbiased 200-source pilot sampling.

Sau khi chọn position, giữ **mọi candidate subtype record và mọi variant** tại
position đó. Review CSV có một row/variant, `variant_index` 1-based trong record.

| Phenomenon | Available positions | Sampled positions | Sampled sources | Records included | Variant review rows |
|---|---:|---:|---:|---:|---:|
| Teencode | 36 | 20 | 18 | 20 | 65 |
| Abbreviation | 50 | 20 | 18 | 20 | 52 |
| Missing Diacritics | 1,908 | 20 | 18 | 20 | 20 |
| Keyboard | 2,311 | 20 | 18 | 39 | 39 |
| Elongation | 144 | 20 | 20 | 20 | 20 |
| Obfuscation | 2,318 | 20 | 20 | 56 | 153 |
| Spacing | 10 | **10 (all)** | 8 | 10 | 18 |
| Total across phenomenon pools | | **130** | **79 unique** | **185** | **367** |

Useful subtype representation:

- Keyboard: 20 KEY_DUP positions, 19 KEY_IME positions (share physical IDs).
- Obfuscation: 20 MASK positions, 19 SEP positions, 17 LEET positions.
- Spacing: toàn bộ 8 SPLIT và 2 MERGE positions.

Mọi `perturbed_preview` được xây đúng bằng `canonical_text[:start_char] +
candidate_variant + canonical_text[end_char:]`. Prefix/suffix ngoài intended
span giữ nguyên; không tạo Severity combinations.

`human_status`, `human_reason`, `reviewer`, `review_date` đều blank. Review sample
không phải Human Review completion và không tự chuyển candidate thành eligible.

## N. Determinism

- Frozen pilot source CSV hash không đổi qua hai runs; selected IDs không resample.
- Raw candidate CSV, runner phenomenon × label counts và subtype counts giống
  nhau từng byte giữa hai lần chạy trên frozen CSV.
- Final rollups/density và review selection/variant rows tái lập deterministically.
- Manifest lưu source/frozen/output hashes, algorithm, versions, selected IDs và seed.
- CSV encoding là UTF-8 BOM. Source/summary/review CSV dùng LF; raw candidates
  giữ CRLF default của existing runner. Điều này không ảnh hưởng byte determinism.

Lệnh rerun, ghi vào thư mục output mới thay vì overwrite frozen/review files:

```powershell
python scripts/05_run_eligibility.py `
  --input data/interim/pilot/pilot_200_sources.csv `
  --text-col canonical_text `
  --output C:/Users/pc/.codex/tmp/milestone8b-validation/rerun_candidates.csv `
  --counts-output C:/Users/pc/.codex/tmp/milestone8b-validation/rerun_counts.csv `
  --subtype-counts-output C:/Users/pc/.codex/tmp/milestone8b-validation/rerun_subtypes.csv `
  --detectors teencode abbreviation missing_diacritics keyboard elongation obfuscation spacing
```

## O. Real-data runtime bugs

Không phát hiện runtime/integration bug trong 200-source pilot. Không thay đổi
production code, không expand/prune resources hoặc điều chỉnh rules từ observed
counts. Technical checks pass không chứng minh variants giữ meaning/label;
367 review rows vẫn cần human inspection.

## P. Protected-resource hashes

SHA-256 trước/sau khớp cho **6 frozen configs và 7 Human Review workbooks**.
Manifest chứa đầy đủ `protected_resources_sha256_before` và
`protected_resources_sha256_after`, với `protected_resources_unchanged=true`.
Excel temporary lock file `~$...` không phải review workbook.

Snapshot cũng xác nhận canonical input, official test reference, toàn bộ source
code/scripts và existing tests không thay đổi. Existing local work trước
Milestone 8B được giữ nguyên; hashes so với đầu milestone, không so với Git HEAD.

## Q. Tests if code changed

Không có production-code change hoặc bug fix, nên không thêm regression tests
và không rerun unit suite trong Milestone 8B. Latest full-suite result ở 8A là
265/265 pass. Bước này chạy pilot-specific quality checks trên saved outputs:
200 sources, ID integrity, source membership, exact schema, JSON/counts, NFC/
offsets, statuses, exclusions, preview boundaries, summary reconciliation,
review completeness và deterministic rerun.

Xác nhận: đúng **200 sources**, **seed 42**, source-level sampling, source list
frozen, đủ **7 detectors**, **Candidate ≠ Eligible**. Không Human Review
auto-labeling, classifier/normalizer inference, model evaluation, Macro-F1,
resource expansion/pruning, methodology change, full 6,680 audit, commit hoặc push.
