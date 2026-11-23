"""Attach frozen C1 validation source IDs to the final C5-B canonical DEV."""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.c5_prepare_dev_pool import write_csv
from src.data import c5_dev_preparation as prep, c5_train_candidates as c1

INTERIM = ROOT / "data/interim"
BASE = INTERIM / "c5b_dev"
INPUT_NAME = "c5b_dev_canonical_no_label_conflicts_2650.csv"
PREP_RUN = INTERIM / "c5_dev_preparation/20261119_c5b_dev_v1"
PREP_SHA = "a361b171e262a7959fc7616e1fb90a258674d27297802fe5f5947d5763393c6f"
FIELDS = ("free_text", "label_id", "label_normalized_text")
OUTPUT_FIELDS = ("source_id", *FIELDS)
LEDGER_FIELDS = ("event", "status", "input_record_numbers", "source_ids", "candidate_source_ids",
                 "label_ids", "train_matches", "test_matches", "evidence", "reason")
EXPECTED_ROWS = 2650


def csv_records(payload, fields):
    with io.StringIO(payload.decode("utf-8-sig"), newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(fields):
            raise ValueError(f"Expected columns {fields}, found {reader.fieldnames}")
        rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("CSV contains a row with an incorrect field count")
    return rows


def load_authority():
    manifest_path = PREP_RUN / "c5_dev_input_manifest.json"
    manifest = json.loads(c1.pinned(manifest_path.read_bytes(), PREP_SHA, str(manifest_path)))
    provenance = manifest["c1_v2"]
    bundle = Path(provenance["dataset_manifest"]["path"]).parents[2]
    _, frozen, _, verified = c1.verify_inputs(bundle, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    if (len(frozen) != 2672 or verified["dataset_manifest"]["sha256"] != provenance["dataset_manifest"]["sha256"]
            or verified["splits"]["validation"]["canonical_row_sha256"] !=
            provenance["splits"]["validation"]["canonical_row_sha256"]):
        raise ValueError("Original DEV disagrees with C5-B preparation authority")
    name = "c5_dev_overlap_ledger.csv"
    ledger_path = PREP_RUN / name
    ledger_sha = manifest["outputs"][name]["sha256"]
    old_ledger = csv_records(c1.pinned(ledger_path.read_bytes(), ledger_sha, str(ledger_path)), prep.LEDGER_FIELDS)
    if len(old_ledger) != len(frozen):
        raise ValueError("DEV preparation ledger row count disagrees with Original DEV")
    sources = {}
    for (index, text, label), row in zip(frozen, old_ledger, strict=True):
        sid = row["source_id"]
        if (sid != prep.source_id("DEV", index) or row["source_row_index"] != str(index)
                or row["label_id"] != str(label) or row["original_split"] != "validation"
                or row["source_hash"] != c1.sha(c1.compact([index, text, label]).encode("utf8"))):
            raise ValueError(f"Frozen DEV lineage mismatch at index {index}")
        sources[sid] = dict(row, free_text=text)
    evidence = {manifest_path: PREP_SHA, ledger_path: ledger_sha}
    for split in verified["splits"].values():
        spec = split["local_input"]
        evidence[Path(spec["path"])] = spec["sha256"]
    return sources, verified, evidence


def reconcile(rows, sources):
    by_pair = defaultdict(list)
    for sid, source in sources.items():
        by_pair[source["free_text"], source["label_id"]].append(sid)
    candidates = {}
    output, ledger = [], []
    totals = Counter()
    groups = defaultdict(list)

    def record(event, status, members=(), *, source_ids=None, candidate_ids=None, label_ids=None,
               train_matches=(), test_matches=(), evidence, reason):
        ledger.append(dict(event=event, status=status, input_record_numbers=c1.compact(list(members)),
                           source_ids=c1.compact(sorted(set(source_ids if source_ids is not None else
                               (output[i-1]["source_id"] for i in members if output[i-1]["source_id"])))),
                           candidate_source_ids=c1.compact(sorted(set(candidate_ids if candidate_ids is not None else
                               (sid for i in members for sid in candidates[i])))),
                           label_ids=c1.compact(sorted(set(label_ids if label_ids is not None else
                               (rows[i-1]["label_id"] for i in members)))),
                           train_matches=c1.compact(list(train_matches)), test_matches=c1.compact(list(test_matches)),
                           evidence=evidence, reason=reason))
        totals[event] += 1
        totals[f"{event}_rows"] += len(members)

    for i, row in enumerate(rows, 1):
        raw, label, canonical = (row[key] for key in FIELDS)
        matches = candidates[i] = by_pair.get((raw, label), [])
        sid = matches[0] if len(matches) == 1 else ""
        output.append(dict(source_id=sid, **row))
        groups["EXACT_DUPLICATE", raw, label, canonical].append(i)
        groups["RAW_LABEL_CONFLICT", raw].append(i)
        if sid:
            totals["MATCHED"] += 1
            groups["DUPLICATE_SOURCE_ID", sid].append(i)
        else:
            event = "AMBIGUOUS" if matches else "UNMATCHED"
            record(event, "BLOCKED", (i,), evidence="C1_V2_FROZEN_VALIDATION_EXACT_PAIR",
                   reason="MULTIPLE_EXACT_FROZEN_IDS_NO_TIN_LINEAGE" if matches else "NO_EXACT_FROZEN_PAIR")
        if canonical.strip():
            groups["CANONICAL_COLLISION", canonical].append(i)
        else:
            record("EMPTY_CANONICAL", "BLOCKED", (i,), evidence="INPUT", reason="EMPTY_CANONICAL_TEXT")

        matches_by_split = []
        for field in ("train_matches", "test_matches"):
            hits = {(hit["source_id"], hit["match_method"])
                    for candidate in matches for hit in json.loads(sources[candidate][field])}
            matches_by_split.append([dict(source_id=s, match_method=m) for s, m in sorted(hits)])
        train, test = matches_by_split
        if train or test:
            totals["RAW_OVERLAP_TRAIN"] += bool(train)
            totals["RAW_OVERLAP_TEST"] += bool(test)
            totals["RAW_OVERLAP_BOTH"] += bool(train and test)
            record("RAW_CROSS_SPLIT_OVERLAP", "BLOCKED_RANKING", (i,), train_matches=train, test_matches=test,
                   evidence="PINNED_PRIOR_C5B_DEV_OVERLAP_LEDGER", reason="RAW_TEXT_MATCHES_C1_TRAIN_OR_TEST")

    for (event, *_), members in groups.items():
        if len(members) < 2:
            continue
        pairs = {(rows[i-1]["free_text"], rows[i-1]["label_id"]) for i in members}
        if event == "RAW_LABEL_CONFLICT" and len({label for _, label in pairs}) == 1:
            continue
        status = "BLOCKED"
        if event == "CANONICAL_COLLISION" and (len(pairs) < 2 or not all(candidates[i] for i in members)):
            event, status = "CANONICAL_REPEAT", "BLOCKED_SOURCE_ID_UNRESOLVED"
        reason = {
            "EXACT_DUPLICATE": "SAME_RAW_LABEL_AND_CANONICAL",
            "RAW_LABEL_CONFLICT": "SAME_RAW_DIFFERENT_LABELS",
            "DUPLICATE_SOURCE_ID": "SAME_ASSIGNED_FROZEN_ID",
            "CANONICAL_COLLISION": "DISTINCT_FROZEN_PAIRS_SHARE_CANONICAL",
            "CANONICAL_REPEAT": "CANONICAL_REPEATED_DISTINCT_FROZEN_IDS_NOT_ESTABLISHED",
        }[event]
        record(event, status, members, evidence="INPUT_AND_FROZEN_PAIR_JOIN", reason=reason)

    present_pairs = {(row["free_text"], row["label_id"]) for row in rows}
    frozen_conflicts = defaultdict(list)
    for sid, source in sources.items():
        if source["dev_label_conflict"] == "True":
            frozen_conflicts[source["free_text"]].append((sid, source["label_id"]))
    for raw, group in frozen_conflicts.items():
        if len({label for _, label in group}) > 1 and all((raw, label) not in present_pairs for _, label in group):
            for sid, label in group:
                record("FROZEN_LABEL_CONFLICT_ABSENT", "ABSENT_FROM_2650_PRIOR_2652_UNVERIFIED",
                       source_ids=[sid], label_ids=[label], evidence="FROZEN_DEV_AND_PINNED_C5B_OVERLAP_LEDGER",
                       reason="EXACT_FROZEN_CONFLICT_CONFIRMED_ABSENT_FROM_CURRENT_INPUT")
    return output, ledger, totals


def matching_report(input_spec, output_spec, frozen, rows, ledger, stats):
    count = len(rows)
    blockers = [event for event in ("AMBIGUOUS", "UNMATCHED", "EXACT_DUPLICATE", "RAW_LABEL_CONFLICT",
                "DUPLICATE_SOURCE_ID", "CANONICAL_COLLISION", "CANONICAL_REPEAT", "EMPTY_CANONICAL",
                "RAW_CROSS_SPLIT_OVERLAP") if stats[event]]
    result = "BLOCKED" if blockers else "PASS"
    labels = Counter(row["label_id"] for row in rows)
    unique = len({row["source_id"] for row in rows if row["source_id"]})
    lines = ["# C5-B Targeted · Đối chiếu source ID cho canonical DEV", "",
             f"**{result}** · " + ("CSV giữ toàn bộ canonical DEV. Ranking đang chờ xử lý các sự kiện trong ledger."
                                      if blockers else "Đủ source ID chính xác và đạt các kiểm tra integrity."), "",
             "| Chỉ số | Giá trị |", "| --- | ---: |", f"| Dòng input / output | {count} / {count} |",
             *[f"| {name} (`{i}`) | {labels[str(i)]} |" for i, name in c1.LABELS.items()],
             f"| Match chính xác với một source ID | {stats['MATCHED']} |",
             f"| Unmatched | {stats['UNMATCHED']} |", f"| Ambiguous | {stats['AMBIGUOUS']} |",
             f"| Source ID duy nhất đã gắn | {unique} |"]
    for event, title in (("EXACT_DUPLICATE", "Duplicate nguyên văn theo ba trường"),
                         ("RAW_LABEL_CONFLICT", "Raw text trùng nhưng khác nhãn"),
                         ("DUPLICATE_SOURCE_ID", "Source ID bị lặp sau khi gắn"),
                         ("CANONICAL_COLLISION", "Canonical collision giữa các nguồn phân biệt được"),
                         ("CANONICAL_REPEAT", "Canonical lặp, chờ phân biệt ID"),
                         ("EMPTY_CANONICAL", "Canonical trống")):
        lines.append(f"| {title} | {stats[event]} nhóm, {stats[event+'_rows']} dòng |")
    lines.extend(["", "## Nguồn xác minh", "",
                  f"- Input `{input_spec['path']}` · SHA-256 `{input_spec['sha256']}`.",
                  f"- Output `{output_spec['path']}` · SHA-256 `{output_spec['sha256']}`.",
                  f"- Original DEV C1 V2 (`validation`, {frozen['rows']} dòng) · CSV frozen SHA-256 "
                  f"`{frozen['csv_sha256']}` · ordered records SHA-256 `{frozen['canonical_row_sha256']}`.",
                  f"- Bản local đã xác minh `{frozen['local_input']['path']}` · SHA-256 `{frozen['local_input']['sha256']}`.",
                  "", "Match dùng duy nhất cặp exact `(free_text, label_id)` theo biểu diễn đã hash của C1. "
                  "ID lấy từ ledger DEV đã đối chiếu đủ với index và source hash của Original DEV. "
                  "So sánh CSV đọc lại xác nhận ba trường gốc và thứ tự bản ghi giống hệt input. "
                  "Cột `input_record_numbers` trong ledger đếm bản ghi từ 1 sau header.", "",
                  "## Chứng cứ loại và các điểm cần nhóm quyết định", ""])
    absent = [json.loads(row["source_ids"])[0] for row in ledger if row["event"] == "FROZEN_LABEL_CONFLICT_ABSENT"]
    if absent:
        lines.append(f"- Original DEV và ledger cũ xác nhận conflict tại {', '.join(f'`{sid}`' for sid in absent)}. "
                     "Cả hai cặp raw text/nhãn đều vắng mặt trong đầu vào hiện tại. Chưa tìm thấy bản 2.652 dòng để kiểm chứng lịch sử loại.")
    if stats["AMBIGUOUS"] or stats["UNMATCHED"]:
        lines.append("- Nhóm cần lineage từ bản Tín dùng trước khi bỏ ID hoặc bảng mapping có provenance để xử lý các dòng còn trống ID. "
                     "Ledger cũ có đại diện được chọn cho pool 2.248 dòng. Chưa có bằng chứng Tín dùng đúng pool hoặc chọn cùng các đại diện.")
    if any(stats[event] for event in ("EXACT_DUPLICATE", "RAW_LABEL_CONFLICT", "DUPLICATE_SOURCE_ID",
                                      "CANONICAL_COLLISION", "CANONICAL_REPEAT")):
        lines.append("- Nhóm quyết định cách xử lý từng nhóm duplicate/collision trong ledger. Mọi dòng vẫn được giữ trong CSV.")
    if stats["RAW_CROSS_SPLIT_OVERLAP"]:
        lines.append(f"- Ledger overlap trước đó xác nhận {stats['RAW_CROSS_SPLIT_OVERLAP']} bản ghi hiện tại còn trùng "
                     f"raw text với TRAIN hoặc TEST ({stats['RAW_OVERLAP_TRAIN']} TRAIN, {stats['RAW_OVERLAP_TEST']} TEST, "
                     f"{stats['RAW_OVERLAP_BOTH']} trùng cả hai), theo so khớp exact hoặc kỹ thuật. "
                     "Kết quả khác với mô tả đầu vào đã hết overlap. Nhóm cần quyết định phạm vi loại trước ranking.")
    if not blockers:
        lines.extend(["", "## Kế hoạch sau PASS", "",
                      "Sinh single-position `k=1` trên DEV cho bảy phenomena, giữ SEP/LEET/MASK và SPLIT/MERGE là subtype. "
                      "Dùng ba baseline C1 frozen để so sánh Macro-F1 trên cùng source set canonical/perturbed theo phenomenon. "
                      "Xếp Top 3 theo kết quả DEV, độc lập với metrics/predictions C3 TEST."])
    return result, "\n".join([*lines, ""])


def main():
    default = BASE / INPUT_NAME
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=default if default.is_file() else INTERIM / INPUT_NAME)
    parser.add_argument("--run-id", default="20261119_c5b_dev_source_reconciliation_v1")
    args = parser.parse_args()
    if not args.run_id.isascii() or not args.run_id.replace("_", "").isalnum():
        parser.error("Run ID must use ASCII letters, digits and underscores")
    dest = BASE / args.run_id
    if dest.exists():
        raise FileExistsError(dest)
    payload = args.input.read_bytes()
    rows = csv_records(payload, FIELDS)
    if len(rows) != EXPECTED_ROWS or any(row["label_id"] not in {"0", "1", "2"} for row in rows):
        raise ValueError("Input must contain 2,650 data records with C1 label IDs 0, 1 or 2")
    sources, verified, evidence = load_authority()
    output, ledger, stats = reconcile(rows, sources)
    if len(output) != len(rows) or stats["MATCHED"] + stats["AMBIGUOUS"] + stats["UNMATCHED"] != len(rows):
        raise ValueError("Reconciliation row accounting failed")
    for original, assigned in zip(rows, output, strict=True):
        sid = assigned["source_id"]
        if any(original[key] != assigned[key] for key in FIELDS) or (
            sid and any(assigned[key] != sources[sid][key] for key in FIELDS[:2])
        ):
            raise ValueError("Source match or input field changed")
    BASE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".reconcile-dev-", dir=BASE) as directory:
        stage = Path(directory) / "artifacts"
        stage.mkdir()
        output_path = stage / "c5b_canonical_dev_with_source_id.csv"
        write_csv(output_path, OUTPUT_FIELDS, output)
        write_csv(stage / "c5b_dev_exclusion_ledger.csv", LEDGER_FIELDS, ledger)
        input_spec = c1.descriptor(args.input, payload)
        output_spec = c1.descriptor(dest / output_path.name, output_path.read_bytes())
        result, report = matching_report(input_spec, output_spec, verified["splits"]["validation"], output, ledger, stats)
        (stage / "c5b_dev_source_matching_report.md").write_text(report, encoding="utf8", newline="\n")
        for path, digest in {args.input: input_spec["sha256"], **evidence}.items():
            c1.pinned(path.read_bytes(), digest, str(path))
        stage.rename(dest)
    print(f"{result}: {stats['MATCHED']} matched, {stats['UNMATCHED']} unmatched, {stats['AMBIGUOUS']} ambiguous")
    print(dest)


if __name__ == "__main__":
    main()
