# C5 Joint Training Contract V1 · Owner acceptance

Giang xác nhận **GO — C5 Joint Training Contract V1** ngày **21/11/2026**.

1. Original TRAIN follows verified C1 source order. Augmentation follows original_train_row_index, then allocation_ordinal.
2. Keep selected C1 V2 model-specific hyperparameters and epochs. Plan 7,520 PhoBERT steps and 7,516 ViSoBERT/XLM-R steps per run, pending smoke verification.
3. Save checkpoints by epoch, verify Drive backups, retain best and latest, and resume within the same run.
4. Use Google Colab NVIDIA L4 and FP16, with one shared notebook and mirrored Drive structures for Giang and Tín.
5. Select best checkpoints using Original DEV Macro-F1. TEST is excluded from training tuning and checkpoint selection.
6. Pin the accepted YAML to exact SHA-256 62bcec05181f3569ad563320ef31cb2c36f853e31de6214e962c372a7d5a58e5.

Snapshot giữ nguyên bytes của YAML draft. Trạng thái accepted có thẩm quyền nằm trong acceptance manifest đi kèm.

Phạm vi GO gồm duyệt phương pháp và pin hợp đồng. Smoke, Combined TRAIN và training chạy qua các gate riêng.

Xác minh bằng `python -B -X utf8 scripts/c5_pin_joint_training_contract_v1.py --verify`.
