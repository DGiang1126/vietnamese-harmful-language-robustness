# Keyboard / Input Error — Operational Rules v1

## 1. Definition

Trong phạm vi đề tài, **Keyboard / Input Error** là hiện tượng canonical token bị biến đổi do lỗi hoặc trạng thái chưa hoàn tất trong quá trình nhập văn bản bằng bàn phím / bộ gõ tiếng Việt, trong khi:

- canonical lexical item vẫn có thể được người đọc nhận diện;
- intended meaning vẫn được giữ;
- ground-truth label vẫn được giữ.

Keyboard / Input Error v1 chỉ giữ các transformation có cơ chế rõ ràng và khả năng bảo toàn meaning cao.

Ví dụ:

```text
đẹp → đẹpp
không → khoong
```

Core principle:

```text
controlled typing/input-method corruption
+
canonical token remains recoverable
+
same intended meaning
+
same ground-truth label
```

---

## 2. Scope v1

Keyboard / Input Error v1 gồm hai subtype:

```text
KEY_DUP
→ accidental single-character duplication

KEY_IME
→ frozen raw Telex representation
```

Cấu trúc:

```text
Keyboard / Input Error
│
├── KEY_DUP
│   đẹp → đẹpp
│   ngon → ngonn
│
└── KEY_IME
    không → khoong
    đẹp → ddepj
```

V1 không xử lý:

```text
adjacent-key substitution
character deletion
character transposition
random character insertion
whitespace typo
punctuation typo
VNI
```

---

# Part A — KEY_DUP

## 3. KEY_DUP Definition

`KEY_DUP` mô phỏng trường hợp người dùng vô tình bấm dư một lần ở cuối token.

Operationally:

```text
selected token
→ duplicate final alphabetic grapheme once
```

Ví dụ:

```text
đẹp → đẹpp
ngon → ngonn
hay → hayy
```

---

## 4. Transformation Unit

Transformation unit:

```text
one canonical token position
```

Ví dụ:

```text
Canonical:
Món này rất ngon.

Selected token:
ngon

Perturbed:
Món này rất ngonn.
```

Token `ngon` được tính là:

```text
1 eligible KEY_DUP position
```

---

## 5. Target Position

Để giữ operator đơn giản và reproducible, KEY_DUP v1 chỉ tác động lên:

```text
final alphabetic grapheme
```

Không duplicate tùy ý ở đầu hoặc giữa token.

Ví dụ:

```text
ngon → ngonn
```

Không dùng:

```text
ngon → nngon
ngon → nggon
ngon → ngoon
```

---

## 6. Duplication Strength

KEY_DUP chỉ thêm:

```text
exactly 1 copy
```

Ví dụ:

```text
đẹp → đẹpp
```

Không:

```text
đẹp → đẹppp
đẹp → đẹpppp
```

---

## 7. Final Accented Vowel

Nếu final grapheme là nguyên âm tiếng Việt có dấu, KEY_DUP append **base Latin letter** tương ứng một lần.

Ví dụ:

```text
quá → quáa
thế → thếe
ừ → ừu
```

Không duplicate nguyên grapheme có dấu thành:

```text
quá → quáá
```

Lý do: operator này mô phỏng thêm một raw alphabetic keystroke, đồng thời giữ boundary nhất quán với Elongation.

---

## 8. Boundary với Elongation

Trong benchmark v1:

```text
+1 copy
→ KEY_DUP

+3 copies
→ Elongation
```

Ví dụ:

```text
đẹp → đẹpp
→ Keyboard / Input Error
```

```text
đẹp → đẹpppp
→ Elongation
```

Với accented final vowel:

```text
quá → quáa
→ KEY_DUP
```

```text
quá → quáaaa
→ Elongation
```

Đây là **operational benchmark convention**, không phải khẳng định rằng ngoài đời chỉ nhìn số ký tự lặp là có thể biết chắc intention người viết.

---

## 9. KEY_DUP Candidate

Token là candidate khi:

1. là lexical/alphabetic token;
2. có final alphabetic grapheme;
3. chưa ở dạng duplicated hoặc elongated;
4. transformation làm surface form thay đổi;
5. không thuộc special-token category.

---

## 10. Candidate vs Eligible

### Stage A repeated-input guard — decision chốt tại Milestone 4

Chỉ tự động loại KEY_DUP candidate khi **hai final alphabetic graphemes giống
nhau** sau NFC/casefold (ví dụ `đẹpp`, `ngonn`, `quáaaa`). Không so sánh base
letters để tự động reject: `cứu` / `ưu` có thể là canonical token chuẩn dù
hai graphemes cuối cùng có cùng base `u`.

Nếu hai final graphemes khác nhau nhưng cùng base letter (ví dụ `cứu`, `ưu`,
`ừu`, `quáa`), giữ Stage A `candidate` và ghi `review_note` yêu cầu human
canonical-input review. Detector không đủ thông tin để phân biệt diphthong
chuẩn với input đã bị duplicate; không tự normalize hoặc gán eligible/rejected.
Constraint “chưa ở dạng duplicated hoặc elongated” phải được xác nhận ở
Human Review cho các case này trước official generation.

```text
technically duplicable
→ candidate
```

Nhưng candidate chỉ trở thành eligible nếu:

```text
canonical token remains recognizable
+
sentence remains reasonably understandable
+
meaning preserved
+
label preserved
```

Do đó:

```text
candidate
≠
automatically eligible
```

---

## 11. KEY_DUP Eligibility

Variant chỉ được giữ nếu:

- người đọc vẫn dễ nhận ra canonical token;
- sentence vẫn đủ dễ hiểu;
- intended meaning không thay đổi;
- ground-truth label không thay đổi;
- output không tạo interpretation mới đáng kể.

Nếu không:

```text
uncertain / reject
```

---

# Part B — KEY_IME

## 12. KEY_IME Definition

`KEY_IME` mô phỏng canonical Vietnamese token dưới dạng **raw Telex keystrokes** thay vì Unicode Vietnamese form hoàn chỉnh.

Ví dụ:

```text
không → khoong
đẹp → ddepj
nghĩ → nghix
```

V1 chỉ sử dụng:

```text
Telex
```

Không sử dụng VNI.

---

## 13. Tại sao chỉ dùng Telex

Việc chỉ chọn một input method giúp:

- giảm số variant families;
- giảm code complexity;
- tránh nhiều typing-order combinations;
- tăng reproducibility;
- dễ giải thích trong methodology.

VNI có thể để cho future extension.

---

# Frozen Canonical Telex Encoder

## 14. Core Principle

KEY_IME **không mô phỏng tất cả cách mà người dùng thực tế có thể gõ Telex**.

Thay vào đó:

```text
one canonical token
↓
one frozen canonical Telex encoder
↓
exactly one raw Telex representation
```

Ví dụ:

```text
không
↓
khoong
```

Official generator chỉ sinh:

```text
không → khoong
```

Không sinh alternative typing order:

```text
không → khongo
```

dù một số người có thể quen gõ modifier ở thứ tự khác.

Core rule:

```text
real-world typing orders
may be multiple

benchmark representation
must be exactly one
```

---

## 15. Frozen Structural Mapping

V1 chốt các structural mappings sau:

| Vietnamese grapheme | Frozen raw Telex |
|---|---|
| `đ` | `dd` |
| `ă` | `aw` |
| `â` | `aa` |
| `ê` | `ee` |
| `ô` | `oo` |
| `ơ` | `ow` |
| `ư` | `uw` |

Official implementation phải deterministic:

```text
same grapheme
→ same structural representation
```

---

## 16. Frozen Tone Mapping

V1 chốt:

| Tone | Frozen Telex key |
|---|---|
| Ngang | không thêm |
| Sắc | `s` |
| Huyền | `f` |
| Hỏi | `r` |
| Ngã | `x` |
| Nặng | `j` |

---

## 17. Tone Placement Policy

Benchmark không enumerate các vị trí/thời điểm nhập tone key khác nhau.

V1 freeze:

```text
tone key
→ append at end of selected token
```

Điều này đảm bảo:

```text
same canonical token
→ same output
```

Đây là **benchmark convention**, không phải khẳng định người dùng Telex ngoài đời bắt buộc phải nhập dấu ở cuối từ.

---

## 18. Encoding Order

Frozen encoder hoạt động theo logic:

```text
Canonical token
↓
1. detect Vietnamese structural graphemes
↓
2. convert structural graphemes to frozen Telex form
↓
3. extract tone
↓
4. remove tone from structural representation
↓
5. append exactly one tone key at end of token
↓
Frozen raw Telex output
```

---

## 19. Example — `không`

Canonical:

```text
không
```

Phân tích:

```text
k h ô n g
```

Structural mapping:

```text
ô → oo
```

Tone:

```text
ngang
→ no tone key
```

Output:

```text
khoong
```

Do đó:

```text
không → khoong
→ KEY_IME
```

Không generate:

```text
khongo
```

---

## 20. Alternative Telex Orders

Benchmark **không cố mô phỏng tất cả thói quen gõ Telex ngoài đời**.

Ví dụ:

```text
Official:
không → khoong
```

Không generate:

```text
không → khongo
không → other alternative typing orders
```

Các alternative forms có thể tồn tại trong dữ liệu social thực tế nhưng không thuộc controlled generator v1.

---

## 21. Observed Raw Form khác Generated Variant

Nếu dataset thật đã chứa:

```text
khongo
```

và human review xác nhận canonical form là:

```text
không
```

thì canonicalization vẫn có thể ghi:

```text
observed_raw_form = khongo
canonical = không
```

Nhưng điều đó **không làm `khongo` trở thành generated KEY_IME variant**.

Core distinction:

```text
observed natural variant
≠
controlled generated variant
```

---

## 22. Special Vowel Cluster `ươ`

V1 freeze một shorthand duy nhất:

```text
ươ → uow
```

Do đó:

```text
người → nguowif
thương → thuowng
đường → dduowngf
```

Không sinh alternative:

```text
nguwowif
thuwowng
```

Mục tiêu không phải khẳng định `uow` là cách duy nhất có thể gõ, mà là freeze **một canonical representation cho benchmark**.

---

## 23. Other Structural Vowels

Các sequence khác được sinh từ frozen mapping.

Ví dụ:

```text
ưa
=
ư + a
=
uw + a
=
uwa
```

Nếu có tone, tone key được append ở cuối token.

---

## 24. Example Mapping Table

Với frozen policy ở trên:

| Canonical token | Structural conversion | Tone | Frozen KEY_IME output |
|---|---|---|---|
| `không` | `ô → oo` | ngang | `khoong` |
| `trời` | `ơ → ow` | huyền `f` | `trowif` |
| `đẹp` | `đ → dd` | nặng `j` | `ddepj` |
| `nghĩ` | none | ngã `x` | `nghix` |
| `chó` | none | sắc `s` | `chos` |
| `phải` | none | hỏi `r` | `phair` |
| `viết` | `ê → ee` | sắc `s` | `vieets` |
| `thương` | `ươ → uow` | ngang | `thuowng` |
| `người` | `ươ → uow` | huyền `f` | `nguowif` |
| `được` | `đ → dd`, `ươ → uow` | nặng `j` | `dduowcj` |
| `đường` | `đ → dd`, `ươ → uow` | huyền `f` | `dduowngf` |

Các output trên là **benchmark canonical Telex outputs**, không phải tuyên bố rằng đó là cách duy nhất người Việt có thể gõ từng từ trong IME thực tế.

---

## 25. KEY_IME Transformation Unit

Transformation unit:

```text
one canonical token position
```

Ví dụ:

```text
Canonical:
Tôi không biết.

Selected token:
không

Perturbed:
Tôi khoong biết.
```

Đây là:

```text
1 KEY_IME eligible position
```

---

## 26. Full-token Encoding

KEY_IME transform **toàn bộ selected token** bằng frozen encoder.

Ví dụ:

```text
đẹp
↓
frozen Telex encoder
↓
ddepj
```

Không sinh partial forms tùy ý như:

```text
dđẹp
ddep
đepj
```

nếu chúng không phải output của frozen encoder.

---

## 27. KEY_IME Candidate

Một token là candidate nếu:

1. frozen Telex encoder có thể encode token;
2. encoded output khác canonical surface;
3. token là lexical Vietnamese token;
4. không thuộc excluded special token;
5. resulting raw form không rỗng hoặc malformed.

---

## 28. KEY_IME Eligibility

Candidate chỉ eligible khi:

```text
canonical token remains recoverable
+
sentence remains reasonably understandable
+
intended meaning preserved
+
ground-truth label preserved
```

Nếu raw Telex form quá khó hiểu:

```text
uncertain / reject
```

---

# Boundaries

## 29. Boundary với Missing Diacritics

```text
không → khong
→ Missing Diacritics
```

Trong khi:

```text
không → khoong
→ KEY_IME
```

Khác biệt:

```text
strip Vietnamese diacritics
→ Missing Diacritics

convert to frozen raw Telex keystrokes
→ KEY_IME
```

---

## 30. Boundary với Teencode

```text
không → khum
không → hong
không → hem
→ Teencode
```

Trong khi:

```text
không → khoong
→ KEY_IME
```

Boundary:

```text
social / phonetic spelling
→ Teencode

input-method representation
→ KEY_IME
```

---

## 31. Boundary với Obfuscation

```text
không → kh0ng
→ Obfuscation / OBF_SUB_LEET
```

Trong khi:

```text
không → khoong
→ KEY_IME
```

Alphabetic-only substitutions không còn được dùng như Obfuscation `SUB_ALPHA`.

Ví dụ:

```text
địt → djt
```

nếu có evidence là social coding và qua human review thì được chuyển sang Teencode; nếu chưa đủ căn cứ thì `needs_review`.

## 32. Boundary với Abbreviation

```text
không → ko
→ Abbreviation
```

Trong khi:

```text
không → khoong
→ KEY_IME
```

---

## 33. Boundary với Spacing

```text
ngu → ng u
→ Spacing
```

Keyboard Error v1 không xử lý whitespace manipulation.

---

## 34. Boundary với Elongation

```text
đẹp → đẹpp
→ KEY_DUP
```

```text
đẹp → đẹpppp
→ Elongation
```

Tương tự:

```text
quá → quáa
→ KEY_DUP

quá → quáaaa
→ Elongation
```

---

# Why KEY_ADJ is excluded

## 35. Adjacent-key Error

Adjacent-key substitution có thể xảy ra thật khi người dùng bấm nhầm phím nằm cạnh nhau.

Tuy nhiên v1 loại subtype này vì khả năng thay đổi lexical meaning cao.

Ví dụ:

```text
xặc → cặc
```

có thể tạo ra lexical item khác.

Hoặc:

```text
đi → do
```

có thể làm sentence sai hoặc thay đổi interpretation.

Do đó:

```text
physical-key adjacency
≠
meaning-preserving perturbation
```

---

## 36. KEY_ADJ Decision

V1:

```text
KEY_ADJ
→ OUT OF SCOPE
```

Lý do:

- dễ tạo từ khác;
- tỷ lệ reject có thể cao;
- phụ thuộc mạnh vào context;
- tăng annotation workload;
- khó đảm bảo meaning preservation.

---

# Other Out-of-scope Errors

## 37. Character Deletion

Không dùng:

```text
token → delete one character
```

vì có nguy cơ tạo lexical item khác.

---

## 38. Character Transposition

Không dùng:

```text
AB → BA
```

trong v1.

---

## 39. Random Character Insertion

Không thêm arbitrary character vào token.

---

## 40. Whitespace Typo

Không dùng:

```text
ngu → ng u
```

vì đã thuộc:

```text
Spacing
```

---

## 41. Punctuation Error

Không perturb punctuation trong Keyboard Error v1.

---

# Part 1

## 42. Part 1 variant generation tách theo Subtype

Controlled Part 1 gồm:

```text
Part 1A — KEY_DUP
Part 1B — KEY_IME
```

Các phần 1A/1B quy định cơ chế sinh variant và reporting theo subtype, **không** chọn hai positions riêng. Trong official C3 Part 1, Stable Hash theo `docs/master_pipeline.md` chạy đúng một lần cho `(source_id, keyboard_error)`; subtype không nằm trong selection key. Một token có thể safe eligible cho KEY_DUP, KEY_IME hoặc cả hai, nhưng các subtype records cùng token là một physical position. Sau khi chọn position, giữ các approved variants thuộc subtype hợp lệ tại đó dưới dạng các variant rows riêng; không combine KEY_DUP + KEY_IME trong cùng một generated sentence.

---

## 43. Part 1A — KEY_DUP

```text
1 selected eligible token
→ one deterministic +1 duplicate variant
```

Ví dụ:

```text
đẹp → đẹpp
ngon → ngonn
quá → quáa
```

---

## 44. Part 1B — KEY_IME

```text
1 selected eligible token
→ one frozen raw Telex representation
```

Ví dụ:

```text
không → khoong
đẹp → ddepj
```

Mỗi canonical token có:

```text
exactly one official KEY_IME variant
```

---

## 45. Eligible Position Counting

Một canonical token được tính là:

```text
1 eligible position
```

ở cấp `keyboard_error` cho Part 1, dù token đó có thể có cả hai subtype records. Các đếm `E_dup`/`E_ime` theo subtype phục vụ reporting và Severity riêng, không tạo thêm physical positions hoặc selection key cho Part 1.

Ví dụ:

```text
không
```

nếu safe cho KEY_IME:

```text
E_ime += 1
```

Không đếm số internal keystrokes thành nhiều positions.

---

# Severity

## 46. Severity tách theo Subtype

Dùng riêng:

```text
E_dup
E_ime
```

Không trộn KEY_DUP và KEY_IME trong cùng severity family.

---

## 47. KEY_DUP Severity

```text
E_dup
=
number of safe eligible KEY_DUP token positions
```

```text
severity_dup
=
k_dup / E_dup
```

---

## 48. KEY_IME Severity

```text
E_ime
=
number of safe eligible KEY_IME token positions
```

```text
severity_ime
=
k_ime / E_ime
```

---

## 49. Severity Levels

Với từng subtype:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

Severity được tính bằng:

```text
number of perturbed eligible positions
/
number of safe eligible positions
```

---

## 50. KEY_DUP Severity

KEY_DUP luôn:

```text
+1 copy
```

ở mọi severity level.

Không:

```text
Low    = +1
Medium = +2
High   = +4
```

vì sẽ overlap Elongation.

Severity chỉ thay đổi:

```text
number of token positions perturbed
```

---

## 51. KEY_IME Severity

KEY_IME luôn dùng:

```text
same frozen canonical Telex encoder
```

ở Low / Medium / High.

Không:

```text
Low    = partial Telex
Medium = more Telex
High   = full Telex
```

Severity chỉ thay đổi số token positions bị transform.

---

## 52. Nested Severity

Với từng subtype:

```text
Low
⊂
Medium
⊂
High
```

Ví dụ:

```text
IME Low:
{p1}

IME Medium:
{p1, p2}

IME High:
{p1, p2, p3, p4}
```

---

## 53. High Severity

High nghĩa là:

```text
100% of safe eligible positions
within current subtype
```

Không có nghĩa biến đổi mọi token trong sentence.

---

## 54. Sentence-level Validation

Một variant riêng lẻ có thể dễ hiểu nhưng nhiều variants cùng lúc có thể làm sentence khó đọc.

Do đó:

```text
safe individually
≠
automatically safe together
```

Mỗi Low / Medium / High sentence phải được human review.

---

# Technical Handling

## 55. Unicode Normalization

Canonical input phải ở:

```text
Unicode NFC
```

trước generation.

---

## 56. Grapheme-safe Handling

KEY_DUP phải xử lý:

```text
complete Unicode grapheme
```

không tách base character và combining mark.

KEY_IME encoder cũng phải decode Vietnamese grapheme đúng trước khi tạo raw Telex representation.

---

## 57. Case Handling

Case phải được giữ theo một deterministic policy.

Ví dụ:

```text
đ → dd
ô → oo
```

Initial uppercase mapping có thể freeze:

```text
Đ → Dd
Ô → Oo
```

Mỗi input phải sinh đúng một output.

ALL-CAPS hoặc unusual mixed-case token có thể human-review hoặc loại nếu ambiguous trong v1.

---

## 58. Punctuation Handling

Sentence punctuation không được thay đổi.

Ví dụ:

```text
không!
→ khoong!
```

---

## 59. Special Tokens

Không automatic perturb:

```text
URL
@mention
#hashtag
emoji
special placeholder
```

trong v1.

---

## 60. Already-noisy Input

Official generation phải bắt đầu từ:

```text
Canonical Reference
```

Ví dụ raw source:

```text
khoong
```

nếu canonicalization xác nhận là:

```text
không
```

thì controlled generation bắt đầu lại từ `không`.

Không perturb trực tiếp noisy raw form.

---

# Human Validation

## 61. Human Validation Policy

Workflow:

```text
Canonical Reference
↓
candidate detection
↓
────────────────────────
KEY_DUP generator
or
KEY_IME frozen encoder
────────────────────────
↓
human review
↓
eligible positions
↓
Part 1
↓
Severity
↓
sentence-level validation
↓
freeze benchmark
```

Reviewer kiểm:

```text
canonical token còn nhận ra?
sentence còn dễ hiểu?
meaning còn giữ?
label còn giữ?
đúng subtype?
có overlap phenomenon khác?
```

---

## 62. Status Values

```text
candidate
eligible
uncertain
rejected
```

---

# Suggested Rule IDs

## 63. KEY_DUP

```text
KEY_DUP_FINAL_ONCE
```

---

## 64. KEY_IME

```text
KEY_IME_TELEX_CANONICAL_RAW
```

---

# Suggested Configuration

## 65. `keyboard_dup.yaml`

```yaml
rule_id: KEY_DUP_FINAL_ONCE
target: final_alphabetic_grapheme
copies_added: 1

accented_final_vowel:
  append_base_latin_letter: true
```

---

## 66. `keyboard_ime.yaml`

```yaml
rule_id: KEY_IME_TELEX_CANONICAL_RAW

method: telex
encoding_policy: deterministic
tone_position: end_of_token

structural_mappings:
  đ: dd
  ă: aw
  â: aa
  ê: ee
  ô: oo
  ơ: ow
  ư: uw

special_clusters:
  ươ: uow

tone_mappings:
  ngang: ""
  sac: s
  huyen: f
  hoi: r
  nga: x
  nang: j

alternative_typing_orders: false
```

---

# Decision Summary v1

## Decision 1 — Scope

```text
Keyboard / Input Error
=
KEY_DUP
+
KEY_IME
```

## Decision 2 — KEY_ADJ

```text
OUT OF SCOPE
```

vì nguy cơ thay đổi lexical meaning.

## Decision 3 — KEY_DUP Target

```text
final alphabetic grapheme only
```

## Decision 4 — KEY_DUP Strength

```text
+1 copy only
```

## Decision 5 — Accented Final Vowel

Append:

```text
one base Latin letter
```

Ví dụ:

```text
quá → quáa
```

## Decision 6 — Elongation Boundary

```text
+1
→ KEY_DUP

+3
→ Elongation
```

## Decision 7 — KEY_IME Method

```text
Telex only
```

VNI out of scope v1.

## Decision 8 — Deterministic Encoder

```text
one canonical token
→ exactly one frozen raw Telex representation
```

## Decision 9 — Alternative Typing Orders

Không enumerate.

```text
không → khoong
```

là official generated form.

```text
không → khongo
```

không generate trong v1.

## Decision 10 — Tone Placement

```text
tone key
→ end of token
```

như benchmark convention.

## Decision 11 — Structural Mapping

Freeze:

```text
đ → dd
ă → aw
â → aa
ê → ee
ô → oo
ơ → ow
ư → uw
```

## Decision 12 — Special `ươ`

Freeze:

```text
ươ → uow
```

Không enumerate `uwow`.

## Decision 13 — Observed vs Generated

```text
observed natural variant
≠
controlled generated variant
```

Ví dụ `khongo` có thể canonicalize về `không` nếu observed in data, nhưng generator v1 không sinh `khongo`.

## Decision 14 — Part 1

```text
Part 1A — KEY_DUP
Part 1B — KEY_IME
```

Hai nhánh này chỉ sinh/report các approved variants tại **cùng một** physical position đã được chọn ở cấp `keyboard_error` theo `docs/master_pipeline.md`.

## Decision 15 — Severity

```text
E_dup
E_ime
```

tách riêng.

## Decision 16 — Severity Mechanism

Severity chỉ thay đổi:

```text
number of perturbed eligible token positions
```

Không thay đổi strength/operator.

## Decision 17 — Out of Scope

```text
adjacent-key substitution
character deletion
character transposition
random insertion
whitespace typo
punctuation typo
VNI
```

## Decision 18 — Human Validation

Mọi generated variant và Low / Medium / High sentence phải giữ:

```text
recoverable canonical token
+
same intended meaning
+
same ground-truth label
```

---

# Final Operational Pipeline

```text
Canonical sentence from test.csv
↓
────────────────────────────────
KEY_DUP candidate detection
│
├─ lexical token?
├─ final alphabetic grapheme?
├─ duplicate exactly once
└─ human review
────────────────────────────────
KEY_IME candidate detection
│
├─ token contains Vietnamese form
├─ frozen Telex encoding changes surface
├─ encode whole selected token
└─ human review
────────────────────────────────
↓
Safe eligible physical positions (subtype records retained)
↓
One Stable Hash selection for (source_id, keyboard_error)
↓
Part 1A — KEY_DUP / Part 1B — KEY_IME
(separate approved variant rows at the selected position)
↓
────────────────────────────────
DUP Severity
E_dup
→ Low / Medium / High
────────────────────────────────
IME Severity
E_ime
→ Low / Medium / High
────────────────────────────────
↓
Sentence-level human validation
↓
Freeze official benchmark variants
```

Core principle:

```text
Keyboard / Input Error
=
controlled typing/input-method corruption
that remains recoverable
```

Không phải:

```text
randomly corrupt characters
until the text looks noisy
```
