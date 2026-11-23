# C5-A · Release QA

**C5A_OFFICIAL_DATASET_QA_PASS · C5A_FROZEN_AUGMENTED_ROWS_6012_VERIFIED**

Cả bản gốc và bản release được đọc lại dưới schema pinned. CSV/JSONL khớp từng trường. 6.012 row IDs và recipe IDs duy nhất, giữ nguyên thứ tự V2. Raw text, nhãn, canonical và evidence đều khớp nguồn TRAIN. Đối chiếu rendered SHA, Unicode offsets, subtype và mapping/operator với native V2 witnesses.

| Kiểm tra | Kết quả |
|---|---:|
| CSV / JSONL | 6.012 / 6.012 |
| Sources / cap | 3.010 / 2 |
| Source-to-frozen byte equality cho CSV, JSONL, schema | PASS |
| CSV, JSONL, schema và manifest readback | PASS |
| Original TRAIN raw exact / technical-normalized | 0 / 0 |
| Canonical pool / augmented duplicate / no-op | 0 / 0 / 0 |
| Held-out DEV, TEST, C3 và canonical references | 0 |
| HOLD / backup / stale / V1 blockers | 0 / 0 / 0 / 0 |
| Input checksums trước và sau publication | PASS |
| Member inventory và SHA256SUMS | PASS |

| Axis | Observed |
|---|---|
| Hiện tượng | missing_diacritics=859, elongation=859, keyboard_error=859, spacing_manipulation=858, abbreviation=859, obfuscation=859, teencode=859 |
| Nhãn ID | 0=4972, 2=639, 1=401 |
| k | 1=3607, 2=1804, 3=601 |

Tests **67 PASS** từ `python -B -X utf8 -m pytest -q -p no:cacheprovider tests/test_c5a_freeze_official_train.py tests/test_c5a_official_train.py tests/test_c5a_allocation_repair.py tests/test_c5a_recheck_reviewed_sources.py tests/test_c5a_source_expansion.py tests/test_c5_c3_aligned.py tests/test_c5_balanced_capacity.py`. Generation V2 ghi 64 tests PASS và hai lượt native render cho bytes giống nhau. Freeze xác minh lại dữ liệu, witness và checksum của cả hai bản, giữ nguyên text và thứ tự.

Kết quả QA thuộc phạm vi kỹ thuật. `ASSUMED_LABEL_PRESERVATION` và `UNVERIFIED` tiếp tục áp dụng ở cấp biến thể.
