"""Create and read back the Step 4 workbook requested for Tín."""
from datetime import datetime
from io import BytesIO
import math
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

QUEUE = (
    "review_id", "candidate_rank", "candidate_tier", "source_id", "gold_label_id", "gold_label_name",
    "raw_text", "existing_canonical_text", "proposed_canonical_text", "matched_abbreviation_targets", "matched_mapping_ids",
    "eligible_k1_positions", "distinct_valid_k1_variants_count", "remaining_source_cap", "expected_capacity_contribution",
    "preview_variant_1", "preview_variant_2", "canonical_review_status", "leakage_check", "duplicate_check", "guard_check",
    "eligibility_status", "qa_notes", "review_decision", "reviewed_canonical_text", "canonical_meaning_preserved",
    "canonical_gold_label_consistent", "variant_1_meaning_preserved", "variant_1_gold_label_preserved", "variant_2_meaning_preserved",
    "variant_2_gold_label_preserved", "reviewer_notes", "reviewer", "review_date",
)
PREVIEW = ("review_id", "source_id", "gold_label", "canonical_text", "variant_id", "variant_text", "phenomenon", "severity",
           "mapping_id", "original_edit_position", "variant_qa_status", "source_review_tier", "preview_order", "human_variant_decision", "human_review_notes")
EXCLUSIONS = ("source_id", "gold_label_name", "disposition", "reason", "historical_disposition", "evidence")
QUEUE_EDIT = QUEUE[QUEUE.index("review_decision"):]
PREVIEW_EDIT = PREVIEW[PREVIEW.index("human_variant_decision"):]
BOOL = "YES,NO,UNCERTAIN"
DECISIONS = "ACCEPT,REJECT,HOLD"
NAMES = ("README", "REVIEW_QUEUE", "VARIANT_PREVIEW", "CAPACITY_SIMULATION", "QA_EXCLUSIONS", "COLUMN_GUIDE")


def spec_sheet(book, name, fields, rows, *, widths, editable=(), freeze="A2", filter_on=True, compact=False):
    sheet = book.create_sheet(name)
    sheet.freeze_panes = freeze
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 90
    for j, field in enumerate(fields, 1):
        col = get_column_letter(j)
        width = widths.get(field, 22)
        sheet.column_dimensions[col].width = width
        cell = sheet.cell(1, j, field)
        cell.fill = PatternFill("solid", fgColor="106550" if field in editable else "17304A")
        cell.font = Font(name="Calibri", color="FFFFFF", bold=True, size=11)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[1].height = 42
    for i, row in enumerate(rows, 2):
        rows_of_text = 1
        for j, field in enumerate(fields, 1):
            data = row.get(field)
            if data == "":
                data = None
            if isinstance(data, str) and len(data) > 32767:
                raise ValueError(f"Excel text would truncate at {name}/{field}/{i}")
            cell = sheet.cell(i, j, data)
            if isinstance(data, str):
                cell.data_type = "s"
                cell.number_format = "@"
            elif field == "review_date":
                cell.number_format = "dd/mm/yyyy"
            if not compact or field in editable:
                fill = "E5F4EA" if field in editable else "F2F6FA" if i % 2 else "FFFFFF"
                cell.fill = PatternFill("solid", fgColor=fill)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if isinstance(data, str):
                chars = max(6, int(widths.get(field, 22) * 0.90))
                logical_lines = data.splitlines() or [data]
                rows_of_text = max(rows_of_text, sum(max(1, math.ceil(len(line) / chars)) for line in logical_lines))
        sheet.row_dimensions[i].height = min(405, max(30 if not compact else 18, 14 * rows_of_text + 8))
    if filter_on:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(fields))}{len(rows) + 1}"
    return sheet


def add_dropdown(sheet, fields, last, keys, choices):
    if last < 2:
        return
    validator = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=True, showErrorMessage=True,
                               showDropDown=False, errorTitle="Giá trị chưa hợp lệ", error="Chọn một giá trị trong danh sách.")
    sheet.add_data_validation(validator)
    for key in keys:
        letter = get_column_letter(fields.index(key) + 1)
        validator.add(f"{letter}2:{letter}{last}")


def guide_rows():
    specs = {
        "review_id": "Khóa review ổn định để nối hai sheet. Giữ nguyên.",
        "candidate_rank": "Thứ tự ưu tiên trong hàng đợi.",
        "candidate_tier": "01_SOLVER_SELECTED hoặc 02_BACKUP. Cả hai vẫn chờ human review.",
        "source_id": "ViHSD TRAIN ID gốc. Giữ nguyên kể cả khi lọc hoặc sắp xếp.",
        "gold_label_id": "0=CLEAN, 1=OFFENSIVE, 2=HATE. Gold label gốc cố định.",
        "gold_label_name": "Lọc CLEAN hoặc OFFENSIVE trong REVIEW_QUEUE.",
        "gold_label": "Nhãn nguồn gốc dùng để đối chiếu biến thể.",
        "raw_text": "Câu Original ViHSD TRAIN nguyên văn.",
        "existing_canonical_text": "Canonical từ pool đã tồn tại, có thể trống.",
        "proposed_canonical_text": "Bản kỹ thuật từ raw bằng NFC và xử lý ký tự kỹ thuật. Tín xác nhận hoặc sửa cách viết.",
        "canonical_text": "Chuỗi provisional dùng làm đầu vào để sinh chính preview này.",
        "matched_abbreviation_targets": "Canonical targets của các mapping v8 tạo được recipe kỹ thuật.",
        "matched_mapping_ids": "IDs đã bind theo authority v8. Các binding chi tiết ở audit CSV.",
        "eligible_k1_positions": "Số vị trí vật lý có ít nhất một recipe được giữ.",
        "distinct_valid_k1_variants_count": "Số text k1 khác nhau vượt kiểm tra kỹ thuật trước cap.",
        "remaining_source_cap": "Số slot tối đa còn lại, cap 2 trên toàn chiến lược.",
        "expected_capacity_contribution": "Số slot được GLOBAL dry-run chọn từ nguồn này. Backup có thể bằng 0.",
        "preview_variant_1": "Câu preview k1 số 1. Dùng cột tương ứng khi ghi verdict.",
        "preview_variant_2": "Câu preview k1 số 2 nếu có. Để trống verdict nếu preview này trống.",
        "canonical_review_status": "Trạng thái evidence canonical đã biết. Không phải quyết định review mới.",
        "leakage_check": "Kiểm tra exact và technical-normalized với các split/record giữ riêng.",
        "duplicate_check": "Exact duplicate/collision và cờ near-duplicate nếu có.",
        "guard_check": "Guard kỹ thuật v8 trên các preview. Meaning vẫn cần review.",
        "eligibility_status": "Trạng thái khả thi kỹ thuật, chỉ dùng cho mô phỏng.",
        "qa_notes": "Evidence kỹ thuật, ngữ cảnh hoặc cờ cần xem lại.",
        "review_decision": "ACCEPT, REJECT hoặc HOLD cấp nguồn. ACCEPT khi canonical giữ nguyên nghĩa/cues/nhãn và có ít nhất một preview đạt nếu canonical giữ nguyên.",
        "reviewed_canonical_text": "Điền canonical cuối cùng. Copy nguyên câu đã chuẩn. Nếu thay đổi canonical, preview cũ cần tái sinh.",
        "canonical_meaning_preserved": "YES, NO, UNCERTAIN. Đối chiếu với raw, giữ đối tượng, hàm ý và dấu hiệu độc hại.",
        "canonical_gold_label_consistent": "YES, NO, UNCERTAIN. Kiểm tra canonical còn nhất quán với gold label gốc.",
        "variant_1_meaning_preserved": "YES, NO, UNCERTAIN. So preview 1 với đúng canonical dùng để sinh.",
        "variant_1_gold_label_preserved": "YES, NO, UNCERTAIN. Preview 1 còn nhất quán với nhãn gốc.",
        "variant_2_meaning_preserved": "YES, NO, UNCERTAIN. Làm như preview 1 nếu preview 2 có nội dung.",
        "variant_2_gold_label_preserved": "YES, NO, UNCERTAIN. Làm như preview 1 nếu preview 2 có nội dung.",
        "reviewer_notes": "Ghi lý do REJECT/HOLD, cách hiểu từ viết tắt hoặc chỗ canonical thay đổi.",
        "reviewer": "Tên người thực hiện review.",
        "review_date": "Ngày review (dd/mm/yyyy).",
        "variant_id": "ID recipe ràng buộc checksum canonical, quy tắc và vị trí.",
        "variant_text": "Toàn văn câu preview phục vụ review.",
        "phenomenon": "Abbreviation trong Step 4.",
        "severity": "k=1, nghĩa là sửa đúng một vị trí vật lý.",
        "mapping_id": "Một hay nhiều IDs mapping v8 đã bind vào literal này.",
        "original_edit_position": "Offset Unicode trong canonical, zero-based, dạng [start,end).",
        "variant_qa_status": "PASS kỹ thuật với trạng thái semantic PENDING.",
        "source_review_tier": "Tier tương ứng với REVIEW_QUEUE.",
        "preview_order": "Số 1 hoặc 2 để nối đúng các verdict preview trong REVIEW_QUEUE, kể cả sau khi lọc/sort.",
        "human_variant_decision": "ACCEPT, REJECT hoặc HOLD cho từng preview. ACCEPT yêu cầu hai verdict YES tương ứng trong REVIEW_QUEUE.",
        "human_review_notes": "Ghi lý do cấp variant, nhất là nếu hai preview của cùng nguồn có kết luận khác nhau.",
        "disposition": "Lý do định tuyến source ra ngoài REVIEW_QUEUE.",
        "reason": "Diễn giải điều kiện exclude, HOLD hoặc đã hết capacity.",
        "historical_disposition": "Trạng thái từ ledger C5 trước.",
        "evidence": "Mốc nhận dạng, match method hoặc chi tiết guard. Audit CSV giữ evidence đầy đủ.",
    }
    editable = set(QUEUE_EDIT + PREVIEW_EDIT)
    rows = []
    for sheet, fields in (("REVIEW_QUEUE", QUEUE), ("VARIANT_PREVIEW", PREVIEW), ("QA_EXCLUSIONS", EXCLUSIONS)):
        rows.extend(dict(sheet=sheet, field=f, edited_by="Tín" if f in editable else "Codex", meaning=specs[f]) for f in fields)
    rows.extend(dict(sheet="CAPACITY_SIMULATION", field=f, edited_by="Codex", meaning=meaning) for f, meaning in (
        ("metric", "Chỉ số của nghiệm GLOBAL, quota hoặc candidate contribution."),
        ("key", "Nhãn, phenomenon, mức k, source ID hoặc phạm vi chỉ số."),
        ("target", "Giá trị quota đã chốt khi có."), ("baseline", "Nghiệm GLOBAL Step 3 V3 trước mở rộng."),
        ("provisional", "Kết quả kỹ thuật từ overlay. Phase này chưa có acceptance human."), ("remaining_deficit", "Quota còn thiếu sau overlay."),
        ("detail", "Bối cảnh và giới hạn của chỉ số.")))
    return rows


def deterministic_bytes(book):
    original = BytesIO()
    book.save(original)
    output = BytesIO()
    with ZipFile(original) as source, ZipFile(output, "w") as archive:
        for name in sorted(source.namelist()):
            payload = source.read(name)
            if name == "docProps/core.xml":
                payload = re.sub(rb"(</?dcterms:modified[^>]*>)([^<]+)(</dcterms:modified>)",
                                 rb"\g<1>2026-11-21T00:00:00Z\g<3>", payload)
            elif name.startswith("xl/worksheets/sheet"):
                payload = payload.replace(b' outlineLevelCol="0"', b"")
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            archive.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=6)
    return output.getvalue()


def create(path, queue, variants, simulation, exclusions, outcome):
    book = Workbook()
    book.remove(book.active)
    book.properties.creator = "C5-A research team"
    book.properties.created = datetime(2026, 11, 21)
    book.properties.title = "C5-A Step 4 · Abbreviation k1 canonical review"
    readme = [
        ("C5-A Step 4", "Review canonical và preview Abbreviation v8, k=1. Nguồn từ Original ViHSD TRAIN của C1 V2."),
        ("Mục tiêu", "Baseline GLOBAL đạt 5.994/6.012. Còn cần 16 Abbreviation × CLEAN × k1 và 2 Abbreviation × OFFENSIVE × k1."),
        ("Kết quả kỹ thuật", f"{outcome}. Có {len(queue)} nguồn để Tín review, gồm cả phương án dự phòng."),
        ("Trạng thái", "Có trong shortlist không đồng nghĩa được chấp nhận làm TRAIN augmentation."),
        ("Bắt đầu", "Trong REVIEW_QUEUE, lọc candidate_tier=01_SOLVER_SELECTED để review nhóm cần trước. Lọc thêm gold_label_name khi cần và dùng 02_BACKUP nếu có ca HOLD/REJECT."),
        ("1. Review canonical", "Đọc raw_text và proposed_canonical_text. Điền reviewed_canonical_text. Nếu câu đã chuẩn, chép nguyên câu. Chỉ sửa cách viết và giữ nguyên intended meaning, đối tượng được nhắc đến, harmful cues và gold label."),
        ("2. Review các preview", "Kiểm tra preview 1 và preview 2 với canonical đã hiện ở VARIANT_PREVIEW, dựa trên review_id và thứ tự preview. Điền YES, NO hoặc UNCERTAIN cho meaning và gold label. Điền human_variant_decision trên VARIANT_PREVIEW và ghi chú nếu cần."),
        ("3. Chốt nguồn", "ACCEPT khi canonical phù hợp và preview cần dùng đã review. REJECT nếu đổi nghĩa hoặc nhãn, hoặc không thể chuẩn hóa an toàn. HOLD cho điểm chưa chắc. Nếu đổi canonical, ghi HOLD cho preview cũ, ghi chú cần tái sinh và review lại."),
        ("4. Bàn giao", "Điền reviewer, review_date và reviewer_notes. Lưu một bản .xlsx mới, giữ nguyên source_id, review_id, tên sheet và các cột Codex. Gửi lại cho Owner kiểm tra, chạy lại eligibility trên canonical cuối và chạy GLOBAL trên các variant được chấp nhận."),
        ("Cột nhập liệu", "Màu xanh lá và cột human review là ô Tín nhập. Header xanh đậm là evidence Codex tính. COLUMN_GUIDE mô tả từng cột."),
        ("Nguồn kiểm chứng", "Original ViHSD TRAIN revision 88e81b36ca376867640dad9df295e0f7d499ab80. Abbreviation v8 và Step 3 V3 được pin trong source_expansion_manifest.json cùng run."),
    ]
    spec_sheet(book, "README", ("Mục", "Hướng dẫn"), [dict(zip(("Mục", "Hướng dẫn"), item)) for item in readme],
               widths={"Mục": 25, "Hướng dẫn": 103}, filter_on=False)
    q = spec_sheet(book, "REVIEW_QUEUE", QUEUE, queue, widths={
        "review_id": 16, "candidate_rank": 12, "candidate_tier": 24, "source_id": 17, "gold_label_id": 14, "gold_label_name": 17,
        "raw_text": 55, "existing_canonical_text": 48, "proposed_canonical_text": 55, "reviewed_canonical_text": 56,
        "preview_variant_1": 51, "preview_variant_2": 51, "matched_mapping_ids": 48, "matched_abbreviation_targets": 31, "qa_notes": 50,
        "eligibility_status": 29, "canonical_review_status": 28, "reviewer_notes": 47,
    }, editable=QUEUE_EDIT, freeze="E2")
    add_dropdown(q, QUEUE, len(queue) + 1, ("review_decision",), DECISIONS)
    add_dropdown(q, QUEUE, len(queue) + 1, QUEUE_EDIT[2:8], BOOL)
    v = spec_sheet(book, "VARIANT_PREVIEW", PREVIEW, variants, widths={
        "review_id": 16, "source_id": 17, "gold_label": 17, "canonical_text": 54, "variant_id": 33, "variant_text": 54,
        "mapping_id": 43, "original_edit_position": 21, "variant_qa_status": 28, "source_review_tier": 25, "human_review_notes": 50,
    }, editable=PREVIEW_EDIT, freeze="D2")
    add_dropdown(v, PREVIEW, len(variants) + 1, ("human_variant_decision",), DECISIONS)
    sim_fields = ("metric", "key", "target", "baseline", "provisional", "remaining_deficit", "detail")
    spec_sheet(book, "CAPACITY_SIMULATION", sim_fields, simulation, widths={"metric": 31, "key": 33, "detail": 63, "target": 13,
               "baseline": 14, "provisional": 15, "remaining_deficit": 20})
    spec_sheet(book, "QA_EXCLUSIONS", EXCLUSIONS, exclusions, widths={"source_id": 17, "gold_label_name": 15, "disposition": 41,
               "reason": 58, "historical_disposition": 33, "evidence": 63}, compact=True)
    spec_sheet(book, "COLUMN_GUIDE", ("sheet", "field", "edited_by", "meaning"), guide_rows(),
               widths={"sheet": 25, "field": 42, "edited_by": 16, "meaning": 78})
    first = deterministic_bytes(book)
    if first != deterministic_bytes(book):
        raise ValueError("Workbook ZIP bytes failed reproducible serialization")
    with path.open("xb") as output:
        output.write(first)
    book.close()
    qa = verify(path, queue, variants, simulation, exclusions)
    return qa


def verify(path, queue, variants, simulation, exclusions):
    book = load_workbook(path, data_only=False, keep_links=True)
    try:
        if tuple(book.sheetnames) != NAMES or book._external_links or book.security.lockStructure:
            raise ValueError("Unexpected workbook sheets, external links or workbook protection")
        table_fields = {"REVIEW_QUEUE": QUEUE, "VARIANT_PREVIEW": PREVIEW, "QA_EXCLUSIONS": EXCLUSIONS,
                        "CAPACITY_SIMULATION": ("metric", "key", "target", "baseline", "provisional", "remaining_deficit", "detail")}
        for name, expected in zip(table_fields, (queue, variants, exclusions, simulation), strict=True):
            sheet = book[name]
            fields = table_fields[name]
            observed = list(sheet.values)
            normalized = lambda item: None if item == "" else item
            if observed != [fields, *(tuple(normalized(row.get(field)) for field in fields) for row in expected)]:
                raise ValueError(f"Workbook content or full Unicode round trip failed: {name}")
            if (not sheet.freeze_panes or not sheet.auto_filter.ref or sheet.protection.sheet or sheet.merged_cells.ranges
                    or any(cell.data_type in {"f", "e"} for row in sheet.iter_rows() for cell in row)):
                raise ValueError(f"Workbook filter, editability, panes or formula safety failed: {name}")
        keys = {row["source_id"]: row["review_id"] for row in queue}
        if (len(keys) != len(queue) or len(set(keys.values())) != len(queue) or {row["source_id"] for row in variants} != keys.keys()
                or any(keys[row["source_id"]] != row["review_id"] for row in variants)):
            raise ValueError("Workbook source identities or join drift")
        for name, fields, editable, choices, rows in (
                ("REVIEW_QUEUE", QUEUE, QUEUE_EDIT, {"review_decision": DECISIONS, **{f: BOOL for f in QUEUE_EDIT[2:8]}}, queue),
                ("VARIANT_PREVIEW", PREVIEW, PREVIEW_EDIT, {"human_variant_decision": DECISIONS}, variants)):
            sheet = book[name]
            for field in editable:
                j = fields.index(field) + 1
                column = get_column_letter(j)
                for i in range(2, len(rows) + 2):
                    if sheet.cell(i, j).value not in (None, "PENDING"):
                        raise ValueError("Human review column prefilled")
                if rows and field in choices and not any(d.formula1 == f'"{choices[field]}"' and f"{column}2" in d
                                                and f"{column}{len(rows)+1}" in d for d in sheet.data_validations.dataValidation):
                    raise ValueError(f"Dropdown not preserved: {name}/{field}")
        return {"status": "PASS", "sheet_names": book.sheetnames, "queue_rows": len(queue), "preview_rows": len(variants),
                "qa_exclusion_rows": len(exclusions), "dropdowns": 8, "variants_and_text": "EXACT_ROUND_TRIP",
                "formula_cells": 0, "human_cells": "BLANK", "deterministic_serialization": "PASS"}
    finally:
        book.close()
