# C5 V1 · Paired training fairness QA

## Evidence QA đã chạy trên CPU

| Kiểm tra | Kết quả |
|---|---|
| C5-A và C5-B independent release verification | PASS · 2 lệnh `--verify-release` |
| Foundation datasets và source-row mapping | PASS · 24.048/24.048 TRAIN, 2.672/2.672 DEV, 0 lệch text/label trong C1 model-input view |
| Schema tương thích | PASS · 31 tên cột/kiểu/thứ tự giống nhau, cùng `perturbed_text` và `gold_label_id` |
| S0 source alignment | PASS · 3.010 source, usage khớp theo ID, 6.012 slot có thể xếp cùng source |
| Notebook ↔ executed script | PASS · 22 writefile cells, 51.553 bytes, SHA trùng C1 authority |
| C1 evidence đã pin | PASS · 30 metadata files đối chiếu transfer inventory, cộng script, lock và notebook |
| Per-model C1 selected configuration | PASS · 3/3 khớp `BEST_TRIAL`, saved `TrainingArguments`, tokenizer metadata và final params |
| Checkpoint selection audit | PASS · so đủ epoch logs với `CHECKPOINT_SELECTION`, selected state và training complete cả 3 model |
| C5 planned settings | PASS · 6 run IDs, 3 profiles dùng chung, budget và các invariants nhất quán trong CSV/YAML |
| Google Colab L4 FP16 smoke, accepted runtime/notebook pin, prepared combined inputs | PENDING · gate riêng |

Historical C1 best Original DEV checkpoint là PhoBERT epoch **8** step **6.016** với Macro-F1 **0.7070231729055259**, ViSoBERT epoch **3** step **4.509** với **0.713903886273601**, XLM-R epoch **4** step **6.012** với **0.6748958977824072**. ViSoBERT hoàn tất đủ 4 epoch, epoch 4 đạt **0.7081420289282696** trước reload. DEV re-evaluation sau reload được audit tách khỏi candidate epoch logs. Các giá trị C1 dùng để đối chiếu quy tắc chọn checkpoint, còn C5 chọn checkpoint từ DEV của chính run.

## Pair invariants cho các gate kế tiếp

- Xác minh SHA của Original TRAIN/DEV, cả hai releases, prepared input từng nhánh, schema và row fingerprints. Kiểm tra 30.060 row IDs, mapping nhãn, giữ Original duplicates và hai empty TRAIN texts. Audit slot `source_id` theo ordering đã duyệt, kiểm tra args nhận đúng biến thể của chiến lược.
- Trước khi train, so cặp theo architecture và require cùng `contract_sha256`, `model_profile_sha256`, `notebook_sha256`, `code_sha256`, `environment_lock_sha256`, pretrained/model assets, slow tokenizer và fixture digest, đầu vào Original DEV, batch/accumulation, schedule, số epoch và seed. Dùng hash của accepted YAML exact bytes cho contract. Profile hash lấy từ object training chung và current model entries, serialize UTF-8 compact JSON sorted keys. Paths, run IDs, kit locations và augmentation payload riêng theo strategy nằm ngoài profile hash. Runtime requirements vẫn phải qua check độc lập.
- Smoke xác minh head initialization cùng fingerprint, data order, số optimizer/update steps dự kiến, finite FP16 và khả năng khôi phục ở cả hai runtime. Log skipped AMP updates, LR scheduler steps và real exposure. Nếu có khác biệt ảnh hưởng tính so sánh, giữ bằng chứng và chặn full-run hoặc pair acceptance tùy thời điểm.
- Sau training, kiểm tra `TRAINING_COMPLETE.json`, optimizer step budget, manifest, checkpoint hashes và Original DEV coverage. Chọn cùng quy tắc best epoch. Original TEST và C3 TEST giữ ngoài các quyết định training. Final evaluation chỉ mở sau gate riêng.

## Giới hạn diễn giải

C5-A và C5-B dùng chung **4.919** recipe và cùng **3.010** source IDs với usage khớp. Tổng quota label và k bằng nhau, nhưng phân bố k theo source khác ở **316** source và **58/63** joint cells khác. Matched usage và same-seed giảm một số khác biệt so sánh. Nội dung variant, per-source severity, joint mix và số token sau truncation vẫn có thể khác. Technical QA xác minh lineage, không chứng nhận mọi variant bảo toàn nghĩa và nhãn. Một seed cho mỗi architecture hạn chế kết luận biến thiên. So sánh với C1 cũng có thay đổi số update do TRAIN lớn hơn. [Draft contract](C5_JOINT_TRAINING_CONTRACT_V1_DRAFT.md)
