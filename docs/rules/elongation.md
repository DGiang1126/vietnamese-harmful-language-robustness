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

Một token là candidate nếu:

1. có ít nhất một alphabetic character;
2. xác định được final alphabetic character;
3. token chưa ở dạng elongated;
4. việc elongate làm thay đổi surface form.

Ví dụ:

```text
đẹp
hay
trời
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
Bình luận này rất hay.

Selected:
hay

Variant:
Bình luận này rất hayyyy.
```

Các token khác giữ canonical form.

---

## 23. Part 1 Eligibility Procedure

Với từng candidate token:

```text
Canonical sentence
↓
detect final alphabetic character
↓
generate +3 elongation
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
Bộ phim này hay và đẹp.
```

giả sử:

```text
hay → hayyyy
đẹp → đẹpppp
```

đều hợp lệ.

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
Bộ phim này thật hay và đẹp quá.
```

Sau validation có:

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

Automatic code có thể:

```text
Canonical Reference
↓
detect candidate tokens
↓
detect final alphabetic character
↓
generate deterministic +3 elongation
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
= technically transformable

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
Bình luận này rất hay.
```

Automatic detector có thể tạo candidates:

```json
{
  "phenomenon": "elongation",
  "candidate_positions": [
    {
      "canonical": "Bình",
      "target_character": "h",
      "variant": "Bìnhhhh"
    },
    {
      "canonical": "luận",
      "target_character": "n",
      "variant": "luậnnnn"
    },
    {
      "canonical": "này",
      "target_character": "y",
      "variant": "nàyyyy"
    },
    {
      "canonical": "rất",
      "target_character": "t",
      "variant": "rấtttt"
    },
    {
      "canonical": "hay",
      "target_character": "y",
      "variant": "hayyyy"
    }
  ]
}
```

Đây mới là **automatic candidate generation**.

Không phải tất cả candidates đều mặc định trở thành official eligible positions.

---

## 37. Suggested Final Eligibility Output

Sau validation có thể chỉ giữ:

```json
{
  "phenomenon": "elongation",
  "eligible_positions": [
    {
      "canonical": "hay",
      "variant": "hayyyy",
      "status": "eligible"
    }
  ],
  "num_eligible_positions": 1
}
```

Điều này tránh việc generator tự động giữ các dạng technically possible nhưng không tự nhiên như:

```text
Bìnhhhh
luậnnnn
```

nếu reviewer đánh giá chúng không phù hợp.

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
technically elongatable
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

---

## 39. Final Operational Pipeline

```text
Canonical sentence from test.csv
↓
Detect token candidates
↓
Find final alphabetic character
↓
Generate +3 elongation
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
technically repeatable character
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
