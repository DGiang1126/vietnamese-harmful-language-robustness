# C5 V3 · GPU QA checkpoint 2026-11-22

Nguồn evidence là `C5_V3_GPU_QA_CHECKPOINT_20261122.md` của Giang, SHA-256 `bdfa9fd89023c7352adcf7aab9cc19dd869e6d4119bf6f5bf775a6743880aaa8`.

| Phạm vi | Trạng thái và căn cứ |
|---|---|
| V3 CPU QA | DONE theo báo cáo trước đó, 57/57 |
| V3 Colab preflight và GPU smoke | DONE trong phạm vi Giang quan sát. Preflight PASS và 6/6 `SMOKE_ONLY_PASS` trên L4 FP16 do Giang chạy |
| Publication | Giang xác nhận có marker, inventory và receipts. Chưa có rehash độc lập từ Drive |
| Interrupted sequence C5-A | DONE trong phạm vi bounded smoke sau retry |
| Lỗi ViSoBERT ở resume lần đầu | **UNRESOLVED**. Tìm theo attempt ID và lỗi trong workspace/Downloads chỉ thấy checkpoint và yêu cầu. Archive `C5_V2_SMOKE_EVIDENCE.zip` có sáu receipt V2, không chứa attempt V3 này |
| V2 independent Pair QA | **PENDING**, Giang chủ động bỏ qua |
| GPU resume giữa một epoch full | **NOT TESTED** |
| Official Full Training | **OWNER GO PENDING**, checkpoint này không cấp quyền chạy |

## Chuỗi recovery trên Drive

Base path `MyDrive/KLTN_C5/reports/v3_sequences/C5_A/smoke/smoke-v3-c5a-interrupt-01/`.

| Attempt | Sequence | PhoBERT | ViSoBERT | XLM-R |
|---|---|---|---|---|
| `attempt-9b3d01f4632a44c68bbf2085ee6292af` | `IN_PROGRESS` | `SMOKE_ONLY_PASS` | `NOT_RUN` | `NOT_RUN` |
| `attempt-5f4dc47e07714466aa8f040d09085b2b` | `STOPPED_ON_ERROR` | `ALREADY_VERIFIED` | `FAILED` | `NOT_RUN` |
| `attempt-1a9cd2f5804f4f28b2c26b2ccc4b0cc2` | `SEQUENCE_SMOKE_ONLY_PASS` | `ALREADY_VERIFIED` | `SMOKE_ONLY_PASS` | `SMOKE_ONLY_PASS` |

Trong V3, `src/models/c5_colab_training_v3.py::execute` chạy worker bằng `subprocess.run` với stdout/stderr kế thừa. Nếu worker trả code khác 0, sequence lưu lỗi chung cùng exit code. `main` chuyển lỗi bắt được thành `SystemExit`. `src/models/c5_colab_v3_recovery.py::writer` và `restore_epoch` có thể dừng ở nhiều điều kiện kiểm tra khác nhau. Exit code 1 không đủ phân biệt những điều kiện đó với lỗi I/O, runtime hoặc lỗi khác. Thành công ở retry kế tiếp không xác định nguyên nhân của lượt đầu.
