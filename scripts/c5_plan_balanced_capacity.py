"""Filter the canonical C5-A source pool and plan Balanced augmentation quotas."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import c5_audit_coverage as previous
from src.data import c5_balanced_capacity as plan
from src.data import c5_canonical_review as review
from src.data import c5_coverage as coverage
from src.data import c5_train_candidates as c5

AUDIT = ROOT / "data/interim/c5_coverage/20261119_c5_train_coverage_v1"
AUDIT_SHA = "cd2d80595d59741dee30eaba915394e10b8dbac6a9851401c5b1db7613469497"
REVIEW = ROOT / "data/interim/c5_preparation/20261119_canonical_review_v1"
REVIEW_SHA = "65a88c5dc22cbdd249fea4be21ed1f0e8648514e5444b99cd23a43f78501286e"
# These review notes apply only to the six exact source hashes and two canonicals
# inspected for this run. A changed group defaults to HOLD.
COLLISION_NOTES = {
    "0d33fe7028e5c431fc3d44015dce10f3493333c44f6c43f4ab7c28a037c6ac9c": (
        "Cùng lời đáp đồng ý và cách gọi anh. Đc/đc là được, a là anh trong lời gọi, "
        "oi/ui/ưiiiii là cách viết hoặc kéo dài ơi. Không có thay đổi đối tượng, nghĩa chính hoặc nhãn CLEAN."
    ),
    "41847cda0c61e7827787032277399bbad7e9ba1c76636fc93a1b65c50e98ae52": (
        "Cùng nhận xét hợp lí và lời gọi anh. Khác hoa/thường và số ký tự kéo dài trong lời gọi ơi. "
        "Không có thay đổi đối tượng, nghĩa chính hoặc nhãn CLEAN."
    ),
}


def pin(path, checksum, pins):
    if review.file_sha(path) != checksum:
        raise ValueError(f"SHA-256 mismatch: {path}")
    pins[path] = checksum


def verify_prep(pins, full_path, simple_path):
    path = AUDIT / "c5_coverage_manifest.json"
    pin(path, AUDIT_SHA, pins)
    manifest = json.loads(path.read_bytes())
    for name, checksum in manifest["output_sha256"].items():
        pin(AUDIT / name, checksum, pins)
    by_name = {Path(item["path"]).name: item["sha256"] for item in manifest["inputs_and_implementation"]}
    pin(full_path, by_name["c5_full_train.csv"], pins)
    pin(simple_path, by_name["c5_simple_train.csv"], pins)
    prior, checked = previous.base_pins()
    pins.update((Path(item["path"]), item["sha256"]) for item in checked)
    bundle = Path(prior["c1_v2"]["dataset_manifest"]["path"]).parents[2]
    train, dev, test, c1 = c5.verify_inputs(bundle, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    if c1 != prior["c1_v2"] or len(train) != 24048:
        raise ValueError("C1 TRAIN provenance mismatch")
    pins.update((Path(split["local_input"]["path"]), split["local_input"]["sha256"]) for split in c1["splits"].values())
    pool_path = previous.PRIOR / "c5_train_candidate_pool.csv"
    pin(pool_path, prior["outputs"][pool_path.name]["sha256"], pins)
    path = REVIEW / "c5_canonical_review_qa.json"
    pin(path, REVIEW_SHA, pins)
    review_qa = json.loads(path.read_bytes())
    path = REVIEW / "c5_candidate_exclusion_hold_ledger.csv"
    pin(path, review_qa["outputs_sha256"][path.name], pins)
    return train, dev, test, c1


def filter_sources(full, simple, train):
    grouped = defaultdict(list)
    selected = {}
    all_rows = []
    blocked = []
    ledger = previous.load_csv(AUDIT / "c5_exclusion_hold_ledger.csv",
                               set(previous.CSV_SCHEMAS["c5_exclusion_hold_ledger.csv"]))
    for item in ledger:
        eid, sid = item["supplied_id"], item["source_id"]
        source = full[eid]
        row_index = int(item["source_row_index"])
        if (item["vihsd_id"] != f"Train:{row_index + 1}" or sid != f"train_{row_index:06d}"
                or train[row_index] != [row_index, source["free_text"], int(source["label"])]
                or any(source[key] != simple[eid][key] for key in ("free_text", "label", "label_normalized_text"))
                or c5.sha(source["label_normalized_text"].encode()) != item["canonical_sha256"]):
            raise ValueError(f"Source identity changed at {sid}")
        row = dict(
            item, source_row_index=row_index, label_id=int(item["label_id"]),
            original_text=source["free_text"], canonical=source["label_normalized_text"],
            overlap_targets=json.loads(item["overlap_targets"]), flags=json.loads(item["flags"]),
        )
        all_rows.append(row)
        if item["disposition"] == "DIAGNOSTIC_ONLY":
            selected[sid] = row
        elif item["disposition"] == "EXCLUDE":
            blocked.append(row)
        elif item["disposition"] == "HOLD_SOURCE":
            members = json.loads(item["collision_members"]).get("CANONICAL_COLLISION")
            if not members:
                raise ValueError("Unexpected HOLD reason in the pinned pre-coverage report")
            grouped[tuple(sorted(x["source_id"] for x in members))].append(row)
        else:
            raise ValueError(f"Unknown source disposition: {item['disposition']}")
    if len(all_rows) != len(full) or len(simple) != len(full) or len({r["source_id"] for r in all_rows}) != len(all_rows):
        raise ValueError("Pre-coverage source population mismatch")
    if any(tuple(sorted(r["source_id"] for r in group)) != ids for ids, group in grouped.items()):
        raise ValueError("Canonical collision member list mismatch")
    restored, decisions = plan.resolve_collisions(list(grouped.values()), COLLISION_NOTES)
    for group in grouped.values():
        for row in group:
            if row["source_id"] in restored:
                selected[row["source_id"]] = dict(row, disposition="DIAGNOSTIC_ONLY")
    if len({c5.technical_text(r["canonical"]) for r in selected.values()}) != len(selected):
        raise ValueError("Duplicate canonical key remained in filtered source pool")
    return selected, restored, decisions, blocked, all_rows


def current_capacity(selected, restored):
    caps = {sid: {} for sid in sorted(selected)}
    existing = set()
    audits = review.csv_rows(AUDIT / "c5_source_eligibility.csv",
                             previous.CSV_SCHEMAS["c5_source_eligibility.csv"])
    for row in audits:
        sid = row["source_id"]
        if sid not in caps or sid in restored:
            continue
        ph, label = row["phenomenon"], int(row["label_id"])
        if ((sid, ph) in existing or row["canonical_sha256"] != selected[sid]["canonical_sha256"]
                or label != selected[sid]["label_id"] or row["source_disposition"] != "DIAGNOSTIC_ONLY"):
            raise ValueError(f"Prior eligibility does not match retained source {sid}")
        existing.add((sid, ph))
        counts = json.loads(row["diagnostic_recipe_caps_by_k"])
        caps[sid].update({(ph, label, int(k)): n for k, n in counts.items() if n})
    if len(existing) != (len(selected) - len(restored)) * len(c5.PHENOMENA):
        raise ValueError("Incomplete cached eligibility")
    if restored:
        findings, _ = coverage.detection([selected[sid] for sid in restored], ROOT)
        for (sid, ph), positions in findings.items():
            profiles = coverage.count_recipes(positions)
            label = selected[sid]["label_id"]
            for k in coverage.KS:
                value = max((result["caps"][k] for result in profiles.values()), default=0)
                if value:
                    caps[sid][ph, label, k] = value
    return caps


def expansion_candidates(sources, all_rows, targets):
    statuses = review.dispositions(sources)
    previous_rows = list(review.csv_rows(REVIEW / "c5_candidate_exclusion_hold_ledger.csv",
                                         ("source_id", "split", "label_id", "source_hash", "source_disposition",
                                          "split_overlap", "train_exact_peer_count", "train_technical_peer_count",
                                          "technical_duplicate_group_sha256", "duplicate_representative_id",
                                          "structural_phenomena", "lexical_diagnostic_phenomena",
                                          "lexical_provenance_status", "detector_hold_phenomena", "review_flags")))
    recorded = {row["source_id"]: row["source_disposition"] for row in previous_rows}
    if (len(set(recorded)) != len(previous_rows)
            or any(recorded.get(sid, "AVAILABLE") != status for sid, (status, _) in statuses.items())):
        raise ValueError("TRAIN AVAILABLE audit no longer matches the source population")
    old_ids = {r["source_id"] for r in all_rows}
    old_texts = {c5.technical_text(r[key]) for r in all_rows for key in ("original_text", "canonical")}
    safe = {sid for sid, source in sources.items() if statuses[sid][0] == "AVAILABLE" and sid not in old_ids
            and source["scan_text"] not in old_texts}
    capacities = defaultdict(dict)
    evidence = defaultdict(dict)
    for row in review.csv_rows(previous.PRIOR / "c5_train_candidate_pool.csv", c5.POOL_FIELDS):
        sid, ph = row["source_id"], row["phenomenon"]
        if sid not in safe:
            continue
        source = sources[sid]
        review.verify_lineage(row, source)
        label = source["label_id"]
        counts, profiles = plan.raw_proxy(row)
        for k, count in counts.items():
            if count and targets[ph, label, k]:
                capacities[sid][ph, label, k] = count
                evidence[sid][ph, label, k] = {name: val["E"] for name, val in profiles.items() if val["caps"][k]}
    return capacities, evidence, len(safe)


def summarize_cells(targets, current, allocation, candidates, expansion):
    allocations = defaultdict(dict)
    for sid, assigned in allocation.items():
        for cell, n in assigned.items():
            allocations[cell][sid] = n
    expansion_counts = Counter()
    for assigned in expansion.values():
        expansion_counts.update(assigned)
    actual_sources, actual_cap = Counter(), Counter()
    raw_sources = Counter()
    for available in current.values():
        actual_sources.update(available.keys())
        actual_cap.update(available)
    for available in candidates.values():
        raw_sources.update(available.keys())
    cells = []
    for cell, target in targets.items():
        ph, label, k = cell
        got = sum(allocations[cell].values())
        deficit = target - got
        cells.append(dict(
            phenomenon=ph, label_id=label, label=c5.LABELS[label], k=k, target_quota=target,
            diagnostic_sources_feasible=actual_sources[cell], diagnostic_recipe_cap_standalone=actual_cap[cell],
            diagnostic_allocated=got, verified_allocated=0, verified_shortfall=target,
            diagnostic_shortfall=deficit, min_additional_sources_if_two_per_cell=(deficit + 1) // 2,
            available_train_proxy_sources=raw_sources[cell], shortlisted_proxy_slots=expansion_counts[cell],
            residual_proxy_shortfall=deficit - expansion_counts[cell],
            diagnostic_source_slots=c5.compact(allocations[cell]),
        ))
    return cells, raw_sources


def add_shortlist(assignments, evidence, sources, raw_sources, gaps):
    def rank(sid):
        return min((raw_sources[cell], -cell[2], -gaps[cell], cell) for cell in assignments[sid]) + (sid,)
    shortlist = []
    for i, sid in enumerate(sorted(assignments, key=rank), 1):
        source = sources[sid]
        choices = [dict(phenomenon=ph, label_id=label, k=k, proxy_slots=n, raw_profile_E=evidence[sid][ph, label, k],
                        target_cell_deficit=gaps[ph, label, k])
                   for (ph, label, k), n in sorted(assignments[sid].items())]
        shortlist.append(dict(
            review_order=i, source_id=sid, source_row_index=source["source_row_index"], split="TRAIN",
            label_id=source["label_id"], label=c5.LABELS[source["label_id"]], original_text=source["original_text"],
            source_hash=source["source_hash"], source_disposition="AVAILABLE",
            train_provenance=source["provenance"], suggested_cells=c5.compact(choices),
            proposed_canonical="", review_status="PENDING_REVIEW",
            reason="Ô còn thiếu và có đủ span kỹ thuật không giao nhau theo preliminary TRAIN audit.",
        ))
    return shortlist


def reports(selected, restored, decisions, blocked, cells, capacity, expansion, shortlist, safe_count, pins):
    deficit = plan.BUDGET - capacity
    lines = [
        "# C5-A Balanced · Capacity Planning",
        "",
        f"**Source filtering PASS** · {len(selected)} nguồn canonical TRAIN, gồm {len(restored)} đại diện collision. "
        f"{len(blocked)} nguồn EXCLUDE do canonical trùng frozen DEV/TEST. "
        f"{sum(r['disposition'] == 'MERGED_ALIAS' for r in decisions)} dòng cùng nhóm được lưu dưới ID đại diện "
        "cho mục đích augmentation. Các hồ sơ nguồn gốc vẫn được giữ trong collision ledger.",
        "",
        f"**Diagnostic planning PASS** · Phân bổ tối đa **{capacity}/{plan.BUDGET} edit slots**, thiếu **{deficit}**. "
        f"Cap 2 đặt chung trên mỗi source ID. Trần trước quota là {2*len(selected)}. "
        "**Verified capacity BLOCKED** · 0 slots có evidence contextual validation và giữ nhãn cấp biến thể.",
        "",
        "## Chính sách và giải quota",
        "",
        "Shared target → variants rulebook được ghi là dataset-vocabulary-informed. Nhóm xây rulebook "
        "từ vocabulary ViHSD TRAIN/TEST và đối chiếu ViSoLex, ViLexNorm, ViHOS. Việc dùng chung rulebook "
        "với C3 được chấp nhận theo chính sách C5-A. Recipe capacity lấy từ các profile thực sự có trong audit "
        "(TC/ABB v4, EL51 v2, OBF v2 refined, Keyboard/MD v1, Spacing SPLIT v2/MERGE v1). "
        "Predictions và metrics C3 không tham gia. Context và nhãn vẫn cần xác nhận cho từng occurrence.",
        "",
        "Mục tiêu 6.012 dựa trên 25% Original TRAIN 24.048. Quota nhãn 4.972/401/639 và quota k 3.607/1.804/601 "
        "là ràng buộc chính xác. Sáu phenomenon đầu nhận 859 slots. Spacing nhận 858, theo thứ tự hiện tại của danh mục. "
        "Quota 63 ô làm tròn floor/ceil quanh tích tỷ lệ ba biên bằng bài toán nguyên, giữ đúng cả ba tổng biên.",
        "",
        "Capacity giải maximum flow trên source → ô quota với cạnh source cap 2 và mỗi cạnh ô bị giới hạn "
        "bởi số recipe của audit. Chỉ chạy lại detector cho hai nguồn đại diện. Audit cũ cấp edit recipes cơ học, "
        "vì vậy nghiệm này là kế hoạch chẩn đoán. Một nghiệm tối đa khác có thể phân phối thiếu hụt sang ô khác. "
        "Mỗi dòng CSV ghi ID và số slot đã cấp để đối chiếu trần. Standalone capacity của các ô có thể dùng chung nguồn.",
        "",
        "| Phenomenon | Quota | Đã phân bổ | Thiếu | Ít nhất nguồn bổ sung nếu mỗi nguồn cho 2 slots |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for ph in c5.PHENOMENA:
        part = [r for r in cells if r["phenomenon"] == ph]
        need = sum(r["diagnostic_shortfall"] for r in part)
        lines.append(f"| {ph} | {plan.PH_TOTALS[ph]} | {plan.PH_TOTALS[ph]-need} | {need} | {(need+1)//2} |")
    for axis, key, names in (("Nhãn", "label", c5.LABELS.values()), ("k", "k", coverage.KS)):
        lines.extend(["", f"| {axis} | Quota | Đã phân bổ | Thiếu | Ít nhất nguồn bổ sung |",
                      "| --- | ---: | ---: | ---: | ---: |"])
        for name in names:
            part = [r for r in cells if r[key] == name]
            # Label is fixed for a source. For other margins this is a subgroup bound only.
            need = sum(r["diagnostic_shortfall"] for r in part)
            lines.append(f"| {name} | {sum(r['target_quota'] for r in part)} | "
                         f"{sum(r['diagnostic_allocated'] for r in part)} | {need} | {(need+1)//2} |")
    lower = sum((sum(r["diagnostic_shortfall"] for r in cells if r["label_id"] == label)+1)//2 for label in c5.LABELS)
    lines.extend([
        "",
        f"Trên nghiệm hiện tại, tối thiểu **{lower} nguồn bổ sung** khi áp cùng label và cap 2. "
        "Cận của từng ô và từng biên chỉ áp dụng cho nhóm tương ứng. Số làm tròn theo từng ô không cộng để suy tổng "
        "vì một nguồn có thể gánh hai ô. Đạt cận cần nguồn thật sự có vị trí đúng k sau canonical review.",
        "",
        "## Shortlist bổ sung",
        "",
        f"Đã kiểm tra {safe_count} dòng AVAILABLE sau khi bỏ mọi ID cũ, text raw hoặc canonical cũ theo "
        f"technical equality. Chọn **{len(shortlist)} nguồn TRAIN** cho **{expansion} slots proxy**, "
        f"còn **{deficit-expansion} slots** chưa tìm được trong lớp raw evidence đã audit.",
        "",
        "Nguồn được xen kẽ theo nhãn/dải độ dài và xếp hash cố định trong từng nhóm. Proxy dùng các span "
        "không giao nhau theo subtype trên raw preliminary audit với một alternative mỗi vị trí. "
        "Flow bổ sung có thể đổi ô của nguồn canonical để tăng tổng số slot lấp được, "
        "giữ nguyên maximum capacity của pool hiện tại. Thứ tự review ưu tiên ô có ít "
        "nguồn raw khả dụng, rồi k cao hơn. Proxy có thể thay đổi sau chuẩn hóa. Các câu đều PENDING_REVIEW.",
        "",
        "## QA và bằng chứng",
        "",
        f"Đối chiếu SHA-256 đầu vào, CSV readback, 63 ô quota, ba tổng biên và cap từng nguồn. "
        f"{len(pins)} đường dẫn được pin. Hai tài liệu audit làm căn cứ có checksum:",
        "",
        f"- Pre-coverage manifest SHA-256 {AUDIT_SHA}.",
        f"- Canonical review QA SHA-256 {REVIEW_SHA}.",
        "",
    ])
    actions = [
        "# C5-A · Bàn giao review",
        "",
        "**DONE** · Lọc canonical TRAIN và lập kế hoạch theo quota Balanced. Giữ Train-only source lineage.",
        "",
        "**BLOCKED** · Capacity chính thức chờ xác nhận contextual validity, meaning và label preservation cấp recipe. "
        "Shortlist raw chờ canonical review và eligibility lại trước khi đưa vào capacity.",
        "",
        "**PENDING** · Giang và Tín lọc shortlist theo suggested_cells. Ưu tiên k cao và ô còn thiếu. "
        "Giữ nghĩa, đối tượng, sắc thái và harmful cues khi chuẩn hóa. Đối chiếu lại DEV/TEST và collision trên canonical mới.",
        "",
        "Các ô thiếu lớn nhất sau khi dùng toàn bộ shortlist proxy trong kế hoạch này:",
        "",
    ]
    residual = sorted((r for r in cells if r["residual_proxy_shortfall"]), key=lambda r: -r["residual_proxy_shortfall"])
    actions.extend(f"- {r['phenomenon']} × {r['label']} × k={r['k']} · còn {r['residual_proxy_shortfall']} slots."
                   for r in residual[:12])
    if not residual:
        actions.append("- Mọi ô có proxy slots cho review. Mức lấp đầy thực tế phụ thuộc canonical và kiểm tra ngữ cảnh.")
    actions.extend(["", "Dừng ở capacity planning và shortlist. Các bước sinh dữ liệu và huấn luyện chờ sau review.", ""])
    return "\n".join(lines), "\n".join(actions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", required=True, type=Path)
    parser.add_argument("--simple", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not args.run_id.isascii() or not args.run_id.replace("_", "").isalnum():
        parser.error("Use only ASCII letters, digits and underscores for run ID")
    output = ROOT / "data/interim/c5_coverage" / args.run_id
    if output.exists():
        raise FileExistsError(output)
    pins = {p: review.file_sha(p) for p in (Path(__file__), Path(plan.__file__))}
    train, dev, test, c1 = verify_prep(pins, args.full, args.simple)
    full = {row["id"]: row for row in previous.load_csv(args.full, coverage.FULL_REQUIRED)}
    simple = {row["id"]: row for row in previous.load_csv(args.simple, coverage.SIMPLE_REQUIRED)}
    selected, restored, decisions, blocked, all_rows = filter_sources(full, simple, train)
    quotas = plan.joint_quotas()
    capacity = current_capacity(selected, restored)
    print(f"Filtered {len(selected)} sources. Searching TRAIN proxy.", flush=True)
    sources = c5.prepare_train(train, dev, test, c1)
    candidates, evidence, safe_count = expansion_candidates(sources, all_rows, quotas)
    ordered = {sid: candidates[sid] for sid in plan.diverse_order(sources, candidates)}
    supply = Counter(cell for caps in (*capacity.values(), *candidates.values()) for cell in caps)
    prioritized = {cell: quotas[cell] for cell in sorted(
        quotas, key=lambda cell: (supply[cell] / max(1, quotas[cell]), -cell[2], cell))}
    initial, total = plan.allocate(capacity, prioritized)
    joint, combined = plan.allocate({**capacity, **ordered}, prioritized, initial=initial)
    allocation = {sid: slots for sid, slots in joint.items() if sid in capacity}
    expansion = {sid: slots for sid, slots in joint.items() if sid in ordered}
    # The warm start can reroute slots but cannot reduce existing source outflow.
    # The current-only maximum also caps how much of the combined flow is current.
    plan.verify_allocation(allocation, capacity, quotas, total)
    already = Counter()
    for assigned in allocation.values():
        already.update(assigned)
    gaps = {cell: target - already[cell] for cell, target in quotas.items()}
    new_total = combined - total
    plan.verify_allocation(expansion, candidates, gaps, new_total)
    print(f"Diagnostic allocation {total}/{plan.BUDGET}. Combined proxy allocation {combined}/{plan.BUDGET}.",
          flush=True)
    cells, raw_sources = summarize_cells(quotas, capacity, allocation, candidates, expansion)
    shortlist = add_shortlist(expansion, evidence, sources, raw_sources, gaps)
    pool = []
    for sid, row in sorted(selected.items()):
        pool.append(dict(
            source_id=sid, source_row_index=row["source_row_index"], split="TRAIN", label_id=row["label_id"],
            original_text=row["original_text"], label_normalized_text=row["canonical"],
            source_hash=row["source_hash"], canonical_sha256=row["canonical_sha256"],
            supplied_id=row["supplied_id"], vihsd_id=row["vihsd_id"], smalllex_id=row["smalllex_id"],
            canonical_review_basis="TEAM_CANONICAL_REVIEW_REPORTED",
            variant_validation_status="PENDING_CONTEXTUAL_VALIDATION",
            eligibility_provenance="RECHECKED_REPRESENTATIVE" if sid in restored else "REUSED_PRE_COVERAGE_V1",
            merged_source_ids=c5.compact([peer for peer in restored.get(sid, ()) if peer != sid]),
            diagnostic_slots_assigned=sum(allocation.get(sid, {}).values()),
        ))
    for row in blocked:
        decisions.append(dict(
            source_id=row["source_id"], label_id=row["label_id"], source_hash=row["source_hash"],
            canonical_sha256=row["canonical_sha256"], original_text=row["original_text"],
            label_normalized_text="", group_fingerprint="", disposition="EXCLUDE_DEV_TEST_OVERLAP",
            representative_id="", group_source_ids="[]", reason=c5.compact(row["overlap_targets"]),
        ))
    if len({row["source_id"] for row in shortlist}) != len(shortlist):
        raise ValueError("Duplicate expansion sources")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".c5-balanced-") as tmp:
        stage = Path(tmp) / output.name
        stage.mkdir()
        for name, rows in (
            ("c5_filtered_source_pool.csv", pool), ("c5_collision_resolution.csv", decisions),
            ("c5_balanced_capacity_plan.csv", cells), ("c5_source_expansion_shortlist.csv", shortlist),
        ):
            previous.write_csv(stage / name, tuple(rows[0]), rows)
        summary, actions = reports(selected, restored, decisions, blocked, cells, total, new_total, shortlist, safe_count, pins)
        (stage / "c5_balanced_capacity_summary.md").write_text(summary, encoding="utf-8", newline="\n")
        (stage / "c5_next_actions.md").write_text(actions, encoding="utf-8", newline="\n")
        for path, checksum in pins.items():
            if review.file_sha(path) != checksum:
                raise ValueError(f"Input or code modified during run: {path}")
        if output.exists():
            raise FileExistsError(output)
        stage.rename(output)
    print(f"Published {len(shortlist)} TRAIN review sources supporting {new_total} proxy slots to {output}", flush=True)


if __name__ == "__main__":
    main()
