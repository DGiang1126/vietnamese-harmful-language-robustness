"""Verify C1 V2 inputs and publish an overlap-audited DEV canonical review pool."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data import c5_dev_preparation as dev_pool
from src.data import c5_train_candidates as discovery

PRELIMINARY = ROOT / "data/interim/c5_preparation/20261119_v2"
PRELIMINARY_SHA = "073573ac1d3dfef8d65fbec5fa2548e53172eca900ba183da4f0f46d34fb6553"
BASE_OUTPUT = ROOT / "data/interim/c5_dev_preparation"
CSV_FILES = {
    "c5_dev_overlap_ledger.csv": dev_pool.LEDGER_FIELDS,
    "c5_dev_filtered_source_pool.csv": dev_pool.POOL_FIELDS,
    "c5_dev_canonical_review_template.csv": dev_pool.TEMPLATE_FIELDS,
}


def format_summary(run_id, c1, stats):
    counts = stats["counts"]
    dispositions = stats["dispositions"]
    lines = [
        "# C5-B Targeted · DEV Source Pool",
        "",
        f"**PASS** · Đã xác minh C1 V2 và lọc toàn bộ **{stats['input_rows']} dòng Validation**. "
        f"**{stats['pool_rows']} nguồn DEV duy nhất** có trong template canonical review. "
        f"Trong đó **{dispositions['REVIEW_REQUIRED']}** nguồn cần xem xét cờ near-duplicate.",
        "",
        "**BLOCKED** · Coverage cho bảy phenomena và sinh Perturbed Dev chính thức cần canonical đã review, "
        "xử lý các cờ near-duplicate, đối chiếu lại overlap trên canonical và xác minh tài nguyên độc lập "
        "theo từng phenomenon. Audit TRAIN trước đó ghi hạn chế provenance của Teencode, Abbreviation, "
        "Elongation, Obfuscation và Spacing MERGE.",
        "",
        f"Run {run_id}. Nguồn uitnlp/vihsd tại {c1['splits']['validation']['revision']}, "
        f"gắn với C1 V2 {c1['run_id']}. Label mapping 0=CLEAN, 1=OFFENSIVE, 2=HATE.",
        "",
        "| Split C1 V2 | Số dòng | SHA-256 CSV frozen |",
        "| --- | ---: | --- |",
    ]
    lines.extend(f"| {split.upper()} | {spec['rows']} | {spec['csv_sha256']} |"
                 for split, spec in c1["splits"].items())
    lines += [
        "",
        "Cả ba split khớp hash CSV, raw JSONL và chuỗi bản ghi có thứ tự. DEV lấy split validation "
        "với index 0-based. TRAIN và TEST cung cấp văn bản và ID dòng cho phép so khớp. "
        "Nhãn của các split tham chiếu chỉ được kiểm tra khi xác minh input C1.",
        "",
        "## Kết quả lọc",
        "",
        "| Chỉ số | Số dòng hoặc nhóm |",
        "| --- | ---: |",
        f"| DEV ban đầu | {stats['input_rows']} |",
        f"| Trùng TRAIN | {counts.get('overlap_train', 0)} |",
        f"| ↳ Có match nguyên văn | {counts.get('train_exact', 0)} |",
        f"| ↳ Chỉ trùng sau technical preprocessing | {counts.get('train_technical_only', 0)} |",
        f"| Trùng TEST | {counts.get('overlap_test', 0)} |",
        f"| ↳ Có match nguyên văn | {counts.get('test_exact', 0)} |",
        f"| ↳ Chỉ trùng sau technical preprocessing | {counts.get('test_technical_only', 0)} |",
        f"| Trùng cả TRAIN và TEST | {counts['overlap_both']} |",
        f"| Loại vì trùng ít nhất một split | {counts['overlap_union']} |",
        f"| Duplicate DEV nguyên văn | {counts['dev_exact_duplicate_rows']} dòng / {stats['dev_exact_duplicate_groups']} nhóm |",
        f"| Duplicate DEV theo text kỹ thuật | {counts['dev_duplicate_rows']} dòng / {stats['dev_duplicate_groups']} nhóm |",
        f"| ↳ Duplicate cùng nhãn | {counts['dev_same_label_duplicate_rows']} dòng / {stats['dev_same_label_duplicate_groups']} nhóm |",
        f"| ↳ Duplicate khác nhãn | {counts['dev_conflict_rows']} dòng / {stats['dev_conflict_groups']} nhóm |",
        f"| HOLD sau khi xử lý overlap | {dispositions['HOLD']} |",
        f"| Peer cùng nhãn ngoài pool sau khi lọc overlap | {dispositions['DUPLICATE_PEER']} |",
        f"| Nguồn DEV duy nhất trong pool | {stats['pool_rows']} |",
        f"| ↳ Chuyển thẳng vào canonical review | {dispositions['READY_FOR_CANONICAL_REVIEW']} |",
        f"| ↳ Vẫn trong pool, có cờ near-duplicate | {dispositions['REVIEW_REQUIRED']} |",
        "",
        "Các dòng thống kê match và duplicate có thể giao nhau. Tổng số dòng DEV bằng số dòng EXCLUDE, "
        "HOLD, DUPLICATE_PEER và số nguồn trong pool cộng lại.",
        "",
        "| Nhãn | Original DEV | Trong pool | Trong pool có cờ near-duplicate |",
        "| --- | ---: | ---: | ---: |",
    ]
    for label in discovery.LABELS.values():
        lines.append(f"| {label} | {stats['input_labels'][label]} | {stats['pool_labels'][label]} | "
                     f"{stats['near_review_pool_labels'][label]} |")
    lines += [
        "",
        "## Quy tắc xử lý",
        "",
        "- Exact match so sánh chuỗi frozen. Technical match sử dụng đúng hàm từ C5 TRAIN audit. "
        "Hàm áp dụng NFC, trim hai đầu, đổi CRLF/CR/LF/tab thành khoảng trắng và bỏ U+200B/U+FEFF. "
        "Hai phép so khớp phân biệt hoa/thường. Text kỹ thuật chỉ dùng để đối chiếu.",
        "- Nếu trùng TRAIN/TEST, ghi EXCLUDE và giữ mọi target ID. Kế tiếp, nhóm DEV cùng text kỹ thuật "
        "nhưng khác nhãn được HOLD. Với nhóm cùng nhãn, ưu tiên dòng có nguyên văn bằng text kỹ thuật, "
        "rồi index nhỏ nhất. Ledger giữ cả ID và nhãn của các dòng cùng nhóm.",
        "- So gần trùng với TRAIN, TEST và DEV theo hai tín hiệu. Tín hiệu thứ nhất dùng dãy token sau casefold, "
        "đổi dấu câu thành khoảng trắng và tách khoảng trắng. Tín hiệu thứ hai phát hiện thêm, bớt hoặc thay một "
        f"token khi cả hai dãy dài {dev_pool.NEAR_MIN_TOKENS}–{dev_pool.NEAR_MAX_TOKENS} token. "
        "Các tín hiệu có thể gắn cờ nhầm và bỏ sót các dạng gần trùng khác. REVIEW_REQUIRED giữ nguồn trong pool.",
        "",
        "## Bàn giao canonicalization",
        "",
        "Nhóm có thể bắt đầu từ [template](c5_dev_canonical_review_template.csv). Các dòng giữ Original DEV, "
        "gold label và hash. Tất cả review_status là PENDING_REVIEW, trường đề xuất canonical để trống. "
        "Các dòng REVIEW_REQUIRED cần xử lý match nghi ngờ trước khi xét cho Perturbed Dev. "
        "Khi mở CSV bằng trình bảng tính, nhập ID và văn bản dưới dạng Text.",
        "",
        f"Pool còn đủ cả ba nhãn, với lớp ít nhất có **{min(stats['pool_labels'].values())} nguồn**. "
        "Đây là cơ sở để bắt đầu review. Số vị trí có thể dùng cho cả bảy phenomena cần xác minh "
        "sau canonicalization và eligibility audit. DEV dành cho C5-B Targeted validation. TRAIN là nguồn augmentation.",
        "",
        "Chưa tìm thấy tài liệu chiến lược C5-B Targeted riêng trong workspace, handoff local hoặc Drive. "
        "Lượt chuẩn bị dùng phạm vi DEV-only trong yêu cầu hiện tại và ràng buộc TRAIN-only của Stage Q "
        "trong master pipeline. Quyết định downstream cần đối chiếu chiến lược khi tài liệu có sẵn.",
        "",
    ]
    return "\n".join(lines)


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        writer.writerows(rows)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        expected = [{field: str(row[field]) for field in fields} for row in rows]
        if reader.fieldnames != list(fields) or list(reader) != expected:
            raise ValueError(f"CSV schema or readback mismatch: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--context", nargs="*", type=Path, default=[])
    args = parser.parse_args()
    if (not args.run_id.isascii() or not args.run_id.replace("_", "").isalnum()
            or not args.run_id[0].isdigit()):
        parser.error("Use a run ID starting with a digit and containing only letters, digits or underscores")
    output = BASE_OUTPUT / args.run_id
    if output.exists():
        raise FileExistsError(output)

    preliminary_path = PRELIMINARY / "c5_input_manifest.json"
    prior_bytes = discovery.pinned(preliminary_path.read_bytes(), PRELIMINARY_SHA, "C5 TRAIN discovery manifest")
    prior = json.loads(prior_bytes)
    basis = [discovery.descriptor(preliminary_path, prior_bytes)]
    for name in ("c5_candidate_summary.md", "c5_preliminary_eligibility_audit.csv"):
        path = PRELIMINARY / name
        basis.append(discovery.descriptor(
            path, discovery.pinned(path.read_bytes(), prior["outputs"][name]["sha256"], name)
        ))
    for path in (ROOT / "src/data/c5_train_candidates.py", ROOT / "src/eligibility/candidate_utils.py"):
        pin = prior["repo_file_pins"][path.relative_to(ROOT).as_posix()]
        basis.append(discovery.descriptor(path, discovery.pinned(path.read_bytes(), pin, str(path))))
    bundle = Path(prior["c1_v2"]["dataset_manifest"]["path"]).parents[2]
    train, dev, test, c1 = discovery.verify_inputs(bundle, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    if c1 != prior["c1_v2"] or len(dev) != 2672:
        raise ValueError("Input lineage differs from the verified C1 V2 and C5 TRAIN baseline")
    c1["splits"]["train"]["role"] = "overlap_reference"
    c1["splits"]["validation"]["role"] = "sole_source_population"
    c1["splits"]["test"]["role"] = "overlap_reference"
    split_inputs = [split["local_input"] for split in c1["splits"].values()]
    authority = [c1[key] for key in ("dataset_manifest", "label_contract", "source_provenance", "executed_training_script")]
    authority.extend(c1["model_manifests"].values())
    context = [discovery.descriptor(path) for path in (
        ROOT / "docs/project_structure.md", ROOT / "docs/master_pipeline.md",
        ROOT / "docs/canonicalization_guidelines.md", *args.context)]
    code = [discovery.descriptor(path) for path in (Path(__file__), Path(dev_pool.__file__))]
    print("Verified all C1 V2 splits and the C5 TRAIN comparison code", flush=True)
    # Drop labels immediately at the boundary of the cross-split matching API.
    ledger, pool, stats = dev_pool.prepare_dev(
        dev, [(index, text) for index, text, _ in train], [(index, text) for index, text, _ in test])
    template = [dict(row, proposed_canonical="", review_status="PENDING_REVIEW", reviewer="", review_notes="")
                for row in pool]
    pool_ids = {row["source_id"] for row in pool}
    if (len(ledger) != len(dev) or len(pool_ids) != len(pool)
            or len({row["technical_text_sha256"] for row in pool}) != len(pool)
            or len(dev) != sum(stats["dispositions"].values())
            or any((row["test_matches"] != "[]" or row["train_matches"] != "[]" or row["dev_label_conflict"])
                   for row in ledger if row["source_id"] in pool_ids)):
        raise ValueError("DEV routing or lineage check failed")

    BASE_OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BASE_OUTPUT, prefix=".dev-preparation-") as tmp:
        stage = Path(tmp) / args.run_id
        stage.mkdir()
        for (name, fields), rows in zip(CSV_FILES.items(), (ledger, pool, template)):
            write_csv(stage / name, fields, rows)
        (stage / "c5_dev_filter_summary.md").write_text(
            format_summary(args.run_id, c1, stats), encoding="utf-8", newline="\n")
        for spec in [*basis, *split_inputs, *authority, *context, *code]:
            path = Path(spec["path"])
            if discovery.sha(path.read_bytes()) != spec["sha256"]:
                raise RuntimeError(f"Verified input changed during DEV preparation: {path}")
        manifest = {
            "schema": "c5-dev-preparation-v1", "run_id": args.run_id, "status": "PASS",
            "official_coverage": "BLOCKED_PENDING_CANONICAL_REVIEW_AND_RESOURCE_PROVENANCE",
            "purpose": "C5-B Targeted DEV canonical review", "allowed_use": "DEV_EVALUATION_PREPARATION_ONLY",
            "c1_v2": c1, "c5_train_discovery_basis": basis, "context": context, "implementation": code,
            "c5_b_strategy_document": "NOT_FOUND",
            "source_id_basis": "dev_ plus zero-based frozen C1 validation index, padded to six digits",
            "text_hash_basis": "SHA-256 of exact UTF-8 original or technical view",
            "source_hash_basis": "SHA-256 of compact UTF-8 JSON [source_row_index,original_text,label_id]",
            "technical_comparison": prior["preprocessing"],
            "near_duplicate_policy": {
                "scope": ["TRAIN", "TEST", "DEV"], "disposition": "REVIEW_REQUIRED",
                "one_token_edit_min_tokens": dev_pool.NEAR_MIN_TOKENS,
                "one_token_edit_max_tokens": dev_pool.NEAR_MAX_TOKENS,
            },
            "stats": stats,
            "qa": {"csv_round_trip": "PASS", "frozen_input_recheck": "PASS", "pool_lineage_and_isolation": "PASS"},
            "outputs": {path.name: {"bytes": path.stat().st_size,
                                    "sha256": discovery.sha(path.read_bytes())} for path in sorted(stage.iterdir())},
        }
        (stage / "c5_dev_input_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        if output.exists():
            raise FileExistsError(output)
        stage.rename(output)
    print(f"Saved {len(ledger)} ledger rows and {len(pool)} canonical review sources to {output}", flush=True)


if __name__ == "__main__":
    main()
