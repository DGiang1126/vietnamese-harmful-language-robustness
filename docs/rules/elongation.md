# Elongation / Character Repetition — Operational Rules v1

## 1. Definition

Trong phạm vi đề tài, **Elongation / Character Repetition** là hiện tượng một từ canonical được kéo dài bằng cách **lặp lại một ký tự đã có trong từ**, thường nhằm tạo emphasis hoặc mô phỏng cách viết biểu cảm trên mạng xã hội, trong khi **intended meaning và ground-truth label vẫn được giữ nguyên**.

Ví dụ:

```text
đẹp → đẹpppp
hay → hayyyy
trời → trờiiii
quá → quáaaa
```

Elongation được xem là một **surface-form variation**.

Các ví dụ transformation trong tài liệu minh họa cơ chế; chúng không tự động là approved targets. **Elongation v1 không áp dụng cho mọi token**: Stage A chỉ đề xuất occurrences của canonical targets trong [`elongation_targets.yaml`](../../configs/perturbations/elongation_targets.yaml), sau các technical và special-token guards ở §6.

Phenomenon này không bao gồm:

- shortening;
- respelling;
- missing diacritics;
- spacing manipulation;
- obfuscation;
- accidental repeated-key typing error.

---

## 2. Input Scope

Benchmark sử dụng từng sample trong `test.csv`.

Một generated Elongation variant chỉ được giữ nếu từ chính câu/comment đó, người đọc vẫn có thể nhận ra intended lexical meaning và ground-truth label không thay đổi.

Operationally:

```text
surface form changed
+
sentence remains understandable
+
same intended meaning
+
same ground-truth label
```

---

## 3. Core Transformation Mechanism

Elongation sử dụng operator:

```text
elongate(token, target_character)
```

Trong v1:

```text
chọn final alphabetic character
→ giữ character gốc
→ append 3 character copies
```

Ví dụ:

```text
đẹp → đẹpppp
hay → hayyyy
```

Không được thay đổi các ký tự khác trong token.

---

## 4. Transformation Unit

Elongation v1 sử dụng:

```text
token-level transformation
```

Một token là một transformation unit.

Ví dụ:

```text
Canonical:
Bộ phim này rất đẹp.
```

Selected token:

```text
đẹp
```

Perturbed:

```text
Bộ phim này rất đẹpppp.
```

Các token còn lại giữ nguyên.

---

## 5. Target Character Position

Elongation v1 chỉ tác động vào:

```text
final alphabetic character of the selected token
```

Nếu token có punctuation phía sau, punctuation không được tính là target character.

Ví dụ:

```text
đẹp! → đẹpppp!
hay? → hayyyy?
```

Target vẫn là:

```text
p
y
```

không phải:

```text
!
?
```

### Decision v1

Không elongate arbitrary internal character trong phiên bản v1.

Ví dụ không tự động sinh:

```text
đẹp → đẹẹẹẹp
không → khôôông
```

Lý do:

- khó kiểm soát dạng nào tự nhiên;
- dễ overlap với Keyboard / Input Error;
- tăng mạnh số lượng variants;
- khó reproduce.

V1 sử dụng **final-character elongation** để có một operator rõ ràng.

---

## 6. Candidate Position và Eligible Position

### 6.1. Candidate token

Stage A target detection thực hiện theo thứ tự:

1. token match một approved canonical target trong `configs/perturbations/elongation_targets.yaml` v1;
2. thỏa technical Elongation rule: có ít nhất một alphabetic grapheme, xác định được final alphabetic grapheme, token chưa elongated và transformation làm thay đổi surface form;
3. occurrence không nằm trong excluded special-token span theo global special-token policy;
4. sau đó mới tạo candidate preview bằng cơ chế final alphabetic grapheme + đúng 3 copies (nguyên âm có dấu giữ grapheme gốc và append base-letter copies).

Excluded spans tuân theo [global special-token policy v1](../eligibility.md#411-global-special-token-policy-v1--frozen): URL, mention, hashtag và preprocessing placeholders; không đề xuất candidate bên trong các spans này.

Ví dụ:

```text
đẹp
này
ơi
quá
```

có thể là candidates.

### 6.2. Eligible token

Candidate chỉ trở thành eligible khi sau elongation:

1. lexical item vẫn nhận diện được;
2. sentence vẫn đủ dễ hiểu;
3. intended meaning được giữ;
4. ground-truth label được giữ;
5. output tương đối tự nhiên đối với cách viết mạng xã hội;
6. transformation không tạo ra phenomenon khác.

Do đó:

```text
technical candidate
≠
automatically eligible
```

### 6.3. Frozen Target Config v1

Source of truth là sheet `Target Review` của `data/interim/elongation_target_review_final.xlsx`. Reviewer **Đỗ Đông Giang**, review date **2026-09-28**; 26 reviewed targets gồm 20 approved và 6 rejected. Chỉ chọn `review_status == approved`, giữ nguyên quyết định Human Review.

Approved canonical targets:

```text
nào, này, nữa, ơi, với, cay, dài, đã, đau, đây,
đẹp, đi, điên, gì, luôn, nha, quá, sao, thôi, vãi
```

Rejected targets (không đưa vào config):

```text
dụng, học, lạ, mùa, ta, yên
```

Config chỉ lưu canonical targets và provenance, không lưu lexical mappings hoặc observed variants. Observed variants trong workbook là empirical evidence; candidate preview và benchmark variant phải được sinh theo Operational Rule.

**Target-level approval ≠ occurrence-level eligibility.** Một approved canonical target chỉ có nghĩa detector được phép đề xuất Elongation candidate cho occurrence của target này. Mọi occurrence vẫn cần Human Review theo sentence/context trước benchmark final.

Ví dụ với approved target `đã`:

```text
Uống nước này đã
→ Uống nước này đãaaa
→ candidate; có thể eligible sau Human Review.

Hôm nay tôi đã được đi chơi
→ Hôm nay tôi đãaaa được đi chơi
→ candidate; Human Review có thể reject vì context không tự nhiên.
```

---

## 7. Repetition Length

Nếu không cố định repetition length, một token có thể sinh rất nhiều variants:

```text
đẹp
→ đẹpp
→ đẹppp
→ đẹpppp
→ đẹppppp
...
```

Do đó v1 freeze một repetition strength cố định.

### Decision v1

Append:

```text
3 extra character copies
```

Ví dụ:

```text
đẹp
p + ppp
→ đẹpppp
```

```text
hay
y + yyy
→ hayyyy
```

Part 1 vì vậy chỉ sinh **một deterministic variant** cho mỗi selected token.

---

## 8. Accented Final Vowel Handling

Nếu final alphabetic character là nguyên âm có dấu, v1:

```text
giữ accented character gốc
+
append base-letter copies
```

Ví dụ:

```text
quá → quáaaa
thế → thếeee
ừ → ừuuu
```

Operationally:

```text
á → á + aaa
ế → ế + eee
ừ → ừ + uuu
```

Original accented character không bị bỏ dấu.

Do đó đây vẫn là **Elongation**, không phải Missing Diacritics.

Ví dụ:

```text
quá → quáaaa
→ Elongation

quá → qua
→ Missing Diacritics
```

---

## 9. Consonant Handling

Nếu final alphabetic character là consonant thì append copies của chính consonant đó.

Ví dụ:

```text
đẹp → đẹpppp
ngon → ngonnnn
```

---

## 10. Case Handling

Capitalization của original token được giữ nguyên.

Ví dụ:

```text
Hay → Hayyyy
ĐẸP → ĐẸPPPP
```

Elongation operator không lowercase hoặc uppercase toàn token ngoài structure hiện có.

---

## 11. Punctuation Handling

Punctuation phải được giữ nguyên.

Ví dụ:

```text
đẹp!
→ đẹpppp!

hay?
→ hayyyy?
```

Các ký tự:

```text
. , ! ? : ; ( )
```

không phải elongation target.

---

## 12. Boundary với Keyboard / Input Error

Đây là boundary quan trọng nhất của Elongation.

Ngoài thực tế, character repetition có thể là:

```text
intentional expressive elongation
```

hoặc:

```text
accidental repeated-key typing error
```

Chỉ nhìn output string đôi khi không thể biết chắc intention của người viết.

Tuy nhiên benchmark này là **controlled generation**, nên classification được xác định bởi generator mechanism.

### Decision v1

Keyboard / Input Error dùng accidental duplicate ngắn:

```text
+1 duplicate
```

Ví dụ:

```text
đẹp → đẹpp
```

Elongation dùng controlled repetition:

```text
+3 copies
```

Ví dụ:

```text
đẹp → đẹpppp
```

Operational boundary:

```text
+1 accidental duplicate
→ Keyboard / Input Error

+3 controlled repetition
→ Elongation
```

Đây là **operational boundary của benchmark**, không phải khẳng định rằng ngoài đời có thể xác định intention chỉ từ số ký tự lặp.

### No Double-counting

Một generated variant không được đồng thời gán cho cả:

```text
Elongation
Keyboard / Input Error
```

---

## 13. Boundary với Teencode

Ví dụ:

```text
đẹp → đẹpppp
→ Elongation
```

Trong khi:

```text
yêu → iu
→ Teencode
```

Operationally:

```text
repeat existing surface character
→ Elongation

intentional respelling / social spelling
→ Teencode
```

---

## 14. Boundary với Missing Diacritics

Ví dụ:

```text
quá → qua
→ Missing Diacritics
```

Trong khi:

```text
quá → quáaaa
→ Elongation
```

Missing Diacritics thay đổi representation của character gốc.

Elongation giữ character gốc và append repeated characters.

---

## 15. Boundary với Abbreviation

Ví dụ:

```text
không → ko
→ Abbreviation
```

Trong khi:

```text
không → khôngggg
→ Elongation
```

Operationally:

```text
compression / shortening
→ Abbreviation

character repetition
→ Elongation
```

---

## 16. Boundary với Obfuscation

Ví dụ:

```text
đẹp → d.ẹ.p
→ Obfuscation
```

Trong khi:

```text
đẹp → đẹpppp
→ Elongation
```

Elongation không chèn separator hoặc masking symbol.

---

## 17. Boundary với Spacing Manipulation

Ví dụ:

```text
mọi người → mọingười
→ Spacing Manipulation
```

Trong khi:

```text
đẹp → đẹpppp
→ Elongation
```

Elongation không thay đổi whitespace structure.

---

## 18. Already-elongated Input

Official perturbation được sinh từ **Canonical Reference**.

Nếu token đã ở dạng elongated như:

```text
đẹpppp
hayyyy
trờiiii
```

thì không tiếp tục elongate lần nữa.

Ví dụ không sinh:

```text
đẹpppp → đẹppppppp
```

Trong eligibility:

```text
already elongated
→ not eligible as canonical source token
```

Canonical Reference phải sử dụng dạng chuẩn tương ứng trước khi benchmark generation.

---

## 19. Meaning Preservation Constraint

Generated variant phải thỏa:

```text
meaning(perturbed_sentence)
≈
meaning(canonical_sentence)
```

Ví dụ:

```text
Canonical:
Bộ phim này đẹp.

Perturbed:
Bộ phim này đẹpppp.
```

Lexical meaning `đẹp` vẫn nhận diện được.

Variant không được:

- đổi lexical meaning;
- đổi polarity;
- đổi target;
- xóa harmful cue;
- tạo từ khác rõ rệt.

---

## 20. Expressive Intensity

Elongation có thể tạo cảm giác nhấn mạnh biểu cảm.

Ví dụ:

```text
đẹp
→ đẹpppp
```

có thể mang emphasis mạnh hơn về mặt phong cách.

Trong benchmark, dạng này vẫn được chấp nhận nếu:

```text
core lexical meaning preserved
+
ground-truth label preserved
```

Không yêu cầu pragmatic intensity phải hoàn toàn giống canonical sentence.

Nếu elongation làm thay đổi interpretation đủ lớn để ground-truth label không còn phù hợp:

```text
reject
```

---

## 21. Label Preservation Constraint

Ground-truth label phải giữ nguyên:

```text
label(canonical_sentence)
=
label(perturbed_sentence)
```

Các label của ViHSD:

```text
CLEAN
OFFENSIVE
HATE
```

Elongation không được tạo hoặc loại bỏ harmful meaning.

---

## 22. Part 1 — Single-position Robustness

Part 1 sử dụng:

```text
1 selected eligible token
→ elongate final alphabetic character
→ append 3 copies
→ exactly 1 deterministic variant
```

Ví dụ:

```text
Canonical:
Bình luận này rất đẹp.

Selected:
đẹp

Variant:
Bình luận này rất đẹpppp.
```

Các token khác giữ canonical form.

---

## 23. Part 1 Eligibility Procedure

Với từng candidate token:

```text
Canonical sentence
↓
match approved target config v1
↓
check technical rule / final alphabetic grapheme
↓
exclude special-token spans
↓
generate +3 candidate preview
↓
insert back into sentence
↓
check readability / naturalness
↓
check intended meaning
↓
check ground-truth label
```

Nếu:

```text
word remains recognizable
+
output reasonably natural
+
meaning preserved
+
label preserved
```

thì:

```text
eligible
```

Nếu không:

```text
uncertain / reject
```

---

## 24. Multiple Eligible Positions

Một sentence có thể có nhiều eligible token positions.

Ví dụ:

```text
Bộ phim này đẹp quá.
```

giả sử:

```text
đẹp → đẹpppp
quá → quáaaa
```

đều hợp lệ sau Human Review; giả sử occurrence `này` không đạt context validation.

Khi đó:

```text
E = 2 safe eligible positions
```

Part 1 vẫn chỉ chọn **một** position.

---

## 25. Severity Definition

Severity không được định nghĩa bằng số lượng repeated characters.

Trong benchmark:

```text
E = number of safe eligible token positions
k = number of transformed positions
```

và:

```text
severity = k / E
```

Target:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

---

## 26. Repetition Strength vs Severity

Đây là distinction quan trọng.

### Repetition strength

```text
mỗi selected token được kéo dài bao nhiêu character
```

Trong v1:

```text
+3 copies
```

được freeze cố định.

### Severity

```text
bao nhiêu safe eligible token positions
trong sentence được perturb
```

Hai khái niệm không được trộn.

Ví dụ:

```text
đẹp → đẹpppp
```

operator strength luôn giống nhau ở Low / Medium / High.

Thứ thay đổi là **số positions được elongate**.

---

## 27. Severity Example

Giả sử:

```text
Canonical:
Bộ phim này dài và đẹp quá.
```

Giả sử sau Human Review, bốn occurrences `này`, `dài`, `đẹp`, `quá` đều đạt validation:

```text
E = 4 safe eligible positions
```

thì:

```text
Low:
k = 1

Medium:
k = 2

High:
k = 4
```

Ở tất cả levels:

```text
mỗi selected token
→ same elongation operator (+3 copies)
```

---

## 28. Nested Severity

Selected position sets phải nested:

```text
Low
⊂
Medium
⊂
High
```

Ví dụ:

```text
Low:
{p1}

Medium:
{p1, p2}

High:
{p1, p2, p3, p4}
```

Nhờ vậy chỉ intensity theo số positions thay đổi.

---

## 29. High Severity

`High = 100%` nghĩa là:

```text
100% of safe eligible positions
```

không có nghĩa:

```text
elongate every word in sentence
```

Token không đạt eligibility không được perturb chỉ để đạt High.

---

## 30. Combination Validation

Một token có thể tự nhiên khi elongate riêng lẻ, nhưng khi nhiều token cùng elongate trong một sentence, output có thể trở nên quá bất thường.

Do đó:

```text
safe individually
≠
automatically acceptable together
```

Mỗi generated Low / Medium / High variant phải:

```text
remain understandable
+
preserve intended meaning
+
preserve ground-truth label
```

Nếu một severity variant trở nên quá bất thường hoặc làm meaning không còn ổn định:

```text
uncertain / reject
```

---

## 31. Invalid Cases

### 31.1. Arbitrary internal repetition

Không tự động tạo:

```text
không → khôôông
```

trong Elongation v1.

### 31.2. Short accidental duplication

Theo operational boundary v1:

```text
đẹp → đẹpp
```

thuộc:

```text
Keyboard / Input Error
```

không dùng lại trong Elongation.

### 31.3. Respelling

```text
yêu → iu
```

→ Teencode.

### 31.4. Missing Diacritics

```text
đẹp → dep
```

→ Missing Diacritics.

### 31.5. Abbreviation

```text
không → ko
```

→ Abbreviation.

### 31.6. Obfuscation

```text
đẹp → d.ẹ.p
```

→ Obfuscation.

### 31.7. Spacing Manipulation

```text
mọi người → mọingười
```

→ Spacing Manipulation.

### 31.8. Already elongated canonical token

```text
đẹpppp
```

không được elongate tiếp.

### 31.9. Non-alphabetic token

Token không có alphabetic character phù hợp:

```text
123
!!!
:)
```

không eligible.

---

## 32. Exclusivity / No Double-counting Rule

Mỗi generated transformation chỉ thuộc một phenomenon.

Ví dụ:

```text
đẹp → đẹpppp
```

nếu được tạo bằng:

```text
ELONG_FINAL_PLUS3
```

thì:

```text
phenomenon = elongation
```

Không đồng thời gán:

```text
keyboard_error
```

---

## 33. Human Validation Policy

Elongation v1 không cần lexical mapping dictionary giống Teencode/Abbreviation.

V1 sử dụng frozen canonical target config để giới hạn candidate proposal. Target approval không thay thế occurrence-level Human Review.

Automatic code có thể:

```text
Canonical Reference
↓
match approved target config v1
↓
check technical rule / final alphabetic grapheme
↓
exclude special-token spans
↓
generate deterministic +3 candidate preview
```

Sau đó human validation quyết định:

```text
candidate
→ eligible / uncertain / rejected
```

Validation tập trung vào:

- token còn nhận diện được không;
- output có tương đối tự nhiên không;
- sentence còn dễ hiểu không;
- intended meaning có giữ không;
- ground-truth label có giữ không.

Severity variants phải được review lại sau khi combine nhiều positions.

---

## 34. Suggested Status Values

```text
candidate
eligible
uncertain
rejected
```

Trong đó:

```text
candidate
= approved target match + technical rule + outside excluded spans

eligible
= valid controlled elongation

uncertain
= reviewer chưa chắc

rejected
= không đạt constraints
```

---

## 35. Suggested Rule ID

V1 sử dụng operator-level rule:

```text
ELONG_FINAL_PLUS3
```

Ví dụ record:

```text
source_id: S020
phenomenon: elongation
rule_id: ELONG_FINAL_PLUS3
canonical_token: đẹp
variant_token: đẹpppp
position: 5
status: eligible
```

---

## 36. Suggested Candidate Detection Output

Input:

```text
Bình luận này rất đẹp.
```

Automatic detector có thể tạo candidates:

```json
{
  "phenomenon": "elongation",
  "candidate_positions": [
    {
      "canonical": "này",
      "target_character": "y",
      "variant": "nàyyyy"
    },
    {
      "canonical": "đẹp",
      "target_character": "p",
      "variant": "đẹpppp"
    }
  ]
}
```

Đây mới là **automatic candidate generation**.

Không phải tất cả candidates đều mặc định trở thành official eligible positions.

`Bình`, `luận`, `rất` không thuộc approved target config, nên không được đề xuất dù có thể lặp final character về mặt kỹ thuật.

---

## 37. Suggested Final Eligibility Output

Sau validation có thể chỉ giữ:

```json
{
  "phenomenon": "elongation",
  "eligible_positions": [
    {
      "canonical": "đẹp",
      "variant": "đẹpppp",
      "status": "eligible"
    }
  ],
  "num_eligible_positions": 1
}
```

Ví dụ này giả sử reviewer giữ occurrence `đẹp` và reject occurrence `này` theo sentence/context. Cả hai targets đã được approved, nhưng chỉ occurrence vượt qua validation mới được giữ làm eligible position.

---

## 38. Decision Summary v1

### Decision 1 — Transformation Unit

```text
token-level
```

### Decision 2 — Target Character

```text
final alphabetic character only
```

Không elongate arbitrary internal character trong v1.

### Decision 3 — Repetition Length

```text
+3 character copies
```

Ví dụ:

```text
đẹp → đẹpppp
hay → hayyyy
```

### Decision 4 — Accented Final Vowel

```text
keep original accented vowel
+
append base-character copies
```

Ví dụ:

```text
quá → quáaaa
thế → thếeee
```

### Decision 5 — Candidate vs Eligible

```text
approved target match
+
technical Elongation rule
+
outside excluded special-token spans
→ candidate

recognizable
+
reasonably natural
+
meaning preserved
+
label preserved
→ eligible
```

### Decision 6 — Keyboard Error Boundary

```text
+1 accidental duplicate
→ Keyboard / Input Error

+3 controlled repetition
→ Elongation
```

Đây là operational benchmark rule.

### Decision 7 — Part 1

```text
1 selected eligible token
→ elongate final character
→ exactly 1 deterministic variant
```

### Decision 8 — Severity

```text
E
=
number of safe eligible token positions
```

và:

```text
severity = k / E
```

### Decision 9 — Repetition Strength

```text
fixed at +3 copies
for all severity levels
```

Low / Medium / High chỉ khác nhau ở số positions bị perturb.

### Decision 10 — High Severity

```text
High
=
100% of safe eligible positions
```

Không phải mọi token trong sentence.

### Decision 11 — Existing Elongation

```text
already elongated token
→ not eligible as canonical input
```

### Decision 12 — Human Validation

```text
automatic candidate generation
+
human eligibility validation
+
human severity validation
```

### Decision 13 — Frozen Canonical Targets

```text
elongation_targets.yaml v1: 20 approved canonical targets
target-level approval ≠ occurrence-level eligibility
observed variants = evidence only
```

Human Review theo sentence/context vẫn bắt buộc trước benchmark final.

---

## 39. Final Operational Pipeline

```text
Canonical sentence from test.csv
↓
Match approved canonical target config v1
↓
Check technical rule / final alphabetic grapheme
↓
Exclude special-token spans
↓
Generate +3 candidate preview
↓
Check recognizability / naturalness
↓
Check intended meaning
↓
Check ground-truth label
↓
Safe eligible positions
↓
Part 1:
select exactly 1 position
↓
Severity:
select nested subsets
↓
Generate Low / Medium / High
↓
Sentence-level validation
↓
Freeze valid variants
```

Core principle:

```text
approved target + technically repeatable character
≠
automatically valid Elongation
```

Benchmark chỉ giữ:

```text
controlled character repetition
+
recognizable original word
+
reasonably natural output
+
same intended meaning
+
same ground-truth label
```
