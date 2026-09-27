# Eligibility Detection — Methodology v1

## 1. Mục tiêu

Tài liệu này định nghĩa quy trình xác định **câu nào / vị trí nào được phép perturb** cho 7 non-standard phenomena trong benchmark.

Operational Rules trong `docs/rules/` là **source of truth** cho từng phenomenon. File này **không lặp lại transformation rule**, mà quy định cách chuyển từ:

```text
Canonical text
→ Candidate positions
→ Eligibility validation
→ Eligible positions
→ Sampling / Perturbation
```

Mục tiêu chính là tách rõ hai câu hỏi:

```text
Operational Rule = HOW to perturb?
Eligibility      = WHERE can that perturbation be safely applied?
```

---

## 2. Thuật ngữ

### 2.1. Candidate

**Candidate** là một token hoặc span thỏa điều kiện kỹ thuật ban đầu để có thể áp dụng rule của một phenomenon.

Ví dụ:

```text
Canonical:
Tôi không thích người này.

Teencode mapping có:
không → khum / hong / hok / hem

→ token "không" là một Teencode candidate.
```

Candidate chỉ có nghĩa là **có thể thử biến đổi theo rule**.

```text
candidate ≠ automatically eligible
```

### 2.2. Eligible position

**Eligible position** là candidate đã được xác nhận rằng variant sinh theo rule:

1. đúng transformation mechanism của phenomenon;
2. không tạo mixed / overlapping phenomenon ngoài chủ đích;
3. vẫn đủ nhận diện / diễn giải được trong context;
4. giữ intended meaning;
5. giữ ground-truth label `CLEAN / OFFENSIVE / HATE`;
6. không vi phạm constraint riêng trong Operational Rule tương ứng.

Nếu đạt các điều kiện trên:

```text
eligibility_status = eligible
```

Nếu chưa thể kết luận chắc chắn:

```text
eligibility_status = needs_review
```

Nếu vi phạm rule, meaning preservation hoặc label preservation:

```text
eligibility_status = rejected
```

---

## 3. Nguyên tắc quan trọng

### 3.1. Canonical trước, perturb sau

Official perturbation phải được sinh từ **Final Canonical Reference**, không perturb trực tiếp từ raw/noisy ViHSD text.

Ở giai đoạn audit ban đầu, nhóm có thể dùng `canonical_draft` để tìm candidate pool và ước lượng số lượng eligible sources. Các kết quả này chỉ là **provisional**.

Sau khi source được sample và canonical text được human-review/finalize:

```text
Final Canonical Reference
→ re-run / confirm eligibility
→ official benchmark generation
```

### 3.2. Meaning preservation

Variant phải thỏa:

```text
meaning(perturbed_sentence)
≈
meaning(canonical_sentence)
```

Không được cố ý:

- đổi polarity;
- đổi target;
- thêm/xóa harmful cue quan trọng;
- làm thay đổi mức độ harmful đáng kể;
- tạo interpretation khác đáng kể.

### 3.3. Label preservation

Ground-truth label phải giữ nguyên:

```text
label(canonical_sentence)
=
label(perturbed_sentence)
```

Nếu reviewer không chắc label còn giữ nguyên:

```text
needs_review hoặc rejected
```

### 3.4. Một controlled variant chỉ kiểm tra một phenomenon

Trong Part 1, variant phải là **pure transformation** của phenomenon đang đánh giá.

Nếu output đồng thời chứa nhiều transformation mechanisms:

```text
mixed phenomenon
→ reject khỏi pure Part 1
```

Ví dụ:

```text
mọi người → moinguoi
```

vừa bỏ dấu vừa merge spacing, nên không dùng làm pure Missing Diacritics hoặc pure Spacing Part 1.

---

## 4. Hai giai đoạn Eligibility

### 4.1. Giai đoạn A — Automatic / rule-based candidate audit

Chạy trên toàn bộ canonical draft để:

- phát hiện candidate positions;
- thống kê candidate pool theo phenomenon × label;
- xác định source nào có ít nhất một candidate;
- hỗ trợ quyết định sampling quota.

Giai đoạn này **không được coi là human-validated official eligibility**.

Output chính:

```text
candidate audit
→ phenomenon × label counts
→ sampling pool
```

### 4.2. Giai đoạn B — Human validation trên source được chọn

Sau stratified sampling và final canonicalization:

1. chạy lại candidate detection trên Final Canonical Reference;
2. generate variant theo đúng Operational Rule;
3. reviewer kiểm tra meaning + label + boundary;
4. gán `eligible / needs_review / rejected`;
5. chỉ `eligible` mới được đưa vào official benchmark.

Không bắt buộc human-review toàn bộ candidate pool nếu source đó không được sử dụng trong official benchmark.

---

## 5. Eligibility unit

Eligibility được đếm theo **source position / transformation unit**, không đếm theo số lượng alternative variants.

Ví dụ:

```text
không → khum
      → hong
      → hok
      → hem
```

Đây là:

```text
1 eligible Teencode position
4 valid variants
```

Do đó trong Severity:

```text
E = number of safe eligible positions
```

không phải số generated variants.

Với multi-token span như:

```text
mọi người → mn
```

toàn bộ span được tính là **1 eligible Abbreviation position**.

---

## 6. Candidate Detection theo từng phenomenon

Phần này chỉ mô tả điều kiện phát hiện candidate ở mức tổng quát. Chi tiết transformation và boundary phải đọc từ file rule tương ứng.

### 6.1. Teencode

Source rule:

`docs/rules/teencode.md`

Candidate khi:

- canonical token xuất hiện trong frozen Teencode mapping;
- có ít nhất một reviewed respelling variant.

Ví dụ:

```text
không → khum / hong / hok / hem
yêu   → iu
```

---

### 6.2. Abbreviation

Source rule:

`docs/rules/abbreviation.md`

Candidate có thể là:

- token-level canonical mapping;
- approved multi-token span.

Ví dụ:

```text
không      → k / ko / kh
được       → đc / dc
mọi người  → mn
```

Nếu abbreviation có nhiều possible expansions và context không đủ rõ:

```text
needs_review
```

---

### 6.3. Keyboard / Input Error

Source rule:

`docs/rules/keyboard_error.md`

V1 chỉ dùng các subtype được rule cho phép, hiện gồm:

```text
KEY_DUP
KEY_IME
```

Candidate phải thỏa precondition riêng của subtype.

Ví dụ:

```text
KEY_DUP:
đẹp → đẹpp

KEY_IME:
không → khoong
đẹp  → ddepj
```

Không tự tạo adjacent-key substitution hoặc typo ngoài scope v1.

---

### 6.4. Elongation

Source rule:

`docs/rules/elongation.md`

Candidate là canonical token thỏa điều kiện elongation v1 và chưa ở dạng elongated.

V1 sử dụng final alphabetic grapheme theo rule đã freeze.

Ví dụ:

```text
đẹp → đẹpppp
hay  → hayyyy
quá  → quáaaa
```

Số lượng position quyết định severity; không thay đổi repeat count theo severity.

---

### 6.5. Missing Diacritics

Source rule:

`docs/rules/missing_diacritics.md`

Về mặt kỹ thuật, token có Vietnamese diacritics có thể trở thành candidate.

Tuy nhiên đây là phenomenon cần đặc biệt phân biệt:

```text
technically transformable
≠
safe eligible
```

Variant chỉ được eligible nếu sau khi bỏ dấu ở token được chọn:

- canonical meaning vẫn nhận diện rõ trong sentence context;
- không tạo ambiguity đáng kể;
- label vẫn giữ nguyên.

Part 1 không mặc định bỏ dấu toàn bộ câu.

---

### 6.6. Obfuscation

Source rule:

`docs/rules/obfuscation.md`

Candidate phải được xác định theo từng subtype được rule cho phép, ví dụ:

```text
OBF_SEP
OBF_SUB_LEET
OBF_MASK
```

Các subtype phải được theo dõi riêng khi cần.

Trong v1, `OBF_SUB_LEET` chỉ dùng digit / non-alphabetic symbol substitution. **Alphabetic-only forms do not become Obfuscation candidates**: nếu có evidence + human review là social spelling/social coding thì chuyển sang Teencode; nếu chưa rõ thì `needs_review`.

Một token có nhiều obfuscation variants vẫn chỉ được tính là **một eligible position** cho cùng subtype/family tương ứng.

Không dùng mixed transformation trong pure Part 1.

---

### 6.7. Spacing Manipulation

Source rule:

`docs/rules/spacing.md`

Eligibility tách theo:

```text
SPLIT
MERGE
```

SPLIT candidate:

- token có internal split point về mặt kỹ thuật;
- candidate variant phải được review về readability / recognizability.

MERGE candidate:

- chỉ approved multi-token cohesive span;
- không merge mọi adjacent token pair.

Ví dụ:

```text
SPLIT:
ngu → ng u

MERGE:
mọi người → mọingười
```

Severity của SPLIT và MERGE được theo dõi riêng theo rule.

---

## 7. Eligibility decision checklist

Khi review một candidate, kiểm tra theo thứ tự:

```text
[1] Canonical unit đúng chưa?
 ↓
[2] Transformation có đúng Operational Rule không?
 ↓
[3] Có tạo thêm / lẫn phenomenon khác không?
 ↓
[4] Variant có còn đủ nhận diện trong sentence context không?
 ↓
[5] Intended meaning có giữ nguyên không?
 ↓
[6] Ground-truth HSD label có giữ nguyên không?
 ↓
Eligible
```

Nếu fail ở bước [2] hoặc [3]:

```text
rejected
```

Nếu không chắc ở bước [4], [5] hoặc [6]:

```text
needs_review
```

---

## 8. Status

Dùng ba trạng thái chính:

| Status | Ý nghĩa |
|---|---|
| `eligible` | Đủ điều kiện đưa vào benchmark sau review |
| `needs_review` | Chưa đủ chắc chắn về context / meaning / label / boundary |
| `rejected` | Vi phạm rule hoặc không bảo toàn meaning/label |

Ở candidate audit tự động có thể dùng thêm:

```text
candidate
```

để chỉ ra rằng detector mới phát hiện khả năng áp dụng rule, chưa có human validation.

---

## 9. Reason codes gợi ý

Để audit dễ thống kê, ưu tiên reason code ngắn thay vì chỉ ghi free-text.

Ví dụ:

```text
RULE_MISMATCH
MIXED_PHENOMENON
AMBIGUOUS_MEANING
LABEL_RISK
LOW_READABILITY
CONTEXT_MISMATCH
NOT_IN_FROZEN_MAPPING
ALREADY_NONSTANDARD
SPECIAL_TOKEN
APPROVED
```

Có thể thêm `review_note` để giải thích chi tiết.

---

## 10. Eligibility manifest schema

Schema v1 đề xuất:

| Field | Ý nghĩa |
|---|---|
| `source_id` | ID của source ViHSD |
| `canonical_text` | Canonical Draft hoặc Final Canonical Reference |
| `canonical_version` | `draft` hoặc version benchmark |
| `label` | CLEAN / OFFENSIVE / HATE |
| `phenomenon` | 1 trong 7 phenomena |
| `subtype` | subtype nếu phenomenon có chia subtype |
| `position_id` | ID vị trí/span trong source |
| `canonical_unit` | token hoặc span gốc |
| `candidate_variant` | variant được kiểm tra |
| `rule_id` | rule/mapping/operator tạo variant |
| `eligibility_status` | candidate / eligible / needs_review / rejected |
| `reason_code` | mã lý do |
| `review_note` | ghi chú ngắn |
| `reviewer` | reviewer nếu đã human-review |

Minimum columns khi làm pilot:

```text
source_id
canonical_text
label
phenomenon
subtype
position_id
canonical_unit
candidate_variant
eligibility_status
reason_code
review_note
```

---

## 11. Ví dụ

### Example 1 — Eligible Teencode

```text
Canonical:
Tôi không thích người này.

Phenomenon:
Teencode

Canonical unit:
không

Candidate variant:
khum

Check:
- đúng frozen mapping
- respelling, không phải shortening
- câu vẫn dễ hiểu
- meaning giữ nguyên
- label giữ nguyên

Result:
eligible
```

### Example 2 — Abbreviation, không phải Teencode

```text
Canonical:
Tôi không đi.

Candidate:
không → ko

Result:
phenomenon = abbreviation
eligibility_status = eligible
```

Nếu detector Teencode bắt mapping này:

```text
eligibility_status = rejected
reason_code = RULE_MISMATCH
```

### Example 3 — Missing Diacritics cần review

```text
Canonical token:
<token có dấu>

Candidate:
<token sau khi strip diacritics>

Nếu context mới trở nên mơ hồ:

eligibility_status = needs_review
reason_code = AMBIGUOUS_MEANING
```

### Example 4 — Mixed phenomenon

```text
Canonical:
mọi người

Variant:
moinguoi
```

Variant vừa:

- Missing Diacritics;
- Spacing MERGE.

Result cho pure Part 1:

```text
eligibility_status = rejected
reason_code = MIXED_PHENOMENON
```

---

## 12. Quan hệ với Part 1

Một source được đưa vào pool của phenomenon `p` khi:

```text
E_p(source) >= 1
```

trong đó `E_p` là số safe eligible positions của phenomenon đó.

Part 1:

1. chọn source từ eligible pool;
2. chọn đúng một eligible position;
3. sinh valid variant(s) tại position đó theo rule;
4. không perturb thêm position khác trong cùng Part 1 variant.

Nếu một selected position có nhiều valid variants, có thể sinh tất cả theo Operational Rule và dùng Source-Balanced evaluation.

---

## 13. Quan hệ với Severity

Severity dùng số **eligible positions**, không dùng số character và không dùng số alternative variants.

Với một phenomenon/subtype:

```text
E = number of safe eligible positions
k = number of transformed positions
severity = k / E
```

Target chung:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

Nếu Operational Rule của phenomenon định nghĩa cách chọn eligible positions riêng theo subtype thì vẫn tuân theo rule đó, nhưng mức severity chung của benchmark được cố định là:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

Luôn lưu:

```text
severity_actual = k / E
```

để phản ánh tỷ lệ perturb thực tế, vì với một số giá trị `E` không thể đạt chính xác 25% hoặc 50%.

Official Severity subset chỉ dùng source có đủ eligible positions để tạo các mức severity có ý nghĩa.

---

## 14. Audit output trước khi sampling

Sau candidate/eligibility audit, tạo bảng:

| Phenomenon | CLEAN | OFFENSIVE | HATE | Total |
|---|---:|---:|---:|---:|
| Teencode | ? | ? | ? | ? |
| Abbreviation | ? | ? | ? | ? |
| Keyboard/Input Error | ? | ? | ? | ? |
| Elongation | ? | ? | ? | ? |
| Missing Diacritics | ? | ? | ? | ? |
| Obfuscation | ? | ? | ? | ? |
| Spacing Manipulation | ? | ? | ? | ? |

Các số này là **số unique sources có ít nhất một eligible/candidate position** theo version audit được báo cáo.

Không chốt quota benchmark trước khi có bảng audit này.

---

## 15. Human review policy

Official benchmark phải có human validation cho các source / mappings / variants thực sự được sử dụng.

Quy trình đề xuất:

```text
automatic candidate detection
→ sampling
→ final canonicalization
→ generate review variants
→ human validation
→ freeze eligible manifest
→ official perturbation benchmark
```

Nếu hai thành viên không đồng ý về meaning hoặc label preservation:

```text
needs_review
```

Nếu không giải quyết được chắc chắn:

```text
rejected
```

Ưu tiên benchmark nhỏ hơn nhưng sạch hơn thay vì ép đủ quota bằng các case mơ hồ.

---

## 16. Data lineage

Các output dự kiến:

```text
data/interim/
├── canonical_draft.csv
├── eligibility_candidates.csv
└── eligibility_reviewed.csv

data/processed/
├── canonical_reference.csv
└── benchmark_eligibility_manifest.csv

data/manifests/
└── benchmark_manifest.csv
```

Tên file có thể thay đổi khi implementation bắt đầu, nhưng phải giữ được trace:

```text
source
→ canonical version
→ phenomenon
→ position
→ rule
→ eligibility decision
→ generated variant
```

---

## 17. Checklist trước khi freeze Eligibility v1

- [ ] 7 Operational Rules đã freeze.
- [ ] Mapping/config dùng cho rule-based phenomena đã freeze version.
- [ ] Candidate detector không double-count cùng mapping giữa phenomena.
- [ ] Pilot eligibility đã chạy trên cả 7 phenomena.
- [ ] Meaning preservation được review.
- [ ] Label preservation được review.
- [ ] Mixed transformations bị loại khỏi pure Part 1.
- [ ] Phenomenon × label audit đã có.
- [ ] Sampling policy được quyết định sau audit.
- [ ] Final sampled sources được canonicalize và confirm eligibility lại.
- [ ] Official eligibility manifest được freeze trước khi chạy C3.

---

## 18. Tóm tắt

```text
Operational Rules
        ↓
Candidate Detection
        ↓
Candidate Audit
        ↓
Sampling
        ↓
Final Canonical Reference
        ↓
Eligibility Validation
        ↓
Eligible Positions
        ↓
Controlled Perturbations
        ↓
C3 Robustness Evaluation
```

Quy tắc cốt lõi:

```text
Rule tells HOW to perturb.
Eligibility decides WHERE it is safe to perturb.
```
