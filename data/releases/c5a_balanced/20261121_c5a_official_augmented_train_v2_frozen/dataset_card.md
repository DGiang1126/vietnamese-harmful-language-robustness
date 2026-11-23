# C5-A Balanced Augmented TRAIN V2

Release `20261121_c5a_official_augmented_train_v2_frozen`.

## Mục đích và dữ liệu

Dùng để huấn luyện và đối chiếu mô hình phát hiện harmful language tiếng Việt trong thí nghiệm cân bằng hiện tượng. Tập gồm **6.012 câu biến đổi** từ **3.010** nguồn Original ViHSD TRAIN qua canonicalization cấp nguồn và các quy tắc biến đổi deterministic. Các điều kiện và quota dùng `GLOBAL_MARGINAL_QUOTAS`, cap 2/source. `perturbed_text` là model input và `gold_label_id` là nhãn C1.

| Axis | Phân bố |
|---|---|
| Hiện tượng | missing_diacritics=859, elongation=859, keyboard_error=859, spacing_manipulation=858, abbreviation=859, obfuscation=859, teencode=859 |
| Nhãn ID | 0=4972, 2=639, 1=401 |
| k | 1=3607, 2=1804, 3=601 |

`k1`, `k2`, `k3` lần lượt sửa đúng một, hai hoặc ba vị trí vật lý trong canonical. Gold labels lần lượt là 0=CLEAN, 1=OFFENSIVE, 2=HATE.

## Review và giới hạn

Canonical source review theo evidence đã có, gồm 9 canonical bổ sung có ACCEPT của Giang và Tín. Metadata giữ nguyên provenance và trạng thái theo từng nguồn. Các variant không được review riêng. Nhãn được thừa kế từ Original TRAIN với `ASSUMED_LABEL_PRESERVATION`. Semantic verification là `UNVERIFIED`. Các biến thể tự động và nhãn kế thừa có thể có nhiễu ngữ nghĩa. Technical QA xác nhận lineage, transform, quota và collision rules.

## Leakage và tái lập

Chỉ nguồn TRAIN được biến đổi. Exact/technical-normalized collision guard chạy trên dữ liệu đọc lại với raw Original TRAIN, canonical pool và các tham chiếu held-out DEV/TEST/C3. Fingerprint và toàn bộ checksums nằm trong [freeze QA](freeze_qa_report.md) và [release manifest](frozen_release_manifest.json).

Allocation SHA-256 `7beeda83405a5b476598f1e33cff3c38cda9480c25df704ad0b92927e2deb4c0`. Generator revision `8d94d8cc962bc06039d344d42665b1c116d9cbbb`. Áp dụng TC/ABB v8, Obfuscation v7 và profile structural/extensions đã ghi trong manifest. Generation command lịch sử `python -B -X utf8 scripts/c5a_generate_official_train_v2.py`. Kiểm tra release với `python -B -X utf8 scripts/c5a_freeze_official_train_v1.py --verify-release`.

Tệp release chỉ đọc theo contract. Thay đổi dữ liệu, schema, thứ tự hoặc resource bindings phải tạo version mới.
