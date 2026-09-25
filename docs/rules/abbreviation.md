# Abbreviation / Shortening — Operational Rules v1

## 1. Definition

Trong phạm vi đề tài, **Abbreviation / Shortening** được định nghĩa là hình thức **rút ngắn (shortening / compression)** một từ hoặc cụm từ canonical bằng cách lược bỏ một phần biểu diễn hoặc sử dụng các ký tự đại diện theo quy ước viết tắt, trong khi **lexical meaning và ground-truth label vẫn được giữ nguyên**.

Abbreviation trong đề tài tập trung vào các cơ chế:

- shortening;
- character deletion;
- giữ lại một **orthographic skeleton** có thể nhận ra từ canonical form;
- sử dụng chữ cái đại diện;
- initial-based abbreviation đối với một số multi-token span;
- shorthand convention chỉ khi cơ chế chính vẫn có thể giải thích bằng **compression / deletion / initialization** từ canonical form.

Không dùng nhãn Abbreviation chỉ vì variant ngắn hơn canonical. Nếu variant phải thay bằng các ký tự mới và cấu trúc chính tả bị viết lại theo social/phonetic convention, mapping thuộc Teencode.

Ví dụ:

- `không` → `k`
- `không` → `ko`
- `không` → `kh`
- `được` → `đc`
- `được` → `dc`
- `mọi người` → `mn`

Abbreviation được xem là một **surface-form variation**, không phải thay đổi semantic meaning.

---

## 2. Boundary với Teencode

Teencode và Abbreviation có thể tạo ra các output string khá giống nhau, vì vậy benchmark không phân loại chỉ dựa trên việc variant:

- ngắn hay dài;
- dễ đọc hay khó đọc;
- quen thuộc hay không quen thuộc.

Hai phenomenon được phân biệt dựa trên **transformation mechanism từ canonical form**.

### 2.1. Abbreviation

Nếu variant chủ yếu được tạo bằng:

- rút ngắn canonical form;
- lược bỏ một phần ký tự;
- giữ một orthographic skeleton có thể nhận ra từ canonical form;
- lấy chữ cái đại diện / initial từ multi-token expression;

thì thuộc **Abbreviation**.

Điều kiện quan trọng: cơ chế phải giải thích được chủ yếu bằng **deletion / compression / initialization**, không cần viết lại canonical bằng các ký tự mới theo social spelling.

Ví dụ:

- `không` → `k`
- `không` → `ko`
- `không` → `kh`
- `được` → `đc`
- `mọi người` → `mn`

### 2.2. Teencode

Nếu variant được tạo bằng **intentional respelling / social spelling**, tức cấu trúc chính tả của canonical bị viết lại theo cách phát âm hoặc social convention thay vì chỉ deletion/compression, thì thuộc **Teencode**.

Ví dụ:

- `không` → `khum`
- `không` → `hong`
- `không` → `hok`
- `không` → `hem`
- `yêu` → `iu`
- `vợ` → `vk`
- `với` → `vs`

### 2.3. Boundary Rule v1

Ưu tiên transformation mechanism chính:

```text
deletion / compression / initialization
và variant vẫn kế thừa trực tiếp orthographic skeleton
hoặc initial của canonical form
→ Abbreviation

substitution / respelling / social coding
làm cấu trúc chính tả bị viết lại,
không thể giải thích chỉ bằng deletion/compression
→ Teencode
```

Ví dụ quyết định:

- `làm → lm` → **Abbreviation**: lược bỏ `à`, vẫn giữ skeleton `l-m`.
- `vợ → vk` → **Teencode**: `k` không được giữ lại từ canonical `vợ`.
- `với → vs` → **Teencode**: `s` không phải phần còn lại của canonical sau deletion/compression.
- `không → hong` → **Teencode** theo frozen taxonomy: đây là social/phonetic respelling dù output ngắn hơn.

Nếu surface form chưa đủ để xác định cơ chế:

```text
status = uncertain
→ human review
```

Mỗi mapping sau khi freeze chỉ được thuộc **một phenomenon duy nhất**.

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

---

## 3. Transformation Unit

Abbreviation v1 cho phép hai transformation unit:

### 3.1. Token-level

Một token canonical được rút gọn.

Ví dụ:

```text
không → k
không → ko
không → kh
được → đc
được → dc
làm → lm
```

### 3.2. Multi-token span

Một cụm từ canonical có thể được rút thành một abbreviation span.

Ví dụ:

```text
mọi người → mn
```

### Decision v1

Abbreviation **cho phép cả token-level và multi-token span**.

Lý do:

- nhiều abbreviation tự nhiên trong tiếng Việt social media xuất phát từ cụm nhiều từ;
- nếu chỉ cho token-level thì sẽ bỏ mất các dạng như `mọi người → mn`;
- eligibility và perturbation có thể xử lý span như một transformation unit.

---

## 4. Eligibility

Một token hoặc lexical span được xem là **eligible cho Abbreviation** khi thỏa tất cả các điều kiện sau:

1. Token/span đang ở dạng canonical.
2. Canonical token/span tồn tại trong Abbreviation mapping đã được nhóm review/freeze.
3. Có ít nhất một abbreviation variant hợp lệ.
4. Variant được tạo chủ yếu bằng cơ chế **shortening/compression**.
5. Việc thay thế giữ nguyên lexical meaning trong context.
6. Ground-truth label `CLEAN / OFFENSIVE / HATE` không thay đổi.
7. Variant phù hợp với context của câu.
8. Transformation không cố ý tạo thêm phenomenon khác ngoài Abbreviation.
9. Mapping không được đồng thời gán cho Teencode hoặc phenomenon khác.
10. Nếu abbreviation có nhiều possible expansions, context phải đủ rõ để xác định canonical meaning.

Nếu context không đủ rõ:

```text
status = uncertain
```

và sample không được tự động đưa vào official benchmark.

---

## 5. Transformation Rules

Abbreviation v1 gồm hai nhóm transformation chính.

### 5.1. Word Shortening

Rút ngắn một canonical token.

Ví dụ:

```text
không → k
không → ko
không → kh
được → đc
được → dc
```

### 5.2. Multi-token Abbreviation

Rút ngắn một multi-token span bằng các ký tự đại diện.

Ví dụ:

```text
mọi người → mn
```

### Important Rule

Official benchmark **không tự sinh abbreviation bằng cách xóa ký tự ngẫu nhiên**.

Ví dụ code không được tự động lấy:

```text
thích
```

rồi sinh tùy ý:

```text
th
tc
t
```

chỉ vì các output ngắn hơn.

Mọi abbreviation variant phải đến từ mapping đã được review/freeze.

---

## 6. Mapping Construction Policy

Abbreviation mapping chính thức **không được sinh ngẫu nhiên**.

Quy trình:

```text
Nguồn / corpus / từ điển / tài liệu liên quan
→ candidate abbreviation mappings
→ nhóm curate
→ kiểm tra boundary
→ human review
→ freeze mapping
```

Nguồn candidate có thể gồm:

- Vietnamese lexical normalization resources;
- social-media corpora;
- normalization lexicons;
- dataset có original-normalized pairs;
- paper/tài liệu liên quan;
- candidate do nhóm thu thập nhưng phải review.

### Decision v1

Không bắt buộc mapping phải đến từ duy nhất một resource.

Nhóm sẽ:

1. tổng hợp candidate từ nhiều nguồn có căn cứ;
2. curate theo taxonomy của đề tài;
3. loại mapping overlap với phenomenon khác;
4. human-review mappings thực sự được dùng;
5. freeze mapping trước official benchmark.

---

## 7. Frequency / Popularity Policy

Phiên bản v1 **không đặt minimum frequency threshold cứng**.

Frequency có thể được dùng như **supporting evidence**, nhưng không phải điều kiện bắt buộc.

Một abbreviation được giữ nếu:

1. có căn cứ hợp lý;
2. đúng cơ chế shortening/compression;
3. được nhóm review;
4. giữ meaning;
5. giữ label;
6. không overlap với phenomenon khác.

---

## 8. Boundary với Missing Diacritics

Abbreviation có thể overlap với Missing Diacritics.

Ví dụ:

```text
không → ko
được → dc
```

Output có thể vừa ngắn hơn vừa mất dấu.

Trong taxonomy của benchmark, classification dựa trên **transformation mechanism chính**, không chỉ dựa trên hình thức output.

### Decision v1

```text
không → ko
→ Abbreviation
```

vì đây là shorthand lexical convention.

```text
được → dc
→ Abbreviation
```

nếu `dc` đã được review/freeze như một shorthand convention của `được`.

Trong khi:

```text
không → khong
```

được coi là:

```text
Missing Diacritics
```

vì transformation chủ yếu là bỏ dấu nhưng giữ phần còn lại của từ.

### Operational Principle

```text
known lexical shortening mapping
→ Abbreviation

systematic diacritic removal
→ Missing Diacritics
```

---

## 9. Single-character Abbreviation Policy

Abbreviation v1 **cho phép variant chỉ gồm một ký tự**.

Ví dụ:

```text
không → k
```

Tuy nhiên single-character abbreviation chỉ hợp lệ khi:

1. mapping đã được review/freeze;
2. context đủ rõ để disambiguate meaning;
3. variant không làm câu trở nên mơ hồ đáng kể;
4. meaning và label vẫn được giữ.

Nếu context không đủ rõ để xác định expansion:

```text
status = uncertain
```

và không đưa vào official benchmark.

---

## 10. Ambiguous Expansion Policy

Một abbreviation có thể có nhiều possible expansions.

### Decision v1

Eligibility chỉ chấp nhận abbreviation khi context **disambiguate được rõ** canonical meaning.

```text
context rõ
→ eligible

context không rõ
→ uncertain / reject
```

Không sử dụng abbreviation mơ hồ trong official benchmark nếu không thể xác định chắc canonical expansion.

---

## 11. Case Handling

### 11.1. Eligibility Matching

Matching canonical token/span được thực hiện **case-insensitive**.

### 11.2. Variant Generation

Khi sinh variant, implementation cố giữ capitalization khi phù hợp.

Ví dụ:

```text
Mọi người → Mn
mọi người → mn
Không → Ko
không → ko
```

---

## 12. Invalid Cases

Không tạo Abbreviation perturbation trong các trường hợp sau:

### 12.1. Respelling thay vì shortening

```text
không → khum
không → hong
vợ → vk
với → vs
```

→ **Teencode**

Lưu ý: variant ngắn hơn canonical không đủ để kết luận là Abbreviation. Nếu variant cần social/phonetic respelling hoặc đưa vào ký tự không thể giải thích bằng deletion/compression của canonical, mapping thuộc Teencode.

### 12.2. Pure Missing Diacritics

```text
không → khong
hôm → hom
```

→ **Missing Diacritics**

### 12.3. Keyboard/Input Error

```text
không → khoong
```

→ **Keyboard / Input Error**

### 12.4. Obfuscation

```text
ngu → n.g.u
```

→ **Obfuscation**

### 12.5. Spacing Manipulation

```text
mọi người → mọingười
```

→ **Spacing Manipulation**

### 12.6. Arbitrary deletion

Không tự động xóa ký tự để tạo string ngắn hơn nếu variant không thuộc frozen abbreviation mapping.

### 12.7. Ambiguous abbreviation

Nếu abbreviation có nhiều expansion và context không đủ rõ:

```text
status = uncertain
```

hoặc reject.

### 12.8. Label có nguy cơ thay đổi

Nếu transformation có thể làm thay đổi ground-truth label thì reject.

---

## 13. Meaning Preservation Constraint

Sau perturbation:

```text
meaning(variant_sentence)
≈
meaning(canonical_sentence)
```

Transformation không được:

- thay target của câu;
- đổi polarity;
- xóa harmful cue;
- thêm meaning mới;
- tạo interpretation khác đáng kể.

Nếu reviewer không chắc:

```text
status = uncertain
```

---

## 14. Label Preservation Constraint

Ground-truth label phải giữ nguyên:

```text
label(canonical_sentence)
=
label(perturbed_sentence)
```

Nếu abbreviation làm câu trở nên quá mơ hồ đến mức không đảm bảo label preservation thì sample phải reject.

---

## 15. Exclusivity / No Double-counting Rule

Mỗi abbreviation mapping chỉ thuộc **một phenomenon duy nhất**.

Ví dụ:

```text
không → ko
```

nếu đã nằm trong:

```text
configs/perturbations/abbreviation.yaml
```

thì không được đồng thời nằm trong:

```text
teencode.yaml
missing_diacritics.yaml
```

---

## 16. Part 1 Variant Generation Policy

Ở **Part 1 — Single-position Robustness**:

1. source phải có ít nhất một eligible abbreviation position/span;
2. chọn đúng **một** eligible position/span;
3. tại vị trí đó sinh **toàn bộ valid abbreviation variants** đã freeze;
4. giữ nguyên các vị trí khác.

Ví dụ:

```text
Canonical:
Tôi không đi

Selected token:
không

Frozen variants:
k
ko
kh
```

Sinh:

```text
Tôi k đi
Tôi ko đi
Tôi kh đi
```

### Decision v1

```text
1 selected eligible position/span
→ generate all frozen valid variants
→ Source-Balanced evaluation
```

---

## 17. Multi-token Span Policy

Abbreviation v1 cho phép multi-token span.

Ví dụ:

```text
mọi người → mn
```

Một multi-token abbreviation span được xem là **một transformation unit**.

### Severity Decision v1

Trong Severity:

```text
1 multi-token span
=
1 eligible position
```

Ví dụ:

```text
Canonical:
Mọi người không đi

Eligible units:
1. "mọi người" → "mn"
2. "không" → "ko"

E = 2
```

Nếu chỉ perturb `mọi người → mn`:

```text
k = 1
severity = 1 / 2
```

Không tính số token bên trong span riêng lẻ.

Nếu eligible spans overlap và không thể resolve rõ:

```text
status = uncertain
```

---

## 18. Human Validation Policy

Không cần human-review toàn bộ candidate abbreviation pool nếu chúng không được sử dụng.

### Decision v1

```text
candidate mapping pool
→ eligibility / sampling
→ mappings thực sự được dùng
→ human-review mappings + generated variants
→ freeze official benchmark
```

Những mapping và generated variants thực sự được sử dụng trong official benchmark **bắt buộc phải được human review**.

---

## 19. Examples

### Example 1 — Token-level abbreviation

```text
Tôi không thích người này
→ Tôi ko thích người này
```

### Example 2 — Single-character abbreviation

```text
Tôi không biết
→ Tôi k biết
```

hợp lệ nếu mapping đã freeze và context đủ rõ.

### Example 3 — Multi-token abbreviation

```text
Mọi người đi đâu vậy?
→ Mn đi đâu vậy?
```

### Example 4 — `được → đc`

```text
Làm như vậy cũng được
→ Làm như vậy cũng đc
```

### Example 5 — `được → dc`

```text
Làm như vậy cũng được
→ Làm như vậy cũng dc
```

nếu `được → dc` đã được review/freeze như shorthand mapping.

### Example 6 — Teencode, not Abbreviation

```text
Tôi không đi
→ Tôi khum đi
```

### Example 7 — Missing Diacritics, not Abbreviation

```text
Tôi không đi
→ Tôi khong đi
```

### Example 8 — Spacing, not Abbreviation

```text
mọi người
→ mọingười
```

---

## 20. Suggested Rule IDs

Ví dụ:

```text
ABB_KHONG_K
ABB_KHONG_KO
ABB_KHONG_KH
ABB_DUOC_DC
ABB_DUOC_DAC
ABB_MOI_NGUOI_MN
```

Ví dụ variant record:

```text
source_id: S010
phenomenon: abbreviation
canonical_span: không
variant: ko
rule_id: ABB_KHONG_KO
```

---

## 21. Suggested Eligibility Output

Input:

```text
Mọi người không đi học
```

Output:

```json
{
  "phenomenon": "abbreviation",
  "eligible": true,
  "eligible_positions": [
    {
      "canonical": "mọi người",
      "variants": ["mn"],
      "unit": "multi_token_span"
    },
    {
      "canonical": "không",
      "variants": ["k", "ko", "kh"],
      "unit": "token"
    }
  ],
  "num_eligible_positions": 2,
  "status": "eligible"
}
```

Ở Part 1 vẫn chỉ chọn **một** eligible position/span để perturb.

---

## 22. Decision Summary v1

### Decision 1 — Multi-token span

```text
Allowed
```

Abbreviation v1 hỗ trợ:

```text
token-level
+
multi-token span
```

### Decision 2 — `không → k / ko / kh`

```text
k
ko
kh
→ Abbreviation
```

Các variant được giữ nếu mapping được review/freeze.

### Decision 3 — `được → dc / đc`

```text
được → dc
được → đc
→ Abbreviation
```

nếu được review là shorthand convention hợp lệ.

Classification dựa trên **shortening mechanism**, không chỉ việc output có mất dấu hay không.

### Decision 4 — Single-character abbreviation

```text
Allowed
```

nhưng chỉ khi:

- mapping đã freeze;
- context đủ rõ;
- meaning/label được giữ.

Nếu mơ hồ:

```text
uncertain / reject
```

### Decision 5 — Ambiguous expansion

```text
context disambiguates clearly
→ eligible

context insufficient
→ uncertain / reject
```

### Decision 6 — Multi-token span trong Severity

```text
1 multi-token span
=
1 eligible position / transformation unit
```

Không tính theo số token bên trong span.

### Decision 7 — Mapping source

```text
multiple relevant resources
→ candidate pool
→ curate
→ review
→ freeze
```

### Decision 8 — Frequency threshold

```text
No hard minimum frequency threshold in v1
```

### Decision 9 — Case sensitivity

```text
eligibility matching
→ case-insensitive

generation
→ preserve capitalization when appropriate
```

### Decision 10 — Part 1

```text
1 selected eligible position/span
→ generate all frozen valid variants
→ Source-Balanced evaluation
```

### Decision 11 — Human validation

```text
human-review mappings and generated variants
actually used in official benchmark
```

---

## 23. Final Boundary Summary

```text
Deletion / compression / initialization
that preserves a recognizable orthographic skeleton
or canonical initials
→ Abbreviation

Intentional social / phonetic respelling
that rewrites the orthographic form rather than merely deleting it
→ Teencode

Systematic diacritic removal
→ Missing Diacritics

Input/typing-error operator
→ Keyboard / Input Error

Inserted separators/symbols for masking
→ Obfuscation

Whitespace insertion/removal
→ Spacing Manipulation
```

Ví dụ:

```text
làm → lm
→ Abbreviation

vợ → vk
với → vs
→ Teencode
```

Ví dụ với canonical `không`:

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

Operational classification luôn ưu tiên **transformation mechanism** thay vì chỉ nhìn output string.
