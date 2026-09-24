# Obfuscation / Character-level Evasive Transformation — Operational Rules v1

## 1. Definition

Trong phạm vi đề tài, **Obfuscation** là hiện tượng làm biến dạng surface form của một canonical token bằng các phép biến đổi ở **character level**, sao cho:

- canonical lexical item vẫn có thể được người đọc nhận diện;
- intended meaning vẫn được giữ;
- ground-truth label vẫn được giữ;
- exact surface string khác canonical form.

Ví dụ:

```text
không → kh0ng
địt → đ!t
địt → djt
địt → đ*t
địt → đ.ị.t
địt → đ_ị_t
```

Obfuscation thường xuất hiện trong các cách viết nhằm tránh exact keyword matching hoặc filtering trên mạng xã hội.

Tuy nhiên benchmark không suy đoán chắc chắn intention thật của người dùng.

Operationally:

```text
phenomenon classification
=
observable transformation mechanism
+
frozen mapping / rule
```

---

## 2. Core distinction với Teencode

### Teencode / Social Spelling

Teencode tạo ra một **social spelling / lexical form thay thế**, thường phản ánh cách phát âm hoặc thói quen giao tiếp.

Ví dụ:

```text
không → khum
không → hong
không → hem
không → hăm
yêu → iu
```

Đây là:

```text
phonetic / lexical-level respelling
```

### Obfuscation

Obfuscation giữ lexical identity / structural skeleton của từ tương đối rõ, nhưng biến đổi một hoặc nhiều characters để exact string khác canonical form.

Ví dụ:

```text
không → kh0ng
địt → djt
địt → đ!t
địt → đ*t
địt → đ.ị.t
```

Đây là:

```text
character-level surface distortion
```

### Operational boundary

```text
social lexical / phonetic respelling
→ Teencode

character-level evasive transformation
while lexical identity remains recoverable
→ Obfuscation
```

---

## 3. Obfuscation Subtypes v1

Obfuscation v1 gồm ba subtype chính:

```text
OBF_SEP
→ separator insertion

OBF_SUB
→ character substitution

OBF_MASK
→ character masking
```

Trong `OBF_SUB` có thể phân tích tiếp:

```text
OBF_SUB
├── SUB_LEET
│   digit / non-alphabetic symbol substitution
└── SUB_ALPHA
    approved alphabetic evasive substitution
```

Ví dụ:

```text
OBF_SEP:
địt → đ.ị.t
địt → đ_ị_t

SUB_LEET:
không → kh0ng
địt → đ!t
mẹ → m3
mày → m4y

SUB_ALPHA:
địt → djt

OBF_MASK:
địt → đ*t
mẹ → m*
```

---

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

# Part B — OBF_SUB

## 10. OBF_SUB Definition

`OBF_SUB` là việc thay thế một hoặc nhiều canonical grapheme bằng character khác theo **approved obfuscation mapping**, trong khi lexical identity của token vẫn recoverable.

Ví dụ:

```text
không → kh0ng
địt → đ!t
mẹ → m3
địt → djt
```

`OBF_SUB` gồm:

```text
SUB_LEET
+
SUB_ALPHA
```

---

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

# Part C — SUB_ALPHA

## 15. SUB_ALPHA Definition

`SUB_ALPHA` là approved alphabetic character-level obfuscation.

Ví dụ:

```text
địt → djt
```

Trong taxonomy v1, nếu lexical pair này đã được:

```text
collected
+
reviewed
+
approved
+
frozen
```

thì:

```text
địt → djt
→ OBF_SUB / SUB_ALPHA
```

---

## 16. SUB_ALPHA khác Teencode như thế nào

Không phải mọi alphabetic replacement đều là Obfuscation.

Ví dụ:

```text
không → khum
không → hong
không → hem
yêu → iu
```

được xem là:

```text
Teencode
```

vì đó là:

```text
social lexical / phonetic respelling
```

Trong khi:

```text
địt → djt
```

được xem là:

```text
approved character-level evasive lexical mapping
```

nếu pair đã freeze.

Boundary:

```text
phonetic / lexical social spelling
→ Teencode

approved character-level disguise
→ OBF_SUB / SUB_ALPHA
```

---

## 17. SUB_ALPHA không dùng Global Arbitrary Replacement

Không cho generator tự động áp dụng:

```text
i → j
e → i
a → e
```

trên mọi từ.

Thay vào đó, alphabetic obfuscation v1 sử dụng:

```text
lexical-pair-based mapping
```

Ví dụ:

```yaml
- canonical: "địt"
  variants:
    - "djt"
```

Lý do:

- tránh artificial outputs;
- tránh overlap với Teencode;
- giữ mapping có evidence/review cụ thể.

---

## 18. `đ → d` Standalone Rule

Standalone transformation:

```text
đ → d
```

vẫn thuộc:

```text
Missing Diacritics
```

Ví dụ:

```text
đẹp → dep
```

là Missing Diacritics.

Tuy nhiên approved lexical pair:

```text
địt → djt
```

được xét như một **whole approved obfuscation mapping**, không decomposition thành:

```text
đ → d
ị → j
```

trong official benchmark.

Do đó:

```text
standalone systematic stripping
→ Missing Diacritics

approved lexical pair địt → djt
→ OBF_SUB / SUB_ALPHA
```

---

# Part D — OBF_MASK

## 19. OBF_MASK Definition

`OBF_MASK` là việc thay một canonical grapheme bằng generic masking symbol.

Ví dụ:

```text
địt → đ*t
mẹ → m*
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

## 21. MASK Part 1 Rule

Trong Part 1:

```text
1 selected token
→ replace exactly 1 grapheme with "*"
```

Ví dụ:

```text
địt → đ*t
mẹ → m*
```

Không dùng:

```text
địt → ***
```

vì lexical identity bị mất quá nhiều.

---

# Common Eligibility Rules

## 22. Candidate vs Eligible

Cả:

```text
OBF_SEP
OBF_SUB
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
→ Teencode

không → hong
→ Teencode

yêu → iu
→ Teencode
```

Trong khi:

```text
không → kh0ng
→ OBF_SUB / SUB_LEET

địt → djt
→ OBF_SUB / SUB_ALPHA
```

---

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
→ Missing Diacritics

không → khong
→ Missing Diacritics
```

Trong khi:

```text
địt → djt
→ OBF_SUB / SUB_ALPHA
```

nếu lexical pair đã freeze.

---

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
địt → djt
→ SUB_ALPHA

địt → đ!t
→ SUB_LEET

địt → đ*t
→ MASK

địt → đ.ị.t
→ SEP
```

---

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
OBF_SUB / SUB_LEET
```

vì:

```text
o → 0
```

là character-level substitution.

---

## 35. `địt → djt`

```text
OBF_SUB / SUB_ALPHA
```

nếu pair:

```text
địt ↔ djt
```

đã được review và freeze.

---

## 36. `địt → đ!t`

```text
OBF_SUB / SUB_LEET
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
→ OBF_SUB / SUB_ALPHA

mẹ → me
→ Missing Diacritics

mày → may
→ Missing Diacritics
```

Do đó toàn câu:

```text
djt con me may
```

là:

```text
mixed transformation
```

Không dùng làm pure Part 1 Obfuscation.

---

# Part 1

## 42. Part 1 tách theo Subtype

Controlled Part 1 tách:

```text
Part 1A — SEP
Part 1B — SUB
Part 1C — MASK
```

Không combine subtype trong cùng một Part 1 variant.

---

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

## 44. Part 1B — SUB

```text
1 selected eligible token
→ apply one approved substitution variant
```

Ví dụ:

```text
không → kh0ng
mẹ → m3
địt → đ!t
địt → djt
```

Mỗi pair phải thuộc approved mapping/lexical variant pool.

---

## 45. Part 1C — MASK

```text
1 selected eligible token
→ replace exactly 1 grapheme with "*"
```

Ví dụ:

```text
địt → đ*t
mẹ → m*
```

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
SUB
MASK
```

trong cùng severity family.

Dùng:

```text
E_sep
E_sub
E_mask
```

riêng.

---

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

## 50. SUB Severity

```text
E_sub
=
number of safe eligible SUB token positions
```

```text
severity_sub
=
k_sub / E_sub
```

---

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

### SUB

Freeze một approved variant, ví dụ:

```text
không → kh0ng
địt → djt
```

### MASK

Freeze:

```text
symbol = "*"
```

và một approved mask position.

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
SUB Low:
{p1}

SUB Medium:
{p1, p2}

SUB High:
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

## 57. Arbitrary Alphabetic Replacement

Không cho generator tự động tạo:

```text
mọi i → j
mọi e → i
```

Alphabetic obfuscation phải:

```text
lexical-pair-based
+
reviewed
+
frozen
```

---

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

## 68. SUB — Alphabetic

Ví dụ:

```text
OBF_SUB_DIT_DJT
```

Lexical pair:

```yaml
canonical: "địt"
variant: "djt"
phenomenon: "obfuscation"
subtype: "sub_alpha"
```

---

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

## 72. `obfuscation_lexical.yaml`

Ví dụ:

```yaml
- canonical: "địt"
  variants:
    - "djt"
```

Các lexical mappings phải được:

```text
collected
reviewed
approved
frozen
```

trước official benchmark generation.

---

# Decision Summary v1

## Decision 1 — Core Taxonomy

```text
OBF_SEP
OBF_SUB
OBF_MASK
```

Trong đó:

```text
OBF_SUB
├── SUB_LEET
└── SUB_ALPHA
```

---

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

## Decision 6 — SUB_ALPHA

Alphabetic evasive forms được phép nếu là:

```text
approved lexical mapping
```

Ví dụ:

```text
địt → djt
```

Không dùng global arbitrary replacement.

---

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

Nhưng approved pair:

```text
địt → djt
→ SUB_ALPHA
```

được xử lý như whole lexical mapping.

---

## Decision 10 — MASK

```text
MASK_SYMBOL = "*"
```

Part 1 chỉ replace:

```text
exactly 1 grapheme
```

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
Part 1B — SUB
Part 1C — MASK
```

---

## Decision 13 — Severity

Tách:

```text
E_sep
E_sub
E_mask
```

---

## Decision 14 — Severity Variant Freeze

Freeze:

```text
one deterministic approved variant
per eligible token position
```

---

## Decision 15 — `địt → djt`

```text
pure OBF_SUB / SUB_ALPHA
```

nếu pair được review + freeze.

---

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
OBF_SUB
├─ approved symbol mappings
├─ approved lexical mappings
└─ human review
────────────────────────────────
OBF_MASK
├─ mask candidate positions
└─ human review
────────────────────────────────
↓
Safe eligible positions by subtype
↓
Part 1A — SEP
Part 1B — SUB
Part 1C — MASK
↓
Source-Balanced evaluation
↓
────────────────────────────────
SEP Severity
E_sep
→ Low / Medium / High
────────────────────────────────
SUB Severity
E_sub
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
social / phonetic lexical spelling
→ Teencode

character-level disguise
→ Obfuscation
```
