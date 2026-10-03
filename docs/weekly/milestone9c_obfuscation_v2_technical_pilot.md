# M9C — Obfuscation v2 technical pilot trên 200 nguồn M8B

**Trạng thái:** kiểm tra kỹ thuật trên Canonical Draft chưa được Human Review; tất cả record là `candidate`, không phải official eligible positions.

## Input lineage và cách chạy

- Đọc nguyên `data/interim/pilot/pilot_200_sources.csv` (SHA-256 `e4cc3a6f848322f43cb4b0d9c682c7501caeabe8c14c935827acd668d7bd3378`), với `source_id`, `canonical_text`, `label`. CSV khớp `pilot_manifest.json` của M8B: đúng 200 ID duy nhất, đúng thứ tự mẫu source-row seed 42; M9C không lấy mẫu lại.
- Ba source có `canonical_text` trống vẫn nằm trong denominator và trong `obfuscation_v2_source_matches.csv`: `test_001583`, `test_003044`, `test_005400`. Source text và label đầu vào không bị sửa.
- Detector được gọi rõ `detect_obfuscation_candidates(frame, text_col="canonical_text", mode="v2")`. Lexicon là `configs/perturbations/obfuscation_targets_v2.yaml` (SHA-256 `ebb1fe28b5604638715193691b0210cefba8cfff42d9462a5efbfa42561e9b0e`); LEET vẫn dùng `obfuscation_substitution.yaml` v1 (SHA-256 `8383c48a59965b6aaabc531d99f96c2e566a7952feafc62dbbd83b14e704f836`). Runner M8B `scripts/05_run_eligibility.py` không có tham số v2 và vẫn gọi v1 mặc định, nên M9C dùng runner riêng.
- Lệnh tạo artifact lần đầu: `python scripts/run_obfuscation_v2_pilot.py`. Để kiểm tra lại, dùng `python scripts/run_obfuscation_v2_pilot.py --output-dir <thư-mục-mới>`; runner từ chối ghi đè file đã có.

## Kết quả v2

| Chỉ số | Giá trị |
| --- | ---: |
| Nguồn trong mẫu | 200 |
| Nguồn có ít nhất một target | 26 (13,0%) |
| Lexicon được duyệt | 18 target |
| Target quan sát trong mẫu | 12 |
| Vị trí token vật lý | 37 |
| Candidate records | 107 |
| Generated variants | 293 |

Phân bố nhãn của **26 nguồn khớp**: CLEAN (`0`) 12, OFFENSIVE (`1`) 2, HATE (`2`) 12. Nhãn chỉ được sao chép để kiểm tra lineage và mô tả mẫu, không dùng để quyết định eligibility.

| Subtype | Nguồn | Vị trí | Records | Variants |
| --- | ---: | ---: | ---: | ---: |
| OBF_SEP | 26 | 37 | 37 | 111 |
| OBF_SUB_LEET | 24 | 33 | 33 | 58 |
| OBF_MASK | 26 | 37 | 37 | 124 |

Tất cả 37 vị trí cho SEP và MASK có ít nhất một technical variant. Bốn vị trí `ngu` không có LEET variant theo mapping ký tự v1, nên SUB_LEET có 33 records. Ba subtype chia sẻ cùng physical `position_id` tại một token; 107 records không có nghĩa là 107 vị trí độc lập.

| Target | Nguồn | Vị trí |
| --- | ---: | ---: |
| bọn | 4 | 5 |
| chó | 3 | 3 |
| chết | 6 | 7 |
| chửi | 6 | 7 |
| cướp | 0 | 0 |
| cặc | 0 | 0 |
| cứt | 1 | 1 |
| giết | 1 | 1 |
| láo | 0 | 0 |
| lồn | 2 | 2 |
| ngu | 3 | 4 |
| sủa | 1 | 3 |
| đái | 0 | 0 |
| đéo | 2 | 2 |
| đĩ | 1 | 1 |
| địt | 0 | 0 |
| đụ | 0 | 0 |
| ỉa | 1 | 1 |

Các target có 0 vị trí chỉ vắng trong **mẫu 200 nguồn**, không bị loại khỏi lexicon. `obfuscation_v2_target_frequency.csv` lưu thêm số records, variants và source IDs cho từng target. `obfuscation_v2_source_matches.csv` có đủ **200 dòng**, giữ source order, text, label, blank-text membership; mỗi dòng lưu target và vị trí khớp dưới dạng JSON. `obfuscation_v2_candidates.csv` chứa đầy đủ 16 cột của common candidate schema. `obfuscation_v2_summary.json` lưu số liệu, hash, so sánh và kết quả kiểm tra.

## Đối chiếu coverage sơ bộ và M8B v1

Coverage sơ bộ ghi 26/200 nguồn, 37 vị trí, 18 target **trong lexicon được duyệt**. M9C cho cùng 26 nguồn và đúng cùng 37 bộ `(source_id, start_char, end_char, target)`: không có vị trí thừa hoặc thiếu. Cả hai dùng cùng CSV đóng băng, tách nguyên Unicode word-run rồi NFC/casefold; không có vị trí sơ bộ nào bị loại bởi guard special-token hoặc thiếu SEP/MASK technical variant. Trong 18 target được duyệt, chỉ 12 xuất hiện trong 200 nguồn, nên `18` không phải số target quan sát.

| Chỉ số Obfuscation | M8B v1 đã lưu | M9C v2 | Giảm |
| --- | ---: | ---: | ---: |
| Candidate sources | 196 | 26 | 170 (86,73%) |
| Physical positions | 2.318 | 37 | 2.281 (98,40%) |
| Records | 6.744 | 107 | 6.637 (98,41%) |
| Variants | 18.131 | 293 | 17.838 (98,38%) |

Số v1 đọc từ `data/interim/pilot/pilot_summary.csv` và kiểm tra với `pilot_candidates.csv` đã lưu; không chạy lại v1 hay ghi đè M8B. Mọi record v2 đều tìm thấy record tương ứng trong v1 với cùng surface, offset, label và variants; `config_version` là `v2` để ghi rõ chế độ hạn chế target. Mức giảm là hiệu ứng phạm vi lexicon 18 target đã review, không phải bằng chứng từ trung tính không thể bị obfuscate.

## Validation và giới hạn

- 200 ID duy nhất, thứ tự và hash CSV khớp M8B manifest; 3 nguồn trống được giữ. Hash của pilot, manifest, coverage sơ bộ, lexicon v2, LEET v1 và artifact M8B được kiểm tra trước/sau run và không đổi.
- Từng candidate được đối chiếu với source ID, label, NFC canonical text, whole-token span và offset `[start_char, end_char)`. Không có candidate ngoài approved targets hoặc trong URL/mention/hashtag/placeholder.
- Mọi `candidate_variants` là JSON list không rỗng/không trùng, khớp operator v1 theo subtype và tái dựng được câu tại đúng offset. Không có duplicate record key; mọi `eligibility_status` là `candidate`.
- Hai lần detector execution cho DataFrame giống hệt; hai lần runner độc lập cho cả bốn artifact giống byte-for-byte. Tổng per-subtype, per-target và per-source khớp rollup.
- Canonical Draft ở đây là bản AI-generated chưa được Human Review. Target-level approval không xác nhận occurrence cụ thể hoặc từng variant. Pilot này không cung cấp official eligibility, không sinh benchmark C3/C4, không chạy classifier/normalizer và không tính Macro-F1.
