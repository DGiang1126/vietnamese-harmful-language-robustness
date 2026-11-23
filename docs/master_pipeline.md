# Master Pipeline — Vietnamese Harmful Language Robustness

> Tài liệu này là **pipeline triển khai chính thức hiện tại** của khóa luận.  
> Mọi implementation lớn nên bám theo tài liệu này và `AGENTS.md`.  
> Nếu thay đổi methodology, cần cập nhật tài liệu trước hoặc cùng lúc với code.

---

# 1. Thông tin đề tài

**Tên tiếng Việt:**  
Đánh giá và cải thiện độ bền vững của các mô hình phát hiện harmful language tiếng Việt trước các hiện tượng ngôn ngữ không chuẩn trên mạng xã hội.

**Tên tiếng Anh:**  
*Robustness Evaluation of Vietnamese Harmful Language Detection Models under Non-standard Social Media Variations*

**Dataset chính:** ViHSD

**Nhãn:**
- CLEAN
- OFFENSIVE
- HATE

**Baseline models:**
- PhoBERT
- ViSoBERT
- XLM-R

---

# 2. Câu hỏi nghiên cứu cốt lõi

Cùng một meaning và cùng ground-truth label, nhưng surface form bị thay đổi theo các dạng non-standard thường gặp trên mạng xã hội, thì mô hình Harmful Language Detection có còn giữ được prediction/performance hay không?

Các câu hỏi triển khai:

1. Baseline của PhoBERT, ViSoBERT, XLM-R trên ViHSD tốt đến đâu?
2. Automatic normalization trên dữ liệu gốc giúp hay làm giảm performance?
3. Phenomenon nào làm model giảm performance nhiều nhất?
4. Model nào robust hơn theo từng phenomenon?
5. Khi severity tăng thì performance giảm như thế nào?
6. Normalizer recover được bao nhiêu performance đã mất?
7. Perturbation-aware augmentation có cải thiện robustness không?
8. Model có generalize sang unseen variants hay chỉ memorize các mapping đã thấy?
9. Các failure pattern chính là gì?

---

# 3. Scope nghiên cứu

## 3.1. 7 non-standard phenomena

1. **Teencode / Social Spelling**
2. **Abbreviation**
3. **Keyboard / Input Error**
4. **Elongation**
5. **Missing Diacritics**
6. **Obfuscation**
7. **Spacing Manipulation**

## 3.2. Ngoài scope hiện tại

Pipeline hiện tại tập trung vào **surface-form variations**.

Không mở rộng sang các hiện tượng như:
- sarcasm;
- implicit hate;
- contextual meaning phụ thuộc hội thoại;
- semantic shift;
- code-mixing phức tạp;

trừ khi có quyết định methodology mới.

---

# 4. Các khái niệm phải phân biệt

## 4.1. Original Test

Tập `test.csv` chính thức của ViHSD.

Dùng cho:
- C1;
- C2.

Không thay thế Original Test bằng Canonical Reference khi chạy C1/C2.

---

## 4.2. Technical Preprocessing

Chỉ xử lý **artifact kỹ thuật**, không sửa non-standard language.

Các thao tác hiện tại:

- Unicode normalization NFC;
- remove zero-width / invisible characters;
- newline `\n` → space;
- tab `\t` → space;
- trim whitespace đầu/cuối.

Không tự động:

- lowercase toàn bộ;
- xóa emoji;
- xóa punctuation;
- sửa teencode;
- sửa abbreviation;
- thêm/bỏ dấu tiếng Việt;
- collapse spacing bất thường bên trong câu.

---

## 4.3. Canonical Draft

Bản chuẩn hóa sơ bộ có thể được tạo bằng:
- rule;
- AI assistance;
- human editing.

Canonical Draft:
- chưa phải ground truth;
- chưa phải Canonical Reference chính thức;
- có thể tồn tại cho toàn bộ test set để tham khảo;
- phải có trạng thái review.

Suggested statuses:

```text
unreviewed
needs_review
approved
rejected
```

---

## 4.4. Canonical Reference

Câu tham chiếu đã được human review và được dùng để sinh controlled perturbations.

Phải đảm bảo:

- giữ meaning;
- giữ label CLEAN / OFFENSIVE / HATE;
- giữ relevant harmful-language cues;
- không còn noise ngoài ý muốn gây khó attribution.

---

## 4.5. Eligibility

Eligibility trả lời:

> Câu này có thể dùng cho phenomenon nào, và vị trí nào trong câu có thể perturb hợp lệ?

Eligibility **không phải** perturbation generation.

---

## 4.6. Perturbation

Controlled transformation được sinh từ Canonical Reference.

Mục tiêu:
- thay surface form;
- giữ meaning;
- giữ label;
- kiểm soát đúng phenomenon;
- tránh thêm noise ngoài ý muốn.

---

## 4.7. Automatic Normalization

Normalizer là hệ thống được **đánh giá** trong C2/C4.

Canonicalization và Automatic Normalization là hai khái niệm khác nhau.

---

# 5. Định nghĩa C1–C6

## C1 — Baseline

```text
Original ViHSD Test
→ Baseline Classifier
→ Macro-F1 + Per-class F1
```

Models:
- PhoBERT
- ViSoBERT
- XLM-R

Sau C1:
- freeze checkpoint;
- freeze model config dùng cho downstream evaluation.

---

## C2 — Normalization Effect

```text
Original ViHSD Test
→ Automatic Normalizer
→ SAME C1 Classifier
→ Macro-F1 + Per-class F1
```

C2 không:
- normalize train;
- retrain classifier.

Mục tiêu:
- đo normalization benefit/cost trên dữ liệu gốc.

---

## C3 — Robustness Evaluation

```text
Canonical Reference
vs
Perturbed Variants
→ SAME C1 Classifier
```

Đo:

- Canonical Macro-F1;
- Perturbed Source-Balanced Macro-F1;
- Robustness Drop;
- Per-class F1;
- Prediction Flip Rate.

Canonical và Perturbed phải thuộc **cùng source population**.

---

## C4 — Normalization Recovery

```text
Perturbed Variant
→ Normalizer
→ SAME C1 Classifier
```

Mục tiêu:
- đo normalizer recover được bao nhiêu performance từ perturbation.

Metrics có thể gồm:

```text
Recovery Gain
Recovery Rate
```

---

## C5 — Perturbation-aware Augmentation

```text
Original TRAIN
+
Perturbed TRAIN generated from TRAIN ONLY
→ fine-tune augmented model
```

Không bao giờ đưa perturbed test vào train.

Evaluate:
- Original Test;
- Part 1 Benchmark;
- Severity Benchmark.

---

## C6 — Unseen Variant Generalization

Tách transformation mappings thành:

- seen variants;
- held-out unseen variants.

```text
Train augmentation:
seen variants only

Evaluation:
held-out unseen variants
```

Mục tiêu:
- phân biệt generalization với memorization.

---

# 6. Full Pipeline

```text
                           ViHSD
                    Train / Dev / Test
                           │
           ┌───────────────┴────────────────┐
           │                                │
         TRAIN                             TEST
           │                                │
           │                                ├──────── C1
           │                                │ Original Test
           │                                │      ↓
           │                                │ Baseline Classifier
           │                                │      ↓
           │                                │ Macro-F1 / Per-class F1
           │                                │
           │                                ├──────── C2
           │                                │ Original Test
           │                                │      ↓
           │                                │ Normalizer
           │                                │      ↓
           │                                │ SAME C1 Classifier
           │                                │      ↓
           │                                │ Normalization Effect
           │                                │
           │                                ▼
           │                     Technical Preprocessing
           │                                │
           │                                ▼
           │                         Canonical Draft
           │                                │
           │                        Operational Rules
           │                                │
           │                                ▼
           │                       Eligibility Detection
           │                                │
           │                                ▼
           │                     Phenomenon × Label Audit
           │                                │
           │                                ▼
           │                     Stratified Source Sampling
           │                                │
           │                                ▼
           │                        Human Canonicalization
           │                                │
           │                         Human Validation
           │                                │
           │                                ▼
           │                    FINAL CANONICAL REFERENCES
           │                                │
           │                 ┌──────────────┴──────────────┐
           │                 │                             │
           │                 ▼                             ▼
           │        PART 1: Phenomenon             PART 2: Severity
           │       Single-position                  k / E design
           │                 │                             │
           │                 └──────────────┬──────────────┘
           │                                ▼
           │                       Perturbed Benchmark
           │                                │
           │                     ┌──────────┴──────────┐
           │                     │                     │
           │                     ▼                     ▼
           │                    C3                    C4
           │             Baseline Classifier       Normalizer
           │                     │                     ↓
           │                     │              SAME Classifier
           │                     ▼                     │
           │              Robustness Drop             ▼
           │                                      Recovery
           │
           ├──────────────── C5 ────────────────────────────┐
           │                                                │
           ▼                                                │
      Original Train                                        │
           +                                                │
      Perturbed Train                                       │
           ↓                                                │
      Fine-tune Augmented Models                            │
           ↓                                                │
      Original Test + Same Benchmark                        │
           ↓                                                │
      Robustness Improvement                                │
           │                                                │
           └────────────────── C6 ──────────────────────────┘
                              ↓
                     Held-out Unseen Variants
                              ↓
                     Generalization Analysis
                              ↓
                        Error Analysis
                              ↓
                  Tables / Figures / Report
```

---

# 7. Stage A — C1 Baseline

## Input

```text
train.csv
dev.csv
test.csv
```

## Training

```text
train.csv
→ fine-tune model
→ dev.csv
→ checkpoint selection
```

Ba baseline:

- PhoBERT_base;
- ViSoBERT_base;
- XLMR_base.

## Final Evaluation

```text
Original Test
→ frozen baseline model
→ predictions
→ Macro-F1
→ Per-class F1
```

## Required outputs

```text
results/c1/c1_results.csv
results/c1/predictions_phobert.csv
results/c1/predictions_visobert.csv
results/c1/predictions_xlmr.csv
```

---

# 8. Stage B — C2 Normalization Effect

## Pipeline

```text
Original Test
     │
     ├────────────→ C1 Classifier
     │                 ↓
     │            Pred Before
     │
     ▼
Normalizer
     ↓
Normalized Text
     ↓
SAME C1 Classifier
     ↓
Pred After
```

## Suggested prediction schema

```text
source_id
model
original_text
normalized_text
label
pred_before
pred_after
text_changed
prediction_changed
```

## Case Analysis

### Help case

```text
pred_before != label
pred_after == label
```

### Hurt case

```text
pred_before == label
pred_after != label
```

### Text changed but prediction unchanged

```text
text_changed == True
prediction_changed == False
```

## Required outputs

```text
results/c2/c2_results.csv
results/c2/c2_predictions.csv
results/c2/c2_help_cases.csv
results/c2/c2_hurt_cases.csv
```

---

# 9. Stage C — Technical Preprocessing

## Pipeline

```text
Original Test
→ technical preprocessing
→ test_preprocessed.csv
```

## Output schema

```text
source_id
original_text
preprocessing_text
label
```

## Rule

Technical preprocessing không được tự động làm mất hoặc sửa 7 phenomena.

---

# 10. Stage D — Canonical Draft

Có thể tạo canonical draft cho toàn test để làm tài nguyên tham khảo.

```text
preprocessing_text
→ AI / rule-assisted draft
→ canonical_draft
```

Suggested schema:

```text
source_id
preprocessing_text
canonical_draft
label
review_status
note
```

Canonical Draft chưa được dùng trực tiếp như ground truth cho official benchmark nếu chưa review.

---

# 11. Stage E — Operational Rules

Mỗi phenomenon phải có rulebook riêng.

Suggested documentation:

```text
docs/rules/
├── teencode.md
├── abbreviation.md
├── keyboard_error.md
├── elongation.md
├── missing_diacritics.md
├── obfuscation.md
└── spacing.md
```

Mỗi rulebook cần có:

```text
Definition
Eligible unit
Eligibility conditions
Transformation operators
Valid examples
Invalid examples
Ambiguous/overlap cases
Meaning-preservation constraints
Label-preservation constraints
```

Không để implementation tự suy đoán methodology chưa được chốt.

---

# 12. Stage F — Eligibility Detection

## Mục tiêu

Xác định:

- source có eligible cho phenomenon hay không;
- eligible positions nằm ở đâu;
- có bao nhiêu eligible positions.

## Separation

```text
src/eligibility/
= WHERE can we perturb?

src/perturbations/
= HOW do we perturb?
```

## Suggested statuses

```text
eligible
not_eligible
uncertain
```

## Suggested output schema

```text
source_id
phenomenon
eligible
eligible_positions
num_eligible_positions
rule_ids
auto_status
review_status
note
```

## Review principle

Không lọc candidate bằng cảm giác riêng của từng người.

Preferred workflow:

```text
freeze rules
→ deterministic detector
→ run candidate filtering
→ human review uncertain/disagreement cases
```

---

# 13. Stage G — Eligibility Audit 7 × 3

Sau khi detector chạy trên source pool, tạo bảng:

| Phenomenon | CLEAN | OFFENSIVE | HATE |
|---|---:|---:|---:|
| Teencode | ? | ? | ? |
| Abbreviation | ? | ? | ? |
| Keyboard/Input Error | ? | ? | ? |
| Elongation | ? | ? | ? |
| Missing Diacritics | ? | ? | ? |
| Obfuscation | ? | ? | ? |
| Spacing Manipulation | ? | ? | ? |

Sau bảng này mới chốt benchmark quota.

Không hard-code 300 sources/phenomenon trước khi audit.

---

# 14. Stage H — Stratified Sampling

Process:

```text
Eligible Pool
→ group by phenomenon
→ group by label
→ determine feasible N
→ stratified random sampling
```

Preferred:
- cùng N giữa các phenomena nếu feasible;
- cùng label ratio;
- controlled benchmark có thể cân bằng CLEAN/OFFENSIVE/HATE nếu đủ data.

Rules:

### Within one phenomenon

```text
source_id unique
```

### Across phenomena

```text
source overlap allowed
```

Luôn lưu random seed và sampled source IDs.

---

# 15. Stage I — Final Canonical Reference

Chỉ những source đã được chọn cho official benchmark mới cần human review nghiêm ngặt.

```text
sampled source
→ canonical draft
→ human review
→ final canonical reference
```

Human validation kiểm:

1. Meaning preserved?
2. Label preserved?
3. Harmful cue preserved?
4. Canonicalization có làm đổi sắc thái không?
5. Có ambiguity/context dependency lớn không?

Nếu fail:

```text
reject
→ sample replacement
```

Suggested output:

```text
source_id
phenomenon
original_text
preprocessing_text
canonical_text
label
reviewer_1
reviewer_2
final_status
note
```

---

# 16. Stage J — Part 1: Single-position Robustness

## Goal

Đo ảnh hưởng của **perturbation type** trên controlled variants, đồng thời tránh combinatorial explosion khi một source có nhiều eligible positions và mỗi position có nhiều valid variants.

## Phân biệt Eligibility Detection và official Part 1 generation

**Eligibility Detection / Pilot Candidate Detection** phải phát hiện và giữ **tất cả candidate positions** theo từng `(source_id, phenomenon)`; Human Validation có thể xác nhận nhiều physical positions là eligible. Detector **không được** tự giới hạn kết quả còn một position chỉ vì Part 1 là single-position.

- `candidate` chỉ đáp ứng điều kiện kỹ thuật ban đầu, **không đồng nghĩa** với Human-Approved `eligible`.
- Eligibility/Pilot Review Sample có thể lưu nhiều positions, nhiều subtype records và nhiều variant previews để phục vụ audit/Human QA; các outputs đó **không phải official Part 1 benchmark**.
- Candidate detectors giữ toàn bộ candidate physical positions, subtype records và alternative candidate variants trong output audit với `eligibility_status = candidate`; detector không chạy Stable Hash hay đưa ra final Human Approval.
- Quy tắc chọn một position chỉ áp dụng tại bước **official Part 1 benchmark construction**, sau Eligibility Human Validation (xem Stage F và `docs/eligibility.md`).

## Canonical phenomenon IDs và authority cho C3 Part 1

Giá trị `phenomenon` trong detector output là ID canonical duy nhất được dùng trong Part 1 selection key và manifest:

| Phenomenon | Canonical `phenomenon` ID | Subtypes |
| --- | --- | --- |
| Teencode | `teencode` | Không có |
| Abbreviation | `abbreviation` | Không có |
| Missing Diacritics | `missing_diacritics` | Không có |
| Keyboard / Input Error | `keyboard_error` | `KEY_DUP`, `KEY_IME` |
| Elongation | `elongation` | Không có |
| Obfuscation | `obfuscation` | `OBF_SEP`, `OBF_SUB_LEET`, `OBF_MASK` |
| Spacing Manipulation | `spacing_manipulation` | `SPLIT`, `MERGE` |

Chỉ bảy ID trên được thay vào `phenomenon` trong `source_id|phenomenon|part1-v1` và trường `phenomenon` của manifest. Không dùng CLI aliases (`keyboard`, `spacing`), YAML display strings (`Elongation`, `Obfuscation`, `Spacing Manipulation`) hoặc subtype IDs làm phenomenon ID. `docs/master_pipeline.md` là authority chung cho **chọn physical position** của Part 1; `docs/rules/<phenomenon>.md` là authority cho eligibility, transformation mechanism, subtype và valid variant generation của từng phenomenon.

Đơn vị chọn position luôn là `(source_id, phenomenon)`, không phải `(source_id, phenomenon, subtype)`. Physical position được nhận diện ở cấp phenomenon bằng `source_id`, `phenomenon`, `start_char`, `end_char`, `position_id`; nó có thể là một token hoặc một approved multi-token span (ví dụ Abbreviation/MERGE). `position_id` hiện được tạo không có subtype trong physical identity. Nhiều subtype records hoặc nhiều alternatives cùng span vẫn chỉ là **một** physical position trong `E`. Subtype chỉ mô tả transformation family, variant generation và reporting/diagnostic strata; nó không chọn position độc lập.

Ví dụ tại `source_id = test_x`, token `đẹp` có thể có `KEY_DUP → đẹpp` và `KEY_IME → ddepj` nếu cả hai variant được Human-Approved. Đây là hai variant rows của cùng một `keyboard_error` physical position. Stable Hash chạy **một lần** với `test_x|keyboard_error|part1-v1`; mỗi generated sentence chỉ dùng một subtype operation tại selected position.

Các resource paths hiện có giữ nguyên: Teencode dùng `configs/perturbations/teencode.yaml`; Abbreviation dùng `configs/perturbations/abbreviation.yaml`; Elongation dùng `configs/perturbations/elongation_targets.yaml`; Obfuscation dùng `configs/perturbations/obfuscation_substitution.yaml` và `configs/perturbations/obfuscation_targets_v2.yaml`; Spacing dùng `configs/perturbations/spacing_split_targets.yaml` và `configs/perturbations/spacing_merge.yaml`. Missing Diacritics dùng deterministic operational rule, không cần YAML; Keyboard / Input Error dùng frozen deterministic operational rules, hiện không cần YAML. Không tạo YAML mới chỉ để đồng nhất cấu trúc; khác biệt cấu trúc config không làm thay đổi Part 1 selection contract.

Elongation working resource hiện là EL51 `v2/candidate` (EL20 + 31 Wave2 APPROVE,
không có `dịch`). EL20 `v1/frozen` lịch sử được bảo toàn qua package/pins A2/A3.
Theo [EL51 addendum](rules/elongation_v2.md), transformation validity, semantic và
label preservation bắt buộc; naturalness diagnostic-only. Lexical approval và
mechanical certification không cấp occurrence eligibility: Stage J vẫn cần Human
Validation. Official EL51 cần newly authorised package/profile/manifest và final
code pins; candidate config không tự kế thừa authority A2/A3.

## Controlled Perturbation Generation Protocol

Với mỗi `(source_id, phenomenon)` được đưa vào official Part 1:

1. Tập hợp **tất cả physical positions đã được xác nhận safe eligible** cho phenomenon đó và deduplicate theo physical identity. Gọi `E` là số physical eligible positions (không đếm alternative variants hoặc subtype records thành positions độc lập). Source chỉ được sử dụng khi `E >= 1`.
2. Chọn **đúng một physical eligible position** bằng frozen policy **Stable Hash Selection `part1-v1`** được định nghĩa bên dưới. Policy này deterministic và model-independent; **không dùng random seed**.
3. Tại selected position, lấy/sinh **tất cả valid variants đã được phê duyệt** theo frozen Operational Rules và mapping/config version. Các alternatives khác nhau tại **cùng selected position** được phép trở thành nhiều variant rows.
4. **Không perturb bất kỳ eligible position nào khác** trong cùng `(source_id, phenomenon)`. Mỗi generated sentence chỉ thay đổi **đúng một physical position** so với Final Canonical Reference.
5. **Không tạo Cartesian product** giữa các positions, không sinh tổ hợp biến đổi nhiều positions và không lựa chọn position/variant theo classifier predictions, confidence hoặc error rate.
6. Nếu selected position không có valid Human-Approved variant, không tự ý dùng candidate chưa duyệt hoặc cherry-pick position khác sau khi nhìn model outputs; phải giải quyết bằng một fallback/exclusion rule deterministic, được ghi nhận và freeze **trước inference**.

### TC/ABB v8 opt-in — operational eligible pool

Phạm vi bổ sung là TC/ABB v8 opt-in. Nguồn là `R4_1_P2C_G02_METHODOLOGY_ADDENDUM_20261107.md`, SHA-256 `e4a71fffc5a21e1cf781d55f24e5215e3708e483e76c466cf01d85fbc1206dca`, theo owner policies G02-1…G02-6.

1. Stage A giữ mọi match và overlap. Stage J quyết định contextual eligibility trên từng occurrence, với record Human và provenance được lưu nguyên văn.
2. Theo từng `(source_id, phenomenon)`, gom các variant eligible có cùng physical parent `[start_char,end_char)` và stable `position_id`. Giữ các distinct surfaces và đầy đủ lineage nếu nhiều approvals cùng surface.
3. Ưu tiên component chỉ khi có independent mapping authority và chính occurrence đó Stage J eligible. TC và ABB được xử lý riêng. Crossing single-word spans trái token invariant làm group fail closed, với witness trong audit. Whole-phrase authority chỉ áp cho span đã duyệt.
4. Suppress phrase chồng eligible component cùng phenomenon với reason `ELIGIBLE_COMPONENT_PRIORITY` và suppressor IDs. Xét các phrase còn lại theo `(-(end_char-start_char), start_char, end_char, position_id)`. Giữ greedy khi disjoint, ghi `ELIGIBLE_LONGEST_PHRASE_PRIORITY` và winner IDs khi conflict. Dùng half-open intersection, nên hai span chạm biên được giữ riêng.
5. Freeze `operational_final_eligible_pool = Stage_J_eligible_occurrences ∩ arbitration_KEEP` rồi gọi frozen builder. Lưu pre/post pool, digests, E trước/sau, original Stage J decisions, suppressions, provenance và source attrition. E=0 được audit trước selection.
6. Giữ full SHA-256 của `source_id|phenomenon|part1-v1`, modulo E và đúng một physical parent với mọi distinct approved variants của parent đó. Pool được freeze trước hash, không có pruning sau selection hoặc cross-position Cartesian.

Synthetic witness `SYN_POLICY_0` trên `khóc lóc` chọn phrase `[0,8)` với E=2 và component `[0,4)` với E=1 sau arbitration. Thay đổi E hoặc selected span được báo cáo như operational-pool drift khi so sánh experiment versions. Official Stage J connectivity và official dataset freeze cần evidence và authority riêng. Default v4, v7 và các phenomena khác tiếp tục dùng protocol baseline.

## Frozen Part 1 Position Selection — Stable Hash (`part1-v1`)

Position selection chỉ được áp dụng tại **Part 1 builder**, sau Eligibility Detection và Human Validation. Eligibility Detector vẫn phải giữ toàn bộ candidate/eligible positions; detector **không được** áp dụng hash selection hoặc cắt xuống một position.

Với mỗi `(source_id, phenomenon)`:

1. Lấy toàn bộ Human-Approved eligible **physical positions** duy nhất ở cấp phenomenon, độc lập với subtype.
2. Sort ổn định theo tuple:

```text
(start_char, end_char, position_id)
```

Trong đó `start_char` và `end_char` được so sánh theo giá trị số; `position_id` là tie-breaker ổn định.
3. Freeze:

```text
selection_version = part1-v1
```

4. Tạo exact UTF-8 key:

```text
source_id|phenomenon|part1-v1
```

Không thêm whitespace, seed, model name, label, subtype, prediction hoặc runtime-dependent value vào key.
5. Tính:

```text
digest = SHA-256(UTF-8(key))
H = integer value of the full SHA-256 digest
```

Tương đương implementation:

```text
H = int(sha256(key.encode("utf-8")).hexdigest(), 16)
```

6. Với `E = len(sorted_positions)`:

```text
selected_index = H % E
selected_position = sorted_positions[selected_index]
```

Index là **zero-based**.
7. Sau khi position đã được chọn, giữ tất cả approved valid variants gắn với đúng physical position đó; loại variants thuộc các position còn lại khỏi official Part 1 instance.

Đây là **stable hash selection**, không phải random sampling mỗi lần chạy. Vì vậy Part 1 position selection **không dùng `random.seed(...)` hay `selection_seed`**. Khi `source_id`, `phenomenon`, `selection_version = part1-v1` và eligible-position set không đổi, rerun phải chọn cùng position. Thêm/bớt source khác trong dataset không được làm thay đổi selection của source hiện tại.

Không dùng `first position` làm policy vì sẽ tạo systematic positional bias về đầu câu. Không dùng classifier prediction, confidence, error rate hoặc bất kỳ model output nào để chọn position.

Lưu ý: `E = 1, 2, 3, ...` chỉ là số lượng eligible physical positions sau sorting; không có ánh xạ cố định kiểu `E=2 → p2`. Position được chọn phụ thuộc stable hash riêng của từng `(source_id, phenomenon)`.

## Minh họa: hai eligible occurrences của cùng một target

```text
Canonical:
Tôi không thích nó và tôi không muốn gặp nó

Teencode eligible positions:
p1 = "không" (lần xuất hiện thứ nhất)
p2 = "không" (lần xuất hiện thứ hai)

Giả sử deterministic selection chọn p1. Official Part 1 variants:
Tôi khum thích nó và tôi không muốn gặp nó
Tôi hong thích nó và tôi không muốn gặp nó
Tôi hok thích nó và tôi không muốn gặp nó
Tôi hem thích nó và tôi không muốn gặp nó
```

Chỉ bốn valid alternatives tại `p1` được giữ (theo frozen approved mapping trong ví dụ); không tiếp tục sinh variants ở `p2` cho cùng Part 1 source/phenomenon instance, và không biến đổi `p1` + `p2` đồng thời.

## Implementation invariants / acceptance checks

```text
For each (source_id, phenomenon), selected physical position count == 1.
```

Invariant trên áp dụng cho **mỗi instance đã đưa vào official Part 1** (`E >= 1` và có approved output). Nhiều rows/variants có cùng `selected_position_id` là hợp lệ; nhiều `selected_position_id` trong cùng `(source_id, phenomenon)` là không hợp lệ.

Kiểm tra thêm:

- Mọi emitted variant của một instance cùng tham chiếu selected position đã freeze, Final Canonical và ground-truth label không đổi.
- Chỉ selected physical span được thay đổi; mọi span khác giữ nguyên. Không xuất hiện mixed/unintended phenomenon.
- Mỗi variant đúng frozen Operational Rules, meaning và label được Human Validation xác nhận.
- Freeze selected source IDs, position/offsets, `selection_version = part1-v1`, exact stable-hash selection key/rule, mapping/config version, generator/rule IDs, approved variants và generation metadata **trước khi chạy model**; dùng **cùng một benchmark** cho PhoBERT, ViSoBERT và XLM-R.

## Suggested output schema

```text
variant_id
source_id
phenomenon
canonical_text
selected_position_id
start_char
end_char
variant_text
rule_id
mapping_or_config_version
label
validation_status
selection_rule
selection_version
selection_key
selection_hash_sha256
selected_index
```

---

# 17. Stage K — Source-Balanced Weighting

Các source có thể có số valid variants khác nhau **tại một selected position**, nên không dùng unweighted variant F1 làm metric chính và không cho source có nhiều alternatives chi phối kết quả.

Trong một phenomenon's frozen Part 1 subset, nếu source `i` có `n_i >= 1` **valid generated variants** tại position đã chọn, gán cho từng variant `j`:

```text
weight_ij = 1 / n_i

sum_j(weight_ij) = 1   (for every included source i)
```

Trọng số được dùng khi tổng hợp weighted confusion counts trước khi tính Per-class F1 và **Source-Balanced Macro-F1 (SB-Macro-F1)**. Một source có 1 variant hay 10 variants đều có tổng đóng góp bằng 1. Canonical subset chỉ có một original Canonical Reference trên mỗi source trong cùng population.

Metric chính:

> Perturbed Source-Balanced Macro-F1 (SB-Macro-F1).

Unweighted variant F1 có thể báo cáo như diagnostic metric, nhưng **không thay thế** metric chính. Không lấy số variant rows làm số source độc lập.

---

# 18. Stage L — C3 Part 1 Robustness

Với **từng phenomenon và từng frozen C1 classifier**, đánh giá Canonical và Perturbed trên **chính cùng source population** được giữ lại trong frozen Part 1 benchmark:

```text
Same selected source population
├── One Final Canonical Reference per source
│   → frozen C1 classifier
│   → Canonical Macro-F1
└── All approved variants at ONE selected position per source
    → SAME frozen C1 classifier
    → Perturbed Source-Balanced Macro-F1
```

```text
Robustness Drop
= Canonical Macro-F1 - Perturbed Source-Balanced Macro-F1
```

Báo cáo thêm Per-class F1 và Prediction Flip Rate theo C3 methodology. Ba model PhoBERT, ViSoBERT và XLM-R phải nhận **cùng** frozen benchmark (source IDs, selected positions, approved variants, mapping/config version và generation metadata), không tạo hoặc chọn lại variants theo từng model.

Không dùng:

```text
Official Test F1 - Perturbed subset F1
```

vì khác source population. Không điều chỉnh selected position hoặc variant set sau khi quan sát predictions/model performance.

---

# 19. Stage M — Part 2: Severity

## Goal

Đo ảnh hưởng của **perturbation intensity**.

Let:

```text
E = total eligible positions
k = number of perturbed positions
```

```text
severity_actual = k / E
```

Target levels:

- Low ≈ 25%;
- Medium ≈ 50%;
- High = 100%.

Luôn lưu actual ratio.

## Nested design

Preferred:

```text
Low positions
⊂ Medium positions
⊂ High positions
```

Avoid:
- exhaustive Cartesian combinations.

Part 2 có thể dùng subset riêng vì cần source có đủ eligible positions.

---

# 20. Stage N — C3 Severity Evaluation

Run:

```text
Canonical
→ Low
→ Medium
→ High
```

trên:

- PhoBERT;
- ViSoBERT;
- XLM-R.

Outputs:

- Macro-F1;
- Per-class F1;
- Robustness Drop;
- Prediction Flip Rate;
- severity curves.

---

# 21. Stage O — Preliminary Normalizer Capability Check

Đây là sanity check trước C4, không phải kết luận chính thức.

```text
Canonical sentence
→ create exactly one phenomenon
→ perturbed sentence
→ normalizer
→ compare with canonical
```

Result labels:

```text
Correct
Partial
Unchanged
Wrong
```

Nên làm 3–5 câu/phenomenon nếu kịp; tối thiểu 1–2 câu/phenomenon để demo.

Không dùng sample nhỏ này để kết luận normalizer tốt/kém chính thức.

---

# 22. Stage P — C4 Normalization Recovery

Dùng chính variants của C3.

```text
Perturbed Variant
→ Normalizer
→ Normalized Variant
→ SAME C1 Classifier
```

Metrics:

## Recovery Gain

```text
Recovery Gain
=
F1_normalized
-
F1_perturbed
```

## Recovery Rate

```text
Recovery Rate
=
(F1_normalized - F1_perturbed)
/
(F1_canonical - F1_perturbed)
```

Cần xử lý edge case khi denominator <= 0.

Report:
- theo phenomenon;
- theo model;
- theo severity nếu phù hợp.

---

# 23. Core Freeze — C1 đến C4

Đây là milestone quan trọng nhất.

Sau core freeze, nhóm phải trả lời được:

1. Baseline models tốt bao nhiêu?
2. Normalization trên Original Test giúp/hại gì?
3. Phenomenon nào gây drop?
4. Model nào robust hơn?
5. Severity ảnh hưởng thế nào?
6. Normalizer recover bao nhiêu?

Nếu thiếu thời gian, Controlled Benchmark + C1–C4 vẫn là core thesis.

---

# 24. Stage Q — C5 Augmentation

## Train data

```text
Original TRAIN
+
Perturbed TRAIN generated from TRAIN ONLY
```

Không dùng perturbed test cho training.

## Models

```text
M_base
vs
M_aug
```

## Evaluation

Both evaluate on:

- Original Test;
- Part 1 Benchmark;
- Severity Benchmark.

Analyze:

- robustness gain;
- original-performance cost;
- per-phenomenon gain;
- per-class gain.

---

# 25. Stage R — C6 Unseen Variant Generalization

Split mappings **before** augmented train generation.

Example:

```text
Seen:
không → ko
không → hong

Unseen:
không → khum
```

Then:

```text
M_aug trained on seen only
→ unseen perturbed benchmark
→ evaluate
```

Compare:
- seen performance;
- unseen performance.

---

# 26. Stage S — Error Analysis

Không chỉ report F1.

Các transition cần phân tích:

```text
Canonical đúng → Perturbed sai
Perturbed sai → Normalized đúng
Perturbed đúng → Normalized sai
M_base sai → M_aug đúng
Seen đúng → Unseen sai
```

Prediction flip examples:

```text
OFFENSIVE → CLEAN
HATE → CLEAN
HATE → OFFENSIVE
CLEAN → OFFENSIVE
```

Các câu hỏi phân tích:

- phenomenon nào gây lỗi nhiều nhất?
- class nào nhạy nhất?
- model nào có error pattern riêng?
- normalizer over-normalize ở đâu?
- augmentation có trade-off không?
- unseen variants giảm bao nhiêu so với seen?

---

# 27. Data Lineage

Mỗi kết quả nên truy ngược được về source gốc.

Desired lineage:

```text
Original source
→ Preprocessed source
→ Canonical Draft
→ Final Canonical Reference
→ Perturbed Variant
→ Normalized Variant (nếu có)
→ Prediction
→ Metric
```

Suggested files:

```text
01_raw_test.csv
02_preprocessed_test.csv
03_canonical_draft.csv
04_eligibility.csv
05_eligibility_counts.csv
06_sampled_sources.csv
07_canonical_final.csv
08_part1_variants.csv
09_severity_variants.csv
10_c3_predictions.csv
11_c4_normalized_variants.csv
12_c4_predictions.csv
13_augmented_train.csv
14_c5_predictions.csv
15_c6_unseen_variants.csv
16_c6_predictions.csv
17_final_metrics.csv
```

Giữ `source_id` xuyên suốt pipeline.

---

# 28. Repository Mapping

## configs/

Cấu hình:
- labels;
- models;
- perturbation mappings/parameters.

## data/raw/

Raw dataset, không chỉnh trực tiếp.

## data/interim/

Intermediate artifacts:
- preprocessing;
- canonical draft;
- eligibility;
- audit.

## data/processed/

Final benchmark/dataset artifacts:
- canonical;
- part1;
- severity;
- normalized;
- augmentation.

## notebooks/

Colab/Jupyter:
- experiment;
- training;
- inference;
- exploratory work.

## src/

Reusable code:
- data;
- models;
- normalization;
- canonical;
- eligibility;
- perturbations;
- evaluation;
- augmentation;
- analysis.

## scripts/

Entry points chạy pipeline.

## results/

Experiment outputs:
- c1–c6;
- tables;
- figures.

## docs/

Methodology, rules, weekly progress.

## tests/

Automated tests.

---

# 29. Timeline cập nhật — hoàn thành trước cuối tháng 11/2026

Mốc hiện tại: **21/09/2026**.

Mục tiêu: trước cuối tháng 11 phải có experiment đủ để báo cáo.

---

## Tuần 1 — 21/09 đến 27/09

### Trọng tâm

- freeze C1/C2;
- chốt technical preprocessing;
- tạo canonical draft;
- chốt Operational Rules v1 cho 7 phenomena;
- code eligibility prototype;
- preliminary normalizer capability check;
- gom code/notebook vào repository.

### Deliverables

```text
C1 results
C2 results
test_preprocessed.csv
canonical_draft.csv
7 operational rules
eligibility prototype
normalizer capability table
repository baseline
```

---

## Tuần 2 — 28/09 đến 04/10

### Trọng tâm

- hoàn thiện eligibility detector;
- chạy eligibility audit toàn test;
- tạo bảng 7 × 3;
- human-check detector;
- sửa rules nếu cần;
- chốt benchmark quota;
- stratified sampling.

### Deliverables

```text
eligibility.csv
eligibility_counts.csv
sampled_sources.csv
benchmark quota
```

### Milestone

**04/10: Eligibility audit hoàn thành và benchmark size được chốt.**

---

## Tuần 3 — 05/10 đến 11/10

### Trọng tâm

- human canonicalization;
- human validation;
- freeze Canonical Reference;
- implement 7 perturbation generators;
- sinh Part 1 variants;
- validate variants.

### Deliverables

```text
canonical_final.csv
part1_variants_v1.csv
7 perturbation generators
```

### Milestone

**11/10: Canonical Reference freeze, Part 1 benchmark sinh được.**

---

## Tuần 4 — 12/10 đến 18/10

### Trọng tâm

- hoàn thiện Part 1;
- chạy C3 Part 1 trên 3 models;
- implement Source-Balanced Macro-F1;
- Robustness Drop;
- Per-class F1;
- Prediction Flip Rate.

### Deliverables

```text
C3 Part 1 results
model × phenomenon table
initial robustness findings
```

### Milestone

**18/10: C3 Part 1 hoàn thành.**

---

## Tuần 5 — 19/10 đến 25/10

### Trọng tâm

- xây Severity Benchmark;
- tính E, k, severity_actual;
- sinh Low / Medium / High nested variants;
- chạy 3 models;
- vẽ severity curves.

### Deliverables

```text
severity_variants.csv
C3 Severity results
severity curves
```

### Milestone

**25/10: Severity hoàn thành.**

---

## Tuần 6 — 26/10 đến 01/11

### Trọng tâm

- chạy C4;
- normalize variants C3;
- same baseline classifiers;
- Recovery Gain / Recovery Rate;
- compare C2 vs C4;
- preliminary error analysis;
- freeze C1–C4.

### Deliverables

```text
C4 results
Recovery tables
Recovery plots
C1–C4 core frozen
```

### Milestone

**01/11: Core C1–C4 hoàn thành.**

---

## Tuần 7 — 02/11 đến 08/11

### Trọng tâm

- thiết kế C5;
- chốt augmentation ratio;
- chốt phenomenon/class balance;
- sinh Perturbed Train từ TRAIN ONLY;
- leakage checks;
- fine-tune augmented models.

### Deliverables

```text
augmented_train.csv
M_aug PhoBERT
M_aug ViSoBERT
M_aug XLM-R
```

---

## Tuần 8 — 09/11 đến 15/11

### Trọng tâm

- C5 evaluation;
- M_base vs M_aug;
- Original Test;
- Part 1;
- Severity;
- thiết kế seen/unseen split;
- bắt đầu C6.

### Deliverables

```text
C5 results
augmentation gain tables
seen/unseen split
```

### Milestone

**15/11: C5 hoàn thành.**

---

## Tuần 9 — 16/11 đến 22/11

### Trọng tâm

- hoàn thành C6;
- seen vs unseen;
- deep error analysis;
- rerun lỗi/outlier;
- tổng hợp final experiment tables v1.

### Deliverables

```text
C6 results
unseen generalization results
failure-case taxonomy
final experiment tables v1
```

### Milestone

**22/11: C6 + Error Analysis hoàn thành.**

---

## Tuần 10 — 23/11 đến 30/11

### Trọng tâm

- freeze experiments;
- tổng hợp C1–C6;
- robustness matrix;
- severity curves;
- recovery plots;
- augmentation plots;
- seen/unseen plots;
- error-analysis examples;
- viết Chương 4;
- viết Chương 5;
- chuẩn bị slide;
- kiểm tra reproducibility.

### Deliverables

```text
FINAL experiment results
FINAL figures
FINAL tables
Chapter 4 draft
Chapter 5 draft
report slides
project freeze v1
```

### Milestone

**30/11: đủ experiment, bảng, biểu đồ và nội dung để báo cáo.**

---

# 30. Priority nếu tiến độ bị trễ

## P0 — Core bắt buộc

```text
C1
C2
Operational Rules
Eligibility
Canonical Reference
Part 1
Severity
C3
C4
Error Analysis
```

## P1 — Nên hoàn thành

```text
C5 Augmentation
```

## P2 — Có thể thu gọn nếu thiếu thời gian

```text
C6 Unseen Variant Generalization
```

Nếu cuối tháng 10 tiến độ chậm:

> Ưu tiên chất lượng Controlled Benchmark + C1–C4 trước khi mở rộng C5/C6.

---

# 31. Current Status

Hiện tại:

```text
✓ Research gap
✓ 7-phenomena taxonomy
✓ Overall methodology
✓ C1
✓ C2
✓ Repository structure baseline

CURRENT:
Technical Preprocessing
Canonical Draft
Operational Rules
Eligibility Detection

NEXT:
Eligibility Audit
→ Sampling
→ Final Canonical Reference
→ Part 1
→ C3
→ Severity
→ C4
```

---

# 32. Nguyên tắc không được quên

1. Original Test ≠ Canonical Reference.
2. Canonical Draft ≠ Final Canonical Reference.
3. Canonicalization ≠ Automatic Normalization.
4. C1/C2 dùng Original Test.
5. C3/C4 dùng controlled Canonical/Perturbed Benchmark.
6. C1–C4 dùng cùng frozen baseline classifier.
7. C5 mới train model mới.
8. Perturbed test không được leak vào train.
9. Một source không cần eligible cho cả 7 phenomena.
10. Part 1 đo **perturbation type**.
11. Part 2 đo **perturbation intensity**.
12. Severity luôn lưu actual `k/E`.
13. Canonical và Perturbed phải cùng source population khi tính Robustness Drop.
14. Variant counts khác nhau phải dùng source-balanced weighting.
15. AI chỉ hỗ trợ Canonical Draft; final canonical cần human validation.
16. Không tự động thay đổi methodology trong code.
17. Mọi benchmark artifact nên giữ `source_id`.
18. Raw data không được chỉnh sửa trực tiếp.
19. Reusable logic phải dần được đưa về `src/`.
20. Nếu methodology chưa rõ, flag/ask trước khi implement.

---

# 33. Một câu mô tả toàn bộ pipeline

> Nhóm fine-tune PhoBERT, ViSoBERT và XLM-R trên ViHSD, đánh giá baseline và normalization effect trên official test set; sau đó xây controlled benchmark bằng technical preprocessing, eligibility filtering, canonicalization và human validation; từ Canonical Reference sinh perturbations độc lập theo 7 non-standard phenomena và severity để đo robustness, đánh giá normalization recovery, thử perturbation-aware augmentation và unseen-variant generalization, cuối cùng thực hiện error analysis và tổng hợp kết quả.
