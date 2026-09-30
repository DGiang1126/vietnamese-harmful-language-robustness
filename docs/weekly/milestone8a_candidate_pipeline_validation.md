# Milestone 8A — Seven-detector Integration Validation

Ngày validation: 2026-09-29. Branch: `Giang`.

Integrated Stage A candidate pipeline pass validation trên controlled synthetic
fixture. Full suite: **265/265 tests pass**, gồm 245 tests cũ và 20 integration
tests mới. Không đánh giá model performance hoặc quyết định Human Review eligibility.

## A. Files changed

- Tạo `tests/fixtures/candidate_pipeline_integration.csv`: controlled input 12 rows.
- Tạo `tests/test_candidate_pipeline_integration.py`: 20 integration tests.
- Cập nhật `scripts/05_run_eligibility.py`: thêm console tổng `Unique candidate sources`.
- Tạo báo cáo này. Không thay đổi detector/operator implementation, frozen configs,
  workbooks, taxonomy, common schema hoặc position ID format.

## B. Integration fixture

Fixture có `source_id`, `canonical_draft`, `label`. IDs `0001`–`0012` là synthetic,
không liên quan source population ViHSD. Labels 0/1/2 chỉ là test inputs, không
phải human-reviewed annotations. Blank text field được pandas đọc thành NaN.

| Source | Controlled case |
|---|---|
| 0001 | `không đẹp ngu chia tay`: một câu trigger đủ 7 phenomena |
| 0002 | Cùng text với 0001, khác source ID/label để kiểm tra lineage và collisions |
| 0003 | Repeated occurrences: `không`, `đẹp`, `ngu`, `chia tay` |
| 0004 | NFC Vietnamese, uppercase, punctuation adjacency, emoji, approved Spacing spans |
| 0005 | NFD representation của text 0004; không normalize fixture trước runner |
| 0006 | URL/mention/hashtag/placeholders only; không có candidate |
| 0007 | Mixed special tokens, lexical text ngoài exclusions, multi-token partial overlap |
| 0008 | Empty CSV field → NaN; không có candidate |
| 0009 | Whitespace-only text; không có candidate |
| 0010 | Multiple spaces, tab/newline trong approved MERGE spans; casing được giữ |
| 0011 | `không` ở source khác; kiểm tra ID không collision |
| 0012 | Repeated `đẹp` xen special tokens; chỉ detect occurrences bên ngoài |

## C. Seven-detector execution

Runner nhận chính xác `teencode abbreviation missing_diacritics keyboard
elongation obfuscation spacing`. Emitted phenomenon của Keyboard là
`keyboard_error`, của Spacing là `spacing_manipulation`.

| Phenomenon | Records | Variants | Unique positions | Unique sources |
|---|---:|---:|---:|---:|
| Teencode | 5 | 20 | 5 | 4 |
| Abbreviation | 6 | 16 | 6 | 5 |
| Missing Diacritics | 29 | 29 | 29 | 9 |
| Keyboard Error | 87 | 87 | 58 | 9 |
| Elongation | 7 | 7 | 7 | 5 |
| Obfuscation | 166 | 473 | 58 | 9 |
| Spacing Manipulation | 30 | 46 | 30 | 7 |
| Combined | **330** | **678** | **193** | **9** |

Combined unique sources được tính trực tiếp bằng source ID, không cộng các
phenomenon pools. Positions có identity riêng theo phenomenon; 193 không phải
193 independent disjoint spans và không phải final eligible E. Counts này chỉ
đặc trưng synthetic fixture, không dùng để chọn benchmark size hoặc suy ra
real-data phenomenon distribution.

Hai runner executions dùng cùng fixture và frozen resources tạo candidate,
phenomenon-count và subtype-count CSVs giống nhau từng byte. Test cũng chạy
detector selection theo thứ tự đảo ngược và xác nhận cùng output. Runner giữ
thứ tự composition hiện tại, không dùng argument order để reorder records.

Ví dụ tái lập, ghi riêng synthetic outputs (không dùng output defaults):

```powershell
python scripts/05_run_eligibility.py `
  --input tests/fixtures/candidate_pipeline_integration.csv `
  --output C:/Users/pc/.codex/tmp/milestone8a-validation/candidates.csv `
  --counts-output C:/Users/pc/.codex/tmp/milestone8a-validation/counts.csv `
  --subtype-counts-output C:/Users/pc/.codex/tmp/milestone8a-validation/subtypes.csv `
  --detectors teencode abbreviation missing_diacritics keyboard elongation obfuscation spacing
```

## D. Schema validation

Mỗi detector và combined output đều có đúng 16 columns, đúng thứ tự:

```text
source_id, canonical_text, label, phenomenon, subtype, position_id,
start_char, end_char, canonical_unit, candidate_variants,
num_candidate_variants, rule_id, eligibility_status, reason_code,
review_note, config_version
```

Không có detector-specific extra columns. CSV round-trip giữ leading-zero source
IDs và empty subtype strings. Tất cả automatic records là `candidate`.

## E. Position/ID validation

- `position_id` vẫn theo `(source_id, phenomenon, start_char, end_char)`.
- Identity → ID và ID → identity đều one-to-one trên combined fixture.
- Repeated occurrences có IDs khác nhau; identical text ở source khác không collision.
- Keyboard `KEY_DUP`/`KEY_IME` và Obfuscation subtype records ở cùng occurrence share ID.
- Common schema không có riêng `record_id`; test tính duy nhất của record qua
  `(position_id, subtype, rule_id)`. Không phát hiện duplicate record keys.
- Candidate overlap được giữ riêng; không resolve occurrence eligibility hoặc
  combine multiple positions ở bước validation này.

## F. Offset validation

Mọi emitted canonical text đúng bằng NFC của source input tương ứng; label không
đổi. Half-open offsets luôn thỏa `canonical_text[start_char:end_char] ==
canonical_unit`, không cắt attached combining marks. Token records có full token
span; approved multi-token Abbreviation/MERGE records chứa full span.

NFC/NFD sources cho cùng text, variants, offsets và metadata sau khi loại source
identity khác nhau. Gọi từng detector với cùng source ID cho NFC và NFD còn xác
nhận IDs giống nhau. Actual spacing/case/punctuation ngoài replacement span được giữ.

## G. Variant/count validation

Mỗi `candidate_variants` decode thành non-empty JSON list of unique strings;
`num_candidate_variants` đúng bằng list length. CLI composition bằng direct
detector composition, không mất/thêm record.

Mọi phenomenon × label và phenomenon × subtype × label summary đều được đối
chiếu độc lập với records thực tế: record count, decoded variant count, unique
position IDs và unique source IDs. Keyboard/Obfuscation subtype position sums
lớn hơn phenomenon-level positions vì share IDs; không cộng subtype counts để
suy ra E. SPLIT alternative variants không làm tăng position count.

Console hiện có đủ input rows, records, variants, unique positions và unique
candidate sources; audit CSVs tiếp tục giữ cả bốn candidate summary measures.

## H. Special-token consistency

Tất cả applicable detectors obey shared excluded spans cho `http://`, `https://`,
`www.`, `@mention`, `#hashtag`, `<URL>`, `<USER>` và approved whitespace/case
variants của placeholders. Special-only row có zero output từ mọi detector.

Không có candidate span overlap excluded span, kể cả một phần. Mixed row vẫn
giữ lexical candidates bên ngoài. Abbreviation `mọi người` và Spacing MERGE
`chia tay` bị loại khi overlap mention/hashtag/URL. Không thêm special-token
syntax hoặc regex policy mới.

## I. Determinism

Candidate ordering, IDs, variants, offsets và cả hai summary CSVs identical
giữa hai lần chạy. Console summaries identical sau khi loại output paths.
Detector calls theo thứ tự đảo ngược không đổi kết quả và không mutate input
DataFrame. Không phát hiện cross-detector state leakage.

## J. Cross-phenomenon checks

| Pair | Preserved family |
|---|---|
| `không → khum` | Teencode |
| `không → ko` | Abbreviation |
| `không → khong` | Missing Diacritics |
| `không → khoong` | Keyboard KEY_IME |
| `đẹp → đẹpp` | Keyboard KEY_DUP |
| `đẹp → đẹpppp` | Elongation |
| `không → kh0ng` | Obfuscation OBF_SUB_LEET |
| `ngu → n.g.u` | Obfuscation OBF_SEP |
| `ngu → ng u` | Spacing SPLIT |
| `chia tay → chiatay` | Spacing MERGE |

Các expected pairs có đúng family ở combined output. Rule IDs/config versions
giữ convention đã triển khai; không redesign taxonomy hoặc provenance.

## K. Protected-resource hashes

SHA-256 trước/sau giống nhau cho **6 frozen YAMLs + 7 Human Review workbooks**.
Các paths dưới đây relative to repository. Excel temporary `~$` lock file không
phải Human Review workbook và không nằm trong snapshot.

| Resource | Unchanged SHA-256 |
|---|---|
| configs/perturbations/abbreviation.yaml | `f302223da5c09ffbf06026b4f147a6a1e7206c4f8506979cf711974d542f2710` |
| configs/perturbations/elongation_targets.yaml | `7d928e513f009ac2eb33904464a684b79a5630d2735eb158d6e8c3eb40331066` |
| configs/perturbations/obfuscation_substitution.yaml | `8383c48a59965b6aaabc531d99f96c2e566a7952feafc62dbbd83b14e704f836` |
| configs/perturbations/spacing_merge.yaml | `5ebaf2ac8ff74f17a574bcd05fcfc95cd45ececddd703be5213f4cfbe2228af8` |
| configs/perturbations/spacing_split_targets.yaml | `e3f58c319a305eebece5913a1f7306c75526d8c026b3189154491378c73d9862` |
| configs/perturbations/teencode.yaml | `de08bfc2d6c475b50e784f0fe6d4d0163aa115891e3d2bd3b28712ceb91fcb7c` |
| data/interim/elongation_target_review.xlsx | `f9cf65bacfe512b2386310d8cb6070813cd76f297c38102d7d39fafd69b5385a` |
| data/interim/elongation_target_review_final.xlsx | `49fed7b4669e7dd7fe837fe197daaa74cfa225306a333f9f80489c828c28d7a6` |
| data/interim/leet_char_mapping_review.xlsx | `cc3417c9f63510ee5be7f67d35425a06d7867e7ec7a6f0dd5581364c3bf7c3fb` |
| data/interim/spacing_target_review.xlsx | `5476b05d8fbed444826d307c952e59454cfc7deeae732db8b20b0e30449b77ef` |
| data/interim/spacing_target_review_final.xlsx | `76bafe3a8da96ce46ece872f6a216e92726e0dbe2ed9bd3ebfc89b2f3bea8076` |
| data/interim/vilexnorm_mapping_vihsd_review.xlsx | `f9e4333df0651eb3b004010a9ca6ef06dd121e40474b03a6672cb9fb003c9609` |
| data/interim/vilexnorm_mapping_vihsd_review_suggested_draft.xlsx | `6cdeeb8307217521b9690588971c4a107302d79b8301829dc3d6c04213a8528e` |

Snapshot cũng xác nhận detector/operator source files và toàn bộ tests cũ không
đổi. Các existing local changes trước Milestone 8A được giữ nguyên; resource
hashes so sánh với đầu milestone, không so sánh với Git HEAD.

## L. Tests added

Dedicated module có **20 integration tests**, tập trung composition, shared
contracts, lineage, ID integrity, special-span interactions, audit reconciliation,
repeat-run determinism và state isolation. Không sao chép toàn bộ unit tests
của từng detector; chỉ dùng frozen resources, không synthetic lexical mappings.

## M. Total tests pass

```text
python -m unittest discover -s tests -v
Ran 265 tests in 36.632s
OK
```

20 tests mới và đủ 245 tests cũ pass. CLI executions chỉ đọc controlled fixtures
(12 rows hoặc 3-row empty/special subset); không đọc canonical 6,680-row dataset.

## N. Integration bugs found/fixed

Không phát hiện integration bug trong phạm vi fixtures: schema, IDs, offsets,
status, JSON serialization, physical counts, exclusions và determinism đều pass.
Thay đổi runner duy nhất là thêm global unique-source total vào console; không
đổi counting logic hoặc output schema. Synthetic pass không thay thế real-data
pilot hoặc Human Review.

## O. Open issues before real-data pilot

- Xác nhận canonical input lineage và technical-preprocessing readiness khi
  chuyển sang real-data pilot; Stage A không tự canonicalize noisy raw sentences.
- Human Review vẫn phải xác nhận canonical references, occurrence/variant
  readability, meaning và label preservation trước official benchmark.
- Chỉ sau eligibility audit mới quyết định feasible sampling size. Raw candidate
  counts không phải final eligible E; không hard-code benchmark size từ fixture.
- Spacing Severity vẫn cần freeze variant choice và resolve overlapping positions
  theo rules đã có; Milestone 8A không chọn official benchmark positions.

Xác nhận: **Candidate ≠ Eligible**; không methodology changes; không frozen
resource modifications; không full 6,680 audit; không commit; không push.
