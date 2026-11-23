# C5-B · Frozen release QA

**C5B_FROZEN_RELEASE_QA_PASS · C5B_OFFICIAL_AUGMENTED_TRAIN_6012_ROWS_FROZEN**

Đã đối chiếu exact bytes của CSV, JSONL và schema với bản official. Bộ đọc UTF-8 kiểm tra từng field, thứ tự S0, nhãn, raw/canonical lineage, resource bindings và tọa độ edit từ witness đã pin. SHA-256 của text xuất khớp witness. Evidence hai lượt generation giống nhau từng byte được xác minh qua manifest nguồn.

| Kiểm tra | Kết quả |
|---|---:|
| CSV / JSONL records | 6.012 / 6.012 |
| Source IDs / cap | 3.010 / 2 |
| Exact matched per-source usage | PASS |
| Original TRAIN exact / technical-normalized overlap | 0 / 0 |
| Forbidden canonical TRAIN / held-out DEV, TEST, C3 overlap | 0 / 0 |
| Render duplicates / no-op / duplicate IDs | 0 / 0 / 0 |
| HOLD / pending backup / stale or excluded selection | 0 / 0 / 0 |
| Quota deficits | 0 |
| Input pins checked before and after publication | 430 |
| Schema and SHA256SUMS | PASS |

Đã chạy `python -B -X utf8 -m pytest -q -p no:cacheprovider tests/test_c5b_targeted_capacity.py tests/test_c5a_freeze_official_train.py tests/test_c5a_allocation_repair.py tests/test_c5a_official_train.py tests/test_c5_c3_aligned.py tests/test_c5_balanced_capacity.py tests/test_c5a_recheck_reviewed_sources.py tests/test_c5a_source_expansion.py tests/test_c5b_official_train.py tests/test_c5b_freeze_official_train_s0.py`.

```text
73 passed in 26.58s
```

Warnings **0**. Có thể tái kiểm tra release độc lập bằng `python -B -X utf8 scripts/c5b_freeze_official_train_s0_v1.py --verify-release`.
