# C5-B Targeted Augmented TRAIN S0 V1

Release `20261121_c5b_official_augmented_train_s0_v1_frozen`.

## Mục đích

Dùng để xây tập huấn luyện cho thí nghiệm tăng độ bền của mô hình phát hiện harmful language tiếng Việt. S0 gồm 6.012 câu biến đổi từ 3.010 canonical source IDs của frozen Original ViHSD TRAIN, cùng source và số lượt dùng như C5-A Balanced.

Frozen Original TRAIN có 24.048 dòng, SHA-256 `f6a2e991d5824d172ffd6084c14fa9c3e8ef2bc4978e72a07b1970588031a6a3`. S0 dùng `GLOBAL_MARGINAL_QUOTAS`. Ordered allocation digest `6684ad46c45758fe96532385e20ecca13418ac2143fa5d9d28b321670146d650`. 8 source dùng một lần, 3.002 source dùng hai lần, cap 2.

| Trục | Phân bổ |
|---|---|
| Hiện tượng | obfuscation=1503, keyboard_error=1143, teencode=962, spacing_manipulation=601, missing_diacritics=601, abbreviation=601, elongation=601 |
| Nhãn ID | 0=4972, 1=401, 2=639 |
| Severity k | 1=3607, 2=1804, 3=601 |

`perturbed_text` là đầu vào mô hình và `gold_label_id` là nhãn kế thừa. Mapping là 0=CLEAN, 1=OFFENSIVE, 2=HATE. Severity k đếm số vị trí vật lý khác nhau của một biến thể.

## So sánh và giới hạn

S0 có 4,919 recipe IDs chung với C5-A. Phân bố k thay đổi ở 316 source và 58/63 ô giao. Tổng quota label, k và số lượt theo source khớp C5-A. Phân bổ phenomenon căn cứ DEV Part 1 PRIMARY. Kết quả sensitivity có thứ tự khác và chênh lệch ranking chưa có kiểm định ý nghĩa thống kê.

Canonical review xác nhận nguồn tham chiếu theo hồ sơ hiện có. Gold label cấp variant mang `ASSUMED_LABEL_PRESERVATION` và semantic validation là `UNVERIFIED`. Dữ liệu có thể chứa nhiễu ngữ nghĩa. Tập chỉ dành cho training trong thí nghiệm, không dùng làm tập đo độc lập hay bằng chứng semantic certification.

## Tài nguyên và integrity

Generation revision `8d94d8cc962bc06039d344d42665b1c116d9cbbb`. Profile dùng TC/ABB v8, Obfuscation sealed v7, và các profile structural/C5 đã pin. Source, canonical review, resource và method pins nằm trong [release manifest](frozen_release_manifest.json).

- CSV SHA-256 `2ab5c62978debf4a852205fd06b3ed1e4eb976dfc6d9324e0a87a322792f67b5`.
- JSONL SHA-256 `d837ab1ac674e749b702a93f101b1c390534de769f14443ef13ddf0817c54255`.
- Schema SHA-256 `eec11ce2ab4442474473e355a9a70b6c007fee0bcbc5a6e0444c05ed4112d563`.

Kiểm tra bằng `python -B -X utf8 scripts/c5b_freeze_official_train_s0_v1.py --verify-release`. Chính sách bất biến theo release version. Mọi thay đổi tạo bản phát hành mới.
