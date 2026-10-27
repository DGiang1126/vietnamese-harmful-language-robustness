# Canonicalization Guidelines — v1

**Project:** Vietnamese Harmful Language Robustness Evaluation  
**File:** `docs/canonicalization_guidelines.md`  
**Version:** v1  
**Primary Reviewer:** Tín  
**Secondary Validator:** Giang

---

## 1. Mục tiêu

Tài liệu quy định cách xây dựng lại **Canonical Reference** từ dữ liệu ViHSD Test, nhằm đảm bảo các câu sau chuẩn hóa có căn cứ, nhất quán và bảo toàn nội dung gốc.

Canonicalization là quá trình chuyển những hình thức ngôn ngữ không chuẩn về dạng chuẩn khi có đủ căn cứ.

**Canonicalization không phải paraphrase, viết lại câu hoặc tự diễn giải những nội dung không rõ nghĩa.**

Quy trình thực hiện:

```text
Raw ViHSD Test
       ↓
Technical Preprocessing
       ↓
Normalization Mapping (ViLexNorm)
       ↓
Canonical Draft v2
       ↓
Human Review (Tín)
       ↓
Secondary Validation (Giang)
       ↓
Final Canonical Reference
```

Trước mắt, quy trình được thực hiện trên đúng **200 frozen pilot sources của M8B (seed = 42)**, chưa triển khai toàn bộ ViHSD Test.

## 2. Nguồn tham chiếu

### 2.1. Nguồn chính

Sử dụng ViLexNorm để trích xuất các cặp:

```text
non_standard_form → normalized_form
```

Mỗi mapping phải có thông tin nguồn để có thể truy vết.

Ưu tiên trích xuất các mapping liên quan đến những non-standard forms thực sự xuất hiện trong ViHSD.

Không tự nghĩ ra normalized form chỉ vì cách diễn giải đó có vẻ hợp lý.

### 2.2. Nguyên tắc sử dụng mapping

- Ưu tiên mapping có bằng chứng trực tiếp từ ViLexNorm.
- Ghi nhận đúng normalized form được cung cấp trong nguồn tham chiếu.
- Không tự thay một normalized form bằng một cách diễn đạt đồng nghĩa khác.
- Chỉ áp dụng mapping khi phù hợp với ngữ cảnh câu ViHSD.
- Nếu một raw form có nhiều normalized forms, cần ghi nhận các phương án và chuyển Human Review.
- Mapping ngoài ViLexNorm chỉ được bổ sung khi nhóm đã kiểm tra, chấp thuận và ghi rõ căn cứ.

**Lưu ý:** Một mapping xuất hiện trong ViLexNorm không mặc định là quy tắc thay thế đúng cho mọi ngữ cảnh trong ViHSD.

## 3. Canonicalization Rules

### Rule 01 — Preserve Original Meaning

Phải giữ nguyên ý nghĩa, đối tượng được nhắc đến, sắc thái và harmful-language cues của câu gốc.

Không được:

- Tự thêm hoặc xóa nội dung.
- Thay đổi ý nghĩa câu.
- Làm nhẹ hoặc tăng mức độ tục tĩu.
- Tự bổ sung thông tin không có trong Raw Text.
- Paraphrase câu sang một cách diễn đạt khác.
- Tự thay đổi nhãn CLEAN / OFFENSIVE / HATE của ViHSD.

### Rule 02 — Preserve Original Sentence Structure

Giữ nguyên cấu trúc và thứ tự các thành phần trong câu gốc.

Chỉ thay đổi đúng lexical span cần canonicalize.

Ví dụ:

```text
Raw:
mày khum biết gì à

Canonical:
mày không biết gì à
```

Không tự chuyển thành:

```text
Mày không biết gì à?
```

Vì đã tự viết hoa và bổ sung dấu câu ngoài phạm vi normalization.

### Rule 03 — Preserve Letter Case

Phải giữ nguyên kiểu chữ hoa/thường của văn bản gốc.

Quy định:

- Raw viết thường → Canonical giữ chữ thường.
- Không tự viết hoa chữ đầu câu.
- Không tự chuyển toàn bộ câu thành lowercase.
- Với span được chuẩn hóa, áp dụng cách viết hoa/thường tương ứng nếu xác định được.

Ví dụ:

```text
khum → không
Khum → Không
KHUM → KHÔNG
```

Không tự chỉnh kiểu chữ của những từ nằm ngoài span được chuẩn hóa.

### Rule 04 — Preserve Whitespace and Punctuation

Không tự ý:

- Thêm hoặc xóa khoảng trắng.
- Collapse nhiều khoảng trắng bên trong câu.
- Thêm dấu chấm, dấu phẩy hoặc dấu chấm hỏi.
- Thay đổi punctuation hoặc emoji.
- Tách/ghép các từ khi không có mapping tương ứng.

Ngoại lệ:

- Những thay đổi thuộc Technical Preprocessing đã được thống nhất.
- Mapping hợp lệ yêu cầu thay đổi khoảng trắng ngay trong span, chẳng hạn mở rộng một abbreviation thành cụm nhiều từ.

Ngoài span được chuẩn hóa, khoảng trắng và nội dung phải được bảo toàn.

### Rule 04a — Human-Approved Whitespace Correction (08/10/2026)

**Phạm vi ngoại lệ của Rule 04:** Trong quá trình Human Review/Secondary Validation, reviewer có thể thay chuỗi nhiều ASCII spaces liên tiếp giữa các lexical tokens bằng **một ASCII space** chỉ khi xác nhận đó là lỗi định dạng không mang ý nghĩa ngôn ngữ. Đây không phải thao tác Technical Preprocessing mặc định.

Điều kiện áp dụng:

1. Giữ nguyên lexical content, intended meaning, harmful cues và ground-truth label; không tự ý paraphrase hoặc sửa punctuation.
2. Không tự động collapse mọi whitespace; không tự tách/ghép tokens, không thay đổi approved cohesive spans, không sửa spacing có chủ đích hoặc trường hợp chưa rõ đó là non-standard linguistic phenomenon hay formatting noise.
3. Với trường hợp chưa chắc, giữ nguyên để Human Review/adjudication; không áp dụng correction ngầm.
4. Phải có audit trail: `source_id`, raw/preprocessed text, canonical text trước và sau correction, loại/vị trí whitespace, reviewer, lý do và final decision. Các chỉnh sửa sau này phải được phê duyệt trước khi freeze Canonical Reference.
5. Không ghi đè Raw ViHSD, Final Canonical Pilot 200 đã freeze hoặc các artifacts review lịch sử. Rule 04 hiện hành tiếp tục áp dụng cho mọi trường hợp ngoài ngoại lệ này.

**Hai trường hợp lịch sử Giang đã xác nhận chủ động sửa trong Final Canonical Pilot 200:**

| `source_id` | Whitespace correction đã xác nhận | Giới hạn xác nhận |
| --- | --- | --- |
| `test_004222` | Chuỗi 3 spaces giữa các lexical tokens được đưa về 1 space | Không suy diễn rằng những chỉnh sửa canonical khác trong câu đều thuộc Rule 04a |
| `test_004635` | Các chuỗi 2–3 spaces giữa lexical tokens được đưa về 1 space | Không suy diễn những thay đổi lexical khác thuộc Rule 04a |

Quyết định mới chỉ mở rộng **ngoại lệ Human-Approved** và không thay đổi quy tắc Canonical/Perturbed Benchmark, frozen operators hay cơ chế Human Review eligibility. Giữ audit trail để tái lập và minh bạch phương pháp.

### Rule 05 — Only Normalize Supported Forms

Một lexical span chỉ được chuẩn hóa khi đáp ứng đầy đủ:

1. Xác định được non-standard form.
2. Có mapping/căn cứ đáng tin cậy.
3. Normalized form phù hợp với ngữ cảnh câu.
4. Không làm thay đổi intended meaning và harmful cues.

Chỉ thay thế đúng token/span được xác định, không replace tùy tiện chuỗi con nằm bên trong một từ khác.

**Nếu không có mapping hoặc không đủ căn cứ để xác định nghĩa thì giữ nguyên span gốc.**

Không cố chuẩn hóa tất cả non-standard forms chỉ để tạo ra một câu hoàn toàn chuẩn.

### Rule 06 — Ambiguous Abbreviations

Đặc biệt chú ý các abbreviation/slang:

```text
dm, đm, cc, vl, vcl, vcc...
```

Ví dụ, nếu xác minh được ViLexNorm có mapping:

```text
đm → đụ má
```

Thì ghi nhận đúng cặp mapping cùng bằng chứng nguồn.

Không tự ý thay thành `địt mẹ`, `mẹ kiếp` hoặc một cách diễn đạt khác nếu không có căn cứ tương ứng.

Nếu một raw form có nhiều cách mở rộng hoặc ngữ cảnh không đủ để quyết định, giữ nguyên và đánh dấu cần review.

Ví dụ:

```text
Raw:
mày ngu vcc
```

Nếu chưa xác định chắc `vcc` có nghĩa gì:

- Giữ nguyên `vcc`.
- Ghi nhận vào `uncertain_spans`.
- Đánh dấu `AMBIGUOUS`.
- Không tự tạo normalized form.

**Không được cố chuẩn hóa một từ chỉ để sau này có target phục vụ perturbation generation.**

### Rule 07 — Preserve Other Content

- Giữ nguyên emoji và emoticon.
- Giữ nguyên tên riêng nếu không có bằng chứng rõ ràng về lỗi chính tả.
- Không tự thay URL, mention hoặc hashtag.
- Không tự diễn giải emoji thành văn bản.
- Không tự xóa các từ tục hoặc từ mang nghĩa công kích.
- Với source chỉ chứa emoji/ký hiệu, giữ nguyên dữ liệu và đánh dấu `NONLEXICAL_ONLY`.

---

## 4. Quy trình triển khai — Pilot 200

### Step 1 — Prepare Input

Tín lấy đúng 200 frozen source IDs từ dữ liệu M8B Pilot:

```text
data/interim/pilot/pilot_200_sources.csv
```

Đối chiếu với:

```text
data/raw/test.csv
data/interim/canonical_draft_with_source_id.csv
```

Yêu cầu:

- Không random lại 200 source.
- Không lấy 200 dòng đầu tiên của ViHSD Test.
- Không tự tạo lại source ID sau khi lọc dữ liệu.
- Không thay đổi Raw Text hoặc label gốc.
- Bắt đầu canonicalization từ Raw/Technical Preprocessing.
- Canonical Draft v1 chỉ được sử dụng để so sánh, không mặc định là ground truth.

### Step 2 — Build Normalization Mapping

Trích xuất các cặp non-standard → normalized từ ViLexNorm.

Ưu tiên những forms xuất hiện trong 200 pilot sources.

Output:

```text
data/interim/canonical_review/
normalization_mapping.csv
```

Required columns:

| Column | Description |
|---|---|
| `raw_form` | Non-standard form |
| `normalized_form` | Normalized form được đề xuất |
| `evidence_source` | Nguồn mapping, ví dụ ViLexNorm |
| `evidence_reference` | Tham chiếu có thể truy vết đến dữ liệu nguồn |
| `mapping_status` | approved / needs_review / rejected |
| `review_note` | Ghi chú về mapping hoặc điều kiện ngữ cảnh |

Quy định mapping status:

- `approved`: Mapping đã được kiểm tra và chấp thuận trong phạm vi sử dụng.
- `needs_review`: Có nhiều cách diễn giải hoặc chưa đủ căn cứ.
- `rejected`: Mapping không phù hợp, không được sử dụng.

Mapping được approved vẫn phải được kiểm tra sự phù hợp khi áp dụng vào từng ngữ cảnh cụ thể.

### Step 3 — Generate Canonical Draft v2

Áp dụng những mapping đã được chấp thuận lên đúng 200 pilot sources theo các Canonicalization Rules.

Yêu cầu:

- Chỉ thay đổi những lexical spans có căn cứ.
- Không tự ý chỉnh sửa các thành phần khác của câu.
- Giữ nguyên những forms không có mapping hoặc chưa chắc nghĩa.
- Lưu lại những thay đổi đã áp dụng để phục vụ Human Review.

Output:

```text
data/interim/canonical_review/
Task5_canonical_pilot200_v2.csv
```

### Step 4 — Human Review (Tín)

Sau khi tạo Canonical Draft v2, Tín phải trực tiếp đọc và đối chiếu lại toàn bộ 200 câu.

Nội dung kiểm tra:

1. Canonical có bảo toàn ý nghĩa Raw Text không?
2. Mapping được áp dụng có phù hợp với ngữ cảnh không?
3. Có tự thay đổi cấu trúc câu, chữ hoa/thường hoặc punctuation không?
4. Có thêm/xóa khoảng trắng không cần thiết không?
5. Có từ viết tắt hoặc lexical span nào chưa xác định được nghĩa không?
6. Có làm thay đổi harmful-language cues hoặc sắc thái câu không?

Nếu phát hiện lỗi, thực hiện chỉnh sửa và ghi rõ lý do.

#### Human Review Status

| Status | Description |
|---|---|
| `CLEAR` | Đã kiểm tra Canonical Draft v2, không phát hiện vấn đề |
| `CORRECTED` | Phát hiện lỗi và đã sửa lại có căn cứ |
| `AMBIGUOUS` | Chưa xác định chắc nghĩa của một hoặc nhiều span quan trọng |
| `NONLEXICAL_ONLY` | Source chỉ chứa emoji/ký hiệu hoặc không có lexical content hữu ích |

Với trường hợp `AMBIGUOUS`:

- Giữ nguyên span chưa xác định.
- Ghi vào `uncertain_spans`.
- Giải thích trong `tin_review_note`.
- Không ép chuẩn hóa thành một phương án duy nhất.

Một từ không có trong mapping nhưng có nghĩa rõ ràng có thể được giữ nguyên và ghi chú nếu cần; không bắt buộc đánh dấu toàn bộ câu là AMBIGUOUS.

### Step 5 — Secondary Validation (Giang)

Sau khi Tín hoàn thành Human Review và bàn giao Canonical Draft v2, Giang thực hiện kiểm tra vòng hai.

Tập trung vào:

- Các source `CORRECTED`.
- Các source `AMBIGUOUS`.
- Những câu có thay đổi lexical content quan trọng.
- Kiểm tra bổ sung các câu `CLEAR`.

Các trường hợp chưa thống nhất phải được đối chiếu lại với Raw Text, mapping evidence và Canonicalization Rules.

Chỉ những Canonical Reference đã được xác nhận mới được coi là Final Canonical.

---

## 5. Required Output

### 5.1. Normalization Mapping

```text
data/interim/canonical_review/
normalization_mapping.csv
```

Lưu các cặp non-standard → normalized và căn cứ tương ứng.

### 5.2. Canonical Pilot v2

```text
data/interim/canonical_review/
Task5_canonical_pilot200_v2.csv
```

Required columns:

```csv
source_id,raw_text,preprocessing_text,label,canonical_draft_v1,canonical_proposed_v2,normalization_evidence,changed_spans,uncertain_spans,tin_review_status,tin_review_note,giang_validation_status,giang_validation_note,final_canonical
```

Trong đó:

- `canonical_draft_v1`: Bản canonical trước đây, dùng để so sánh.
- `canonical_proposed_v2`: Bản đã được Tín chuẩn hóa và review.
- `normalization_evidence`: Mapping hoặc căn cứ đã sử dụng.
- `changed_spans`: Những span đã được chuẩn hóa.
- `uncertain_spans`: Những span chưa xác định chắc nghĩa.
- `tin_review_status`: Kết quả Human Review vòng đầu.
- `tin_review_note`: Giải thích hoặc ghi chú của Tín.

Các cột `giang_validation_status`, `giang_validation_note` và `final_canonical` để trống khi Tín bàn giao vòng đầu.

### 5.3. QA Summary

```text
data/interim/canonical_review/
canonical_qa_summary.md
```

Nội dung tối thiểu:

- Tổng số source đã review.
- Số lượng CLEAR / CORRECTED / AMBIGUOUS / NONLEXICAL_ONLY.
- Những lỗi phổ biến được phát hiện trong Canonical Draft cũ.
- Danh sách normalization mappings chưa thống nhất.
- Danh sách source cần Giang kiểm tra.

---

## 6. Definition of Done

Canonical Pilot v2 hoàn thành vòng Primary Review khi đáp ứng:

- [ ] Đúng 200 frozen pilot source IDs.
- [ ] Không thay đổi Raw Text và label gốc.
- [ ] Có file Normalization Mapping kèm evidence.
- [ ] Chỉ áp dụng những mapping có căn cứ và phù hợp ngữ cảnh.
- [ ] Giữ nguyên cấu trúc câu, kiểu chữ hoa/thường và punctuation theo guideline.
- [ ] Không tự diễn giải những từ/câu chưa chắc nghĩa.
- [ ] Tín đã trực tiếp Human Review toàn bộ 200 source.
- [ ] Những trường hợp chưa xác định được ghi nhận rõ.
- [ ] Có đầy đủ review status và review note khi cần.
- [ ] Không ghi đè Canonical Draft v1.
- [ ] Xuất đầy đủ Canonical Pilot v2 và QA Summary.

**Canonical Draft v2 chỉ trở thành Final Canonical Reference sau khi hoàn tất Secondary Validation.**
