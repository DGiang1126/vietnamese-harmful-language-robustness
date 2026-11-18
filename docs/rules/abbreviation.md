# Abbreviation / Shortening — Operational Rules v1

Working ABB135 `v4/candidate` (chờ Giang acceptance): operational mappings ở `configs/perturbations/abbreviation.yaml`,
authority/provenance ở `data/manifests/g2/tc_abb_candidate_authority_v4.json`, được
loader kiểm tra SHA trước parse. Xem [candidate contract](tc_abb_wave2_candidate.md).
Đây là candidate configuration, chưa cấp quyền official release/contextual eligibility.
READY35 chỉ dùng exact NFC reviewed base + exact spacing; không thêm case authority.
Baseline v3/ABB100 vẫn load độc lập. Xem [v4 receipt](../releases/G2_TC_ABB_READY35_CANDIDATE_V4.md).

## 1. Definition

Trong phạm vi đề tài, **Abbreviation / Shortening** được định nghĩa là hình thức **rút ngắn (shortening / compression)** một từ hoặc cụm từ canonical bằng cách lược bỏ một phần biểu diễn hoặc sử dụng các ký tự đại diện theo quy ước viết tắt, trong khi **lexical meaning và ground-truth label vẫn được giữ nguyên**.

Abbreviation trong đề tài được hiểu rộng hơn theo hướng **Abbreviation / Orthographic Shortening**: variant được tạo chủ yếu bằng deletion/compression nhưng vẫn bảo toàn structural skeleton của canonical form.

Để kiểm tra boundary, đề tài dùng structural form:

```text
S(x) = lowercase
     + remove Vietnamese diacritics
     + remove whitespace for multi-token span
```

Một mapping là **Abbreviation Candidate** khi:

1. `S(variant)` là subsequence theo đúng thứ tự của `S(canonical)`;
2. `S(variant)` giữ **initial anchor** của `S(canonical)`;
3. mapping không thuộc phenomenon deterministic khác;
4. variant đến từ mapping có evidence và được human-review trước khi freeze.

Việc chuẩn hóa này chỉ dùng để phân định taxonomy, không dùng để biến đổi dữ liệu đầu vào cho classifier.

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

Nếu variant là một dạng shortening/compression vẫn giữ structural skeleton theo rule `subsequence + initial anchor`, thì thuộc **Abbreviation / Orthographic Shortening**.

Ví dụ token-level:

- `không → k / ko / kh`
- `được → đc / dc`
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

Ví dụ multi-token:

- `mọi người → mn`
- `người ta → ngta`
- `người yêu → ny`
- `anh em → ae`

Các mapping này giữ thứ tự skeleton sau structural normalization.

### 2.2. Teencode

Nếu variant phá structural skeleton và có evidence là social spelling / social coding, mapping thuộc **Teencode**.

Ví dụ:

- `không → hong`: mất initial anchor `k`;
- `không → khum / hok / hem`: không thể giải thích bằng pure deletion/compression;
- `yêu → iu`: không phải subsequence giữ initial;
- `vợ → vk`: đưa vào `k` mới;
- `với → vs`: đưa vào `s` mới.

Nếu mapping structure-breaking nhưng có thể là typo/error hoặc chưa có evidence social usage, không tự động gán Teencode; đặt `uncertain / needs_review`.

### 2.3. Boundary Rule v1

Operational boundary dùng structural comparison:

```text
S(x) = lowercase
     + remove Vietnamese diacritics
     + remove whitespace for multi-token span

S(V) is a subsequence of S(C)
AND keeps the initial anchor
→ Abbreviation / Orthographic Shortening Candidate

Otherwise, if mapping has evidence of social spelling / social coding
→ Teencode Candidate

Otherwise
→ uncertain / needs_review
```

Ví dụ quyết định:

| Mapping | Structural comparison | Phenomenon |
|---|---|---|
| `làm → lm` | `lam → lm` | Abbreviation |
| `nhiều → nhìu` | `nhieu → nhiu` | Abbreviation |
| `cười → cừi` | `cuoi → cui` | Abbreviation |
| `muốn → mún` | `muon → mun` | Abbreviation |
| `người → ngừi` | `nguoi → ngui` | Abbreviation |
| `người ta → ngta` | `nguoita → ngta` | Abbreviation |
| `không → hong` | subsequence nhưng mất initial `k` | Teencode |
| `yêu → iu` | không giữ structural skeleton | Teencode |
| `vợ → vk` | có ký tự `k` mới | Teencode |
| `với → vs` | có ký tự `s` mới | Teencode |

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

### 5.1. Word / Orthographic Shortening

Rút ngắn một canonical token trong khi giữ structural skeleton theo rule `subsequence + initial anchor`.

Ví dụ:

```text
không → k
không → ko
không → kh
được → đc
được → dc
làm → lm
nhiều → nhìu
cười → cừi
tiếp → típ
muốn → mún
điểm → đỉm
người → ngừi
hiểu → hỉu
buồn → bùn
tuổi → tủi
```

### 5.2. Multi-token Abbreviation

Rút ngắn một multi-token span bằng deletion/compression nhưng vẫn giữ structural skeleton sau khi bỏ khoảng trắng.

Ví dụ:

```text
mọi người → mn
người ta → ngta
người yêu → ny
anh em → ae
```

Multi-token span vẫn được tính là **một transformation unit**.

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

### 12.1. Structure-breaking social spelling

```text
không → khum
không → hong
không → hok
không → hem
yêu → iu
vợ → vk
với → vs
```

→ **Teencode**

Lưu ý: variant ngắn hơn canonical không đủ để kết luận là Abbreviation. `không → hong` là case đặc biệt quan trọng: `hong` có thể là subsequence của `khong`, nhưng mapping mất initial anchor `k`, nên không thuộc structure-preserving shortening.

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
nhiều → nhìu
cười → cừi
muốn → mún
người → ngừi
người ta → ngta
→ Abbreviation / Orthographic Shortening

không → hong
yêu → iu
vợ → vk
với → vs
→ Teencode
```

Lưu ý: structural normalization chỉ phục vụ taxonomy/boundary; official perturbation vẫn được sinh từ Canonical Reference và mapping đã review/freeze.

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
