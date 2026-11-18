# Teencode / Social Spelling — Operational Rules v1

Working TC32 `v4/candidate` (chờ Giang acceptance): operational mappings ở `configs/perturbations/teencode.yaml`,
authority/provenance ở `data/manifests/g2/tc_abb_candidate_authority_v4.json`, được
loader kiểm tra SHA trước parse. Xem [candidate contract](tc_abb_wave2_candidate.md).
Đây là candidate configuration, chưa cấp quyền official release/contextual eligibility.
TC32 identities/mechanics giữ nguyên; chỉ đổi version/ref envelope chung với ABB135.
Baseline v3 vẫn load độc lập. Xem [v4 receipt](../releases/G2_TC_ABB_READY35_CANDIDATE_V4.md).

> **Revision 2026-09-27:** alphabetic-only social respelling/social coding được ưu tiên về Teencode thay vì Obfuscation `SUB_ALPHA`. Ví dụ `vô → zô` là Teencode candidate nếu có evidence + human review; chưa tự động thêm vào frozen mapping.

## 1. Definition

Trong phạm vi đề tài, **Teencode / Social Spelling** được định nghĩa là hình thức **cố ý viết lại (intentional respelling)** một từ canonical thành một cách viết phi chuẩn thường gặp trong giao tiếp mạng xã hội, trong đó **lexical meaning và ground-truth label vẫn được giữ nguyên**.

Teencode trong đề tài tập trung vào **respelling / social spelling**, không dùng tiêu chí “khó đọc” hay “dễ đọc” làm tiêu chí phân loại chính vì tiêu chí này mang tính chủ quan.

Về mặt operational, Teencode được hiểu là **structure-breaking social spelling / social coding**: variant không còn chỉ là phiên bản rút gọn giữ lại cấu trúc chính tả của canonical form, mà làm thay đổi representation của từ theo convention mạng xã hội.

Sau khi chuẩn hóa **chỉ để so sánh cấu trúc** (lowercase + bỏ dấu tiếng Việt + bỏ khoảng trắng đối với multi-token span), một mapping có xu hướng thuộc Teencode khi:

- variant không thể tạo chỉ bằng deletion/compression từ canonical;
- hoặc variant làm mất **initial anchor** của canonical;
- hoặc variant đưa vào/thay bằng ký tự alphabet mới không có trong structural skeleton;
- và mapping có căn cứ là social spelling / social coding, không phải lỗi gõ ngẫu nhiên.

Việc chuẩn hóa này **chỉ dùng để phân định taxonomy**, không phải preprocessing đầu vào cho mô hình.

Ví dụ:

- `không` → `khum`
- `không` → `hong`
- `không` → `hok`
- `không` → `hem`
- `yêu` → `iu`

Teencode được xem là một **surface-form variation**, không phải thay đổi semantic meaning.

---

## 2. Boundary với Abbreviation

Teencode và Abbreviation có thể rất giống nhau ở output string, vì vậy benchmark phân biệt hai phenomenon dựa trên **transformation mechanism từ canonical form**, không dựa đơn thuần vào việc variant trông “lạ”, “ngắn”, “dễ đọc” hay “khó đọc”.

### 2.1. Abbreviation

Nếu biến thể chủ yếu được tạo bằng **deletion / compression** nhưng vẫn bảo toàn structural skeleton của canonical form thì được xếp vào **Abbreviation / Orthographic Shortening**.

Operational test:

1. lowercase;
2. bỏ dấu tiếng Việt;
3. bỏ khoảng trắng nếu canonical là multi-token span;
4. kiểm tra variant normalized có phải **subsequence theo đúng thứ tự** của canonical normalized hay không;
5. kiểm tra variant vẫn giữ **initial anchor** của canonical.

Nếu thỏa hai điều kiện cuối và transformation không thuộc phenomenon khác, mapping là **Abbreviation Candidate**.

Ví dụ:

- `làm → lm`
- `nhiều → nhìu`
- `cười → cừi`
- `muốn → mún`
- `người ta → ngta`

Đây đều là shortening/compression giữ lại skeleton chính tả theo taxonomy vận hành của đề tài.

Ví dụ:

- `không` → `k`
- `không` → `ko`
- `không` → `kh`
- `mọi người` → `mn`
- `được` → `đc`

### 2.2. Teencode

Nếu variant **phá structural skeleton** của canonical form thay vì chỉ rút gọn nó, và mapping có căn cứ là social spelling / social coding, thì được xếp vào **Teencode**.

Các dấu hiệu chính:

- mất initial anchor;
- thêm/thay bằng ký tự alphabet mới;
- thay đổi thứ tự skeleton;
- không thể giải thích chỉ bằng deletion/compression.

Ví dụ:

- `không → hong`: `khong → hong` là subsequence nhưng mất initial anchor `k`;
- `không → khum`: có cấu trúc mới, không phải pure deletion;
- `không → hok`, `không → hem`;
- `yêu → iu`: `yeu → iu` không phải subsequence giữ initial;
- `vợ → vk`: `k` không có trong skeleton `vo`;
- `với → vs`: `s` không có trong skeleton `voi`.

Structure-breaking **không tự động đồng nghĩa với Teencode**. Nếu mapping có thể là typo/error hoặc không có evidence social usage, đặt `uncertain / needs_review`.

### 2.3. Boundary Rule v1

Boundary chính thức dùng **structural comparison**.

Với canonical `C` và variant `V`, tạo structural form:

```text
S(x) = lowercase
     + remove Vietnamese diacritics
     + remove whitespace for multi-token span
```

Sau đó:

```text
Nếu S(V) là subsequence theo đúng thứ tự của S(C)
VÀ S(V) giữ initial anchor của S(C)
→ Abbreviation / Orthographic Shortening Candidate

Nếu không thỏa điều trên
VÀ mapping có evidence là social spelling / social coding
→ Teencode Candidate

Nếu không chắc transformation thuộc social spelling hay lỗi/biến thể khác
→ uncertain / needs_review
```

Ví dụ quyết định:

| Mapping | Structural comparison | Phenomenon |
|---|---|---|
| `làm → lm` | `lam → lm`: subsequence + giữ `l` | Abbreviation |
| `nhiều → nhìu` | `nhieu → nhiu`: subsequence + giữ `n` | Abbreviation |
| `cười → cừi` | `cuoi → cui`: subsequence + giữ `c` | Abbreviation |
| `tiếp → típ` | `tiep → tip`: subsequence + giữ `t` | Abbreviation |
| `muốn → mún` | `muon → mun`: subsequence + giữ `m` | Abbreviation |
| `điểm → đỉm` | `diem → dim`: subsequence + giữ `d` | Abbreviation |
| `người → ngừi` | `nguoi → ngui`: subsequence + giữ `n` | Abbreviation |
| `hiểu → hỉu` | `hieu → hiu`: subsequence + giữ `h` | Abbreviation |
| `buồn → bùn` | `buon → bun`: subsequence + giữ `b` | Abbreviation |
| `tuổi → tủi` | `tuoi → tui`: subsequence + giữ `t` | Abbreviation |
| `người ta → ngta` | `nguoita → ngta`: subsequence + giữ `n` | Abbreviation |
| `không → hong` | `khong → hong`: subsequence nhưng mất initial `k` | Teencode |
| `yêu → iu` | `yeu → iu`: không phải structure-preserving deletion | Teencode |
| `vợ → vk` | `vo → vk`: có `k` mới | Teencode |
| `với → vs` | `voi → vs`: có `s` mới | Teencode |

Mỗi mapping sau khi freeze chỉ được thuộc **một phenomenon duy nhất** để tránh double-counting.

Ví dụ với canonical `không`:

```text
k         → Abbreviation
ko        → Abbreviation
kh        → Abbreviation

khum      → Teencode
hong      → Teencode
hok       → Teencode
hem       → Teencode

khong     → Missing Diacritics
khoong    → Keyboard / Input Error
k.h.ô.n.g → Obfuscation
```

### 2.4. Boundary với Obfuscation alphabetic-only

Trong taxonomy v1, **alphabetic-only substitution không còn là một subtype của Obfuscation**.

Nếu variant chỉ dùng alphabetic characters và có evidence là social spelling / phonetic respelling / social coding, sau human review nó thuộc:

```text
Teencode
```

Ví dụ:

```text
vô → zô
→ Teencode candidate nếu có evidence + human review
```

Một alphabetic-only pair như:

```text
địt → djt
```

cũng không được mặc định là Obfuscation. Nếu evidence cho thấy đây là social coding và reviewer chấp nhận thì có thể là Teencode; nếu chưa đủ căn cứ:

```text
needs_review
```

Ngược lại, Obfuscation v1 giữ các mechanism có dấu hiệu surface rõ:

```text
không → kh0ng
→ OBF_SUB_LEET

địt → đ.ị.t
→ OBF_SEP

địt → đ*t
→ OBF_MASK
```

**Lưu ý:** ví dụ `vô → zô` trong rules chỉ minh họa taxonomy; mapping này chưa tự động thuộc frozen `teencode.yaml` nếu chưa qua evidence + Human Review.

---

## 3. Transformation Unit

Đơn vị biến đổi chính của Teencode ở phiên bản v1 là:

- **token**

Phiên bản v1 chỉ sử dụng **token-level transformation**.

Lý do:

- dễ xác định eligibility;
- dễ kiểm soát meaning preservation;
- dễ trace source → position → variant;
- hạn chế overlap giữa các phenomenon;
- đơn giản hơn cho Part 1 và Severity.

**Multi-token Teencode không được sử dụng trong v1.**

Nếu sau này cần mở rộng sang multi-token mapping, phải cập nhật lại Operational Rules và implementation.

---

## 4. Eligibility

Một token được xem là **eligible cho Teencode** khi thỏa tất cả các điều kiện sau:

1. Token đang ở dạng canonical.
2. Canonical token tồn tại trong Teencode mapping đã được nhóm review/freeze.
3. Có ít nhất một Teencode variant hợp lệ thuộc cơ chế **respelling**, không phải shortening.
4. Việc thay thế giữ nguyên lexical meaning trong context.
5. Ground-truth label `CLEAN / OFFENSIVE / HATE` không thay đổi.
6. Variant phù hợp với context của câu.
7. Transformation không cố ý tạo thêm phenomenon khác.
8. Mapping không thuộc Abbreviation, Missing Diacritics, Keyboard/Input Error, Obfuscation hoặc Spacing Manipulation.

Nếu không chắc một token/variant thuộc Teencode hay phenomenon khác:

```text
status = uncertain
```

và không tự động đưa vào official benchmark.

---

## 5. Transformation Rule

Với một eligible canonical token `c`, lấy các Teencode variants hợp lệ từ mapping:

```text
V(c) = {v1, v2, ..., vn}
```

Mỗi variant được tạo bằng cách:

1. chọn đúng một eligible position;
2. thay canonical token tại vị trí đó bằng một Teencode variant;
3. giữ nguyên các thành phần còn lại của câu.

Ví dụ:

Canonical:

`Tôi không thích người này`

Selected token:

`không`

Teencode variants:

- `Tôi khum thích người này`
- `Tôi hong thích người này`
- `Tôi hok thích người này`
- `Tôi hem thích người này`

Ở **Part 1 — Single-position Robustness**, chỉ thay đúng một selected eligible position trong câu.

---

## 6. Mapping Construction Policy

Teencode mapping chính thức **không được tạo ngẫu nhiên**.

Mapping được xây theo quy trình:

```text
Nguồn / corpus / từ điển / tài liệu liên quan
→ thu thập candidate variants
→ nhóm curate
→ human review
→ freeze mapping dùng cho benchmark
```

Nguồn candidate có thể đến từ:

- Vietnamese lexical normalization resources;
- social-media corpora;
- normalization lexicons;
- paper/tài liệu liên quan;
- candidate do nhóm đề xuất nhưng phải được review trước khi sử dụng.

### Decision v1

**Không dùng duy nhất một nguồn bắt buộc.**

Nhóm sẽ:

1. tổng hợp candidate từ nhiều nguồn có căn cứ;
2. curate lại theo taxonomy của đề tài;
3. loại overlap với phenomenon khác;
4. human-review các mapping thực sự được dùng;
5. freeze mapping trước official benchmark.

---

## 7. Frequency / Popularity Policy

Phiên bản v1 **không đặt minimum frequency threshold cứng**.

Ví dụ, không có rule kiểu:

```text
variant phải xuất hiện >= 20 lần
```

Lý do:

- chưa có một corpus duy nhất đại diện cho toàn bộ Vietnamese social media;
- threshold tự đặt có thể mang tính tùy ý;
- mục tiêu nghiên cứu là controlled robustness benchmark, không phải ước lượng độ phổ biến dân số.

Một variant có thể được giữ nếu:

1. có căn cứ hợp lý;
2. đúng boundary Teencode;
3. được nhóm review;
4. giữ meaning trong context;
5. giữ ground-truth label.

Frequency nếu có chỉ được dùng như **evidence hỗ trợ**, không phải điều kiện bắt buộc.

---

## 8. Variant Review Policy

Không tự động coi mọi cách viết nghe giống canonical word là Teencode variant hợp lệ.

Ví dụ với canonical `không`, các candidate như:

- `hông`
- `hăm`
- `hơm`

phải được **review từng variant** trước khi thêm vào mapping chính thức.

### Decision v1

Không mặc định:

```text
hông, hăm, hơm
→ đều thuộc không
```

Thay vào đó, từng candidate phải qua kiểm tra:

1. có thực sự được dùng với meaning tương đương `không` hay không;
2. có phù hợp với context benchmark hay không;
3. có làm thay đổi sắc thái/meaning đáng kể không;
4. có overlap với phenomenon khác không.

Variant chỉ được đưa vào mapping chính thức nếu qua review.

---

## 9. Case Handling

### 9.1. Eligibility Matching

Eligibility matching ở v1 được thực hiện **case-insensitive**.

Ví dụ:

```text
không
Không
KHÔNG
```

đều có thể được phát hiện là canonical token nếu phù hợp với mapping.

### 9.2. Variant Generation

Khi sinh variant, implementation nên cố gắng giữ capitalization tương ứng với vị trí gốc.

Ví dụ:

```text
không → khum
Không → Khum
KHÔNG → KHUM
```

### Decision v1

```text
matching
→ case-insensitive

generation
→ preserve capitalization when possible
```

---

## 10. Allowed Variants

Teencode variants phải đến từ mapping được nhóm review/freeze trước khi chạy official benchmark.

### Mapping draft v1

| Canonical | Teencode variants |
|---|---|
| không | khum, hong, hok, hem |
| yêu | iu |

Các mapping sau **không thuộc Teencode**:

- `không → k`
- `không → ko`
- `không → kh`

Các mapping này thuộc **Abbreviation**.

Mapping chính thức được lưu tách khỏi methodology tại:

```text
configs/perturbations/teencode.yaml
```

Ví dụ:

```yaml
không:
  - khum
  - hong
  - hok
  - hem

yêu:
  - iu
```

---

## 11. Invalid Cases

Không tạo Teencode perturbation trong các trường hợp sau.

### 11.1. Structure-preserving shortening

Các mapping sau **không thuộc Teencode**:

- `không → k`
- `không → ko`
- `được → đc`
- `làm → lm`
- `nhiều → nhìu`
- `cười → cừi`
- `tiếp → típ`
- `muốn → mún`
- `điểm → đỉm`
- `người → ngừi`
- `hiểu → hỉu`
- `buồn → bùn`
- `tuổi → tủi`
- `người ta → ngta`

Theo taxonomy vận hành của đề tài, các mapping này thuộc **Abbreviation / Orthographic Shortening** vì structural form của variant là subsequence giữ initial anchor của canonical form.

Ngược lại, `không → hong` vẫn thuộc Teencode vì mất initial anchor, còn `vợ → vk` và `với → vs` đưa vào ký tự mới không có trong canonical skeleton.

### 11.2. Missing Diacritics

Ví dụ:

`không → khong`

Thuộc **Missing Diacritics**.

### 11.3. Keyboard / Input Error

Ví dụ:

`không → khoong`

Thuộc **Keyboard / Input Error** nếu được tạo theo rule lỗi nhập liệu.

### 11.4. Obfuscation

Obfuscation v1 dùng explicit non-alphabetic surface mechanisms, ví dụ:

```text
không → kh0ng
→ OBF_SUB_LEET

không → k.h.ô.n.g
→ OBF_SEP

địt → đ*t
→ OBF_MASK
```

Alphabetic-only social respelling như `vô → zô` không bị loại khỏi Teencode chỉ vì có phép thay chữ; nếu có evidence + human review, nó được xử lý như Teencode. Unsupported alphabetic-only forms đi vào `needs_review`.

### 11.5. Spacing Manipulation

Ví dụ:

`không → k h ô n g`

Thuộc **Spacing Manipulation**.

### 11.6. Context làm đổi meaning

Không dùng variant nếu respelling làm interpretation của câu thay đổi đáng kể hoặc trở nên mơ hồ.

### 11.7. Label có nguy cơ thay đổi

Nếu transformation có thể làm thay đổi ground-truth label thì reject.

### 11.8. Token đã là non-standard form

Official perturbation được sinh từ **Canonical Reference**.

Ví dụ token hiện tại đã là `khum` thì không tiếp tục coi `khum` là canonical token để tạo Teencode khác.

---

## 12. Meaning Preservation Constraint

Sau perturbation:

```text
meaning(variant_sentence)
≈
meaning(canonical_sentence)
```

Transformation không được:

- thêm meaning mới;
- xóa harmful cue quan trọng;
- thay target của câu;
- đổi polarity;
- làm thay đổi mức độ harmful đáng kể.

Nếu reviewer không chắc:

```text
status = uncertain
```

---

## 13. Label Preservation Constraint

Ground-truth label phải giữ nguyên:

```text
label(canonical_sentence)
=
label(perturbed_sentence)
```

Nếu không thể đảm bảo label preservation, sample phải bị reject.

---

## 14. Exclusivity / No Double-counting Rule

Một transformation mapping sau khi freeze chỉ được gán cho **một phenomenon duy nhất**.

Không cho phép:

```text
không → ko
```

xuất hiện đồng thời trong:

```text
teencode.yaml
abbreviation.yaml
```

Với boundary v1:

```text
không → ko
→ Abbreviation
```

Quy tắc này giúp:

- eligibility detector không double-count;
- source/variant attribution rõ ràng;
- metric theo phenomenon không bị lẫn;
- error analysis dễ giải thích hơn.

---

## 15. Part 1 Variant Generation Policy

Ở **Part 1 — Single-position Robustness**:

1. source phải có ít nhất một eligible Teencode position;
2. chọn đúng **một** eligible position;
3. tại vị trí đó, sinh **toàn bộ valid variants** đã được freeze trong mapping;
4. không perturb thêm vị trí thứ hai trong cùng variant.

Ví dụ:

```text
Canonical:
Tôi không thích người này

Selected position:
không

Valid variants:
khum
hong
hok
hem
```

Sinh:

```text
Tôi khum thích người này
Tôi hong thích người này
Tôi hok thích người này
Tôi hem thích người này
```

### Decision v1

Nếu một canonical token có nhiều valid variants thì **sinh toàn bộ valid variants** tại selected position.

Do số variants giữa các source có thể khác nhau, evaluation chính dùng **Source-Balanced weighting** để mỗi source có tổng weight bằng nhau.

---

## 16. Human Validation Policy

Không cần human-review toàn bộ mọi candidate mapping từng được thu thập nếu chúng không xuất hiện trong official benchmark.

### Decision v1

Quy trình:

```text
candidate mapping pool
→ eligibility / sampling
→ xác định mappings thực sự được dùng
→ human-review mappings + generated variants thực sự dùng
→ freeze official benchmark
```

Những mapping và generated variants thực sự được sử dụng trong official benchmark **bắt buộc phải được human review**.

Không bắt buộc review toàn bộ candidate pool nếu mapping đó không được dùng.

---

## 17. Examples

### Example 1 — Eligible Teencode

Canonical:

`Tôi không thích người này`

Eligible token:

`không`

Variants:

- `Tôi khum thích người này`
- `Tôi hong thích người này`
- `Tôi hok thích người này`

Result:

```text
eligible = true
phenomenon = teencode
```

### Example 2 — Eligible Teencode

Canonical:

`Tôi yêu bạn`

Variant:

`Tôi iu bạn`

Result:

```text
eligible = true
phenomenon = teencode
```

### Example 3 — Abbreviation, not Teencode

Canonical:

`Tôi không đi`

Variant:

`Tôi ko đi`

Result:

```text
phenomenon = abbreviation
```

### Example 4 — Missing Diacritics, not Teencode

Canonical:

`Tôi không đi`

Variant:

`Tôi khong đi`

Result:

```text
phenomenon = missing_diacritics
```

### Example 5 — Keyboard Error, not Teencode

Canonical:

`Tôi không đi`

Variant:

`Tôi khoong đi`

Result:

```text
phenomenon = keyboard_error
```

### Example 6 — Obfuscation, not Teencode

Canonical:

`không`

Variant:

`k.h.ô.n.g`

Result:

```text
phenomenon = obfuscation
```

---

## 18. Suggested Rule IDs

Ví dụ:

- `TEE_KHONG_KHUM`
- `TEE_KHONG_HONG`
- `TEE_KHONG_HOK`
- `TEE_KHONG_HEM`
- `TEE_YEU_IU`

Ví dụ một variant record:

```text
source_id: S001
phenomenon: teencode
canonical_token: không
variant_token: khum
rule_id: TEE_KHONG_KHUM
```

---

## 19. Suggested Eligibility Output

Input:

`Mọi người hôm nay không đi học`

Output:

```json
{
  "phenomenon": "teencode",
  "eligible": true,
  "eligible_positions": [
    {
      "token": "không",
      "canonical": "không",
      "variants": ["khum", "hong", "hok", "hem"]
    }
  ],
  "num_eligible_positions": 1,
  "status": "eligible"
}
```

---

## 20. Decision Summary v1

### Decision 1 — Mapping source

```text
multiple relevant resources
→ candidate mapping pool
→ group curate
→ human review
→ freeze
```

Không phụ thuộc duy nhất vào một nguồn.

### Decision 2 — Frequency threshold

```text
No hard minimum frequency threshold in v1
```

Frequency chỉ là supporting evidence.

### Decision 3 — hông / hăm / hơm

```text
Review individually
```

Không tự động thêm tất cả vào mapping của `không`.

### Decision 4 — Case sensitivity

```text
Eligibility matching
→ case-insensitive

Variant generation
→ preserve capitalization when possible
```

### Decision 5 — Transformation unit

```text
v1
→ token-level only
```

Không dùng multi-token Teencode trong v1.

### Decision 6 — Multiple variants in Part 1

```text
1 selected eligible position
→ generate all frozen valid variants
→ evaluate with Source-Balanced weighting
```

### Decision 7 — Human validation

```text
Human-review mappings and generated variants
actually used in the official benchmark
```

Không bắt buộc review toàn bộ candidate pool nếu mapping không được sử dụng.

---

## 21. Final Boundary Summary

```text
Structure-preserving deletion / compression:
S(V) is a subsequence of S(C)
AND keeps the initial anchor
→ Abbreviation / Orthographic Shortening

Structure-breaking social spelling / social coding:
loses the initial anchor, introduces new alphabetic symbols,
changes skeleton order, or otherwise cannot be explained
by pure deletion/compression
→ Teencode

Unclear / possible typo / unsupported social form
→ uncertain / needs_review
```

Ví dụ:

```text
nhiều → nhìu
cười → cừi
muốn → mún
người ta → ngta
→ Abbreviation / Orthographic Shortening

không → hong
yêu → iu
vợ → vk
với → vs
→ Teencode
```

Lưu ý: `S(x)` chỉ là structural form dùng để phân định taxonomy; không thay thế canonical text và không phải preprocessing cho classifier.

Đối với canonical `không`:

```text
k, ko, kh
→ Abbreviation

khum, hong, hok, hem
→ Teencode

khong
→ Missing Diacritics

khoong
→ Keyboard / Input Error

k.h.ô.n.g
→ Obfuscation
```

Bổ sung boundary với Obfuscation v1:

```text
Alphabetic-only social spelling / social coding
→ Teencode nếu có evidence + human review

Digit/symbol substitution, separator insertion, masking
→ Obfuscation

Unsupported alphabetic-only form
→ needs_review
```

Ví dụ `vô → zô` là Teencode candidate theo rule này, nhưng chưa tự động được thêm vào frozen mapping.

“Dễ đọc / khó đọc” chỉ dùng để mô tả hiện tượng, **không dùng làm operational criterion** vì mang tính chủ quan.
