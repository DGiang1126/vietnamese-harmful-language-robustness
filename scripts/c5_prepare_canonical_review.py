"""Prepare a versioned C5 human review batch from preliminary discovery v2."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data import c5_canonical_review as review
from src.data import c5_train_candidates as discovery

MANIFEST_SHA = "073573ac1d3dfef8d65fbec5fa2548e53172eca900ba183da4f0f46d34fb6553"
BASIS_FILES = {
    "c5_train_candidate_pool.csv", "c5_preliminary_eligibility_audit.csv",
    "c5_candidate_review_queue.csv", "c5_candidate_summary.md",
}
WORKBOOKS = {
    "elongation_target_review_final.xlsx": "49fed7b4669e7dd7fe837fe197daaa74cfa225306a333f9f80489c828c28d7a6",
    "spacing_target_review_final.xlsx": "76bafe3a8da96ce46ece872f6a216e92726e0dbe2ed9bd3ebfc89b2f3bea8076",
    "obfuscation_target_review.xlsx": "cc239cc0fb95374575c7e42a243549aafee5101410679026f3bc9a71456c5c5e",
    "obfuscation_target_expansion_batch1.xlsx": "f34115941f1c384ab5ac2439fd9afa5557abb787d3c490df71901b70fdd59d61",
    "leet_char_mapping_review.xlsx": "cc3417c9f63510ee5be7f67d35425a06d7867e7ec7a6f0dd5581364c3bf7c3fb",
}
TC_AUTHORITY = "data/manifests/g2/tc_abb_candidate_authority_v4.json"
LEDGER_FIELDS = (
    "source_id", "split", "label_id", "source_hash", "source_disposition", "split_overlap",
    "train_exact_peer_count", "train_technical_peer_count", "technical_duplicate_group_sha256",
    "duplicate_representative_id", "structural_phenomena", "lexical_diagnostic_phenomena",
    "lexical_provenance_status", "detector_hold_phenomena", "review_flags",
)
SHORTLIST_FIELDS = (
    "review_order", "source_id", "split", "label_id", "label", "source_hash",
    "focus_phenomenon", "focus_scope", "focus_subtype", "review_pass", "length_band",
    "distinct_focus_surfaces", "candidate_phenomena", "structural_phenomena",
    "lexical_diagnostic_phenomena", "detector_hold_phenomena", "source_disposition",
    "review_flags", "review_status",
)
TEMPLATE_FIELDS = (
    "review_order", "source_id", "split", "label_id", "label", "source_hash", "original_text",
    "proposed_canonical", "proposal_evidence", "focus_phenomenon", "focus_scope", "focus_subtype",
    "candidate_phenomena", "structural_phenomena", "lexical_diagnostic_phenomena",
    "detector_hold_phenomena", "review_flags", "notes", "reviewer_canonical",
    "reviewer", "reviewer_notes", "meaning_check", "label_check", "review_status",
)
ARTIFACTS = {
    "ledger": ("c5_candidate_exclusion_hold_ledger.csv", LEDGER_FIELDS),
    "shortlist": ("c5_priority_review_shortlist.csv", SHORTLIST_FIELDS),
    "template": ("c5_human_canonical_review_template.csv", TEMPLATE_FIELDS),
}


def source_scope(by_ph: dict) -> dict:
    def listed(predicate):
        return discovery.compact([ph for ph in discovery.PHENOMENA if ph in by_ph and predicate(by_ph[ph])])

    return dict(
        candidate_phenomena=listed(lambda hit: True),
        structural_phenomena=listed(lambda hit: discovery.STRUCTURAL in hit.scopes),
        lexical_diagnostic_phenomena=listed(lambda hit: discovery.DIAGNOSTIC in hit.scopes),
        detector_hold_phenomena=listed(lambda hit: hit.detector_holds),
    )


def review_artifacts(sources, hits, flags, dispositions, selection):
    data = {name: [] for name in ARTIFACTS}
    for sid, source in sources.items():
        status, representative = dispositions[sid]
        scopes = source_scope(hits.get(sid, {}))
        has_lexical = scopes["lexical_diagnostic_phenomena"] != "[]"
        if status == "AVAILABLE" and not has_lexical and scopes["detector_hold_phenomena"] == "[]":
            continue
        data["ledger"].append(dict(
            source_id=sid, split="TRAIN", label_id=source["label_id"], source_hash=source["source_hash"],
            source_disposition=status, split_overlap=discovery.compact(source["split_overlap"]),
            train_exact_peer_count=source["train_exact_peer_count"],
            train_technical_peer_count=source["train_technical_peer_count"],
            technical_duplicate_group_sha256=(
                discovery.sha(source["scan_text"].encode("utf-8")) if source["train_technical_peer_count"] else ""),
            duplicate_representative_id=representative,
            lexical_provenance_status="BLOCKED" if has_lexical else "",
            review_flags=discovery.compact(flags[sid]),
            **{key: value for key, value in scopes.items() if key != "candidate_phenomena"},
        ))
    for order, selected in enumerate(selection, 1):
        sid = selected["source_id"]
        source = sources[sid]
        primary_diagnostic = selected["focus_scope"] == discovery.DIAGNOSTIC
        item = dict(
            selected, review_order=order, split=source["split"], label_id=source["label_id"],
            label=discovery.LABELS[source["label_id"]], source_hash=source["source_hash"],
            source_disposition=dispositions[sid][0], review_status=review.PENDING,
            review_flags=discovery.compact(flags[sid]), **source_scope(hits[sid]),
        )
        data["shortlist"].append(item)
        template = dict(
            item, original_text=source["original_text"], proposed_canonical="", proposal_evidence="",
            notes=("Rà soát chẩn đoán. Nguồn được chọn theo hit lexical đang BLOCKED."
                   if primary_diagnostic else "Rà soát canonical theo hit structural trên TRAIN."),
            reviewer_canonical="", reviewer="", reviewer_notes="", meaning_check="", label_check="",
        )
        data["template"].append({key: template[key] for key in TEMPLATE_FIELDS})
    return data


def read_basis(basis: Path):
    manifest_path = basis / "c5_input_manifest.json"
    payload = discovery.pinned(manifest_path.read_bytes(), MANIFEST_SHA, "preliminary discovery v2 manifest")
    manifest = json.loads(payload)
    if (set(manifest["outputs"]) != BASIS_FILES or manifest["training_data_authorized"]
            or manifest["schema"] != "c5-preliminary-train-discovery-v1"
            or manifest["candidate_position_schema"]["spans"] != list(discovery.POSITION_FIELDS)
            or manifest["candidate_position_schema"]["rules"] != list(discovery.RULE_FIELDS)):
        raise ValueError("Unexpected preliminary discovery contract")
    pins = {manifest_path: MANIFEST_SHA}
    for name, info in manifest["outputs"].items():
        asset = basis / name
        if asset.stat().st_size != info["bytes"] or review.file_sha(asset) != info["sha256"]:
            raise ValueError(f"Invalid preliminary artifact: {name}")
        pins[asset] = info["sha256"]
    if "# C5 preliminary TRAIN candidate discovery" not in (basis / "c5_candidate_summary.md").read_text(encoding="utf-8"):
        raise ValueError("Unexpected preliminary summary")
    bundle = Path(manifest["c1_v2"]["dataset_manifest"]["path"]).parents[2]
    train, dev, test, verified = discovery.verify_inputs(bundle, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    if manifest["c1_v2"] != verified:
        raise ValueError("Current C1 V2 input lineage differs from preliminary run")
    for split in verified["splits"].values():
        pins[Path(split["local_input"]["path"])] = split["local_input"]["sha256"]
    return manifest, discovery.prepare_train(train, dev, test, verified), pins


def audit_provenance(manifest: dict, wave2: Path) -> tuple[dict, dict]:
    resources = [TC_AUTHORITY, *(f"configs/perturbations/{name}" for name in discovery.RESOURCES)]
    pins = {ROOT / name: manifest["repo_file_pins"][name] for name in resources}
    pins.update({ROOT / "data/interim" / name: value for name, value in WORKBOOKS.items()})
    pins[wave2] = "2a62010dbecc845db24918e04ddc8002bac865f43b227a9db2405b52b8d69d5e"
    verify_files(pins)
    identities = json.loads((ROOT / TC_AUTHORITY).read_bytes())["resources"]
    grouped = {name: dict(Counter(i.get("C5_view", "UNSPECIFIED") for i in info["identities"]))
               for name, info in identities.items()}
    with wave2.open(encoding="utf-8-sig", newline="") as handle:
        primary = Counter(row["primary_source_record_id"].split("_")[0] for row in csv.DictReader(handle))
    if (grouped != {"teencode": {"UNSPECIFIED": 32},
                    "abbreviation": {"UNSPECIFIED": 100, "C5_TEST_INFORMED": 28, "C5_PROVENANCE_UNKNOWN": 7}}
            or primary != {"train": 23, "dev": 3, "test": 5}):
        raise ValueError("Historical provenance tally differs from the evidence reviewed")
    return {"tc_abb_v4_identity_c5_view": grouped, "elongation_wave2_primary_split": dict(primary),
            "status": {key: "BLOCKED" for key in
                       ("teencode", "abbreviation", "elongation", "obfuscation", "spacing_merge")}}, pins


def verify_files(pins: dict):
    for path, checksum in pins.items():
        if review.file_sha(path) != checksum:
            raise ValueError(f"File does not match its evidence hash: {path}")


MERGE_CONTRACT = """# Quy tắc ghép canonical TRAIN với Small-LexNormViHSD

**PENDING** · Chờ gói bàn giao của Tín và review theo ngữ cảnh. Lần chuẩn bị này giữ trống mọi đề xuất canonical.

1. Ghi URL hoặc nơi lưu gói, commit hoặc version, SHA-256 file, split gốc Small-LexNorm,
   record ID gốc, phương pháp nối, span và căn cứ chuẩn hóa. Chỉ tiếp nhận record từ split
   TRAIN của gói Small-LexNorm có đối chiếu được tới Original ViHSD TRAIN của C1 V2.
2. Khóa nối là `(frozen_train_csv_sha256, split, source_id, source_hash, label_id)`.
   `source_id = train_%06d` theo **index 0-based** C1 V2. Tái tính `source_hash` từ
   `[index, original_text, label_id]` theo compact UTF-8 JSON. Kiểm tra chuỗi gốc nguyên văn
   và nhãn với C1. Giữ external record ID ở cột riêng. Nếu text của gói bàn giao đã được
   token hóa, yêu cầu crosswalk có bằng chứng căn chỉnh tới đúng chuỗi gốc và index.
   ID số, thứ tự dòng, cùng nhãn, text gần giống hoặc collapse khoảng trắng chỉ hỗ trợ dò ứng viên.
3. Kiểm tra lại exclusion/hold ledger và các bản sao theo text kỹ thuật trước khi đưa vào review.
   Ghi riêng UNKNOWN_ID, SPLIT_MISMATCH, LABEL_MISMATCH, SOURCE_HASH_MISMATCH và
   AMBIGUOUS_ALIGNMENT. Giữ hồ sơ nguồn và nhãn frozen cho từng xung đột. Một nguồn trong
   hàng chẩn đoán lexical chỉ được xét cho C5 theo quy trình chọn độc lập.
4. Một khóa có nhiều record cùng canonical nguyên văn được gộp bằng chứng, giữ tất cả record ID.
   Hai canonical khác nhau, hoặc canonical của người review khác bản của Tín, đi vào
   `HOLD_CANONICAL_CONFLICT` để nhóm adjudicate. Ưu tiên review theo nguồn,
   giữ mọi proposal và provenance cho đến khi nhóm chốt. Lưu quyết định kèm reviewer.
5. Với nguồn ngoài shortlist, kiểm tra theo cùng khóa trên toàn bộ frozen TRAIN trước khi thêm.
   Với nguồn đã có review, giữ nguyên lịch sử review và thêm đề xuất như một phiên bản mới.
   Sau khi có canonical, kiểm tra lại va chạm DEV/TEST, duplicate/conflicting label trên
   canonical, và nếu sử dụng, đối chiếu với canonical frozen C3 ở chế độ audit-only.
   Đánh giá theo ngữ cảnh về nghĩa, đối tượng, sắc thái, harmful cues và nhãn. Chỉ Giang/nhóm
   xác nhận trạng thái human. Canonical đủ bằng chứng là điều kiện để đo eligibility về sau.

Bản xuất lịch sử `small_lexnorm_sentence_reference.csv` chỉ có text gốc, text normalized và
nhãn, chứa cả train/test Small-LexNorm. Cần gói bàn giao có split và crosswalk cấp record để
ghép theo khóa ở trên.
"""


def triage_report(data, metrics, statuses, counts):
    selected = data["shortlist"]
    structural = sum(row["focus_scope"] == discovery.STRUCTURAL for row in selected)
    lines = [
        "# C5 Canonical Review Preparation",
        "",
        f"**DONE** · Đối chiếu SHA-256 của năm artifact 20261119_v2, tái xác minh C1 V2 và "
        f"đối chiếu pool, 21 ô audit, review queue. Shortlist có **{len(selected)} nguồn TRAIN**, "
        f"gồm **{structural}** structural và **{len(selected) - structural}** chẩn đoán lexical theo mục đích chọn.",
        "",
        "**IN PROGRESS** · Tín đang chuẩn bị Small-LexNormViHSD theo phân công.",
        "",
        "**BLOCKED** · Cả năm tài nguyên lexical của lần quét chưa có căn cứ dùng độc lập với C3 Test "
        "trong C5. MERGE nội từ còn cần chạy và xác minh phân đoạn trên canonical TRAIN đã review.",
        "",
        "**PENDING** · Human review, ghép gói của Tín, xử lý bất đồng và kiểm tra văn bản "
        "canonical với held-out. Official Coverage, augmentation budget và sinh dữ liệu thuộc các bước sau.",
        "",
        "## Triage nguồn",
        "",
        "Kiểm tra trên toàn bộ Original TRAIN. Đối chiếu DEV/TEST theo văn bản gốc hoặc sau technical "
        "preprocessing của lần quét, có phân biệt chữ hoa/thường. Ledger chỉ giữ số lần trùng và số nhãn khác "
        "từ DEV/TEST. Duplicate trong TRAIN được nhóm theo scan text. Nhãn và dòng frozen giữ nguyên.",
        "",
        "| Quyết định ở cấp nguồn | Số nguồn |",
        "| --- | ---: |",
    ]
    lines.extend(f"| {status} | {n:,} |" for status, n in sorted(statuses.items()))
    lines += [
        "",
        f"Ledger có **{len(data['ledger']):,} dòng TRAIN**. Các cờ có thể giao nhau. "
        f"Trùng TEST **{counts['TEST_TEXT_OVERLAP']:,}**, trùng DEV **{counts['DEV_TEXT_OVERLAP']:,}**, "
        f"trùng text trong TRAIN và khác nhãn **{counts['TRAIN_TEXT_LABEL_CONFLICT']:,}**. "
        f"Nhóm duplicate chính xác có **{counts['TRAIN_EXACT_DUPLICATE_TEXT']:,} nguồn**. "
        f"Thêm **{counts['TRAIN_TECHNICAL_DUPLICATE_TEXT']:,} nguồn** có ít nhất một peer mới sau tiền xử lý "
        f"(có thể đã có peer chính xác). Có **{counts['DETECTOR_AMBIGUITY_OR_HOLD']:,} nguồn** mang cờ detector.",
        "",
        "Thứ tự quyết định là loại overlap, loại dòng trống, hold label conflict, hold ký tự điều khiển/khoảng trắng "
        "bất thường, rồi triage duplicate cùng nhãn. Với nhóm duplicate còn nguồn có thể review, ưu tiên nguyên văn "
        "bằng scan text rồi source ID nhỏ nhất. Các peer còn lại giữ để đối chiếu. Cờ lexical BLOCKED ở cấp hit "
        "không làm mất hit structural khác trên cùng nguồn. Lượt này kiểm tra exact/technical equality. Near-duplicate "
        "và va chạm phát sinh sau canonicalization vẫn cần kiểm tra trước Official Coverage.",
        "",
        "## Cách chọn shortlist",
        "",
        "Đợt review giới hạn 5 nguồn chính cho mỗi nhãn × phenomenon, tổng tối đa 105. Spacing dành "
        "4 slot cho SPLIT và 1 slot cho MERGE chẩn đoán ở mỗi nhãn. Đây là cỡ batch để nhóm review. "
        "Mỗi nguồn có một mục đích chọn chính và giữ danh sách các hit phụ. Phần structural được chọn trước, "
        "dựa trên tín hiệu structural và các cờ ở cấp nguồn. Lượt lexical chỉ dành cho chẩn đoán. "
        "Một nguồn được chọn theo lexical cần được chọn lại theo bằng chứng độc lập trước khi đưa vào C5.",
        "",
        "Chỉ xét những vị trí có tín hiệu cơ học và bỏ rule ghi case-pending hoặc final-base repetition ambiguity. "
        "Trong từng lượt, ưu tiên strata có ít ứng viên an toàn hơn. Mỗi stratum lấy tối đa một nguồn mỗi lượt, "
        "không lặp ID hoặc nhóm duplicate. Ưu tiên nguồn không mang vai trò đại diện duplicate, dải độ dài "
        "ít xuất hiện trong stratum (1–8, 9–24, ≥25 đơn vị tách bằng khoảng trắng), rồi bề mặt ở vị trí hit "
        f"chưa xuất hiện trong stratum. Cuối cùng dùng SHA-256 với seed `{review.SEED}`, stratum, source ID. "
        "Đa dạng này dựa trên độ dài và bề mặt. Các số dưới đây mô tả batch review.",
        "",
        "| Phenomenon | Scope | Subtype | Nhãn | Nguồn có thể chọn | Đã chọn | Dải độ dài | Bề mặt phân biệt |",
        "| --- | --- | --- | --- | ---: | ---: | --- | ---: |",
    ]
    for row in metrics:
        lane = "structural" if row["scope"] == discovery.STRUCTURAL else "lexical diagnostic"
        bands = ", ".join(f"{band}={count}" for band, count in row["length_bands"].items())
        lines.append(f"| {row['phenomenon']} | {lane} | {row['subtype'] or '—'} | "
                     f"{discovery.LABELS[row['label_id']]} | {row['available']:,} | "
                     f"{row['selected']}/{row['target']} | {bands} | {row['distinct_surface_count']} |")
    lines += [
        "",
        "## Audit nguồn tài nguyên lexical",
        "",
        "Hash exact artifacts và workbook được đối chiếu. Nguồn cơ sở của mapping và cách chọn vào "
        "allowlist phải được kiểm tra riêng. Vị trí trên TRAIN chỉ xác nhận detector tìm thấy bề mặt.",
        "",
        "| Tài nguyên | Trạng thái | Chứng cứ và điểm thiếu |",
        "| --- | --- | --- |",
        "| Teencode v4 | BLOCKED | Authority v4 có 32 identity (7 v1, 18 Wave1, 7 Wave2). "
        "C5_view trống cho cả 32. Có lineage G2 và evidence refs lịch sử, chưa có hồ sơ chọn Train-only "
        "theo identity. Xem authority v4 và hồ sơ READY35/Wave2. |",
        "| Abbreviation v4 | BLOCKED | Authority v4 có 135 identity. 28 ghi C5_TEST_INFORMED, 7 ghi "
        "C5_PROVENANCE_UNKNOWN, 100 kế thừa chưa khai báo C5_view. Bằng chứng Small-LexNorm train của "
        "một số cặp không xóa bước chọn từ pool Test. Xem authority v4 và hồ sơ READY35. |",
        "| Elongation EL51 | BLOCKED | Method của EL20 sử dụng ViLexNorm ViHSD-relevant, lọc theo "
        "Draft TEST. 31 target Wave2 có primary source 23 TRAIN, 3 DEV, 5 TEST. "
        "Tách lại selection và xác minh lineage trước khi dùng subset TRAIN. Giữ ngoại lệ V2_VLN_PAIR_000140. |",
        "| Obfuscation v2 | BLOCKED | Seed dùng ViLexNorm ViHSD-relevant và context từ Draft TEST. "
        "Batch mở rộng có ViHOS, dùng ViHSD relevance trong xếp hạng và kế thừa trạng thái seed. "
        "Kho ký tự LEET có nguồn ViLexNorm chưa lọc theo ViHSD, song điều này chưa xác nhận independence "
        "của target allowlist hoặc đầy đủ lineage cấp split. |",
        "| Spacing MERGE v1 | BLOCKED | Method của workbook MERGE lấy từ ViLexNorm ViHSD-relevant. "
        "Ba span lịch sử xuất phát từ pool đã lọc bằng Draft TEST. MERGE nội từ bằng segmenter là một đường riêng. |",
        "",
        "Giang cần chốt phạm vi tài nguyên Train-only cho từng phenomenon còn BLOCKED, kèm revision/hash, "
        "bằng chứng cấp record và log cách chọn độc lập với Test. Nếu lấy lại từ upstream, chạy chọn mới trên "
        "TRAIN và review lại các identity liên quan. Với overlap, giữ nguyên frozen splits và để ngoài review shortlist. "
        "Khi có nhu cầu phục hồi nhóm conflict/hold, cần quyết định của reviewer có lưu lý do.",
        "",
        "Nguồn đối chiếu gồm `data/manifests/g2/tc_abb_candidate_authority_v4.json`, "
        "`docs/releases/G2_TC_ABB_READY35_CANDIDATE_V4.md`, `scripts/06_filter_vilexnorm_by_vihsd.py`, "
        "tab Method của các workbook EL/Spacing/OBF và `EL_WAVE2_32_APPROVED_LEXICAL_CANDIDATES.csv`. "
        "Xem QA receipt để lấy đường dẫn và hash exact files.",
        "",
        "## Handoff review",
        "",
        "Template giữ text gốc nguyên văn. `proposed_canonical` và `proposal_evidence` để trống vì chưa có "
        "evidence canonical cấp câu gắn đủ với khóa frozen TRAIN của shortlist. Tiền xử lý kỹ thuật và detector "
        "hits chỉ hỗ trợ triage. Nhóm ghi canonical, căn cứ, người review, notes, kiểm tra nghĩa và nhãn trong "
        "các cột reviewer. Mọi dòng bắt đầu ở `PENDING_REVIEW`. Khi nhập CSV vào spreadsheet, đặt các cột "
        "text và ID ở dạng Text để giữ nguyên nội dung. Xem [quy tắc ghép Small-LexNorm](c5_small_lexnorm_merge_contract.md).",
        "",
    ]
    return "\n".join(lines)


def publish(output, data, metrics, statuses, counts, provenance, pins):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".c5-review-") as tmp:
        stage = Path(tmp) / output.name
        stage.mkdir()
        for kind, (name, fields) in ARTIFACTS.items():
            path = stage / name
            with path.open("w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(data[kind])
            expected = [{col: str(row[col]) for col in fields} for row in data[kind]]
            if list(review.csv_rows(path, fields)) != expected:
                raise ValueError(f"CSV schema or Unicode round-trip mismatch: {name}")
        (stage / "c5_canonical_review_triage_summary.md").write_text(
            triage_report(data, metrics, statuses, counts), encoding="utf-8", newline="\n")
        (stage / "c5_small_lexnorm_merge_contract.md").write_text(MERGE_CONTRACT, encoding="utf-8", newline="\n")
        verify_files(pins)
        receipt = {
            "schema": "c5-canonical-review-preparation-v1", "status": "PASS",
            "checks": ["preliminary_artifact_hashes", "frozen_c1_split_hashes", "full_lineage",
                       "21_strata_reconciliation", "queue_reconciliation", "scope_isolation",
                       "selection_order_independence", "shortlist_safety_and_position",
                       "pending_review_fields", "csv_round_trip", "read_only_input_recheck"],
            "scope": "human_canonical_review_preparation",
            "seed": review.SEED, "routed_sources": dict(statuses), "source_reason_counts": dict(counts),
            "row_counts": {name: len(rows) for name, rows in data.items()},
            "selection_strata": metrics, "lexical_provenance": provenance,
            "inputs_sha256": {path.resolve().as_posix(): sha for path, sha in pins.items()},
            "outputs_sha256": {p.name: review.file_sha(p) for p in sorted(stage.iterdir())},
        }
        (stage / "c5_canonical_review_qa.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        if output.exists():
            raise FileExistsError(output)
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--basis", type=Path, default=ROOT / "data/interim/c5_preparation/20261119_v2")
    parser.add_argument("--wave2-evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    manifest, sources, pins = read_basis(args.basis)
    provenance, evidence_pins = audit_provenance(manifest, args.wave2_evidence)
    pins.update(evidence_pins)
    for name in ("scripts/c5_prepare_canonical_review.py", "src/data/c5_canonical_review.py",
                 "src/data/c5_train_candidates.py", "docs/canonicalization_guidelines.md",
                 "docs/releases/G2_TC_ABB_READY35_CANDIDATE_V4.md", "scripts/06_filter_vilexnorm_by_vihsd.py"):
        path = ROOT / name
        pins[path] = review.file_sha(path)
    print("Verified preliminary files, all C1 V2 splits and lexical evidence pins", flush=True)
    hits, flags = review.indexed_hits(args.basis, sources, manifest)
    dispositions = review.dispositions(sources)
    selection, metrics = review.make_shortlist(sources, hits, dispositions)
    repeated, _ = review.make_shortlist(sources, dict(reversed(list(hits.items()))), dispositions)
    structural_only = {
        sid: {ph: review.Hit(
            {discovery.STRUCTURAL},
            {key: values for key, values in hit.positions.items() if key[0] == discovery.STRUCTURAL},
        ) for ph, hit in by_ph.items() if discovery.STRUCTURAL in hit.scopes}
        for sid, by_ph in hits.items()
    }
    structural, _ = review.make_shortlist(sources, structural_only, dispositions)
    structural = [row for row in structural if row["focus_scope"] == discovery.STRUCTURAL]
    if (selection != repeated
            or structural != [row for row in selection if row["focus_scope"] == discovery.STRUCTURAL]):
        raise ValueError("Ordering or structural-isolation regression")
    data = review_artifacts(sources, hits, flags, dispositions, selection)
    ids = [row["source_id"] for row in selection]
    if (len(set(ids)) != len(ids) or len({sources[sid]["scan_text"] for sid in ids}) != len(ids)
            or any(sources[sid]["split_overlap"] or dispositions[sid][0] not in review.SAFE_DISPOSITIONS for sid in ids)
            or any(not hits[row["source_id"]][row["focus_phenomenon"]].positions.get(
                (row["focus_scope"], row["focus_subtype"])) for row in selection)
            or any(row["selected"] != row["target"] for row in metrics)
            or any(row["review_status"] != review.PENDING or row["proposed_canonical"] or row["proposal_evidence"]
                   for row in data["template"])):
        raise ValueError("Shortlist safety, strata or review template mismatch")
    statuses = Counter(status for status, _ in dispositions.values())
    counts = Counter(flag for reason_list in flags.values() for flag in reason_list)
    publish(output, data, metrics, statuses, counts, provenance, pins)
    print(f"Saved {len(ids)} review sources and {len(data['ledger'])} ledger rows to {output}", flush=True)


if __name__ == "__main__":
    main()
