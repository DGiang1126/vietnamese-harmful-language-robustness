# C5-B · Training readiness handoff

**C5B_COMBINED_TRAIN_PREPARATION_PENDING**
**C5_JOINT_TRAINING_CONTRACT_PENDING_FINAL_ACCEPTANCE**
**C5_FINETUNING_PENDING**

| Frozen augmented file | Path |
|---|---|
| CSV | `D:/HK1_IUH_22646851_Final/KLTN/vietnamese-harmful-language-robustness/data/releases/c5b_targeted/20261121_c5b_official_augmented_train_s0_v1_frozen/c5b_targeted_augmented_train_s0_v1.csv` |
| JSONL | `D:/HK1_IUH_22646851_Final/KLTN/vietnamese-harmful-language-robustness/data/releases/c5b_targeted/20261121_c5b_official_augmented_train_s0_v1_frozen/c5b_targeted_augmented_train_s0_v1.jsonl` |

- CSV SHA-256 `2ab5c62978debf4a852205fd06b3ed1e4eb976dfc6d9324e0a87a322792f67b5`.
- JSONL SHA-256 `d837ab1ac674e749b702a93f101b1c390534de769f14443ef13ddf0817c54255`.
- Schema SHA-256 `eec11ce2ab4442474473e355a9a70b6c007fee0bcbc5a6e0444c05ed4112d563`.

Schema chính xác gồm 31 trường, kiểu dữ liệu và quy tắc UTF-8 tại [c5b_augmented_train_s0_v1_schema.json](c5b_augmented_train_s0_v1_schema.json). Dùng `perturbed_text` và `gold_label_id` cho augmented TRAIN. Giữ `source_id`, `original_train_row_index`, `split`, `recipe_id`, `augmented_row_id`, `source_identity_sha256`, `canonical_text_sha256` và `source_review_provenance` để audit lineage.

Với Original TRAIN dùng exact `free_text` và `label_id` theo C1. Frozen CSV SHA-256 `f6a2e991d5824d172ffd6084c14fa9c3e8ef2bc4978e72a07b1970588031a6a3`. 24.048 Original TRAIN + 6.012 augmented TRAIN = **30.060 dòng** sau bước ghép được duyệt.

C5-A và C5-B cần dùng cùng Original TRAIN, schema và label mapping, cùng số lượt dùng source, cùng cap và cùng training/evaluation contract. Hai chiến lược có quota phenomenon riêng và được huấn luyện riêng.

Nhãn augmented là `ASSUMED_LABEL_PRESERVATION`. Semantic cấp variant là `UNVERIFIED`. Bước tiếp theo thuộc quy trình chuẩn bị TRAIN và duyệt hợp đồng huấn luyện chung.
