"""Read-only C3 candidate expansion and PREVIEW_ONLY independent review workbooks."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PHENOMENA = (
    "teencode", "abbreviation", "missing_diacritics", "keyboard_error",
    "elongation", "spacing_manipulation",
)
EXPECTED_VARIANTS = dict(zip(PHENOMENA, (113, 121, 1918, 4268, 149, 18)))
INPUT_COLUMNS = (
    "source_id", "canonical_text", "label", "phenomenon", "subtype", "position_id",
    "start_char", "end_char", "canonical_unit", "candidate_variants",
    "num_candidate_variants", "rule_id", "eligibility_status", "reason_code",
    "review_note", "config_version",
)
REVIEW_FIELDS = ("reviewer_decision", "reviewer_reason", "reviewer", "review_date")
ITEM_COLUMNS = (
    "review_id", "source_id", "phenomenon", "subtype", "canonical_text", "label",
    "matched_surface", "position_id", "start_char", "end_char", "variant",
    "generated_variant_sentence", "rule_id", "config_version", *REVIEW_FIELDS,
)
IDENTITY_FIELDS = (
    "source_id", "phenomenon", "subtype", "position_id", "start_char", "end_char",
    "rule_id", "variant", "config_version",
)
OUTPUT_NAMES = (
    "full_items.csv", "demo_items.csv", "demo_Giang_PREVIEW_ONLY.xlsx",
    "demo_Tin_PREVIEW_ONLY.xlsx", "REVIEW_WORKLOAD_SUMMARY.md", "README_PREVIEW.md",
)


class PreviewError(ValueError):
    """Invalid lineage or unsafe/partial output: never skip input rows."""


def read_candidates(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or not set(INPUT_COLUMNS) <= set(columns):
            raise PreviewError("Missing or duplicate candidate CSV columns")
        rows = list(reader)
    if not rows or any(None in row or any(v is None for v in row.values()) for row in rows):
        raise PreviewError("Empty CSV or malformed CSV row width")
    return rows


def _integer(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"0|[1-9][0-9]*", value):
        raise PreviewError(f"{name} must be a non-negative base-10 integer")
    return int(value)


def review_identity(item):
    return tuple(item[field] for field in IDENTITY_FIELDS)


def make_review_id(identity):
    # Identity only. This hash never selects, ranks or filters candidate positions.
    payload = json.dumps(["c3-review-preview-v1", *identity], ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    return "review_" + hashlib.sha256(payload).hexdigest()


def sort_key(item):
    return (item["source_id"], item["start_char"], item["end_char"],
            item["phenomenon"], item["subtype"], item["variant"],
            item["position_id"], item["rule_id"], item["review_id"])


def explode_candidates(rows):
    if not rows:
        raise PreviewError("No candidate records")
    items, identities, ids = [], set(), set()
    source_references, position_references = {}, {}
    for number, row in enumerate(rows, 2):
        try:
            if not set(INPUT_COLUMNS) <= set(row):
                raise PreviewError("Missing candidate columns")
            for name in INPUT_COLUMNS:
                if not isinstance(row[name], str):
                    raise PreviewError(f"{name}: CSV value must be text")
            for name in ("source_id", "canonical_text", "position_id", "canonical_unit",
                         "rule_id", "config_version"):
                if not row[name].strip():
                    raise PreviewError(f"Empty {name}")
            if row["label"] not in ("0", "1", "2"):
                raise PreviewError("Label must be 0/1/2")
            phenomenon, subtype = row["phenomenon"], row["subtype"]
            if phenomenon not in PHENOMENA:
                raise PreviewError("Unsupported phenomenon")
            allowed = {"keyboard_error": ("KEY_DUP", "KEY_IME"),
                       "spacing_manipulation": ("SPLIT", "MERGE")}.get(phenomenon, ("",))
            if subtype not in allowed:
                raise PreviewError("Invalid phenomenon/subtype combination")
            if row["eligibility_status"] != "candidate":
                raise PreviewError("Preview input must retain eligibility_status=candidate")
            start, end = (_integer(row[name], name) for name in ("start_char", "end_char"))
            text = row["canonical_text"]
            if not 0 <= start < end <= len(text) or text[start:end] != row["canonical_unit"]:
                raise PreviewError("Offset/canonical_unit mismatch")
            reference = (text, row["label"])
            if source_references.setdefault(row["source_id"], reference) != reference:
                raise PreviewError("Conflicting canonical text/label within source")
            position_reference = (phenomenon, start, end)
            position_key = (row["source_id"], row["position_id"])
            if position_references.setdefault(position_key, position_reference) != position_reference:
                raise PreviewError("Conflicting position_id lineage")
            try:
                variants = json.loads(row["candidate_variants"])
            except (json.JSONDecodeError, TypeError) as error:
                raise PreviewError("Invalid candidate_variants JSON") from error
            count = _integer(row["num_candidate_variants"], "num_candidate_variants")
            if (not isinstance(variants, list) or not variants or len(variants) != count
                    or any(not isinstance(v, str) or not v.strip() for v in variants)):
                raise PreviewError("Variants must be non-empty strings in a counted JSON list")
            for variant in variants:
                if variant == row["canonical_unit"]:
                    raise PreviewError("No-op variant")
                item = {name: row[name] for name in (
                    "source_id", "phenomenon", "subtype", "canonical_text", "label",
                    "position_id", "rule_id", "config_version")}
                item.update(start_char=start, end_char=end, matched_surface=row["canonical_unit"],
                            variant=variant, generated_variant_sentence=text[:start] + variant + text[end:])
                identity = review_identity(item)
                rid = make_review_id(identity)
                if identity in identities or rid in ids:
                    raise PreviewError("Duplicate review identity or review_id collision")
                identities.add(identity)
                ids.add(rid)
                item.update(review_id=rid, **{name: "" for name in REVIEW_FIELDS})
                items.append({name: item[name] for name in ITEM_COLUMNS})
        except PreviewError as error:
            raise PreviewError(f"CSV row {number}: {error}") from error
    items.sort(key=sort_key)
    validate_items(items)
    return items


def validate_items(items):
    seen = set()
    for item in items:
        if set(item) != set(ITEM_COLUMNS):
            raise PreviewError("Unexpected review-facing columns")
        identity = review_identity(item)
        if item["review_id"] != make_review_id(identity) or item["review_id"] in seen:
            raise PreviewError("Review ID identity mismatch/collision")
        seen.add(item["review_id"])
        a, b = int(item["start_char"]), int(item["end_char"])
        text = item["canonical_text"]
        if (text[a:b] != item["matched_surface"]
                or item["generated_variant_sentence"] != text[:a] + item["variant"] + text[b:]):
            raise PreviewError("Reconstruction mismatch")
        if any(item[name] != "" for name in REVIEW_FIELDS):
            raise PreviewError("Prefilled reviewer fields forbidden")


def physical_key(item, phenomenon=True):
    return ((item["source_id"], item["phenomenon"], int(item["start_char"]), int(item["end_char"]))
            if phenomenon else (item["source_id"], int(item["start_char"]), int(item["end_char"])))


def verify_pilot_expectations(rows, items):
    actual = Counter(item["phenomenon"] for item in items)
    observed = (len(rows), len(items), len({i["source_id"] for i in items}),
                len({physical_key(i) for i in items}))
    if observed != (6428, 6587, 196, 4511) or dict(actual) != EXPECTED_VARIANTS:
        raise PreviewError(f"Pilot audit regression mismatch: {observed}; variants={dict(actual)}. "
                           "Stop and report to Giang; do not rerun detectors or adjust inputs.")


def select_demo(items, limit=20):
    by_source = defaultdict(list)
    for item in items:
        by_source[item["source_id"]].append(item)
    chosen = []

    def add_first(predicate):
        for sid in sorted(by_source):
            if predicate(by_source[sid]):
                if sid not in chosen:
                    if len(chosen) >= limit:
                        raise PreviewError("Demo source limit cannot cover required features")
                    chosen.append(sid)
                return

    for label in ("0", "1", "2"):
        add_first(lambda group, label=label: any(i["label"] == label for i in group))
    for phenomenon in PHENOMENA:
        if not any(i["phenomenon"] == phenomenon for sid in chosen for i in by_source[sid]):
            add_first(lambda group, p=phenomenon: any(i["phenomenon"] == p for i in group))

    def shared(group):
        md = {physical_key(i, False) for i in group if i["phenomenon"] == "missing_diacritics"}
        kb = {physical_key(i, False) for i in group if i["phenomenon"] == "keyboard_error"}
        return bool(md & kb)

    def multiple(group):
        # Same operation and physical position with more than one alternative variant.
        counts = Counter((physical_key(i), i["subtype"], i["rule_id"]) for i in group)
        return any(n > 1 for n in counts.values())

    if not any(shared(by_source[sid]) for sid in chosen):
        add_first(shared)
    if not any(multiple(by_source[sid]) for sid in chosen):
        add_first(multiple)
    for sid in sorted(by_source):
        if len(chosen) == limit:
            break
        if sid not in chosen:
            chosen.append(sid)
    return [i for i in items if i["source_id"] in set(chosen)]


def write_csv(path, items, columns=ITEM_COLUMNS):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(items)


def create_workbook(path, items, reviewer_name):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    overview = workbook.active
    overview.title = "Overview"
    overview.sheet_view.showGridLines = False
    overview.append(["C3 Human Review — PREVIEW_ONLY"])
    overview.append(["Bản demo độc lập dành cho", reviewer_name])
    overview.append(["Số review items", len(items)])
    overview.append(["Số sources", len({i["source_id"] for i in items})])
    overview.append(["Số phenomena", len({i["phenomenon"] for i in items})])
    overview.append(["Labels", "0=CLEAN; 1=OFFENSIVE; 2=HATE"])
    overview.append(["Cách xem", "Mở Review Items; lọc source_id/phenomenon để xem các variants cùng context."])
    overview.append(["Trường được sửa", ", ".join(REVIEW_FIELDS)])
    overview.append(["Decision", "eligible / uncertain / rejected — riêng cho từng variant"])
    overview.append(["Reason", "Ghi rulebook/section và nhận xét về occurrence; không sửa reference."])
    overview.append(["Review độc lập", "Không xem hay sao chép quyết định của reviewer còn lại."])
    overview.append(["Giới hạn", "PREVIEW_ONLY: thử giao diện, chưa phải official Human Validation."])
    overview.append(["Grouping", "Một hàng vẫn là một decision. Grouping không giảm số items phải review."])
    overview.append(["Nguồn", "demo_items.csv; docs/c3_sixphenom_human_review_protocol.md"])
    overview.column_dimensions["A"].width = 32
    overview.column_dimensions["B"].width = 100
    for row in overview:
        for cell in row:
            cell.font = Font(name="Arial", size=11)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        overview.row_dimensions[row[0].row].height = 32
    overview["A1"].font = Font(name="Arial", size=15, bold=True, color="17365D")
    overview.row_dimensions[1].height = 48

    sheet = workbook.create_sheet("Review Items")
    sheet.sheet_view.showGridLines = False
    sheet.append(list(ITEM_COLUMNS))
    for item in items:
        sheet.append([item[col] if item[col] != "" else None for col in ITEM_COLUMNS])
    # Literal text cells, including strings starting '=': no formula interpretation.
    for row in sheet:
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
            cell.font = Font(name="Arial", size=11, color="172B4D")
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for row in overview:
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    end_row = len(items) + 1
    table = Table(displayName="ReviewItems", ref=f"A1:R{end_row}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=False,
                                         showColumnStripes=False)
    sheet.add_table(table)
    sheet.freeze_panes = "C2"
    widths = [22, 18, 24, 14, 68, 9, 20, 22, 12, 12, 22, 68, 28, 22, 20, 46, 18, 18]
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.row_dimensions[1].height = 45
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor="17365D")
        cell.font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
    previous_source, previous_position, block = None, None, -1
    for row_number, item in enumerate(items, 2):
        position = physical_key(item, False)
        new_source = item["source_id"] != previous_source
        if new_source:
            block += 1
        color = "F2F6FC" if block % 2 == 0 else "FFFFFF"
        for col in range(1, 19):
            cell = sheet.cell(row_number, col)
            cell.fill = PatternFill("solid", fgColor="FFF2CC" if col >= 15 else color)
            if new_source or position != previous_position:
                cell.border = Border(top=Side(style="medium" if new_source else "thin",
                                              color="829AB1" if new_source else "CBD5E1"))
        # Fit full canonical/generated text and metadata without removing repeated context.
        estimated_lines = max(math.ceil(len(item["canonical_text"]) / 58),
                              math.ceil(len(item["generated_variant_sentence"]) / 58),
                              math.ceil(len(item["position_id"]) / 18),
                              math.ceil(len(item["review_id"]) / 18),
                              math.ceil(len(item["rule_id"]) / 24), 2)
        sheet.row_dimensions[row_number].height = min(409, max(44, estimated_lines * 16))
        previous_source, previous_position = item["source_id"], position
    validation = DataValidation(type="list", formula1='"eligible,uncertain,rejected"', allow_blank=True)
    validation.errorTitle = "Decision không hợp lệ"
    validation.error = "Chỉ chọn eligible, uncertain hoặc rejected."
    validation.showErrorMessage = True
    validation.errorStyle = "stop"
    sheet.add_data_validation(validation)
    validation.add(f"O2:O{end_row}")
    workbook.save(path)
    validate_workbook(path, items)


def validate_workbook(path, items):
    from openpyxl import load_workbook
    book = load_workbook(path, data_only=False)
    try:
        sheet = book["Review Items"]
        if sheet.max_row != len(items) + 1 or sheet.max_column != len(ITEM_COLUMNS):
            raise PreviewError("Workbook item dimensions mismatch")
        if tuple(c.value for c in sheet[1]) != ITEM_COLUMNS or sheet.merged_cells.ranges:
            raise PreviewError("Workbook schema/merged rows mismatch")
        for cells, item in zip(sheet.iter_rows(min_row=2), items):
            actual = ["" if cell.value is None else cell.value for cell in cells]
            if actual != [item[name] for name in ITEM_COLUMNS] or any(c.data_type == "f" for c in cells):
                raise PreviewError("Workbook references, reviewer fields or literal text mismatch")
        if not sheet.freeze_panes or len(sheet.tables) != 1:
            raise PreviewError("Workbook freeze/filter table missing")
        if "PREVIEW_ONLY" not in str(book["Overview"]["A1"].value):
            raise PreviewError("Workbook PREVIEW_ONLY notice missing")
    finally:
        book.close()


def workload_summary(rows, items, demo):
    def keys(p, subtype=None):
        return {physical_key(i, False) for i in items if i["phenomenon"] == p
                and (subtype is None or i["subtype"] == subtype)}
    groups = Counter(physical_key(i, False) for i in items)
    lines = ["# REVIEW WORKLOAD — PREVIEW_ONLY", "",
             f"- Input records: {len(rows):,}.", f"- Exploded review items: {len(items):,}.",
             f"- Distinct sources: {len({i['source_id'] for i in items})}.",
             f"- Phenomenon-level physical positions: {len({physical_key(i) for i in items}):,}.", "",
             "| Phenomenon | review_items | unique_sources | unique_positions | items_per_source median | items_per_source max |",
             "|---|---:|---:|---:|---:|---:|"]
    for p in PHENOMENA:
        group = [i for i in items if i["phenomenon"] == p]
        counter = Counter(i["source_id"] for i in group)
        lines.append(f"| {p} | {len(group)} | {len(counter)} | {len({physical_key(i) for i in group})} | "
                     f"{statistics.median(counter.values()) if counter else 0:g} | {max(counter.values(), default=0)} |")
    lines += ["", "## Display-only grouping", "",
              f"- Unique (source_id, start_char, end_char) groups across phenomena: {len(groups):,}.",
              f"- Items/group: median={statistics.median(groups.values()):g}; max={max(groups.values())}.",
              f"- Groups with more than one item: {sum(v > 1 for v in groups.values()):,}.",
              f"- Offsets with both missing_diacritics and keyboard_error/KEY_IME: {len(keys('missing_diacritics') & keys('keyboard_error', 'KEY_IME')):,}.",
              f"- Keyboard physical positions with both KEY_DUP and KEY_IME: {len(keys('keyboard_error', 'KEY_DUP') & keys('keyboard_error', 'KEY_IME')):,}.",
              "", "## Integrity and demo", "",
              f"- Review items: {len(items):,}; distinct review IDs: {len({i['review_id'] for i in items}):,}.",
              "- reviewer_decision/reviewer_reason/reviewer/review_date: đều trống.",
              f"- Demo: {len(demo):,} items, {len({i['source_id'] for i in demo})} sources; hai bản reviewer độc lập.",
              "- Median/max theo phenomenon tính trên sources có ít nhất một item của phenomenon đó.",
              "- Grouping chỉ giảm thao tác đọc lại context. Số decisions vẫn bằng số review items, không giảm bằng grouping.",
              "- Display groups không phải official E. Không chọn vị trí Part 1 hay giảm tập review chính thức."]
    return "\n".join(lines) + "\n"


def readme(input_path, demo):
    digest = hashlib.sha256(Path(input_path).read_bytes()).hexdigest()
    return f"""# C3 Review Preview — PREVIEW_ONLY

Nguồn: `{Path(input_path).name}`; SHA256 bytes: `{digest}`.
Protocol: `docs/c3_sixphenom_human_review_protocol.md` trên nhánh Giang.
Không chạy lại detector; không sửa audit/frozen resource. Full file giữ mọi variant.

## Review ID và grouping

`review_id = 'review_' + sha256(UTF8(JSON(["c3-review-preview-v1", source_id,
phenomenon, subtype, position_id, start_char, end_char, rule_id, variant,
config_version], ensure_ascii=False, separators=(',', ':')))).hexdigest()`.
Offsets trong JSON là integer. Không Unicode-normalize hay sửa text khi expand.
Hash này chỉ nhận diện item, không chọn/lọc/rank position và không phải Stable Hash selection Part 1.
Duplicate identity hoặc collision làm CLI fail closed; không deduplicate im lặng.

Sort: source_id, numeric start_char, numeric end_char, phenomenon, subtype, variant;
tie-break position_id/rule_id/review_id. Một row vẫn là một variant/decision.

## Demo deterministic

Chọn source_id nhỏ nhất cho mỗi label 0/1/2 có trong input; thêm source_id nhỏ nhất
cho mỗi phenomenon chưa được bao phủ; bảo đảm source có chung offsets giữa Missing
Diacritics và Keyboard, và source có nhiều alternatives cùng position/operation.
Nếu thiếu điều kiện nào thì thêm source_id nhỏ nhất đạt điều kiện đó. Cuối cùng
điền theo source_id tăng dần tới tối đa 20 sources. Giữ TOÀN BỘ items của sources đã chọn.
Demo hiện có {len({i['source_id'] for i in demo})} sources và {len(demo)} items.
Đây là tập UX/demo, không phải official sampling methodology. Không dùng model score.

## Cách dùng workbook

Hai workbook có cùng reference rows/IDs; mọi reviewer field bắt đầu trống,
kể cả reviewer và review_date. Overview nêu reviewer được phân công theo tên file.
Chỉ sửa bốn cột màu vàng: reviewer_decision, reviewer_reason, reviewer, review_date.
Decision dropdown: eligible/uncertain/rejected. Ghi reason theo rulebook/section
và context cụ thể. Giang/Tín review độc lập. Không sửa các cột reference.
Review Items là table có filter và freeze header/identifiers; không có merged cells
hay group header rows. Source blocks/vạch vị trí chỉ phục vụ hiển thị.
Demo chưa phải official review set và chưa phải Human-Validated benchmark.

## Tái tạo trên Windows / VS Code

Trong repo, dùng Python 3.12 và interpreter .venv\\Scripts\\python.exe:

```powershell
.\\.venv\\Scripts\\python.exe -m pip install openpyxl pyyaml pytest
.\\.venv\\Scripts\\python.exe scripts/c3_resource_hit_matrix.py --input data/interim/c3_6phenom_audit_v1/candidates.csv --output-dir tmp/c3_review_tooling_v1
.\\.venv\\Scripts\\python.exe scripts/c3_prepare_review_preview.py --input data/interim/c3_6phenom_audit_v1/candidates.csv --output-dir tmp/c3_review_tooling_v1
.\\.venv\\Scripts\\python.exe -m pytest tests/test_c3_prepare_review_preview.py tests/test_c3_resource_hit_matrix.py -v
```

Hai scripts dùng chung output-dir; mỗi script từ chối ghi đè những output thuộc
script đó để tránh mất review đã nhập. Nếu cần chạy lại, giữ bản cũ và chọn output-dir
mới cho cả hai scripts. Input regression mismatch: dừng, báo Giang; không sửa resource
hoặc rerun Coverage Audit để khớp số. Tests unit dùng dữ liệu synthetic tạo trong code;
integration đọc audit thực ở đường dẫn task, không đưa dữ liệu thực vào fixtures.
"""


def check_output_directory(output, names, protected=()):
    output = Path(output).resolve()
    protected_roots = (ROOT / "configs", ROOT / "data", ROOT / "docs/rules")
    if any(output == p.resolve() or p.resolve() in output.parents for p in protected_roots):
        raise PreviewError("Output directory must not be a resource/frozen data directory")
    for source in protected:
        source = Path(source).resolve()
        if source == output or output in source.parents:
            raise PreviewError("Output directory contains input/resource file")
    if any((output / name).exists() for name in names):
        raise PreviewError("Output already exists; preserve it and choose a new output directory")
    return output


def generate_preview(input_path, output_dir):
    rows = read_candidates(input_path)
    items = explode_candidates(rows)
    verify_pilot_expectations(rows, items)
    demo = select_demo(items)
    output = check_output_directory(output_dir, OUTPUT_NAMES, [input_path])
    output.parent.mkdir(parents=True, exist_ok=True)
    # Stage all outputs; workbook failure never publishes partial review deliverables.
    with tempfile.TemporaryDirectory(prefix="c3-preview-", dir=output.parent) as temp:
        stage = Path(temp)
        write_csv(stage / "full_items.csv", items)
        write_csv(stage / "demo_items.csv", demo)
        for reviewer in ("Giang", "Tin"):
            create_workbook(stage / f"demo_{reviewer}_PREVIEW_ONLY.xlsx", demo,
                            "Tín" if reviewer == "Tin" else reviewer)
        (stage / "REVIEW_WORKLOAD_SUMMARY.md").write_text(workload_summary(rows, items, demo), encoding="utf-8")
        (stage / "README_PREVIEW.md").write_text(readme(input_path, demo), encoding="utf-8")
        output.mkdir(exist_ok=True)
        for name in OUTPUT_NAMES:
            os.replace(stage / name, output / name)
    return rows, items, demo


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "tmp/c3_review_tooling_v1")
    args = parser.parse_args(argv)
    try:
        rows, items, demo = generate_preview(args.input, args.output_dir)
    except (OSError, ValueError, ImportError) as error:
        print(f"FAIL CLOSED: {error}", file=sys.stderr)
        return 2
    print(f"PASS PREVIEW_ONLY: {len(rows)} records -> {len(items)} items; "
          f"{len({i['review_id'] for i in items})} distinct review IDs")
    print(f"Demo: {len(demo)} items / {len({i['source_id'] for i in demo})} sources; 2 independent XLSX")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
