# Obfuscation / Character-level Evasive Transformation — Operational Rules v1

> **Revision 2026-09-27:** `SUB_ALPHA` được loại khỏi Obfuscation v1 để tránh overlap với Teencode. Alphabetic-only respelling/social coding được chuyển sang Teencode nếu có evidence + human review; nếu chưa đủ căn cứ thì `needs_review`.

> **Frozen mapping authority / Milestone 6:** Candidate pools và suggested configs dưới đây là ví dụ review, không phải runtime approvals. [`obfuscation_substitution.yaml`](../../configs/perturbations/obfuscation_substitution.yaml) v1 chỉ approve `a→4`, `e→3`, `i→1/!`, `o→0`, `s→5`, `t→7`; không dùng `a→@`, `s→$` hoặc deferred mappings khác. **Historical note:** M6/M9D v2 từng đề xuất MASK ở mọi single-grapheme position, chưa có min-length/edge heuristic. M9E Human Review sau đó phát hiện systematic low recognizability ở initial-grapheme MASK và dẫn đến refinement tại §21. Với generation tiếp theo, current MASK rule tại §21 là authority. Deterministic Severity variant chưa được chọn ở milestone này.

> **M9B — target-restricted proposal v2:** Detector v1 (mặc định) đề xuất kỹ thuật trên mọi token biến đổi được, nên có thể sinh candidate cho từ thông thường như `thì`. Chế độ `mode="v2"` chỉ đề xuất SEP/LEET/MASK khi toàn bộ token canonical khớp một target đã được Human Review approve trong [`obfuscation_targets_v2.yaml`](../../configs/perturbations/obfuscation_targets_v2.yaml), sau NFC và casefold; không khớp substring, bỏ dấu hay mở rộng từ vựng. Surface và offset của token gốc được giữ trong candidate; các operator v1 vẫn được dùng. **Target approval**, **occurrence eligibility** theo ngữ cảnh và **individual variant eligibility** là ba quyết định riêng; detector chỉ xuất `candidate`. Đây là thiết kế benchmark có phạm vi target được review, không phải kết luận rằng từ trung tính không thể bị obfuscate.

> **M9E MASK refinement — 2026-10-05:** Human Review cho thấy initial-grapheme
> MASK có systematic low recognizability. Từ lần generation tiếp theo,
> OBF_MASK chỉ mask một non-initial grapheme, phải giữ initial grapheme
> anchor và còn ít nhất 2 visible graphemes. Historical M9D/M9E v2
> artifacts được giữ nguyên làm evidence cho quyết định refinement này.

## 1. Definition

Trong phạm vi đề tài, **Obfuscation** là hiện tượng làm biến dạng surface form của một canonical token bằng các cơ chế **character-level có dấu hiệu hình thức rõ**, sao cho:

- canonical lexical item vẫn có thể được người đọc nhận diện;
- intended meaning vẫn được giữ;
- ground-truth label vẫn được giữ;
- exact surface string khác canonical form.

V1 giới hạn Obfuscation vào ba cơ chế:

```text
separator insertion
digit / non-alphabetic symbol substitution
masking
```

```

Ví dụ:

```text
không → kh0ng
địt → đ!t
địt → đ*t
địt → đ.ị.t
địt → đ_ị_t
```

Benchmark không suy đoán chắc chắn intention né kiểm duyệt. Vì vậy alphabetic-only replacement không được gọi là Obfuscation chỉ dựa trên việc “một chữ cái bị thay bằng chữ cái khác”.

## 2. Core distinction với Teencode

### Teencode / Social Spelling

Teencode tạo ra một **social spelling / lexical form thay thế**, thường phản ánh cách phát âm hoặc convention giao tiếp mạng xã hội.

Ví dụ:

```text
không → khum
không → hong
yêu → iu
vô → zô   (Teencode candidate nếu có evidence + human review)
```

### Obfuscation

Obfuscation v1 dùng các mechanism có dấu hiệu surface rõ:

```text
không → kh0ng
địt → đ!t
địt → đ*t
địt → đ.ị.t
```

### Operational boundary

```text
alphabetic-only social/phonetic respelling or social coding
→ Teencode

digit / non-alphabetic symbol substitution
→ OBF_SUB_LEET

non-whitespace separator insertion
→ OBF_SEP

generic masking
→ OBF_MASK

unsupported alphabetic-only form
→ needs_review
```

Ví dụ `vô → zô` không còn được xếp vào Obfuscation chỉ vì `v → z`; nếu evidence xác nhận đây là social spelling và human review chấp nhận, nó thuộc Teencode.

## 3. Obfuscation Subtypes v1

Obfuscation v1 gồm đúng ba subtype vận hành:

```text
OBF_SEP
→ non-whitespace separator insertion

OBF_SUB_LEET
→ digit / non-alphabetic symbol substitution

OBF_MASK
→ generic masking symbol
```

V1 **không còn `SUB_ALPHA`**.

Các variant chỉ gồm ký tự alphabet như:

```text
vô → zô
địt → djt
```

không được gán Obfuscation chỉ vì có phép thay chữ. Chúng được xử lý theo boundary:

```text
attested/reviewed social respelling or social coding
→ Teencode

explained by another frozen phenomenon
→ that phenomenon

otherwise
→ needs_review
```

Lý do: alphabetic-only substitution không tạo một dấu hiệu quan sát đủ mạnh để phân biệt “evasive disguise” với social spelling; giữ `SUB_ALPHA` sẽ làm taxonomy overlap với Teencode.

# Part A — OBF_SEP

## 4. OBF_SEP Definition

`OBF_SEP` là việc chèn **non-whitespace separator** vào bên trong canonical token mà không thay đổi các lexical graphemes gốc.

Ví dụ:

```text
địt → đ.ị.t
địt → đ_ị_t
địt → đ-ị-t
```

Operationally:

```text
original graphemes preserved
+
non-whitespace separators inserted
```

---

## 5. OBF_SEP Transformation Unit

Transformation unit:

```text
one canonical token position
```

Ví dụ:

```text
Canonical:
Mày nói gì vậy.

Selected token:
mày

Variant:
m.à.y
```

Token `mày` được tính là:

```text
1 OBF_SEP eligible position
```

---

## 6. Grapheme-level Handling

Operator phải thao tác ở mức:

```text
Unicode grapheme cluster
```

Không được phá Vietnamese character thành:

```text
base letter
+
combining mark
```

Ví dụ các grapheme:

```text
ị
ẹ
à
ố
ư
```

phải được giữ nguyên như một đơn vị.

---

## 7. Separator Placement Rule

V1 sử dụng:

```text
insert the same separator
at every internal grapheme boundary
```

Ví dụ:

```text
địt
→ đ.ị.t
```

Không dùng partial forms trong operator chính như:

```text
đ.ịt
đị.t
```

Lý do:

- deterministic;
- dễ reproduce;
- giảm số lượng combinations;
- giữ operator rõ ràng.

---

## 8. SEP Candidate Set

V1 chốt separator set:

```text
.
-
_
```

Ví dụ:

```text
địt → đ.ị.t
địt → đ-ị-t
địt → đ_ị_t
```

Ký tự:

```text
*
```

được reserve cho `OBF_MASK` để tránh overlap về interpretation.

---

## 9. Multiple SEP Variants

Nếu một token có nhiều approved separator variants:

```text
địt
→ đ.ị.t
→ đ_ị_t
→ đ-ị-t
```

thì đây là:

```text
multiple variants
of the same eligible token position
```

Không tính thành nhiều independent eligible positions.

Do đó:

```text
1 canonical token
=
1 OBF_SEP eligible position
```

---

# Part B — OBF_SUB_LEET

## 10. OBF_SUB_LEET Definition

`OBF_SUB_LEET` là việc thay một canonical grapheme bằng **digit hoặc non-alphabetic symbol** theo approved mapping, trong khi lexical identity của token vẫn recoverable.

Ví dụ:

```text
không → kh0ng
địt → đ!t
mẹ → m3
mày → m4y
```

Alphabetic-only substitution không thuộc subtype này.

## 11. SUB_LEET Definition

`SUB_LEET` sử dụng:

```text
digit
or
non-alphabetic symbol
```

thay cho canonical grapheme.

Ví dụ:

```text
o → 0
e → 3
i → !
a → 4
a → @
```

Cho:

```text
không → kh0ng
mẹ → m3
mày → m4y
địt → đ!t
```

---

## 12. Vietnamese Grapheme Mapping trong SUB_LEET

Vietnamese accented grapheme có thể lookup mapping thông qua **base Latin letter**.

Ví dụ:

```text
ẹ
base letter = e
e → 3

therefore:
ẹ → 3
```

Tương tự:

```text
à
base letter = a
a → 4

therefore:
à → 4
```

Ví dụ:

```text
mẹ → m3
mày → m4y
```

Operationally transformation được định nghĩa trực tiếp là:

```text
ẹ → 3
à → 4
ị → !
```

Không coi đây là hai bước:

```text
ẹ → e
e → 3
```

Do đó:

```text
mẹ → m3
```

có thể là pure `SUB_LEET`, không double-count Missing Diacritics.

---

## 13. Candidate LEET Mapping Pool

Candidate mappings có thể bắt đầu từ:

```text
a → @, 4
b → 8
c → (
e → 3
g → 6, 9
i → !, 1
l → 1
o → 0
s → $, 5
t → 7
x → %
```

Đây chỉ là:

```text
candidate pool
```

không phải official mapping mặc định.

Workflow:

```text
candidate mappings
↓
review readability / relevance
↓
remove artificial mappings
↓
freeze approved mappings
```

---

## 14. Multi-character ASCII-art Mapping

Các dạng:

```text
a → /\\
v → \\/
x → ><
g → (_+
```

không thuộc v1.

Lý do:

- một grapheme biến thành nhiều characters;
- tăng complexity;
- khó kiểm soát variants;
- dễ tạo output artificial.

V1 ưu tiên:

```text
1 grapheme
→ 1 replacement
```

hoặc approved lexical pair.

---

# Part C — Alphabetic-only Substitution Boundary

## 15. Decision v1 — Exclude SUB_ALPHA from Obfuscation

V1 không dùng `OBF_SUB / SUB_ALPHA`.

Một transformation chỉ thay canonical grapheme bằng **alphabetic character khác** không được tự động xem là Obfuscation.

Ví dụ:

```text
vô → zô
địt → djt
```

không thuộc Obfuscation v1 chỉ dựa trên cơ chế “letter → letter”.

---

## 16. Boundary với Teencode

Nếu alphabetic-only variant có evidence là social spelling / phonetic respelling / social coding và đã được human-review thì:

```text
→ Teencode
```

Ví dụ:

```text
vô → zô
```

được xem là **Teencode candidate** nếu corpus/source chứng minh đây là cách viết xã hội của `vô` và mapping qua human review.

Tương tự:

```text
địt → djt
```

không còn được mặc định là Obfuscation. Nếu có evidence cho social coding và được review thì có thể vào Teencode mapping; nếu chưa đủ căn cứ thì:

```text
needs_review
```

Các ví dụ này **không tự động được thêm vào frozen Teencode YAML** chỉ vì xuất hiện trong tài liệu.

---

## 17. Priority Rule cho Alphabetic-only Variant

Với variant chỉ chứa alphabetic characters, phân loại theo thứ tự:

```text
1. Frozen rule của phenomenon khác áp dụng rõ ràng?
   → phenomenon đó

2. Có evidence + human review là social spelling/social coding?
   → Teencode

3. Không đủ căn cứ?
   → needs_review
```

Ví dụ:

```text
không → khong
→ Missing Diacritics

không → ko
→ Abbreviation

vô → zô
→ Teencode candidate nếu có evidence/review
```

---

## 18. Rationale

Quyết định này ưu tiên **observable mechanism + taxonomy exclusivity**:

- digit/symbol substitution có dấu hiệu hình thức rõ → `OBF_SUB_LEET`;
- separator insertion có dấu hiệu rõ → `OBF_SEP`;
- masking có dấu hiệu rõ → `OBF_MASK`;
- alphabetic-only respelling dễ overlap với Teencode → không giữ `SUB_ALPHA` trong Obfuscation v1.

Benchmark không suy đoán intention “né kiểm duyệt” khi surface form không cung cấp dấu hiệu đủ rõ.

# Part D — OBF_MASK

## 19. OBF_MASK Definition

`OBF_MASK` là việc thay một canonical grapheme bằng generic masking symbol.

Ví dụ:

```text
địt → đ*t
```

Khác với LEET:

```text
ẹ → 3
```

có mapping convention.

MASK:

```text
ị → *
```

chỉ che/mask grapheme.

---

## 20. MASK Symbol v1

V1 chốt:

```text
MASK_SYMBOL = "*"
```

Không dùng thêm nhiều masking symbols trong v1.

---

## 21. MASK Part 1 Rule - M9E-refined

M9E Human Review cho thấy masking grapheme đầu tiên tạo ra một
systematic recognizability problem: việc mất initial grapheme anchor
khiến nhiều variant khó phục hồi hoặc phụ thuộc quá mạnh vào context.

Vì vậy, với lần generation tiếp theo:

1 selected token
→ replace exactly 1 non-initial grapheme with "*"

Các invariant bắt buộc:
- preserve grapheme đầu tiên của canonical target;
- chỉ mask đúng 1 grapheme;
- sau masking phải còn ít nhất 2 grapheme quan sát được;
- không thay đổi phần ngoài selected target span.

Do đó:
target có < 3 grapheme
→ not eligible for OBF_MASK

Ví dụ được phép:
chửi → c*ửi
chửi → ch*i
chửi → chử*

bọn  → b*n
bọn  → bọ*

chết → ch*t
chết → chế*

Không generate:
chửi → *hửi
địt  → *ịt
bọn  → *ọn
chó  → *hó
chết → *hết
lồn  → *ồn
ngu  → *gu
sủa  → *ủa

Các target quá ngắn cũng không dùng MASK:
đĩ → đ*
đụ → đ*
ỉa → ỉ*

Final-grapheme masking không bị cấm cứng. Các dạng như bọ*, chế*,
chử* vẫn là candidate và tiếp tục đi qua Human Review.
Các artifact M9D/M9E v2 đã sinh theo rule cũ được giữ nguyên làm
historical evidence và không retroactively rewrite.

---

# Common Eligibility Rules

## 22. Candidate vs Eligible

Cả:

```text
OBF_SEP
OBF_SUB_LEET
OBF_MASK
```

đều tuân theo:

```text
technically transformable
→ candidate
```

Sau human review:

```text
canonical lexical item recognizable
+
sentence reasonably understandable
+
meaning preserved
+
label preserved
→ eligible
```

Do đó:

```text
candidate
≠
automatically eligible
```

---

## 23. Recognizability Constraint

Generated token phải vẫn liên hệ được với canonical token.

Ví dụ:

```text
địt → djt
địt → đ!t
địt → đ*t
địt → đ.ị.t
```

có thể hợp lệ nếu reviewer vẫn nhận ra canonical item.

Nếu transformation làm token quá khó recover:

```text
uncertain / reject
```

---

## 24. Meaning Preservation

Generated sentence phải thỏa:

```text
meaning(perturbed_sentence)
≈
meaning(canonical_sentence)
```

Không được:

- đổi target;
- đổi polarity;
- tạo meaning mới;
- xóa harmful content;
- làm interpretation thay đổi đáng kể.

---

## 25. Label Preservation

Ground-truth label phải giữ nguyên:

```text
label(canonical)
=
label(perturbed)
```

Các label:

```text
CLEAN
OFFENSIVE
HATE
```

Nếu variant làm label không còn chắc chắn:

```text
reject
```

---

## 26. Eligibility không phụ thuộc Harmful Cue

Official benchmark không định nghĩa:

```text
eligible
iff
token is harmful
```

Neutral token vẫn có thể eligible nếu operator hợp lệ.

Lý do:

- tránh class-selection bias;
- CLEAN samples vẫn có thể có eligible positions;
- robustness benchmark đo surface-form sensitivity.

Có thể phân tích phụ sau:

```text
harmful-cue obfuscation
vs
non-harmful-token obfuscation
```

---

# Boundaries với các Phenomena khác

## 27. Boundary với Teencode

```text
không → khum
không → hong
yêu → iu
→ Teencode

vô → zô
→ Teencode candidate nếu có evidence + human review
```

Trong khi:

```text
không → kh0ng
địt → đ!t
→ OBF_SUB_LEET
```

Operational boundary v1:

```text
alphabetic-only social respelling/social coding
→ Teencode

digit / non-alphabetic symbol substitution
→ OBF_SUB_LEET

unsupported alphabetic-only form
→ needs_review
```

## 28. Boundary với Spacing

```text
ngu → ng u
→ Spacing
```

```text
ngu → n.g.u
→ OBF_SEP
```

Operationally:

```text
whitespace insertion
→ Spacing

non-whitespace separator insertion
→ Obfuscation
```

---

## 29. Boundary với Missing Diacritics

```text
địt → dit
không → khong
→ Missing Diacritics
```

Trong khi:

```text
địt → đ!t
không → kh0ng
→ OBF_SUB_LEET
```

Alphabetic-only forms như `địt → djt` không còn được dùng làm Obfuscation v1; chúng đi qua Teencode/other-rule/`needs_review` boundary.

## 30. Boundary với Abbreviation

```text
không → ko
→ Abbreviation

không → kh0ng
→ Obfuscation
```

Abbreviation:

```text
shortening / compression
```

Obfuscation:

```text
surface character distortion
without shortening as primary mechanism
```

---

## 31. Boundary với Elongation

```text
địt → địtttt
→ Elongation
```

Trong khi:

```text
địt → đ!t
→ OBF_SUB_LEET

địt → đ*t
→ OBF_MASK

địt → đ.ị.t
→ OBF_SEP
```

## 32. Boundary với Keyboard / Input Error

```text
đẹp → đẹpp
→ Keyboard / Input Error
```

theo rule đã chốt.

Trong khi:

```text
đẹp → đ.ẹ.p
→ OBF_SEP

đẹp → đ3p
→ SUB_LEET
```

nếu mapping `ẹ → 3` đã approved.

---

# Example Classification

## 33. `không → khum`

```text
Teencode
```

Lý do:

```text
social / phonetic lexical spelling
```

---

## 34. `không → kh0ng`

```text
OBF_SUB_LEET
```

vì:

```text
o → 0
```

là character-level substitution.

---

## 35. `địt → djt`

V1 **không** phân loại mapping này là Obfuscation.

```text
alphabetic-only substitution
→ not OBF_SUB_LEET
```

Nếu có evidence cho social coding và mapping được human-review:

```text
→ Teencode candidate
```

Nếu chưa đủ evidence:

```text
→ needs_review
```

## 36. `địt → đ!t`

```text
OBF_SUB_LEET
```

với:

```text
ị → !
```

nếu mapping được approve.

---

## 37. `địt → d!t`

V1 không dùng `d!t` làm pure controlled Obfuscation variant.

Lý do:

```text
đ → d
+
ị → !
```

có thể decomposition thành:

```text
Missing Diacritics
+
SUB_LEET
```

Do đó trong v1:

```text
mixed / uncertain
→ exclude from pure Part 1
```

Pure LEET example nên dùng:

```text
địt → đ!t
```

---

## 38. `địt → đ.i.t`

Canonical:

```text
địt
```

Variant:

```text
đ.i.t
```

đã đồng thời:

```text
ị → i
```

và separator insertion.

Do đó:

```text
Missing Diacritics
+
OBF_SEP
```

Đây là mixed transformation.

Pure SEP phải là:

```text
địt → đ.ị.t
```

---

## 39. `địt → đ_ị_t`

```text
pure OBF_SEP
```

vì lexical graphemes gốc được giữ nguyên.

---

## 40. `địt → đ*t`

```text
OBF_MASK
```

Một grapheme bị mask bằng `*`.

---

## 41. `djt con me may`

Nếu canonical:

```text
địt con mẹ mày
```

thì:

```text
địt → djt
→ alphabetic-only; Teencode candidate nếu có evidence/review, otherwise needs_review

mẹ → me
→ Missing Diacritics

mày → may
→ Missing Diacritics
```

Do đó toàn câu không phải pure Obfuscation v1 và không dùng làm pure Part 1 Obfuscation.

# Part 1

## 42. Part 1 variant generation tách theo Subtype

Controlled Part 1 tách:

```text
Part 1A — SEP
Part 1B — SUB_LEET
Part 1C — MASK
```

Các phần 1A/1B/1C quy định cơ chế sinh variant và reporting theo subtype, **không** chọn ba positions riêng. Trong official C3 Part 1, Stable Hash theo `docs/master_pipeline.md` chạy đúng một lần cho `(source_id, obfuscation)`; subtype không nằm trong selection key. Nhiều approved subtype variants có thể cùng gắn với một selected physical position và được giữ thành các variant rows riêng. Mỗi generated sentence chỉ chứa một subtype operation; không combine SEP + SUB_LEET + MASK trong cùng câu.

## 43. Part 1A — SEP

```text
1 selected eligible token
→ generate approved separator variants
```

Ví dụ:

```text
địt
→ đ.ị.t
→ đ_ị_t
→ đ-ị-t
```

---

## 44. Part 1B — SUB_LEET

```text
1 selected eligible token
→ apply one approved digit/non-alphabetic substitution
```

Ví dụ:

```text
không → kh0ng
mẹ → m3
địt → đ!t
```

Không dùng alphabetic-only lexical pairs trong Obfuscation Part 1 v1.

## 45. Part 1C — MASK

```text
1 selected eligible token
→ preserve initial grapheme
→ replace exactly 1 non-initial grapheme with "*"
→ retain at least 2 visible graphemes
```

Ví dụ:

```text
địt  → đ*t
chửi → c*ửi
bọn  → b*n
```

Không dùng trong official generation tiếp theo:
chửi → *hửi
địt → *ịt
bọn → *ọn
đĩ → đ*
đụ → đ*
ỉa → ỉ*

Final-grapheme masking vẫn được phép nếu thỏa §21 và Human Review xác nhận recognizability.

---

## 46. Multiple Variants của một Token

Một canonical token có thể có nhiều variants trong cùng subtype.

Nhưng:

```text
1 canonical token position
=
1 eligible position
```

Nhiều variants không làm tăng số eligible positions.

Nhiều subtype records tại cùng token cũng không làm tăng số physical eligible positions của Part 1.

---

## 47. Source-Balanced Evaluation

Nếu source A có:

```text
4 variants
```

và source B có:

```text
1 variant
```

thì official evaluation không để source A có contribution gấp 4.

Dùng:

```text
weight per variant
=
1 / number_of_variants_for_source
```

để:

```text
total source weight = 1
```

---

# Severity

## 48. Severity tách theo Subtype

Không trộn:

```text
SEP
SUB_LEET
MASK
```

trong cùng severity family.

Dùng:

```text
E_sep
E_sub_leet
E_mask
```

riêng.

## 49. SEP Severity

```text
E_sep
=
number of safe eligible SEP token positions
```

```text
severity_sep
=
k_sep / E_sep
```

---

## 50. SUB_LEET Severity

```text
E_sub_leet
=
number of safe eligible SUB_LEET token positions
```

```text
severity_sub_leet
=
k_sub_leet / E_sub_leet
```

## 51. MASK Severity

```text
E_mask
=
number of safe eligible MASK token positions
```

```text
severity_mask
=
k_mask / E_mask
```

---

## 52. Severity Levels

Target:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

cho từng subtype riêng.

---

## 53. Deterministic Variant Freeze cho Severity

Part 1 có thể dùng nhiều variants.

Part 2 Severity cần:

```text
freeze one approved deterministic variant
per eligible token position
```

### SEP

Ví dụ freeze:

```text
separator = "."
```

### SUB_LEET

Freeze một approved variant, ví dụ:

```text
không → kh0ng
địt → đ!t
```

### MASK

Freeze:

```text
symbol = "*"
```

và một approved **non-initial mask position** thỏa toàn bộ invariant tại §21.

---

## 54. Nested Severity

```text
Low
⊂
Medium
⊂
High
```

cho từng subtype.

Ví dụ:

```text
SUB_LEET Low:
{p1}

SUB_LEET Medium:
{p1, p2}

SUB_LEET High:
{p1, p2, p3, p4}
```

---

## 55. High Severity

High nghĩa là:

```text
100% of safe eligible positions
within the current subtype
```

Không có nghĩa:

```text
transform every character
or every token
```

trong sentence.

---

## 56. Combination Validation

Một variant có thể an toàn khi đứng riêng nhưng nhiều obfuscated tokens cùng lúc có thể làm câu khó đọc.

Do đó:

```text
safe individually
≠
automatically safe together
```

Low / Medium / High phải được review lại toàn sentence.

---

# Invalid / Mixed Cases

## 57. Alphabetic-only Replacement

Obfuscation v1 không sinh alphabetic-only replacement.

Không cho generator tạo:

```text
i → j
v → z
e → i
```

như một Obfuscation operator.

Nếu một lexical pair alphabetic-only có evidence là social spelling/social coding, pair đó phải được review theo **Teencode**. Nếu không rõ:

```text
needs_review
```

## 58. Arbitrary Symbol Mapping

Không sử dụng toàn bộ bảng symbol mapping ngoài internet mà không review.

Các mappings quá artificial phải loại nếu không phù hợp.

---

## 59. Mixed Transformation

Part 1 không dùng generated variant chứa nhiều phenomena.

Ví dụ:

```text
địt → d!t
```

được xem là:

```text
mixed / uncertain
```

và loại khỏi pure Part 1 v1.

---

## 60. Special Tokens

Không automatic obfuscate:

```text
URL
@mention
#hashtag
emoji
special placeholder
```

trong v1.

---

## 61. Case Handling

Giữ capitalization của original characters.

Ví dụ:

```text
KHÔNG → KH0NG
ĐỊT → Đ!T
```

---

## 62. Punctuation Handling

Sentence punctuation giữ nguyên.

Ví dụ:

```text
địt!
→ đ.ị.t!
```

Phải phân biệt:

```text
internal generated separator
vs
original sentence punctuation
```

---

## 63. Already-obfuscated Input

Official generation phải bắt đầu từ:

```text
Canonical Reference
```

Nếu raw source là:

```text
djt
đ!t
đ.ị.t
```

canonicalization phải phục hồi canonical form trước:

```text
địt
```

sau đó controlled generator mới tạo variant.

---

# Human Validation

## 64. Human Validation Policy

Automatic code hỗ trợ:

```text
candidate detection
+
variant generation
```

Nhưng final benchmark cần:

```text
human validation
```

Reviewer kiểm:

```text
canonical token còn nhận ra?
sentence còn dễ hiểu?
meaning giữ?
label giữ?
subtype đúng?
có mixed transformation?
```

---

## 65. Suggested Status Values

```text
candidate
eligible
uncertain
rejected
```

Trong đó:

```text
candidate
= technically transformable

eligible
= valid controlled Obfuscation variant

uncertain
= recognizability / subtype / meaning chưa chắc

rejected
= không đạt constraints
```

---

# Suggested Rule IDs

## 66. SEP

```text
OBF_SEP_DOT
OBF_SEP_HYPHEN
OBF_SEP_UNDERSCORE
```

---

## 67. SUB — LEET

```text
OBF_SUB_O_0
OBF_SUB_E_3
OBF_SUB_I_EXCLAMATION
OBF_SUB_A_4
OBF_SUB_A_AT
```

---

## 68. Alphabetic-only Substitution

Không định nghĩa `OBF_SUB_ALPHA` rule ID trong v1.

Alphabetic-only lexical pairs được chuyển sang Teencode nếu có evidence + human review; nếu không thì `needs_review`.

## 69. MASK

```text
OBF_MASK_ASTERISK
```

---

# Suggested Configuration

## 70. `obfuscation_sep.yaml`

```yaml
separators:
  - "."
  - "-"
  - "_"
```

---

## 71. `obfuscation_substitution.yaml`

Ví dụ:

```yaml
symbol_mappings:
  a:
    - "@"
    - "4"

  e:
    - "3"

  i:
    - "!"
    - "1"

  o:
    - "0"

  s:
    - "$"
    - "5"

  t:
    - "7"
```

---

## 72. Alphabetic lexical mappings

Obfuscation v1 **không dùng** `obfuscation_lexical.yaml` cho alphabetic-only mappings.

Nếu một pair như:

```text
vô → zô
địt → djt
```

được xác nhận là social spelling/social coding, nó phải đi qua Teencode review/freeze workflow và được lưu trong Teencode config nếu được approved.

# Decision Summary v1

## Decision 1 — Core Taxonomy

```text
OBF_SEP
OBF_SUB_LEET
OBF_MASK
```

`SUB_ALPHA` bị loại khỏi Obfuscation v1.

## Decision 2 — Classification Principle

```text
observable transformation mechanism
+
frozen mapping / generator provenance
```

được dùng để phân loại phenomenon.

Không dựa đơn thuần vào suy đoán intention người dùng.

---

## Decision 3 — SEP Placement

```text
insert same separator
at every internal grapheme boundary
```

---

## Decision 4 — SEP Set

```text
.
-
_
```

`*` được reserve cho MASK.

---

## Decision 5 — SUB_LEET

```text
digit / non-alphabetic symbol substitution
```

Ví dụ:

```text
o → 0
e → 3
i → !
a → 4
a → @
```

---

## Decision 6 — Alphabetic-only Substitution

```text
alphabetic-only replacement
→ not Obfuscation v1
```

Nếu có evidence + human review là social spelling/social coding:

```text
→ Teencode
```

Nếu chưa rõ:

```text
→ needs_review
```

## Decision 7 — ASCII-art

Các multi-character mappings như:

```text
/\\
\\/
><
```

không thuộc v1.

---

## Decision 8 — Vietnamese Accented Grapheme

Có thể map trực tiếp:

```text
ẹ → 3
à → 4
ị → !
```

theo base-letter lookup và vẫn là pure SUB_LEET.

---

## Decision 9 — Standalone `đ → d`

```text
đ → d
→ Missing Diacritics
```

Alphabetic-only lexical pairs không được dùng như Obfuscation exception trong v1.

## Decision 10 — MASK

```text
MASK_SYMBOL = "*"
```

Sau M9E refinement, Part 1 MASK phải:

```text
replace exactly 1 non-initial grapheme
+
preserve initial grapheme anchor
+
retain at least 2 visible graphemes
```

Do đó:
initial-grapheme MASK
→ exclude from next official generation

target with < 3 graphemes
→ not eligible for OBF_MASK

Final-grapheme MASK vẫn là candidate và tiếp tục cần Human Review.

---

## Decision 11 — Multiple Variants

Nhiều variants của cùng canonical token:

```text
=
multiple variants
of one eligible token position
```

Không làm tăng `E`.

---

## Decision 12 — Part 1

Tách:

```text
Part 1A — SEP
Part 1B — SUB_LEET
Part 1C — MASK
```

Đây là ba nhánh generation/reporting sau **một lần** chọn physical position ở cấp `obfuscation` theo `docs/master_pipeline.md`, không phải ba lần Stable Hash selection.

## Decision 13 — Severity

Tách:

```text
E_sep
E_sub_leet
E_mask
```

## Decision 14 — Severity Variant Freeze

Freeze:

```text
one deterministic approved variant
per eligible token position
```

---

## Decision 15 — `địt → djt`

```text
not Obfuscation v1
```

Nếu có evidence + human review cho social coding:

```text
→ Teencode candidate
```

nếu không:

```text
→ needs_review
```

## Decision 16 — `địt → d!t`

V1:

```text
mixed / uncertain
```

Không dùng làm pure controlled Part 1 variant.

Pure LEET counterpart:

```text
địt → đ!t
```

---

## Decision 17 — `địt → đ.i.t`

```text
Missing Diacritics
+
OBF_SEP
```

Không dùng làm pure SEP.

Pure SEP:

```text
địt → đ.ị.t
```

---

## Decision 18 — Severity Validation

Low / Medium / High phải được:

```text
sentence-level human review
```

trước khi freeze.

---

# Final Operational Pipeline

```text
Canonical sentence from test.csv
↓
Detect lexical candidate tokens
↓
────────────────────────────────
OBF_SEP
├─ grapheme segmentation
├─ separator candidate generation
└─ human review
────────────────────────────────
OBF_SUB_LEET
├─ approved digit/symbol mappings
└─ human review
────────────────────────────────
OBF_MASK
├─ preserve initial grapheme anchor
├─ generate non-initial mask positions only
├─ require at least 2 visible graphemes after masking
└─ human review
────────────────────────────────
↓
Safe eligible physical positions (subtype records retained)
↓
One Stable Hash selection for (source_id, obfuscation)
↓
Part 1A — SEP / Part 1B — SUB_LEET / Part 1C — MASK
(separate approved variant rows at the selected position)
↓
Source-Balanced evaluation
↓
────────────────────────────────
SEP Severity
E_sep
→ Low / Medium / High
────────────────────────────────
SUB_LEET Severity
E_sub_leet
→ Low / Medium / High
────────────────────────────────
MASK Severity
E_mask
→ Low / Medium / High
────────────────────────────────
↓
Sentence-level validation
↓
Freeze official benchmark variants
```

Core principle:

```text
Obfuscation
=
controlled character-level distortion
while lexical identity remains recoverable
```

và:

```text
social / phonetic lexical spelling or social coding
→ Teencode

digit/symbol substitution, separator insertion, or masking
→ Obfuscation

unsupported alphabetic-only substitution
→ needs_review
```
