# Spacing Structural v2 candidate

## SPLIT candidate order

Một tiếng vẫn là một vị trí vật lý. Xét các ranh giới extended grapheme bên trong tiếng từ phải sang trái và đề xuất tối đa hai biến thể. Ví dụ, `không` đề xuất `khôn g` trước, rồi `khô ng`. Thứ tự giúp ưu tiên đề xuất cho Human Review. Giang và Tín quyết định tính hợp lệ của từng biến thể trong ngữ cảnh.

Mỗi phép chèn dùng đúng một U+0020 và giữ offset trên chuỗi gốc. Các biến thể còn xuất hiện với cùng nguồn, nhãn và offset giữ nguyên ID. Nếu một biến thể của pool cũ đã rời pool mới, cần đối chiếu lại quyết định review trước khi dùng pool mới.

## SPLIT Severity 1/2/4

- `build_severity_preview` phục vụ kiểm tra kỹ thuật. Kết quả thành công có trạng thái `candidate`.
- `build_reviewed_split_severity` nhận danh sách ID biến thể đã được Human Validation cho đúng occurrence. Hàm từ chối ID ngoài pool, bỏ các vị trí chưa có biến thể được duyệt và dùng biến thể được ưu tiên cao nhất trong số các biến thể đã duyệt tại mỗi vị trí.
- Với ít nhất bốn vị trí đã duyệt và không xung đột, helper giữ cùng biến thể tại các vị trí dùng chung ở Low, Medium và High. Kết quả lưu ID vị trí, ID biến thể, offset gốc, `k` và `k/E`. `E` đếm các vị trí trong pool đã duyệt. Nếu thiếu bốn vị trí, helper trả `insufficient_positions` và không sinh level.
- Helper trả trạng thái `pending_sentence_validation` cho bộ ba level. Mỗi câu sau khi kết hợp vẫn cần Human Validation về nghĩa, khả năng nhận diện, harmful cues và nhãn trước khi đánh giá. Các helper chưa nối vào pipeline benchmark chính thức.

## MERGE

Đường chạy local dùng VnCoreNLP 1.2 với annotator `wseg` và căn chỉnh output với nguyên văn nguồn. Phân loại ranh giới theo kết quả phân đoạn thực tế. Với trường hợp segmenter sửa ký tự hoặc bỏ token làm mất alignment, detector báo lỗi và giữ nguyên nguồn. Profile intra-word và profile cross-word stress chạy riêng. Cross-word stress vẫn chỉ dùng cho severity.

QA tổng hợp trên Windows dùng Temurin 17.0.21+9 và VnCoreNLP từ commit `62bbc58fe5d113c898eae112656be97dcf50b3a0`. JAR thực tế trả thêm một trường rỗng sau dependency head, được adapter đọc như một phần của định dạng `wseg`. Với `Hôm nay đẹp trai quá`, model trả `Hôm_nay đẹp_trai quá`. Bốn ranh giới gốc lần lượt là intra, cross, intra, cross tại offset `3, 7, 11, 16`. Bản NFD của cùng câu căn chỉnh chính xác nhưng model tách thành năm từ độc lập. Vì vậy, audit cần lưu đúng biểu diễn đầu vào và output segmentation khi phân loại ranh giới. [VnCoreNLP upstream](https://github.com/vncorenlp/VnCoreNLP/tree/62bbc58fe5d113c898eae112656be97dcf50b3a0)

## Part 1 track contract đề xuất

**HOLD_FOR_OWNER.** Phương án B dùng hai benchmark độc lập `SPLIT` và `MERGE_INTRA_WORD`, với candidate pool, manifest, population và metrics riêng. Một `source_id` có thể xuất hiện ở cả hai benchmark nếu được duyệt riêng cho từng track. Mỗi lần chạy frozen Part 1 builder chỉ nhận một track và chọn đúng một physical position cho mỗi `(source_id, spacing_manipulation)` trong track đó.

Cả hai lần chạy sẽ dùng nguyên Stable Hash `source_id|spacing_manipulation|part1-v1`. Mỗi track có `E` riêng dựa trên pool đã duyệt. Cần giữ tên track ở cấp artifact và report. Hai selected rows của cùng nguồn phải được lưu và báo cáo dưới hai benchmark độc lập. Cần owner chốt hợp đồng này trước khi nối Stage J và đóng băng benchmark.
