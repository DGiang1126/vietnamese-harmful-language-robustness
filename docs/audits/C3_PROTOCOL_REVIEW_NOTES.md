# C3 Protocol Review Notes — 08/10/2026

**Project:** Vietnamese Harmful Language Robustness Evaluation  
**Reviewer / Decision authority:** Giang  
**Milestone:** G1 — Human Review Protocol Sign-off  
**Status:** DONE — G1 methodology/protocol sign-off (Giang confirmed D1–D9, 08/10/2026). Không đồng nghĩa Human Review Tool, resource readiness hoặc official Human Review đã hoàn tất.

## 1. Nguồn đối chiếu

- `docs/c3_sixphenom_human_review_protocol.md` trên branch `Giang`.
- `docs/canonicalization_guidelines.md`, Rule 04 và Rule 04a (amendment 08/10/2026).
- `docs/master_pipeline.md`, Technical Preprocessing và C3 Part 1.
- `docs/rules/{teencode,abbreviation,missing_diacritics,keyboard_error,elongation,spacing}.md`.
- Final Canonical Pilot 200: `data/interim/canonical_review/final/pilot200_canonical_final_v1.csv`.

## 2. Quyết định đã được Giang xác nhận

### G1-D1 — Decision semantics — CONFIRMED

- `eligible`: đúng frozen transformation/phenomenon, recognizable, giữ intended meaning, ground-truth label và contextual validity.
- `uncertain`: reviewer chưa đủ căn cứ để xác định có vi phạm constraint hay không; ghi reason và chuyển reconciliation/adjudication.
- `rejected`: xác định có vi phạm operational rule/constraint bắt buộc.
- `candidate` không phải Human Review decision; không auto-approve.

### G1-D2 — Readability / Naturalness — CONFIRMED

Không tạo numeric threshold, cutoff phổ biến hoặc một chuẩn naturalness mới. Cách viết bất thường không mặc định bị loại. Áp dụng rulebook và đánh giá recognizability, context, meaning, label từng occurrence.

### G1-D3 — Ambiguity — CONFIRMED

Nhiều lexical readings không tự động gây reject. Nếu context không giúp người đọc khôi phục intended meaning đáng tin cậy và reviewer xác định câu quá mơ hồ, `rejected`; nếu reviewer chưa xác định được mức độ ambiguity/vi phạm, `uncertain`. Ví dụ `cá → ca` phải đánh giá trên chính generated sentence, không chỉ xét token cô lập. Không biến quyết định này thành rule "mọi từ đa nghĩa đều reject".

### G1-D4 — KEY_IME uppercase / mixed case — CONFIRMED

Giữ frozen deterministic encoder hiện hành, không tự tạo alternatives. Lowercase, title-case và ALL-CAPS đều được đưa vào contextual Human Review nếu detector xuất candidate; không auto-reject chỉ vì capitalization. Unusual mixed-case phải kiểm tra canonical-input validity. Nếu output/meaning/label vi phạm rõ ràng thì reject; nếu không chắc thì uncertain. `docs/rules/keyboard_error.md` §57 có ví dụ policy minh họa; tests hiện hành xác nhận `Đẹp → DDepj`, `ĐẸP → DDEPj`. Không tự sửa code ở G1.

### G1-D5 — MERGE atypical whitespace — CONFIRMED for Pilot 200

Kiểm tra Final Canonical Pilot 200 trên GitHub: 0 rows có ≥2 ASCII spaces liên tiếp, tabs, newlines nội bộ, NBSP hoặc leading/trailing whitespace. Hai approved MERGE spans quan sát được (`chia tay`, `con chó`) có một ASCII space giữa các tokens; `1 tháng` không xuất hiện. Không cần sửa detector/config cho vấn đề này trong Pilot 200. Nếu future canonical reference có atypical spacing: flag `REFERENCE_SPACING_ISSUE`, giữ nguyên immutable reference và điều tra trước finalization; không sửa trong workbook review.

### G1-D6 — Human-approved whitespace correction (Rule 04a) — CONFIRMED

Giang xác nhận nhóm đã chủ động collapse khoảng trắng thừa trong hai rows Pilot 200: `test_004222` và `test_004635`. Rule 04a **đã được bổ sung** vào `docs/canonicalization_guidelines.md` trên branch `giang-c3-resource-readiness`: chỉ cho phép correction trong Human Review/Secondary Validation khi xác nhận formatting noise, bảo toàn lexical content, meaning và label, ghi evidence và reviewer; không blanket auto-collapse, không tự tách/ghép từ, không sửa Pilot 200 đã freeze. Phần provenance lịch sử được giới hạn như ghi ở §3 dưới đây.

### G1-D7 — Review Schema — CONFIRMED

Giang phê duyệt §3–4: **1 contextual generated variant occurrence = 1 review item**, có `review_id` riêng, một decision/reason riêng. Giữ **14 immutable reference fields** (`review_id`, `source_id`, `phenomenon`, `subtype`, `canonical_text`, `label`, `matched_surface`, `position_id`, `start_char`, `end_char`, `variant`, `generated_variant_sentence`, `rule_id`, `config_version`) và **4 reviewer-editable fields** (`reviewer_decision`, `reviewer_reason`, `reviewer`, `review_date`). Clean template để editable fields trống. Reference mismatch phải được ghi nhận và sửa qua pipeline/QA, không chỉnh immutable fields trong workbook.

### G1-D8 — Per-Phenomenon Checklists — CONFIRMED

Giang phê duyệt §§7–8 cho cả sáu phenomena theo frozen rulebooks:

- `teencode`: reviewed respelling/social coding, không nhầm Abbreviation;
- `abbreviation`: reviewed structural shortening, token hoặc approved multi-token span;
- `missing_diacritics`: full-token diacritic stripping, contextual ambiguity theo D3;
- `keyboard_error`: KEY_DUP +1 final grapheme, KEY_IME frozen Telex encoder, subtype decisions riêng (capitalization theo D4);
- `elongation`: approved target, +3 final-character copies, expressive emphasis chỉ khi core meaning/label giữ nguyên;
- `spacing_manipulation`: approved SPLIT one-space alternatives hoặc MERGE approved cohesive span, atypical reference spacing theo D5–D6.

Giữ nguyên constraints recognizability, intended meaning, label preservation, taxonomy exclusivity và một-operation-per-preview. **Không** thêm resource, threshold, operator hay tự động approve occurrence.

### G1-D9 — Independent Review / Reconciliation / Joint Adjudication — CONFIRMED

Giang phê duyệt §§9–13: Hai workbook từ cùng clean reference set, Giang và Tín review **độc lập toàn bộ items**, không xem decisions/reasons của nhau. Chỉ compare sau khi cả hai hoàn thành và đối chiếu `review_id`, immutable references, completeness. Cùng decision = consensus, giữ hai reasons. Khác decision = joint adjudication và ghi `final_decision`, `final_reason`, `adjudicators`, `adjudication_date` riêng, không ghi đè independent reviews. `uncertain` không tự động thành approval; chỉ `final_decision = eligible` mới vào Final Human-Validated Set. Stable Hash `part1-v1` chỉ thực hiện **sau** Human Validation. Không sử dụng model predictions, confidence, robustness metrics hoặc selection results trong review.

## 3. Completion checklist & historical provenance

- [x] Rule 04a được bổ sung vào `docs/canonicalization_guidelines.md` và nội dung ngoại lệ được Giang xác nhận.
- [x] G1-D7: Review Schema với 14 immutable / 4 reviewer-editable fields được Giang chốt.
- [x] G1-D8: Sáu per-phenomenon checklists được Giang chốt.
- [x] G1-D9: Independent Review, Reconciliation, Joint Adjudication và Finalization workflow được Giang chốt.
- [x] Hai historical spacing corrections có thể truy vết bằng `source_id` và raw/final text, đồng thời đã được nhóm xác nhận là chỉnh sửa chủ động.

**Provenance limitation (không được suy diễn):** Bằng chứng hiện có gồm `raw_text` và `final_canonical` trong frozen Pilot 200, cộng xác nhận hồi cứu của Giang rằng nhóm chủ động sửa khoảng trắng ở `test_004222` và `test_004635`. Chưa xác minh từ tài liệu hiện đọc được rằng mỗi sửa đổi có bản ghi historical per-item reviewer, review date và reason độc lập. Không giả định các trường đó tồn tại hoặc được duyệt trước khi Rule 04a được bổ sung. Nếu cần tăng cường reproducibility, kiểm tra các audit/report đang được giữ cục bộ rồi bổ sung provenance mà **không chỉnh sửa dữ liệu đã freeze**; đây là follow-up documentation, không phải tái khởi động canonicalization.

Không thay frozen `pilot200_canonical_final_v1.csv`, YAML, detectors, baseline predictions, M9E artifacts hoặc official benchmark trong G1.

## 4. Sign-off scope & next steps

**G1 DONE (methodology/protocol sign-off).** Evidence: Giang xác nhận G1-D1–D9 trong phiên làm việc 08/10/2026; Rule 04a nằm trong Canonicalization Guidelines đã được kiểm tra; tài liệu này tổng hợp quyết định và giới hạn provenance. Lưu file và Git commit SHA để trace vào Milestone Checkpoint/PROJECT_STATE cuối ngày.

**Không bao gồm trong G1 DONE:** resource HIT/MISS và quyết định `READY_V1`, Human Review Tool QA, official independent review, reconciliation trên dữ liệu thật, final eligible set, hoặc benchmark C3. Những phần đó vẫn phụ thuộc kết quả của Tín và các milestone tiếp theo. Không cập nhật trạng thái chúng thành DONE chỉ vì đã sign-off protocol.

**Bước tiếp theo:** Commit/push đúng tài liệu notes mới lên branch `giang-c3-resource-readiness`, kiểm tra GitHub và sau đó làm G2 — Resource Readiness. Merge vào branch `Giang` khi đã review branch changes; không commit `data/interim/` hoặc script helper tạm.
