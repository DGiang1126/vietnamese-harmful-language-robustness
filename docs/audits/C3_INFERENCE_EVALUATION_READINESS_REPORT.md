# C3 Inference / Evaluation Readiness — cập nhật sau real smoke

Ngày: 15/10/2026. Phạm vi: SMOKE_QA_ONLY_NOT_OFFICIAL_C3.
Handoff: READY_FOR_GIANG_REVIEW_WITH_OPEN_ITEMS; toàn task chưa DONE.

## Gate status

| Gate | Trạng thái | Bằng chứng |
|---|---|---|
| LOGIC_QA | PASS | Tín: 74 passed in 2.91s; local assistant tests: 74 passed; baseline Builder 51 passed |
| SYNTHETIC_QA | PASS_REPORTED_BY_TIN | SYNTHETIC_LOGIC_QA_PASS: 21 predictions; golden 1,4/9,5/9 |
| PHOBERT_SMOKE | PASS | 7 REAL_MODEL predictions |
| VISOBERT_SMOKE | PASS | 7 REAL_MODEL predictions |
| XLMR_SMOKE | PASS | 7 REAL_MODEL predictions |
| THREE_MODEL_SMOKE | PROVISIONAL_SMOKE_PASS | exit_code=0; baseline approval chưa xác nhận |
| FROZEN_C1_AUTHORITY | NEEDS_CONFIRMATION | PENDING_GIANG_CONFIRMATION |
| Frozen component verification | PASS_REPORTED_BY_LOCAL_LOADER | 17 hashes có trong smoke; 14 đối chiếu độc lập với audit trước |
| Original freeze files | NOT_SUBMITTED_FOR_DIRECT_REVIEW | Chưa nhận manifest và SHA256SUMS gốc từ Colab |
| C1_C2_HANDOFF | PARTIAL | còn historical C2/normalizer/logs cần đối chiếu |
| Scope preservation local Git | NEEDS_LOCAL_DIFF_EVIDENCE | Chưa nhận git status/diff đầy đủ; không mặc định toàn repository sạch |
| Official C3 | NOT_RUN | Không trong phạm vi |

## Provenance

Checkpoint C1 của lần chạy Optuna ban đầu đã mất. Bộ checkpoint hiện còn được tạo từ lần huấn luyện trên dữ liệu gốc bằng best hyperparameters đã chọn qua Optuna để thực hiện C2. Tín dùng lại chính bộ checkpoint này để suy luận trên test gốc, tạo kết quả C1 ghép cặp với C2. Bước tạo C1 mới chỉ inference, không train thêm; không gọi đây là checkpoint Optuna lịch sử được khôi phục.

## Execution

Run: local_real_run1. Python 3.12.7; CPU; batch=8; max_length=128; seed=42.
Packages: {"numpy": "2.2.6", "pytest": "9.1.1", "tokenizers": "0.21.4", "torch": "2.11.0", "transformers": "4.53.3"}.
UTC: 2026-10-15T16:04:40.110731+00:00 → 2026-10-15T16:05:01.924968+00:00; exit_code=0.
Base SHA quan sát: a5bd7dbbcd080828171afc17f8f1ebe18e75b7e5; local HEAD báo từ máy Tín: 92644063c646fc878f2e9ac3b089405199694bed.
Không suy luận local HEAD là commit chứa code smoke chưa được xác minh bằng git diff.
Lệnh đầy đủ: command trong smoke_manifest.json. Input hashes, component hashes, model/tokenizer class, preprocessing và code hashes cũng nằm trong file đó.

Đã đối chiếu 21 predictions, không thiếu/trùng (model,sample_id), cùng 7 input texts/hashes/order ở 3 model. 3 canonical +4 perturbed; đủ 3 source groups. Text hashes và argmax(logits) hợp lệ. SHA256 của metrics.json/predictions.csv/smoke_manifest.json khớp output_sha256.json.

Cả 3 model thật dự đoán CLEAN trên fixture; F1=1/6, Drop=0. Đây là nhãn synthetic để kiểm tra máy, không Human Review thật, không đánh giá chất lượng mô hình hoặc kết luận C3.

## Methodology được giữ nguyên

Weighted confusion trước F1; 1/n mỗi variant và tổng weight/source=1; cùng source population canonical/perturbed, fixed labels 0/1/2 và zero-denominator F1=0 cho smoke. Drop âm không clamp. Flip rate vẫn PROPOSED_DIAGNOSTIC, không chính thức.
Dùng validator Generic Builder có sẵn, không viết lại Stable Hash/generator. Load local fine-tuned checkpoint sau kiểm hash, không fallback pretrained, không train, không normalization/segmentation thêm.

## Sửa hash pin đã xác minh

Hash Builder đúng: e682c6c10df770896423b88d3b58b68ff72251dc9b59d6b8b919ef9c295fbca6.
Git blob đúng: 10aa8f2d5ef7e99849719006bcfda1f10aa76f11.
Hash cũ 7af784... của bản đóng gói có thêm một newline cuối file. Tín chỉ sửa hash tham chiếu trong scripts/c3_smoke_readiness.py, giữ nguyên Builder. Sau sửa: 74 PASS và real smoke PASS. Không phải thay phương pháp Builder.

## Open items và bàn giao

- Giang: xác nhận model authority và historical C2. Task ghi C2 PhoBERT=0.6818/ViSoBERT=0.6663/XLM-R=0.6778, nhưng bộ cung cấp đang là 0.664966/0.631777/0.647810. Chưa rõ nguyên nhân run/normalizer, không ép khớp.
- Tín: bổ sung original freeze manifest/hash, môi trường/normalizer/logs lịch sử và git status/diff để hoàn thiện task A và scope evidence.
- Không tự đổi baseline_approval, không tự chạy Official C3. Không có commit/push/PR từ assistant; bộ report này chỉ là file để Tín áp dụng.

Nguồn C1: https://drive.google.com/drive/folders/16yhMahXUrj1VPRkpGgKw-fp_1EiMbrld
Nguồn C2: https://drive.google.com/drive/folders/1Yp9pDKQvq3X77_vZRqPt6s0RUa173Nxj
Bằng chứng thực gửi kèm: 04_C3_Readiness_Handoff/local_real_run1/*.json và predictions.csv; logs ở logic_qa/; C1–C2 audit gốc ở 02_C1_C2_Audit_PreSmoke/.
