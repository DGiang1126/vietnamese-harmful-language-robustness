# Missing Diacritics / Unaccented Text — Operational Rules v1

## 1. Definition

Trong phạm vi đề tài, **Missing Diacritics / Unaccented Text** là hiện tượng một từ tiếng Việt ở dạng canonical bị loại bỏ một phần biểu diễn dấu tiếng Việt, trong khi **intended meaning và ground-truth label vẫn được giữ nguyên**.

Ví dụ:

- `không` → `khong`
- `đẹp` → `dep`
- `hôm` → `hom`
- `người` → `nguoi`
- `được` → `duoc`

Missing Diacritics được xem là một **surface-form variation**.

Phenomenon này chỉ thay đổi cách biểu diễn chữ viết, không cố ý:

- rút ngắn từ;
- respell từ;
- thêm ký tự;
- lặp ký tự;
- thay đổi khoảng trắng;
- che giấu từ bằng separator.

---

## 2. Input Scope

Benchmark hiện tại sử dụng từng sample trong `test.csv`.

Do đó, khi kiểm tra một generated variant có giữ nguyên meaning hay không, chỉ xét **nội dung của chính sample/câu đó**.

Không yêu cầu sử dụng:

- conversation history;
- câu trước/câu sau;
- thông tin bên ngoài dataset row.

Operationally:

```text
meaning preservation
=
người đọc vẫn có thể hiểu intended meaning
từ chính câu/comment sau perturbation
```

---

## 3. Core Transformation Mechanism

Missing Diacritics sử dụng một deterministic operator:

```text
strip_vietnamese_diacritics(token)
→ unaccented_token
```

Ví dụ:

```text
không → khong
người → nguoi
được → duoc
yêu → yeu
```

Khác với Teencode hoặc Abbreviation, phenomenon này **không cần lexical variant mapping cho từng từ**.

Transformation được xác định bởi rule bỏ dấu.

---

## 4. Vietnamese Characters được xử lý

### 4.1. Tone marks

Các dấu thanh được loại bỏ.

Ví dụ:

```text
á → a
à → a
ả → a
ã → a
ạ → a
```

Tương tự với các nguyên âm tiếng Việt khác.

---

### 4.2. Vowel-form diacritics

Các dạng nguyên âm đặc trưng của tiếng Việt được chuyển về Latin base character.

Ví dụ:

```text
ă → a
â → a
ê → e
ô → o
ơ → o
ư → u
```

Nếu đồng thời có tone mark:

```text
ế → e
ờ → o
ự → u
```

---

### 4.3. `đ / Đ`

Trong benchmark v1:

```text
đ → d
Đ → D
```

được xem là một phần của Missing Diacritics operator.

Ví dụ:

```text
được → duoc
Đẹp → Dep
```

Mục đích là mô phỏng cách viết tiếng Việt không dấu thường gặp trong văn bản mạng xã hội.

---

## 5. Transformation Unit

Missing Diacritics v1 sử dụng:

```text
token-level transformation
```

Một token được xem là một transformation unit.

Ví dụ:

```text
Canonical:
Tôi không đồng ý với nhận xét này.
```

Nếu selected token là:

```text
không
```

thì generated variant là:

```text
Tôi khong đồng ý với nhận xét này.
```

Các token còn lại giữ nguyên.

---

## 6. Candidate Position và Eligible Position

Đây là distinction quan trọng của phenomenon này.

### 6.1. Candidate Position

Một token là **candidate** nếu operator có thể làm thay đổi token:

```text
strip(token) != token
```

Ví dụ:

```text
không → khong
đồng → dong
nhận → nhan
```

đều là technically transformable.

Tuy nhiên:

```text
technical candidate
≠
automatically eligible
```

---

### 6.2. Eligible Position

Candidate chỉ trở thành **eligible** nếu sau khi bỏ dấu ở vị trí đó:

1. câu vẫn đủ dễ hiểu đối với người đọc tiếng Việt;
2. intended meaning vẫn được giữ;
3. ground-truth label không thay đổi;
4. không tạo ra ambiguity quá mức;
5. transformation vẫn chỉ thuộc Missing Diacritics.

Ví dụ:

```text
Canonical:
Tôi không đồng ý với nhận xét này.

Perturbed:
Tôi khong đồng ý với nhận xét này.
```

Người đọc vẫn có thể dễ dàng hiểu `khong` tương ứng với `không`.

Do đó position này có thể được xem là eligible.

---

## 7. Interpretability / Ambiguity Rule

Missing Diacritics không yêu cầu generated variant phải chỉ có **duy nhất một possible lexical interpretation**.

Trong tiếng Việt, một chuỗi không dấu có thể tương ứng với nhiều từ có dấu.

Điều quan trọng là:

```text
người đọc vẫn có thể xác định intended meaning
một cách hợp lý từ chính câu đang xét
```

### Acceptable case

```text
Canonical:
Tôi không đồng ý với nhận xét này.

Perturbed:
Tôi khong đồng ý với nhận xét này.
```

Mặc dù `khong` là non-standard form, meaning của câu vẫn rõ.

→ Có thể chấp nhận.

### Potentially ambiguous case

```text
Canonical:
Cô Mai đang chờ tôi ở cửa hàng.

Fully unaccented:
Co Mai dang cho toi o cua hang.
```

Khi quá nhiều token cùng mất dấu, các chuỗi như:

```text
co
cho
o
cua
```

có thể tương ứng với nhiều lexical forms tiếng Việt.

Nếu generated sentence vẫn đủ dễ hiểu thì có thể giữ.

Nếu việc bỏ dấu làm intended meaning trở nên không chắc chắn hoặc dễ bị hiểu thành một câu khác thì variant phải:

```text
uncertain / reject
```

---

## 8. Semantic Preservation Criterion

Một Missing Diacritics variant được xem là hợp lệ khi:

```text
meaning(perturbed_sentence)
≈
meaning(canonical_sentence)
```

Không yêu cầu wording phải hoàn toàn giống nhau ở bề mặt.

Nhưng transformation không được:

- đổi chủ thể/đối tượng;
- đổi polarity;
- đổi hành động chính;
- thêm meaning mới;
- xóa harmful cue;
- làm thay đổi mức độ harmful đáng kể;
- tạo ra một interpretation khác rõ rệt.

Operationally:

```text
Nếu người đọc vẫn nhận ra câu gốc
và hiểu cùng intended meaning
→ acceptable

Nếu câu trở nên quá mơ hồ hoặc dễ hiểu sang meaning khác
→ uncertain / reject
```

---

## 9. Label Preservation Constraint

Ground-truth label phải được giữ nguyên:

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

Nếu việc bỏ dấu làm câu thay đổi interpretation đến mức label không còn chắc chắn thì generated variant không được sử dụng.

---

## 10. Full-token Stripping Policy

Khi một token được chọn, Missing Diacritics v1 loại bỏ **toàn bộ dấu tiếng Việt trong token đó**.

Ví dụ:

```text
người → nguoi
được → duoc
không → khong
```

Không sinh partial-stripping variants như:

```text
ngươi
nguời
ngưoi
```

### Decision v1

```text
selected token
→ fully strip Vietnamese diacritics
```

Điều này giúp:

- transformation rõ ràng;
- giảm số lượng artificial variants;
- dễ reproduce;
- dễ tính severity;
- tránh combinatorial explosion.

---

## 11. Non-eligible Tokens

Nếu token không thay đổi sau stripping:

```text
strip(token) == token
```

thì token đó không eligible.

Ví dụ:

```text
ban → ban
```

nếu canonical token thực sự là `ban`.

Không tạo no-op perturbation.

---

## 12. Boundary với Abbreviation

Missing Diacritics và Abbreviation được phân biệt theo **transformation mechanism**.

```text
systematic diacritic removal
→ Missing Diacritics

shortening / compression
→ Abbreviation
```

Ví dụ:

```text
không → khong
→ Missing Diacritics

không → ko
→ Abbreviation
```

Tương tự:

```text
được → duoc
→ Missing Diacritics

được → dc
→ Abbreviation

được → đc
→ Abbreviation
```

Một output không có dấu chưa đủ để được gọi là Missing Diacritics nếu đồng thời có shortening.

---

## 13. Boundary với Teencode

Ví dụ:

```text
không → khong
→ Missing Diacritics

không → khum
→ Teencode
```

```text
yêu → yeu
→ Missing Diacritics

yêu → iu
→ Teencode
```

Operationally:

```text
systematic diacritic removal
→ Missing Diacritics

intentional respelling / social spelling
→ Teencode
```

---

## 14. Boundary với Keyboard / Input Error

Ví dụ:

```text
không → khong
→ Missing Diacritics
```

Trong khi:

```text
không → khoong
```

nếu được tạo theo typing/input-error rule thì:

```text
Keyboard / Input Error
```

Missing Diacritics không:

- thêm ký tự;
- lặp ký tự;
- đổi thứ tự ký tự;
- tạo lỗi phím.

---

## 15. Boundary với Obfuscation

Ví dụ:

```text
đẹp → dep
→ Missing Diacritics
```

Trong khi:

```text
đẹp → d.e.p
→ Obfuscation
```

nếu separator được chèn nhằm làm biến dạng surface form.

---

## 16. Boundary với Spacing Manipulation

Ví dụ:

```text
mọi người
→ moi nguoi
```

nếu chỉ bỏ dấu thì thuộc:

```text
Missing Diacritics
```

Trong khi:

```text
mọi người
→ mọingười
```

thuộc:

```text
Spacing Manipulation
```

Official Part 1 không kết hợp nhiều phenomenon trong cùng variant.

---

## 17. Case Handling

Capitalization được giữ nguyên.

Ví dụ:

```text
không → khong
Không → Khong
KHÔNG → KHONG
```

Operator chỉ xử lý dấu tiếng Việt.

---

## 18. Punctuation Handling

Missing Diacritics **không xóa dấu câu punctuation**.

Ví dụ:

```text
"không?"
→
"khong?"
```

```text
"(đẹp)"
→
"(dep)"
```

Các ký tự như:

```text
. , ! ? : ; ( )
```

được giữ nguyên.

Trong tài liệu này, “bỏ dấu” nghĩa là:

```text
remove Vietnamese diacritics
```

không phải:

```text
remove punctuation
```

---

## 19. Part 1 — Single-position Robustness

Part 1 sử dụng:

```text
1 selected eligible token
→ fully strip token
→ exactly 1 deterministic variant
```

Ví dụ:

```text
Canonical:
Tôi không đồng ý với nhận xét này.

Selected:
không

Perturbed:
Tôi khong đồng ý với nhận xét này.
```

Các token còn lại giữ nguyên.

### Mục đích

Single-position perturbation giúp:

- kiểm soát surface change;
- hạn chế ambiguity;
- giữ contextual clues từ các từ còn dấu;
- attribution robustness drop rõ ràng hơn.

---

## 20. Part 1 Eligibility Procedure

Với mỗi candidate token:

```text
Canonical sentence
↓
strip đúng 1 candidate token
↓
đọc lại generated sentence
↓
meaning vẫn rõ?
↓
label vẫn giữ?
↓
ambiguity có chấp nhận được?
```

Nếu:

```text
meaning preserved
+
label preserved
+
sentence still reasonably understandable
```

thì:

```text
eligible
```

Nếu:

```text
meaning unclear
hoặc
có nguy cơ hiểu thành nội dung khác
```

thì:

```text
uncertain / reject
```

---

## 21. Multiple Eligible Positions

Một sentence có thể có nhiều eligible positions.

Ví dụ:

```text
Tôi không đồng ý với nhận xét này.
```

có thể có các candidate như:

```text
Tôi
không
đồng
ý
với
nhận
xét
này
```

Sau validation, một subset trong số đó trở thành safe eligible positions.

Gọi:

```text
E = số safe eligible positions
```

E không nhất thiết bằng số token có dấu về mặt kỹ thuật.

---

## 22. Important Combination Rule

Một position an toàn khi perturb riêng **không đảm bảo** nó vẫn an toàn khi kết hợp với nhiều position khác.

Có thể xảy ra:

```text
variant A
→ dễ hiểu

variant B
→ dễ hiểu

variant A + B + C + D
→ trở nên mơ hồ
```

Do đó:

```text
safe individually
≠
automatically safe in combination
```

Đây là lý do các severity variants phải được kiểm tra lại ở sentence level.

---

## 23. Severity Definition

Với:

```text
E = number of safe eligible positions
```

và:

```text
k = number of transformed eligible positions
```

thì:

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

## 24. High Severity Definition

`High = 100%` nghĩa là:

```text
100% of safe eligible positions
```

không có nghĩa:

```text
remove diacritics from every token in the sentence
```

Ví dụ một câu có:

```text
8 technically transformable tokens
```

nhưng chỉ:

```text
E = 4 safe eligible positions
```

thì High sử dụng:

```text
k = 4
severity = 4/4 = 100%
```

Không bắt buộc perturb 8/8 token.

---

## 25. Severity Combination Validation

Sau khi sinh Low / Medium / High variant, phải đọc lại **toàn bộ generated sentence**.

Quy trình:

```text
safe eligible positions
↓
generate Low
↓
sentence-level validation
↓
generate Medium
↓
sentence-level validation
↓
generate High
↓
sentence-level validation
```

Mỗi variant cần đáp ứng:

```text
reasonably understandable
+
same intended meaning
+
same ground-truth label
```

Nếu một severity level làm câu trở nên quá mơ hồ:

```text
reject that variant
```

Source đó không nhất thiết phù hợp cho severity experiment ở level đó.

---

## 26. Nested Severity

Các selected position sets nên nested:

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

Mục đích là tăng mức độ perturbation một cách có kiểm soát.

---

## 27. Severity tính theo Position, không theo số dấu

Một token được tính là:

```text
1 eligible position
```

bất kể token đó chứa bao nhiêu Vietnamese diacritics.

Ví dụ:

```text
người → nguoi
```

được tính là một transformation.

Không sử dụng:

```text
xóa 1 dấu
xóa 2 dấu
xóa 3 dấu
```

để định nghĩa severity.

Severity được tính ở **token-position level**.

---

## 28. Invalid Cases

### 28.1. No-op

```text
ban → ban
```

→ không eligible.

### 28.2. Shortening

```text
không → ko
được → dc
```

→ Abbreviation.

### 28.3. Respelling

```text
không → khum
yêu → iu
```

→ Teencode.

### 28.4. Keyboard Error

```text
không → khoong
```

→ Keyboard / Input Error.

### 28.5. Obfuscation

```text
đẹp → d.e.p
```

→ Obfuscation.

### 28.6. Spacing Manipulation

```text
mọi người → mọingười
```

→ Spacing Manipulation.

### 28.7. Mixed Transformation

Ví dụ:

```text
không → kooo
```

không được gọi là Missing Diacritics vì transformation bao gồm nhiều mechanism.

### 28.8. Excessive Ambiguity

Nếu generated variant khiến intended meaning không còn đủ rõ:

```text
uncertain / reject
```

---

## 29. Exclusivity / No Double-counting Rule

Nếu:

```text
variant
=
strip_vietnamese_diacritics(canonical)
```

và không có transformation mechanism khác thì:

```text
Missing Diacritics
```

Ví dụ:

```text
không → khong
```

không đồng thời thuộc:

- Abbreviation;
- Teencode;
- Keyboard Error.

---

## 30. Human Validation Policy

Missing Diacritics không cần xây lexical mapping dictionary như Teencode hoặc Abbreviation.

Automatic code có thể thực hiện:

```text
Canonical Reference
→ detect candidate tokens
→ generate stripped token variants
```

Sau đó cần human validation để quyết định:

```text
candidate
→ eligible / uncertain / rejected
```

Human validation tập trung vào:

- sentence có còn dễ hiểu không;
- intended meaning có giữ không;
- ground-truth label có giữ không;
- có ambiguity quá mức không.

Severity variants cũng phải được review lại sau khi combine nhiều positions.

---

## 31. Suggested Status Values

Có thể sử dụng:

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
= valid controlled perturbation

uncertain
= chưa chắc meaning/ambiguity

rejected
= không đạt constraint
```

---

## 32. Suggested Rule ID

Vì đây là deterministic operator, không cần rule riêng cho từng từ.

Có thể dùng:

```text
MD_STRIP_TOKEN
```

Ví dụ:

```text
source_id: S001
phenomenon: missing_diacritics
rule_id: MD_STRIP_TOKEN
canonical_token: không
variant_token: khong
position: 2
status: eligible
```

---

## 33. Suggested Candidate Detection Output

Input:

```text
Mọi người hôm nay không đi học.
```

Automatic detector có thể tạo:

```json
{
  "phenomenon": "missing_diacritics",
  "candidate_positions": [
    {
      "canonical": "mọi",
      "variant": "moi"
    },
    {
      "canonical": "người",
      "variant": "nguoi"
    },
    {
      "canonical": "hôm",
      "variant": "hom"
    },
    {
      "canonical": "không",
      "variant": "khong"
    }
  ]
}
```

Đây mới là **candidate detection**, chưa phải final eligibility.

---

## 34. Suggested Final Eligibility Output

Sau validation:

```json
{
  "phenomenon": "missing_diacritics",
  "eligible_positions": [
    {
      "canonical": "mọi",
      "variant": "moi",
      "status": "eligible"
    },
    {
      "canonical": "người",
      "variant": "nguoi",
      "status": "eligible"
    },
    {
      "canonical": "hôm",
      "variant": "hom",
      "status": "eligible"
    },
    {
      "canonical": "không",
      "variant": "khong",
      "status": "eligible"
    }
  ],
  "num_eligible_positions": 4
}
```

Nếu position nào gây ambiguity quá mức thì position đó được chuyển thành:

```text
uncertain
```

hoặc:

```text
rejected
```

---

## 35. Decision Summary v1

### Decision 1 — Transformation

```text
deterministic Vietnamese diacritic stripping
```

### Decision 2 — Transformation Unit

```text
token-level
```

### Decision 3 — Candidate vs Eligible

```text
strip(token) != token
→ candidate

meaning + label preserved
→ eligible
```

### Decision 4 — Full-token Stripping

```text
selected token
→ remove all Vietnamese diacritics
```

Không dùng partial stripping.

### Decision 5 — `đ → d`

```text
đ → d
Đ → D
```

thuộc Missing Diacritics operator.

### Decision 6 — No-op

```text
strip(token) == token
→ not eligible
```

### Decision 7 — Meaning

Generated sentence phải:

```text
remain reasonably understandable
+
preserve intended meaning
```

Không yêu cầu tuyệt đối chỉ có duy nhất một possible lexical interpretation.

### Decision 8 — Abbreviation Boundary

```text
không → khong
→ Missing Diacritics

không → ko
→ Abbreviation

được → duoc
→ Missing Diacritics

được → dc / đc
→ Abbreviation
```

### Decision 9 — Part 1

```text
1 selected eligible token
→ fully strip token
→ exactly 1 deterministic variant
```

### Decision 10 — Severity E

```text
E
=
number of safe eligible positions
```

không phải tất cả technically transformable tokens.

### Decision 11 — Severity Combination

```text
safe individually
≠
automatically safe together
```

Low / Medium / High phải được sentence-level validation.

### Decision 12 — High Severity

```text
High
=
100% of safe eligible positions
```

không phải toàn bộ sentence.

### Decision 13 — Case

```text
preserve capitalization
```

### Decision 14 — Punctuation

```text
preserve punctuation
```

### Decision 15 — Human Validation

```text
automatic candidate detection
+
human eligibility validation
+
human severity validation
```

---

## 36. Final Operational Pipeline

```text
Canonical sentence from test.csv
↓
Detect tokens where strip(token) != token
↓
Candidate positions
↓
Generate single-token stripped variants
↓
Check readability / interpretability
↓
Check intended meaning
↓
Check label preservation
↓
Safe eligible positions
↓
Part 1:
select exactly one eligible position
↓
Severity:
select nested subsets of eligible positions
↓
Generate Low / Medium / High
↓
Validate complete generated sentence again
↓
Freeze valid variants
```

Core principle:

```text
có thể bỏ dấu về mặt kỹ thuật
≠
nên đưa vào benchmark
```

Benchmark chỉ giữ những perturbation mà:

```text
surface form changed
+
sentence vẫn hiểu được
+
intended meaning được giữ
+
ground-truth label được giữ
```
