# C5 V1 · Original TRAIN identity audit

**PASS ở cấp record và đầu vào C1 V2.** Cơ sở là run `C1_OPTUNA_V2_20261115_234902_a582dece`, dataset `uitnlp/vihsd` revision `88e81b36ca376867640dad9df295e0f7d499ab80`, TRAIN fingerprint `5823164bf31d19b4` và dataset manifest SHA-256 `f82fe2efcb3e2f12a91a4e924c3fa2d1309ce61f934eae35ea140e4c3008f8b3`.

| Evidence | SHA-256 |
|---|---|
| Workspace `data/raw/train.csv`, 1.623.108 bytes | `f6a2e991d5824d172ffd6084c14fa9c3e8ef2bc4978e72a07b1970588031a6a3` |
| C1 executed indexed TRAIN CSV, tái dựng trong bộ nhớ, 1.731.526 bytes | `3ca5c4cf4bbbb0f689e566e050a7e5e3d07862eb5cf0d491dcfa242490d4f253` |
| C1 compact ordered records `[source_row_index, exact_text, label_id]` | `dc28a5b619544f0d5f114e0093662ad0ce47e31a27ad00ee21416e5cb1b13b5b` |
| C1 raw JSONL, tái dựng có null | `3cc455bfae8bb0ed66e55a2336ca670c0d19aec8a724a0d401476307f8648b17` |

## Phương pháp và kết quả

1. Đọc pinned manifest tại `C:/Users/pc/Downloads/C1_V2_OFFICIAL_BASELINE_FOR_TIN/models/datasets/DATASET_MANIFEST.json`. C1 transfer bundle hiện có manifest, script và TEST files. CSV TRAIN/DEV lịch sử được tái dựng trong bộ nhớ rồi đối chiếu với SHA-256 do C1 thực thi ghi lại.
2. Map record thứ `i` trong CSV C5, đếm theo record CSV kể cả field nhiều dòng, sang `source_row_index=i` trong CSV C1 và `source_id=train_{i:06d}`. Hai index đầu và cuối lần lượt là `0` và `24047`. Kiểm tra header, row order, type nhãn, mọi record và các digest bằng `src.data.c5_train_candidates.verify_split(..., frozen=False)`.
3. Tái dựng đúng header `source_row_index,free_text,label_id`, serialize UTF-8/LF như C1. Đọc lại chính bytes đã khớp SHA bằng `pandas.read_csv(..., keep_default_na=False)` như `Pipeline.tokenize` của C1. So sánh tuples `(source_row_index, exact_text, label_id)` với cả 24.048 record C5 trong view đọc đã pin. Kết quả **0 lệch index, 0 lệch text, 0 lệch gold label**. CPU audit chạy pandas 2.2.2 và tái tạo đúng byte fingerprints do C1 pandas 2.2.3 ghi.
4. Đọc thêm CSV C5 với newline preservation. Có **26 record TRAIN** chứa CRLF trong field text khác cách biểu diễn xuống dòng của C1. Cả 26 khớp khi áp dụng đúng universal-newline read đã dùng để xác minh authority, với thứ tự và nhãn y nguyên. Chênh lệch file bytes còn gồm cột index C1 và cách đóng gói CSV. Không áp dụng quy tắc newline này cho frozen augmentation.
5. Hai null text upstream ở index `10950` (OFFENSIVE) và `20880` (CLEAN) trở thành chuỗi rỗng trong model input theo `fillna('').astype(str)`. Giữ cả hai record, giữ **1.356** dòng duplicate vượt lần xuất hiện đầu tiên khi xét cặp `(text, label)`, và giữ label hist **19.886 / 1.606 / 2.556** theo CLEAN / OFFENSIVE / HATE.

## Original DEV dùng cho checkpoint selection

`data/raw/dev.csv` SHA-256 `91e4ab66a712e52f89d3f6d6d8ae2c6a5ef088837ebd86e3659e4c5ee1e2157f` tái dựng đúng C1 indexed validation CSV SHA-256 `1b4b194af42db81b9792dff412100d42e552712d50e7533b4277cdf51379f0ef`. Ordered-record digest `d68f42027dc0ef6267286e0a45a78453ed3c77825a5f33f5fa3a8188ddfe5b55`. Mapping theo `source_row_index=0…2671`, **0** lệch text hoặc label sau C1 read, **3** record có CRLF khác ở dạng raw. Giữ source order, **21** duplicate rows và phân bố **2.190 / 212 / 270**. Tập này là Original DEV 2.672 dòng, tách khỏi clean/perturbed DEV dùng cho C5-B ranking.

Khi bước preparation được duyệt, dùng exact C1 text projection đã xác minh cho Original TRAIN/DEV. Với augmentation, chuyển nguyên `perturbed_text` từ frozen payload tới tokenizer. [Draft hợp đồng](C5_JOINT_TRAINING_CONTRACT_V1_DRAFT.md)
