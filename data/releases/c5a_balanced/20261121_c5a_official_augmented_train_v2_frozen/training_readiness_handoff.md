# C5-A · Training preparation handoff

**C5A_COMBINED_TRAIN_PREPARATION_PENDING**

Bước kế tiếp cần chuẩn bị và QA input theo cả frozen Original TRAIN và C5-A frozen augmented TRAIN. Dùng exact `free_text` cho Original TRAIN và exact `perturbed_text` cho augmented TRAIN. Nhãn Original TRAIN là `label_id`. Nhãn augmentation là `gold_label_id`. Giữ ID nguồn, recipe ID và split để audit.

| Thành phần | Số dòng dự kiến |
|---|---:|
| Original TRAIN | 24.048 |
| Augmented TRAIN V2 frozen | 6.012 |
| Combined TRAIN sau phê duyệt riêng | 30.060 |

Đối chiếu byte và label mapping trước ghép. Giữ cùng training/evaluation contract cho so sánh C5-A với C5-B. Held-out DEV/TEST/C3 tiếp tục chỉ làm tập tham chiếu phù hợp scope. Kiểm tra thiếu/trùng key và số lượng sau khi ghép.

Lượt freeze này bàn giao riêng 6.012 augmented rows. Việc ghép tập, fine-tuning, TEST evaluation và C5-B augmentation chờ bước riêng.
