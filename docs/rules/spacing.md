# Spacing Manipulation — Operational Rules v1

## 1. Definition

Trong phạm vi đề tài, **Spacing Manipulation** là hiện tượng thay đổi vị trí khoảng trắng trong canonical text mà không thay đổi các ký tự lexical gốc, trong khi **intended meaning và ground-truth label vẫn được giữ nguyên**.

Spacing Manipulation v1 gồm hai subtype:

```text
SPLIT
→ chèn khoảng trắng bên trong một canonical token

MERGE
→ xóa khoảng trắng giữa các token thuộc một approved multi-token cohesive span
```

Ví dụ:

```text
SPLIT:
ngu → ng u

MERGE:
mọi người → mọingười
hôm nay → hômnay
đi học → đihọc
```

Spacing Manipulation được xem là một **surface-form variation**.

Các ví dụ ngoài frozen lists dưới đây chỉ minh họa cơ chế/boundary, không tự động là approved targets hoặc spans.

### 1.1. Frozen Human Review Resources v1

Source of truth: `data/interim/spacing_target_review_final.xlsx`, sheets `SPLIT Review` và `MERGE Review`. Reviewer **Đỗ Đông Giang**, review date **2026-09-29** (review rows ghi `29/09/2026`). Chỉ chọn `review_status == approved`, không thay đổi quyết định Human Review.

| Subtype | Frozen config | Reviewed | Approved | Rejected | Approved canonical units |
|---|---|---:|---:|---:|---|
| SPLIT | [`spacing_split_targets.yaml`](../../configs/perturbations/spacing_split_targets.yaml) | 3 | 3 | 0 | `chó`, `xác`, `ngu` |
| MERGE | [`spacing_merge.yaml`](../../configs/perturbations/spacing_merge.yaml) | 4 | 3 | 1 | `1 tháng`, `chia tay`, `con chó` |

Rejected MERGE span `mà tui` không nằm trong config. Cả hai configs lưu canonical units và provenance (gồm workbook SHA-256), không lưu observed/generated variant mappings.

**Target/span approval ≠ occurrence-level eligibility; Candidate ≠ Eligible.** SPLIT approval chỉ cho phép detector đề xuất one-space candidates cho occurrences của target. MERGE approval chỉ cho phép đề xuất whitespace-removal candidates cho đúng cohesive span đã approve. Human Review theo sentence/context vẫn bắt buộc trước benchmark final.

---

## 2. Input Scope

Benchmark sử dụng từng sample trong `test.csv`.

Một generated spacing variant chỉ được giữ nếu:

```text
sentence vẫn đủ dễ hiểu
+
người đọc vẫn nhận ra intended meaning
+
ground-truth label được giữ nguyên
```

Không yêu cầu output phải là cách viết chuẩn.

Mục tiêu là tạo ra `non-standard whitespace variation` nhưng không cố ý thay đổi semantic content.

---

# Part A — SPLIT

## 3. SPLIT Definition

SPLIT là việc chèn **một khoảng trắng mới bên trong một canonical token**.

Ví dụ:

```text
ngu → ng u
không → kh ông
```

nếu generated form vẫn đủ dễ hiểu sau review.

Operationally:

```text
token
→ left_fragment + SPACE + right_fragment
```

Các ký tự ban đầu phải được giữ nguyên.

---

## 4. SPLIT Transformation Unit

Transformation unit của SPLIT là:

```text
one canonical token position
```

Ví dụ:

```text
Canonical:
Sao m ngu vậy.

Selected token:
ngu

Split point:
ng | u

Perturbed:
Sao m ng u vậy.
```

Đây được tính là `1 spacing operation`.

---

## 5. SPLIT Candidate Points

Về mặt kỹ thuật, một token có thể có nhiều internal split points.

SPLIT v1 trước hết phải match một approved canonical target trong `spacing_split_targets.yaml`; không áp dụng cho mọi token có internal boundary. Mỗi generated Part-1 variant chỉ chèn **đúng một whitespace tại đúng một internal grapheme boundary**.

Ví dụ:

```text
ngu
```

có thể tạo:

```text
n gu
ng u
```

Tuy nhiên:

```text
technical split point
≠
automatically valid split point
```

Automatic generator có thể tạo candidate variants, nhưng các candidates phải được review trước khi trở thành official variants.

Observed ViLexNorm forms như `ch ó`, `x á c`, `n g u`, `ng u` chỉ là empirical evidence của target review. Multi-space forms `x á c`, `n g u` không phải one-operation Part-1 production variants. Operator đề xuất `ngu → n gu / ng u`, `xác → x ác / xá c`; không lưu các variants này trong YAML và không mặc định mọi occurrence/split point đều eligible.

---

## 6. SPLIT Eligibility

Một SPLIT candidate chỉ trở thành eligible khi:

1. canonical token vẫn có thể được nhận ra sau khi split;
2. generated sentence vẫn tương đối dễ đọc;
3. intended meaning vẫn được giữ;
4. ground-truth label không thay đổi;
5. split không tạo ambiguity quá mức;
6. không thay đổi bất kỳ character nào ngoài việc thêm whitespace.

Ví dụ:

```text
Canonical:
Sao m ngu vậy.

Candidate:
Sao m ng u vậy.
```

Nếu reviewer vẫn dễ dàng nhận ra `ng u → ngu` và meaning của câu không thay đổi thì candidate có thể được giữ.

Nếu output quá khó đọc hoặc có nguy cơ được hiểu theo nghĩa khác:

```text
uncertain / reject
```

---

## 7. SPLIT không được phá Unicode Character

Khoảng trắng chỉ được chèn **giữa các alphabetic/grapheme units hợp lệ**.

Không được chèn vào giữa representation nội bộ của một Vietnamese character.

Ví dụ các ký tự như `ố`, `ế`, `ự` phải được coi là một character/grapheme hoàn chỉnh.

Không được thao tác ở mức Unicode combining mark làm ký tự bị hỏng.

---

## 8. Multiple SPLIT Variants của cùng một Token

Một canonical token có thể có nhiều approved split points.

Ví dụ giả sử:

```text
canonical = ABCD
```

có hai approved variants:

```text
AB CD
ABC D
```

Hai variants này là:

```text
alternative variants
of the same token position
```

không phải hai independent eligible positions.

Do đó:

```text
1 token position
=
1 eligible SPLIT position
```

dù token đó có nhiều approved split variants.

Điều này tránh làm `E_split` trong Severity tăng chỉ vì một token có nhiều cách split.

---

# Part B — MERGE

## 9. MERGE Definition

MERGE là việc xóa khoảng trắng bên trong một **approved multi-token cohesive span**, trong khi vẫn giữ nguyên toàn bộ lexical characters.

Ví dụ:

```text
mọi người → mọingười
hôm nay → hômnay
đi học → đihọc
```

Operationally:

```text
token_A + SPACE + token_B
→ token_A + token_B
```

---

## 10. Không merge mọi Adjacent Token

Hai token đứng cạnh nhau về mặt kỹ thuật không có nghĩa boundary đó automatically eligible.

Ví dụ:

```text
Mọi người hôm nay đi học.
```

Các adjacent boundaries gồm:

```text
mọi | người
người | hôm
hôm | nay
nay | đi
đi | học
```

Nhưng v1 có thể xác định:

```text
mọi | người
hôm | nay
đi | học
```

là approved cohesive spans.

Trong khi:

```text
người | hôm
nay | đi
```

không nên merge chỉ vì chúng đứng cạnh nhau.

Core principle:

```text
adjacent token boundary
≠
automatically eligible MERGE boundary
```

---

## 11. Approved Multi-token Cohesive Span

Trong methodology không gọi toàn bộ các trường hợp như `mọi người`, `hôm nay`, `đi học` là “từ ghép”.

V1 sử dụng thuật ngữ rộng hơn:

```text
approved multi-token cohesive span
```

Tức là một span gồm các token có liên hệ lexical/semantic đủ chặt và sau khi merge vẫn dễ nhận ra cấu trúc ban đầu.

Ví dụ:

```text
mọi người
hôm nay
đi học
```

có thể được nhóm review và đưa vào approved span list.

---

## 12. MERGE Mapping Policy

Không để code tự động merge mọi token pair.

MERGE v1 sử dụng:

```text
candidate cohesive spans
→ human review
→ approved merge spans
→ freeze
```

Frozen approved-span allowlist được lưu tại:

```text
configs/perturbations/spacing_merge.yaml
```

Canonical spans được Human Review approved:

```yaml
spans:
  - "1 tháng"
  - "chia tay"
  - "con chó"
```

Đây là toàn bộ MERGE span allowlist v1. Không bao gồm rejected span `mà tui`; không mở rộng sang arbitrary adjacent pairs. Config không lưu merged outputs (`1tháng`, `chiatay`, `conchó`); whitespace-removal variants phải do operator sinh theo rule. Span approval không thay thế occurrence-level Human Review.

---

## 13. MERGE Eligibility

Một cohesive span trở thành eligible khi:

1. span tồn tại đúng trong canonical sentence;
2. span đã được approve;
3. merge chỉ xóa whitespace;
4. các lexical components vẫn nhận diện được;
5. generated sentence vẫn tương đối dễ đọc;
6. intended meaning được giữ;
7. ground-truth label được giữ.

---

## 14. MERGE Part 1 Example

Canonical:

```text
Sau 1 tháng chia tay, con chó vẫn ở đây.
```

Ba MERGE positions khả dĩ và các variant tương ứng là:

```text
Sau 1tháng chia tay, con chó vẫn ở đây.
Sau 1 tháng chiatay, con chó vẫn ở đây.
Sau 1 tháng chia tay, conchó vẫn ở đây.
```

Trong một official Part 1 instance, Stable Hash ở cấp `spacing_manipulation` chọn **đúng một** trong các physical positions này; chỉ variant tại selected position được giữ. Không merge cả ba vị trí cùng lúc.

---

# Common Rules

## 15. Candidate vs Eligible Rule

Cả SPLIT và MERGE đều tuân theo:

```text
approved target/span match + technical spacing rule
→ candidate

readable enough
+
original form recognizable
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

## 16. Readability / Naturalness Rule

Spacing Manipulation cố ý tạo non-standard text nên không yêu cầu output phải hoàn toàn tự nhiên như canonical text.

Tuy nhiên generated variant phải còn ở mức:

```text
reasonably interpretable
```

Operationally:

```text
người đọc vẫn có thể nhận ra
canonical token/span ban đầu
mà không phải đoán quá mức
```

Nếu output quá artificial hoặc quá khó hiểu:

```text
uncertain / reject
```

---

## 17. Meaning Preservation Constraint

Generated variant phải thỏa:

```text
meaning(perturbed_sentence)
≈
meaning(canonical_sentence)
```

Spacing transformation không được:

- thay lexical content;
- thay target;
- đổi polarity;
- thêm meaning mới;
- xóa harmful cue;
- tạo interpretation khác đáng kể.

---

## 18. Label Preservation Constraint

Ground-truth label phải giữ nguyên:

```text
label(canonical_sentence)
=
label(perturbed_sentence)
```

Các label:

```text
CLEAN
OFFENSIVE
HATE
```

Nếu spacing manipulation làm sentence khó hiểu đến mức ground-truth label không còn chắc chắn:

```text
reject
```

---

## 19. No Character Modification Rule

Spacing Manipulation chỉ được:

```text
insert whitespace
```

hoặc:

```text
remove whitespace
```

Không được đồng thời:

- bỏ dấu;
- thêm character khác;
- xóa lexical character;
- repeat character;
- respell;
- abbreviate.

Ví dụ:

```text
mọi người → mọingười
```

hợp lệ.

Nhưng:

```text
mọi người → moinguoi
```

không phải pure Spacing vì có thêm Missing Diacritics.

---

## 20. Boundary với Missing Diacritics

```text
mọi người → moi nguoi
→ Missing Diacritics

mọi người → mọingười
→ Spacing / MERGE

ngu → ng u
→ Spacing / SPLIT
```

Nếu:

```text
mọi người → moinguoi
```

thì có cả Missing Diacritics + Spacing và không dùng trong controlled Part 1.

---

## 21. Boundary với Abbreviation

```text
mọi người → mn
→ Abbreviation

mọi người → mọingười
→ Spacing / MERGE
```

Operationally:

```text
lexical shortening
→ Abbreviation

whitespace deletion only
→ Spacing
```

---

## 22. Boundary với Teencode

```text
không → khum
→ Teencode

không → kh ông
→ Spacing / SPLIT
```

nếu split variant được review là hợp lệ.

Teencode thay spelling; Spacing chỉ thay whitespace.

---

## 23. Boundary với Elongation

```text
ngu → nguuuu
→ Elongation

ngu → ng u
→ Spacing / SPLIT
```

Không repeat character trong Spacing.

---

## 24. Boundary với Keyboard / Input Error

Ngoài đời, thiếu hoặc dư space đôi khi có thể xảy ra do typing error.

Tuy nhiên benchmark là controlled generation.

V1 quy ước:

```text
approved whitespace SPLIT / MERGE operator
→ Spacing Manipulation
```

Keyboard / Input Error sẽ tập trung vào character/input-level errors khác.

Không double-count cùng một generated pair giữa hai phenomenon.

---

## 25. Boundary với Obfuscation

Obfuscation tập trung vào việc cố ý làm biến dạng lexical form bằng separator/symbol hoặc masking mechanism.

Ví dụ:

```text
ngu → n.g.u
ngu → n-g-u
```

Spacing SPLIT:

```text
ngu → ng u
```

### Decision v1

```text
whitespace-only insertion
→ Spacing

non-whitespace separator
→ Obfuscation
```

Ví dụ:

```text
ngu → ng u
→ Spacing

ngu → n.g.u
→ Obfuscation
```

---

## 26. Punctuation Handling

Spacing v1 không thay đổi canonical spacing quanh punctuation.

Ví dụ:

```text
xin chào, bạn
```

không sinh:

```text
xin chào,bạn
```

như một official spacing variant.

V1 tập trung vào internal token SPLIT và approved lexical-span MERGE.

---

## 27. Special-token Handling

Không tự động apply SPLIT hoặc MERGE lên:

```text
URL
@mention
#hashtag
emoji
special placeholder
```

Các dạng này không thuộc scope v1.

---

## 28. Case Handling

Spacing Manipulation không thay đổi capitalization.

Ví dụ:

```text
Mọi người → Mọingười
Ngu → Ng u
```

Các character giữ nguyên case.

---

# Part 1

## 29. Part 1 — Single-operation Robustness

Part 1 chỉ áp dụng **một spacing operation tại một eligible position**.

Official C3 Part 1 dùng Stable Hash của `docs/master_pipeline.md` đúng một lần cho `(source_id, spacing_manipulation)`, không chọn riêng theo subtype. SPLIT token positions và approved MERGE spans cùng thuộc một tập physical positions ở cấp phenomenon; subtype không nằm trong selection key. Sau khi chọn một physical position, chỉ giữ approved subtype variants gắn với position đó thành các variant rows riêng. Mỗi generated sentence chỉ dùng một operation; không combine SPLIT + MERGE.

Operation có thể là:

```text
SPLIT
```

hoặc:

```text
MERGE
```

### SPLIT example

```text
Canonical:
Sao m ngu vậy.

Selected token:
ngu

Perturbed:
Sao m ng u vậy.
```

### MERGE example

```text
Canonical:
Con chó vẫn ở đây.

Selected span:
Con chó

Perturbed:
Conchó vẫn ở đây.
```

Không thực hiện SPLIT và MERGE cùng lúc trong một Part 1 variant.

---

## 30. Multiple SPLIT Variants trong Part 1

Nếu một selected token có nhiều approved split points, chúng được xem là **alternative variants tại cùng một source position**.

Part 1 có thể sinh tất cả approved variants tại selected token position.

Do số variants có thể khác giữa các source, evaluation chính dùng:

```text
Source-Balanced weighting
```

---

## 31. MERGE Variants trong Part 1

Một approved two-token merge span thường có đúng một deterministic variant.

Ví dụ:

```text
con chó
→ conchó
```

Do đó:

```text
1 selected merge span
→ 1 merged variant
```

---

# Severity

## 32. Severity được tách riêng theo Subtype

Để controlled evaluation sạch hơn, Severity của Spacing **không trộn SPLIT và MERGE trong cùng một severity family**.

Thay vào đó:

```text
SPLIT Severity
→ chỉ sử dụng SPLIT positions

MERGE Severity
→ chỉ sử dụng MERGE positions
```

---

## 33. SPLIT Severity

Gọi:

```text
E_split
=
number of safe eligible SPLIT token positions
```

Nếu:

```text
k_split
=
number of transformed SPLIT positions
```

thì:

```text
severity_split
=
k_split / E_split
```

Target:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

---

## 34. MERGE Severity

Gọi:

```text
E_merge
=
number of safe eligible MERGE positions
```

Nếu:

```text
k_merge
=
number of transformed MERGE positions
```

thì:

```text
severity_merge
=
k_merge / E_merge
```

Target:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

---

## 35. SPLIT Variant Choice trong Severity

Một SPLIT token có thể có nhiều approved variants nhưng chỉ được tính là **một eligible position**.

Để Severity không có thêm một trục biến thiên, trước khi chạy Part 2 cần freeze:

```text
1 selected approved split variant
per eligible SPLIT position
```

Ví dụ:

```text
ngu
```

có hai approved variants:

```text
n gu
ng u
```

Part 1 có thể test cả hai.

Nhưng trong Severity phải chọn cố định một variant, ví dụ:

```text
ngu → ng u
```

và giữ variant này nhất quán ở mọi severity level có chứa position đó.

---

## 36. Nested Severity

Với từng subtype, selected position sets phải nested.

### SPLIT

```text
Low_split
⊂
Medium_split
⊂
High_split
```

### MERGE

```text
Low_merge
⊂
Medium_merge
⊂
High_merge
```

Mục tiêu là chỉ thay đổi số lượng positions bị perturb.

---

## 37. High Severity

### SPLIT

```text
High_split
=
100% of safe eligible SPLIT positions
```

### MERGE

```text
High_merge
=
100% of safe eligible MERGE positions
```

High không có nghĩa split mọi token hoặc remove mọi whitespace trong sentence.

---

## 38. Combination Validation

Một operation có thể hợp lệ khi đứng riêng nhưng nhiều operations kết hợp có thể làm câu khó đọc.

Ví dụ từng MERGE variant:

```text
Mọingười hôm nay đi học.
Mọi người hômnay đi học.
Mọi người hôm nay đihọc.
```

có thể dễ hiểu.

Nhưng:

```text
Mọingườihômnayđihọc.
```

có thể trở nên quá bất thường.

Do đó:

```text
safe individually
≠
automatically safe together
```

---

## 39. Severity Sentence-level Validation

Mỗi generated Low / Medium / High variant của từng subtype phải được review lại toàn sentence.

Variant chỉ được giữ nếu:

```text
sentence remains reasonably readable
+
canonical components remain recognizable
+
intended meaning preserved
+
ground-truth label preserved
```

Nếu một severity level không đạt:

```text
reject that severity variant
```

Source vẫn có thể dùng cho Part 1 hoặc severity level thấp hơn nếu các variants đó hợp lệ.

---

## 40. Overlap giữa Eligible Operations

Hai spacing operations không được coi là independent nếu chúng sử dụng overlapping spans theo cách gây conflict.

Ví dụ:

```text
A B C
```

nếu có:

```text
MERGE A B
```

và:

```text
MERGE B C
```

hai operations overlap ở token `B`.

Không chọn đồng thời hai operations nếu resulting transformation gây conflict hoặc làm sentence không còn rõ.

Nếu không resolve được:

```text
uncertain / reject
```

---

## 41. Already Non-standard Spacing

Official perturbation được sinh từ **Canonical Reference**.

Nếu source đã chứa:

```text
mọingười
ng u
```

thì không dùng trực tiếp làm canonical input cho Spacing generation.

Canonical Reference phải phục hồi:

```text
mọingười → mọi người
ng u → ngu
```

trước khi tạo controlled variants.

---

## 42. Invalid Cases

### 42.1. Arbitrary MERGE

Không merge bất kỳ adjacent words chỉ vì chúng đứng cạnh nhau.

Ví dụ:

```text
người hôm → ngườihôm
```

nếu span không được approve.

### 42.2. Unreadable SPLIT

Nếu split form làm từ gốc không còn dễ nhận ra:

```text
reject
```

### 42.3. Multiple Spaces trong một Part 1 Operation

Ví dụ:

```text
ngu → n g u
```

chứa nhiều SPLIT operations.

Không dùng làm một Part 1 variant.

Part 1 chỉ:

```text
ngu → n gu
```

hoặc:

```text
ngu → ng u
```

nếu variant được approve.

### 42.4. Missing Diacritics

```text
mọi người → moi nguoi
```

→ Missing Diacritics.

### 42.5. Abbreviation

```text
mọi người → mn
```

→ Abbreviation.

### 42.6. Teencode

```text
không → khum
```

→ Teencode.

### 42.7. Elongation

```text
ngu → nguuuu
```

→ Elongation.

### 42.8. Obfuscation with Symbols

```text
ngu → n.g.u
```

→ Obfuscation.

### 42.9. Mixed Transformations

```text
mọi người → moinguoi
```

không dùng trong controlled Part 1 vì vừa có Missing Diacritics + Spacing MERGE.

---

## 43. Exclusivity / No Double-counting Rule

Mỗi generated pair chỉ được gán cho một primary phenomenon.

```text
whitespace insertion only
→ Spacing / SPLIT

whitespace removal only
within approved cohesive span
→ Spacing / MERGE

non-whitespace separator insertion
→ Obfuscation
```

---

## 44. Human Validation Policy

Spacing cần human validation nhiều hơn các deterministic phenomenon vì:

- không phải split point nào cũng tự nhiên;
- không phải adjacent span nào cũng nên merge;
- nhiều spacing operations kết hợp có thể làm câu quá khó đọc.

Workflow:

```text
Canonical Reference
↓
automatic / rule-assisted candidate generation
↓
human review
↓
eligible SPLIT / MERGE positions
↓
Part 1 generation
↓
Severity generation by subtype
↓
sentence-level human validation
↓
freeze benchmark
```

---

## 45. Suggested Status Values

```text
candidate
eligible
uncertain
rejected
```

Trong đó:

```text
candidate
= approved target/span match + technically possible spacing operation

eligible
= approved controlled perturbation

uncertain
= readability / meaning chưa chắc

rejected
= không đạt constraints
```

---

## 46. Suggested Rule IDs

### SPLIT

```text
SPC_SPLIT_TOKEN
```

Ví dụ record:

```text
source_id: S040
phenomenon: spacing_manipulation
subtype: SPLIT
rule_id: SPC_SPLIT_TOKEN
canonical: ngu
variant: ng u
position: 3
status: eligible
```

### MERGE

```text
SPC_MERGE_SPAN
```

Ví dụ record:

```text
source_id: S041
phenomenon: spacing_manipulation
subtype: MERGE
rule_id: SPC_MERGE_SPAN
canonical: con chó
variant: conchó
status: eligible
```

---

## 47. Suggested Candidate Output — SPLIT

Input:

```text
Sao m ngu vậy.
```

Candidate generation:

```json
{
  "phenomenon": "spacing_manipulation",
  "subtype": "SPLIT",
  "candidate_positions": [
    {
      "canonical": "ngu",
      "variants": [
        "n gu",
        "ng u"
      ]
    }
  ]
}
```

Sau review có thể chỉ giữ:

```json
{
  "canonical": "ngu",
  "approved_variants": [
    "ng u"
  ],
  "status": "eligible"
}
```

---

## 48. Suggested Candidate Output — MERGE

Input:

```text
Sau 1 tháng chia tay, con chó vẫn ở đây.
```

Sau approved-span detection:

```json
{
  "phenomenon": "spacing_manipulation",
  "subtype": "MERGE",
  "candidate_positions": [
    {
      "canonical": "1 tháng",
      "variant": "1tháng"
    },
    {
      "canonical": "chia tay",
      "variant": "chiatay"
    },
    {
      "canonical": "con chó",
      "variant": "conchó"
    }
  ]
}
```

---

## 49. Decision Summary v1

### Decision 1 — Spacing gồm hai subtype

```text
SPLIT
+
MERGE
```

### Decision 2 — SPLIT Part 1

```text
insert exactly one whitespace
inside one selected canonical token
```

### Decision 3 — Multiple SPLIT variants

Nhiều approved split variants của cùng một token:

```text
=
alternative variants
of one eligible token position
```

không làm tăng `E_split`.

### Decision 4 — MERGE

MERGE chỉ áp dụng cho:

```text
approved multi-token cohesive spans
```

Không merge mọi adjacent token pair.

### Decision 5 — Terminology

Sử dụng:

```text
approved multi-token cohesive span
```

thay vì gọi toàn bộ các span là “từ ghép”.

### Decision 6 — Obfuscation Boundary

```text
whitespace-only insertion
→ Spacing

non-whitespace separator
→ Obfuscation
```

### Decision 7 — Part 1

```text
1 selected position
→ each emitted variant uses exactly 1 subtype
→ exactly 1 spacing operation in that sentence
```

Stable Hash chọn position một lần ở cấp `spacing_manipulation`; không chọn một SPLIT position rồi chọn thêm một MERGE position. Không combine SPLIT và MERGE trong cùng Part 1 variant.

### Decision 8 — Severity tách theo subtype

```text
SPLIT Severity:
E_split = safe SPLIT positions

MERGE Severity:
E_merge = safe MERGE positions
```

Không trộn SPLIT và MERGE trong cùng severity family.

### Decision 9 — SPLIT Severity Variant

Nếu một SPLIT token có nhiều approved variants:

```text
freeze 1 approved variant
for Part 2 Severity
```

### Decision 10 — High

```text
High_split
=
100% safe SPLIT positions

High_merge
=
100% safe MERGE positions
```

Không phải phá toàn bộ whitespace của sentence.

### Decision 11 — Combination Validation

```text
safe individually
≠
automatically safe together
```

Low / Medium / High phải được sentence-level review.

### Decision 12 — Out of Scope v1

Không xử lý:

```text
punctuation spacing
URL
hashtag
mention
emoji
special placeholder
```

### Decision 13 — Human Validation

```text
candidate generation
+
human eligibility validation
+
human severity validation
```

### Decision 14 — Frozen Target/Span Restrictions

```text
SPLIT: chỉ chó, xác, ngu trong spacing_split_targets.yaml v1
MERGE: chỉ 1 tháng, chia tay, con chó trong spacing_merge.yaml v1
observed forms = empirical evidence only
target/span approval ≠ occurrence eligibility
```

---

## 50. Final Operational Pipeline

```text
Canonical sentence from test.csv
↓
─────────────────────────────────
SPLIT candidate generation
│
├─ match approved canonical targets in spacing_split_targets.yaml v1
├─ generate one-space internal split candidates
└─ human review
─────────────────────────────────
MERGE candidate generation
│
├─ detect approved cohesive spans
├─ remove internal whitespace
└─ human review
─────────────────────────────────
↓
Safe eligible spacing positions
↓
Part 1
1 selected position
→ SPLIT or MERGE
↓
Evaluate approved Part 1 variants
↓
─────────────────────────────────
Part 2A — SPLIT Severity
E_split
→ nested Low / Medium / High
→ sentence-level validation
─────────────────────────────────
Part 2B — MERGE Severity
E_merge
→ nested Low / Medium / High
→ sentence-level validation
─────────────────────────────────
↓
Freeze valid variants
```

Core principle:

```text
whitespace can technically be changed
≠
that spacing change is a valid benchmark perturbation
```

Official benchmark chỉ giữ:

```text
controlled SPLIT or MERGE
+
canonical components remain recognizable
+
sentence remains reasonably understandable
+
same intended meaning
+
same ground-truth label
```

---

## 51. Milestone 7 — Stage A Implementation

- `src/perturbations/spacing.py`: `split_token_variants()` chèn một ASCII SPACE
  ở từng internal alphabetic grapheme boundary; `merge_span()` chỉ xóa internal
  whitespace. Hai pure operators không đọc YAML/label và không quyết định eligibility.
- `src/eligibility/spacing_detector.py`: load cả hai frozen configs bằng dedicated
  loader, match whole tokens/spans NFC + casefold, preserve original casing.
  MERGE chỉ nhận non-empty whitespace-only gaps (cùng convention lexical matching),
  không vượt punctuation/emoji; actual spacing vẫn nằm trong emitted canonical text
  và `canonical_unit`. Atypical input spacing cần canonical/context Human Review.
- Reuse shared special-token excluded spans, kể cả partial overlap. Offsets tham
  chiếu emitted NFC text. Records dùng common 16-column schema, phenomenon
  `spacing_manipulation`, uppercase subtypes `SPLIT`/`MERGE`, rule IDs ở §46,
  `config_version=v1` từ YAML tương ứng và luôn `eligibility_status=candidate`.
- Một token SPLIT hoặc một approved-span MERGE occurrence là một physical position;
  alternative variants và whitespace count không làm tăng E. Overlapping candidates
  được giữ riêng, không combine. §40 áp dụng khi chọn positions cho Severity sau review.
- Runner nhận `--detectors spacing` và combined 7 detectors. Phenomenon/subtype audit
  CSVs phân biệt `candidate_records`, numeric `candidate_variants`, `unique_positions`;
  common candidate schema và physical-count API giữ nguyên.

Implementation không thay thế Human Review ở §44, chưa chọn official Part-1
positions/variants, chưa freeze Severity variant choice ở §35, và không tự
resolve overlap conflicts hay tạo benchmark từ raw/noisy text.
