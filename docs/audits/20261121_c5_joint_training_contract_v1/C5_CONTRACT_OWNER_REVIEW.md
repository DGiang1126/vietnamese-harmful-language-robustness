# C5 Joint Training Contract · Owner review

**`C5_JOINT_TRAINING_CONTRACT_DESIGN_QA_PASS`**  
**`C5_TRAINING_CONTRACT_OWNER_ACCEPTANCE_PENDING`**

Bản này dành cho Giang và Tín duyệt. Xác nhận L4/FP16 trong yêu cầu hiện tại là yêu cầu runtime, còn trạng thái phê duyệt contract V1 vẫn pending. [Draft hợp đồng](C5_JOINT_TRAINING_CONTRACT_V1_DRAFT.md) · [YAML draft](../../../configs/models/c5_joint_training_contract_v1_draft.yaml)

## Đã xác minh

- Hai augmented release frozen đều PASS. C1 Original TRAIN và Original DEV tái dựng đúng hashes của C1 V2. Nguồn TRAIN, mapping nhãn và preprocessing đã resolved.
- Ba per-model profile của C1 có evidence thực thi. C5 đề xuất tái sử dụng selected LR, epochs, batch/accumulation, optimizer và Original DEV checkpoint policy với fresh pretrained initialization và seed 42.
- Thiết kế đảm bảo paired budgets trong từng architecture. C5-B Targeted dùng source usage đúng như frozen C5-A. Hợp đồng chạy hai strategy riêng với cùng quy trình kỹ thuật.

## Quyết định còn mở

| Quyết định | Đề xuất V1 | Trạng thái |
|---|---|---|
| Chốt contract | Duyệt exact SHA của YAML và phạm vi sáu runs | Owner pending |
| Thứ tự chuẩn bị augmentation | Original source order, sau đó source index và allocation order trong mỗi source để align training slots | Owner pending |
| Giữ epoch C1 trên TRAIN lớn hơn | 7.520 updates/run PhoBERT, 7.516 ViSoBERT/XLM-R, xác nhận Trainer remainder khi smoke | Owner pending |
| Khôi phục checkpoint | Lưu theo epoch, marker cuối, giữ best và latest hợp lệ, resume cùng run ID | Owner pending |
| C5 runtime và notebook/code | Thử stack C1 đã ghi trên L4/FP16, pin environment và notebook/code sau smoke. Nếu phải đổi, duyệt một stack chung cho cả hai | Preflight riêng |
| Combined TRAIN | Verify accepted contract trước khi chuẩn bị 30.060 rows mỗi strategy | GO riêng |
| Chạy full | Sau prepared-input QA, L4 smoke/resume PASS và pin match cả hai account | GO riêng |

Khi phản hồi, ghi chính xác hash của tài liệu được duyệt và mọi sai lệch được chấp thuận. Stage này hoàn tất ở review readiness. Chưa có notebook huấn luyện C5 hoặc smoke GPU. [Colab và Drive contract](C5_SHARED_COLAB_L4_DRIVE_CONTRACT.md)
