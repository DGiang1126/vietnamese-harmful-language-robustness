# C5 V1 · Frozen augmented input audit

**PASS** cho hai độc lập release verifier, cả hai exit code 0.

```powershell
python -B -X utf8 scripts/c5a_freeze_official_train_v1.py --verify-release
python -B -X utf8 scripts/c5b_freeze_official_train_s0_v1.py --verify-release
```

| File | C5-A Balanced V2 SHA-256 | C5-B Targeted S0 V1 SHA-256 |
|---|---|---|
| CSV | `8b62143a0bfc460f4aea4f88616a3c1f772c86b1e9a79b9089b2d059aacac421` | `2ab5c62978debf4a852205fd06b3ed1e4eb976dfc6d9324e0a87a322792f67b5` |
| JSONL | `96312f52367a4b0f1c33c4877122d380e0c995ca994f8e48b101115628af3807` | `d837ab1ac674e749b702a93f101b1c390534de769f14443ef13ddf0817c54255` |
| Schema | `382571e93edc4d37b87797ca53a9d9f744ab99caee1e54ead005e5295c5cfca6` | `eec11ce2ab4442474473e355a9a70b6c007fee0bcbc5a6e0444c05ed4112d563` |
| Frozen manifest | `5d4320b7176aa0040ace6b6fe9946357631def20868021c53cf3e4d6eb30ee1c` | `e1b3fbc7a81bd53917102f3dd349ff85f4bfa746abce7d9d19eb246b8cd2d431` |
| `SHA256SUMS.txt` | `001f27b55873f2531f135c0821bd8aa04f966dee9ded3bdc62b11da4adcd3dbe` | `b8aa1f02554b05518b948fa4255633510d80754f7cd7ccf9aadf504044ad64d4` |

Các verifier tái kiểm tra CSV/JSONL typed parity, inventory, schema identity, frozen Original TRAIN lineage, nguồn canonical đã duyệt, quota và collision guard. Mỗi release có **6.012** augmented records từ cùng **3.010** source, cùng số lượt trên từng source. Giữ độc lập từng release và verify theo đúng hash trong YAML draft. [C5-A release](../../../data/releases/c5a_balanced/20261121_c5a_official_augmented_train_v2_frozen/frozen_release_manifest.json) · [C5-B release](../../../data/releases/c5b_targeted/20261121_c5b_official_augmented_train_s0_v1_frozen/frozen_release_manifest.json)

## Schema và mapping cho preparation sau này

Hai schema có cùng **31** tên cột, thứ tự và kiểu dữ liệu. Schema ID, namespace `augmented_row_id`, `generation_run_id` và giá trị `allocation_retention` mang nghĩa riêng theo release. C5-A dùng `RETAINED_V1` / `REPLACEMENT`, C5-B dùng `SHARED_C5A_RECIPE` / `C5B_ONLY_RECIPE`. Các khác biệt metadata này không cản trở mapping training.

| Vai trò | Original C1 projection | Frozen augmentation của cả hai chiến lược |
|---|---|---|
| Model input | `free_text` | `perturbed_text` |
| Inherited gold label | `label_id` | `gold_label_id` |
| Source identity | `source_row_index` và `train_{source_row_index:06d}` | `source_id`, `original_train_row_index`, `source_identity_sha256` |
| Recipe identity | Không áp dụng | `recipe_id`, `augmented_row_id`, `allocation_ordinal` |

Giữ `canonical_text` và `original_raw_text` của augmentation cho lineage. `gold_label_id` là integer với mapping 0=CLEAN, 1=OFFENSIVE, 2=HATE. Khi đọc CSV, dùng parser xử lý chính xác field có xuống dòng, giữ chuỗi rỗng và literal strings. Không suy nhãn từ `gold_label_name` hoặc xóa các dòng trùng theo text. Hai nhánh training có thể có cùng recipe ID theo thiết kế, nên kiểm tra uniqueness trong từng chiến lược theo record identity. Gold label variant là `ASSUMED_LABEL_PRESERVATION` và semantic validation là `UNVERIFIED`.
