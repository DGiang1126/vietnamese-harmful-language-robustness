"""Import the nine reviewed Step 4 canonicals and recheck GLOBAL on CPU."""
import argparse
from collections import Counter
from datetime import date, datetime
from io import BytesIO
import json
from pathlib import Path
from importlib.metadata import version
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import c5a_source_expansion as previous
from src.data import c5_phase2
from src.data.c5a_source_expansion import ABB, BASELINE, MARGINALS, POLICY, Finding, capacity, deficits, detect_abb, edge, load_baseline, method, require

DISCOVERY = previous.OUTPUT
WORKBOOK = DISCOVERY / "C5A_STEP4_TIN_REVIEW.xlsx"
OUTPUT = previous.BASE / "20261121_c5a_review_import_global_recheck_v1"
WORKBOOK_SHA = "04f266396c6c5d9caf395d8a63a348679bd0adf2e9b2602bd5e458629b1a1a12"
DISCOVERY_SHA = "1476c261a92c1036095b0326e640d9ca0a1cc75c103f0aca2e3f292da3944a4c"
IDS = {"train_" + n: int(n == "018065") for n in
       ("000133", "000287", "000306", "000406", "000733", "002390", "003213", "003586", "018065")}
CHANGED_ID = "train_003213"
CANONICAL_CHANGE = ("Ráng qc kiếm tiền nuôi vợ con chứ đừng như e", "Ráng qc kiếm tiền nuôi vợ con chứ đừng như em")
SELECTED_TIER = "01_SOLVER_SELECTED"
BACKUP_TIER = "02_BACKUP"
ASSUMPTION = method.ASSUMPTION
SOURCE_QA = "C5A_REVIEW_IMPORT_QA_PASS"
PASS = "C5A_GLOBAL_CAPACITY_RECHECK_PASS_6012_OF_6012"
SHORT = "C5A_CAPACITY_RECHECK_STILL_SHORT"


def checked_workbook(path):
    payload = path.read_bytes()
    actual = previous.c1.sha(payload)
    require(actual == WORKBOOK_SHA, f"Reviewed workbook SHA-256 mismatch. Actual {actual}. Expected {WORKBOOK_SHA}.")
    return payload


def normalized_date(value):
    if isinstance(value, date):
        return (value.date() if isinstance(value, datetime) else value).isoformat()
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
        match = re.fullmatch(r"(\d{1,2})\s*-\s*(\d{1,2})\s*-\s*(\d{4})", text)
        if match:
            day, month, year = map(int, match.groups())
            return date(year, month, day).isoformat()
    raise ValueError(f"Missing or unsupported review date: {value!r}")


def queue_rows(payload):
    fields = ("review_id", "candidate_rank", "candidate_tier", "source_id", "gold_label_id", "gold_label_name", "raw_text",
              "proposed_canonical_text", "review_decision", "reviewed_canonical_text", "reviewer", "review_date")
    book = load_workbook(BytesIO(payload), read_only=True, data_only=False, keep_links=False)
    try:
        rows = iter(book["REVIEW_QUEUE"].iter_rows())
        header = [cell.value for cell in next(rows)]
        require(all(header.count(name) == 1 for name in fields), "REVIEW_QUEUE evidence columns missing or duplicated")
        column = {name: header.index(name) for name in fields}
        result = []
        for number, cells in enumerate(rows, 2):
            require(all(cells[i].data_type not in {"f", "e"} for i in column.values()), f"Formula/error in review evidence row {number}")
            result.append({"workbook_row": number, **{name: cells[i].value for name, i in column.items()}})
        return result
    finally:
        book.close()


def step4_inputs(pins):
    discovery = pins.read(DISCOVERY / "source_expansion_manifest.json", DISCOVERY_SHA)
    require(discovery["status"] == "DISCOVERY_QA_PASS" and discovery["solver"]["policy"] == POLICY
            and discovery["solver"]["existing_rows"] == BASELINE and discovery["discovery"]["shortlisted"] == 33
            and discovery["solver"]["budget"] == capacity.BUDGET and discovery["solver"]["max_per_source"] == 2,
            "Step 4 manifest no longer binds the expected GLOBAL plan")
    for name, spec in discovery["outputs"].items():
        if name != WORKBOOK.name:
            pins.check(DISCOVERY / name, spec["sha256"])
    for file, checksum in discovery["new_code"].items():
        pins.check(ROOT / file, checksum)
    audit = {r["source_id"]: r for r in previous.csv_rows(DISCOVERY / "candidate_eligibility_audit.csv") if r["rank"]}
    require(len(audit) == 33, "Step 4 audit shortlist changed")
    witness_to_source = {w["recipe_id"]: sid for sid, r in audit.items() for w in json.loads(r["variant_witnesses"])}
    provisional_ids = discovery["solver"]["new_recipe_ids"]
    require(len(set(provisional_ids)) == len(provisional_ids) == 18
            and Counter(witness_to_source[rid] for rid in provisional_ids) == {sid: 2 for sid in IDS},
            "Step 4 solver witness/source join changed")
    return discovery, audit, set(provisional_ids)


def import_review(rows, audit, originals):
    require(len(rows) == len(audit) and {r["source_id"] for r in rows} == audit.keys(), "REVIEW_QUEUE source set or uniqueness changed")
    accepted, backups = [], []
    for row in rows:
        sid = row["source_id"]
        saved, original = audit[sid], originals[sid]
        expected = (f"C5A4-{sid.removeprefix('train_')}", int(saved["rank"]), saved["candidate_tier"], sid,
                    original["label_id"], saved["gold_label_name"], original["original_text"], saved["provisional_canonical_text"])
        require(tuple(row[k] for k in ("review_id", "candidate_rank", "candidate_tier", "source_id", "gold_label_id", "gold_label_name",
                                       "raw_text", "proposed_canonical_text")) == expected
                and type(row["gold_label_id"]) is int and original["source_hash"] == saved["source_hash"]
                and original["split"] == "TRAIN", f"Step 4/C1 identity drift: {sid}")
        require(row["candidate_tier"] == (SELECTED_TIER if sid in IDS else BACKUP_TIER), f"Unexpected review tier: {sid}")
        if sid not in IDS:
            backups.append(dict(source_id=sid, label=row["gold_label_name"], candidate_rank=row["candidate_rank"],
                                decision=row["review_decision"], has_reviewer=bool(row["reviewer"]), has_date=bool(row["review_date"]),
                                disposition="PENDING_REVIEW_EVIDENCE"))
            continue
        canonical = row["reviewed_canonical_text"]
        reviewer = row["reviewer"]
        require(row["gold_label_id"] == IDS[sid] and row["review_decision"] == "ACCEPT"
                and isinstance(canonical, str) and previous.c1.technical_text(canonical)
                and isinstance(reviewer, str) and reviewer.strip(), f"Incomplete selected canonical acceptance: {sid}")
        accepted.append(dict(source_id=sid, source_row_index=original["source_row_index"], review_id=row["review_id"], split="TRAIN",
            gold_label_id=original["label_id"], gold_label_name=row["gold_label_name"], raw_text=row["raw_text"],
            proposed_canonical_text=row["proposed_canonical_text"], reviewed_canonical_text=canonical,
            source_sha256=original["source_hash"], canonical_sha256=method.digest(canonical), source_provenance=original["provenance"],
            review_decision=row["review_decision"], reviewer=reviewer, review_date=normalized_date(row["review_date"]),
            review_date_original=str(row["review_date"]), workbook_sha256=WORKBOOK_SHA, evidence_sheet="REVIEW_QUEUE",
            evidence_row=row["workbook_row"], review_scope="CANONICAL_SOURCE_ONLY", variant_label_preservation=ASSUMPTION))
    require({r["source_id"] for r in accepted} == IDS.keys() and len(backups) == len(audit) - len(IDS), "Incomplete selected acceptance or backup ledger")
    return accepted, backups


def reviewed_population(accepted, pool, held, references, train, baseline):
    holdout = previous.evidence_index(references)
    pool_text = previous.evidence_index({"EXISTING_TRAIN_CANONICAL": [(sid, r["label_normalized_text"]) for sid, r in pool.items()],
                                        "EXISTING_TRAIN_RAW": [(sid, r["original_text"]) for sid, r in pool.items()]})
    added_text = previous.evidence_index({"REVIEWED_TRAIN_CANONICAL": [(r["source_id"], r["reviewed_canonical_text"]) for r in accepted]})
    raw_train = previous.evidence_index({"ORIGINAL_TRAIN_RAW": [(f"train_{i:06d}", text) for i, text, _ in train]})
    raw_labels = {f"train_{i:06d}": label for i, _, label in train}
    existing_hashes = {edge(r)[0] for r in baseline}
    sources = []
    for row in accepted:
        sid, canonical = row["source_id"], row["reviewed_canonical_text"]
        require(sid not in pool and sid not in held and not previous.hits(row["raw_text"], holdout)
                and not previous.hits(canonical, holdout) and not previous.hits(canonical, pool_text)
                and len(previous.hits(canonical, added_text)) == 1
                and all(raw_labels[ref["target_id"]] == row["gold_label_id"] for ref in previous.hits(canonical, raw_train)),
                f"Reviewed canonical identity, collision or overlap failure: {sid}")
        sources.append(method.Source(sid, row["gold_label_id"], canonical))

    def reject_rendered(text):
        if method.digest(text) in existing_hashes:
            return [{"reference": "STEP3_GLOBAL_RENDERED_TEXT", "match": "EXACT"}]
        for index in (holdout, pool_text, added_text, raw_train):
            matches = previous.hits(text, index)
            if matches:
                return matches
        return []

    return sources, reject_rendered


def regenerate(sources, reject_rendered):
    rules = c5_phase2.load_tc_abb(ROOT / "configs/perturbations", "v8")
    doc = json.loads(next(rule.candidate_config_json for rule in rules if rule.phenomenon == ABB.phenomenon))
    catalog = {row["mapping_id"]: row["canonical"] for row in doc["candidate_scope"]["identities"]}
    require(len(catalog) == 692, "Unexpected Abbreviation v8 authority catalog")
    forward = detect_abb(sources, rules, catalog, reject_rendered)
    require(forward == detect_abb(list(reversed(sources)), rules, catalog, reject_rendered), "Regeneration changed with source order")
    for found in forward.values():
        require(len(found.recipes) == len({r.rendered for r in found.recipes}), "Duplicate rendered candidate for one source")
        for recipe in found.recipes:
            edit, = recipe.edits
            text, pos = recipe.source.canonical, edit.position
            require(recipe.profile == ABB and recipe.k == 1 and text[pos.start:pos.end] == pos.original
                    and recipe.rendered == text[:pos.start] + edit.literal.replacement + text[pos.end:]
                    and not reject_rendered(recipe.rendered) and set(edit.literal.mapping_ids) <= catalog.keys(),
                    f"Physical edit, resource binding or leakage QA failed: {recipe.id}")
    return forward


def global_recheck(baseline, found):
    new, omitted = capacity.index_recipe_edges((r for finding in found.values() for r in finding.recipes), edge_limit=64)
    existing = {edge(r): r for r in baseline}
    require(len(existing) == BASELINE and not existing.keys() & new.keys(), "Ambiguous reviewed overlay")
    grid = {**existing, **new}
    chosen = capacity.solve_recipe_edges(grid, POLICY)
    repeated = capacity.solve_recipe_edges(dict(reversed(list(grid.items()))), POLICY)
    require([r.id for r in chosen] == [r.id for r in repeated], "Final GLOBAL allocation changed with edge order")
    if len(chosen) == capacity.BUDGET:
        require(len([r for r in chosen if edge(r) in new]) == 18 and set(existing) <= {edge(r) for r in chosen},
                "Full allocation does not preserve all pinned baseline witnesses")
    return chosen, new, omitted


def candidate_rows(sources, findings, new, selected):
    chosen_ids = {r.id for r in selected}
    rendered_counts = Counter(method.digest(r.rendered) for found in findings.values() for r in found.recipes)
    rows, per_source = [], []
    for source in sources:
        found = findings.get(source.source_id, Finding())
        admitted = sum(edge(r) in new for r in found.recipes)
        picked = sum(r.id in chosen_ids for r in found.recipes)
        common = dict(source_id=source.source_id, review_id=f"C5A4-{source.source_id.removeprefix('train_')}", split="TRAIN",
                      gold_label_id=source.label_id, gold_label_name=previous.c1.LABELS[source.label_id],
                      canonical_sha256=source.canonical_sha256, profile=ABB.id, k=1,
                      label_preservation=ASSUMPTION, variant_semantic_validation="UNVERIFIED",
                      physical_positions=len(found.valid_positions), guard_hold_evidence=method.compact(found.holds))
        per_source.append(dict(source_id=source.source_id, gold_label_name=common["gold_label_name"], positions=len(found.valid_positions),
                               distinct=len(found.recipes), admitted=admitted, selected=picked, rejected=len(found.rejected),
                               slots_short_of_two=max(0, 2 - admitted)))
        for recipe in found.recipes:
            edit, = recipe.edits
            sha = method.digest(recipe.rendered)
            rows.append(dict(**common, recipe_id=recipe.id, rendered_text=recipe.rendered, rendered_sha256=sha,
                start=edit.position.start, end=edit.position.end, original=edit.position.original, replacement=edit.literal.replacement,
                mapping_ids=method.compact(edit.literal.mapping_ids), witness=method.compact(recipe.witness()),
                rendered_duplicate_count=rendered_counts[sha], technical_qa="PASS_REVIEWED_CANONICAL_K1",
                indexed=int(edge(recipe) in new), selected=int(recipe.id in chosen_ids), exclusion_evidence=""))
        for reject in found.rejected or ([{}] if not found.recipes else []):
            rows.append(dict(**common, recipe_id=reject.get("recipe_id", ""), rendered_text="",
                rendered_sha256=reject.get("rendered_sha256", ""), start="", end="", original="", replacement="", mapping_ids="",
                witness="", rendered_duplicate_count="", technical_qa="EXCLUDED_RENDERED_OVERLAP" if reject else "NO_ADMITTED_K1_RECIPE",
                indexed=0, selected=0, exclusion_evidence=method.compact(reject.get("reasons", ()))))
    return rows, per_source


def change_rows(accepted, audit, provisional_ids, selected):
    indexed = {r["source_id"]: {r["recipe_id"] for r in json.loads(r["variant_witnesses"])} & provisional_ids
               for r in audit.values() if r["source_id"] in IDS}
    result = []
    for row in accepted:
        sid = row["source_id"]
        old, new = row["proposed_canonical_text"], row["reviewed_canonical_text"]
        ids = indexed[sid]
        selected_ids = {r.id for r in selected if r.source.source_id == sid}
        require(old == new or not (ids & selected_ids), f"Stale provisional recipe survived for {sid}")
        result.append(dict(source_id=sid, review_id=row["review_id"], evidence_row=row["evidence_row"], old_canonical_text=old,
                           reviewed_canonical_text=new, changed=int(old != new), before_sha256=method.digest(old),
                           after_sha256=row["canonical_sha256"], step4_selected_recipe_ids=method.compact(sorted(ids)),
                           invalidated_step4_recipe_ids=method.compact(sorted(ids) if old != new else []),
                           recheck_selected_recipe_ids=method.compact(sorted(selected_ids)), workbook_sha256=WORKBOOK_SHA))
    require([(r["source_id"], r["old_canonical_text"], r["reviewed_canonical_text"]) for r in result if r["changed"]]
            == [(CHANGED_ID, *CANONICAL_CHANGE)], "Review differs from the Owner-confirmed canonical change")
    return result


def write_report(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_reports(stage, stats, changes, quotas, status, tests, authority, backups, pins):
    full = status == PASS
    changed = next(r for r in changes if r["changed"])
    gate = "OWNER_OFFICIAL_TRAIN_GENERATION_APPROVAL_PENDING" if full else "OFFICIAL_TRAIN_GENERATION_BLOCKED_BY_CAPACITY"
    write_report(stage / "review_import_report.md", ["# C5-A Step 4 · Import canonical đã review", "",
        f"**{SOURCE_QA}**", "", f"Reviewed XLSX SHA-256 `{WORKBOOK_SHA}` khớp giá trị Owner cung cấp.", "",
        "Đã xác nhận 9 nguồn `01_SOLVER_SELECTED` theo quyết định ACCEPT trong `REVIEW_QUEUE`, gồm 8 CLEAN và 1 OFFENSIVE. "
        "Review cấp canonical có reviewer Giang, Tín và ngày `21 - 11 -2026`. Ngày chuẩn hóa trong báo cáo là `2026-11-21`. "
        "24 backup có ACCEPT và thiếu reviewer/date vẫn ở `PENDING_REVIEW_EVIDENCE`. Pool hiện tại và 6 HOLD giữ nguyên.", "",
        "Chỉ dùng `review_decision`, `reviewed_canonical_text`, `reviewer` và `review_date` để xác nhận review. "
        "Lineage dựa trên `review_id`, `source_id`, raw, gold label frozen, vị trí dòng trong `REVIEW_QUEUE` và workbook hash. "
        "Variant giữ `ASSUMED_LABEL_PRESERVATION`.", "",
        f"Canonical thay đổi duy nhất là `{changed['source_id']}`.", "",
        f"- Trước `{changed['old_canonical_text']}`",
        f"- Sau `{changed['reviewed_canonical_text']}`", "",
        "Các recipe của canonical cũ bị thay thế bằng recipe sinh từ câu đã review. Accepted CSV là phần bổ sung có lineage cho gate kế tiếp."])
    write_report(stage / "global_capacity_recheck_report.md", ["# C5-A · GLOBAL capacity sau canonical review", "",
        f"**{status}**", "", f"Baseline **{BASELINE:,}** và overlay **{stats['indexed_new']}** recipe mới đã qua QA. "
        f"GLOBAL phân bổ **{stats['total']:,}/{capacity.BUDGET:,}** dòng, sử dụng **{stats['selected_new']}** recipe mới và "
        f"**{stats['selected_existing']:,}** baseline recipe. Cap 2/source áp dụng trên toàn nghiệm.", "",
        "| Source ID | Nhãn | Vị trí k1 | Recipe distinct | Cạnh đưa vào solver | Chọn | Slot thiếu đến 2 |",
        "|---|---|---:|---:|---:|---:|---:|",
        *(f"| {r['source_id']} | {r['gold_label_name']} | {r['positions']} | {r['distinct']} | {r['admitted']} | {r['selected']} | {r['slots_short_of_two']} |"
          for r in stats["per_source"]), "",
        "| Marginal | Nhóm | Mục tiêu | Đạt | Thiếu |", "|---|---|---:|---:|---:|",
        *(f"| {r['quota_type']} | {r['quota_key']} | {r['target']} | {r['after']} | {r['deficit_after']} |" for r in quotas), "",
        "Input solver giữ nguyên 5.994 baseline witnesses đã replay rồi thêm cạnh từ canonical đã ACCEPT. "
        "Hai lượt solver dùng thứ tự cạnh ngược nhau và trả cùng ordered recipe IDs. Giữ nguyên hiện tượng, nhãn, k và cap theo GLOBAL contract.", "",
        "Biến thể ở mức khả thi kỹ thuật, dùng `ASSUMED_LABEL_PRESERVATION` theo quyết định Owner."])
    write_report(stage / "qa_report.md", ["# C5-A · Review import QA", "", f"**{SOURCE_QA}**", "",
        f"- `{tests['summary']}` từ `{tests['command']}`.",
        "- SHA của workbook, Step 4 manifest, audit, Step 3 witness/positions, bộ rule v8, corrected guard và các frozen references khớp trước và sau. "
        "Pin XLSX trong discovery manifest ghi template gốc. Bản workbook đã điền dùng SHA riêng do Owner chỉ định.",
        "- Verified 33 REVIEW_QUEUE identity rows, 9 source-level ACCEPT và 24 backup pending. Workbook chỉ được đọc. Không dùng quyết định cấp variant.",
        "- Kiểm tra held-out exact/technical đối với raw/canonical và rendered text. Tham chiếu gồm Original DEV/TEST, Clean Canonical DEV, Stage I, Pilot200 và frozen C3 Part 1/2. "
        "Đối chiếu collision với canonical TRAIN pool và các canonical vừa nhận. Variant cũng qua kiểm tra trùng raw TRAIN, canonical và baseline rendered hashes.",
        "- Hai lượt native regeneration trái thứ tự nguồn khớp toàn bộ ID, text, positions, bindings và guard dispositions. "
        "Solver lặp theo thứ tự cạnh ngược lại đạt cùng allocation digest.",
        f"- Original TRAIN C1 `{authority['splits']['train']['local_input']['sha256']}`. Verified `{len(pins.files)}` path pins.",
        f"- ABB v8 YAML `{previous.resource.RULE_PINS['configs/perturbations/abbreviation_v8_candidate.yaml']}`.",
        f"- TC/ABB authority `{previous.resource.RULE_PINS['data/manifests/g2/tc_abb_candidate_authority_v8.json']}`.",
        f"- Ordered allocation SHA-256 `{stats['ordered_allocation_sha256']}`.", "",
        "Phạm vi kết thúc ở import canonical và candidate QA trên CPU. Semantics của variant vẫn là giả định có ghi nhận."])
    pending = [r for r in quotas if r["quota_type"] == "LABEL" and r["deficit_after"]]
    action = [f"Đã đủ **{capacity.BUDGET:,}/{capacity.BUDGET:,}** sau review và automatic QA, sẵn sàng trình Owner quyết định cho phép sinh official C5-A TRAIN. "
              "Chỉ dùng các recipe ID của allocation đã pin sau khi có GO riêng. 24 backup vẫn pending."] if full else [
        "Cần hoàn thành thêm canonical review cho backup phù hợp với số dư quota. Giữ ACCEPT hiện tại của backup ở pending cho đến khi có reviewer và ngày.", "",
        *(f"- {r['quota_key']} thiếu {r['deficit_after']} slot. Nguồn backup ưu tiên trong hàng đợi "
          + ", ".join(f"`{b['source_id']}`" for b in [b for b in backups if b['label'] == r['quota_key']][:3]) for r in pending),
        "- Đối chiếu lại eligibility trên canonical được review và chạy lại GLOBAL trước khi xin duyệt generation."]
    write_report(stage / "next_gate_decision.md", ["# C5-A · Gate sau review import", "", f"**{gate}**", "", *action,
        "", "Chưa merge authoritative pool, sinh official augmented TRAIN, chạy model inference hoặc fine-tune trong lượt này."])
    return gate


def run(output, payload, tests):
    require(not output.exists(), f"Run directory already exists: {output}")
    pins = previous.Pins()
    pins.check(WORKBOOK, WORKBOOK_SHA)
    discovery, audit, provisional_ids = step4_inputs(pins)
    originals, train, dev, test, authority, pool, held, usable, meta = previous.inputs(pins)
    refs = previous.held_out(pins, dev, test, meta)
    accepted, backups = import_review(queue_rows(payload), audit, originals)
    print(f"Imported {len(accepted)} canonical source decisions. {len(backups)} backups pending.", flush=True)
    baseline = load_baseline(previous.V3, usable)
    sources, reject = reviewed_population(accepted, pool, held, refs, train, baseline)
    found = regenerate(sources, reject)
    chosen, new, omitted = global_recheck(baseline, found)
    quotas = deficits(baseline, chosen)
    status = PASS if len(chosen) == capacity.BUDGET else SHORT
    require(status != PASS or not any(r["deficit_after"] for r in quotas), "Full total with unresolved marginal deficit")
    choices, by_source = candidate_rows(sources, found, new, chosen)
    changes = change_rows(accepted, audit, provisional_ids, chosen)
    old_changed = set(json.loads(next(r["invalidated_step4_recipe_ids"] for r in changes if r["changed"])))
    require(old_changed.isdisjoint(r.id for f in found.values() for r in f.recipes), "Stale recipe in reviewed candidates")
    selected_ids = [r.id for r in chosen]
    new_ids = [r.id for r in chosen if edge(r) in new]
    stats = dict(baseline=len(baseline), per_source=by_source, distinct_new=sum(r["distinct"] for r in by_source), indexed_new=len(new),
                 selected_new=len(new_ids), selected_existing=len(chosen)-len(new_ids), total=len(chosen),
                 excluded_candidate_occurrences=sum(r["rejected"] for r in by_source), omitted_by_edge_limit=sum(omitted.values()),
                 ordered_allocation_sha256=method.digest(method.compact(selected_ids)))
    print(f"GLOBAL {len(chosen)}/{capacity.BUDGET}, {stats['distinct_new']} regenerated and {len(new_ids)} selected", flush=True)
    with TemporaryDirectory(prefix="c5a-review-recheck-", dir=output.parent) as tmp:
        stage = Path(tmp) / "deliverables"
        stage.mkdir()
        for name, rows in (("accepted_canonical_sources.csv", accepted), ("canonical_change_ledger.csv", changes),
                           ("regenerated_candidate_qa.csv", choices), ("quota_deficits_after_review.csv", quotas)):
            previous.write_csv(stage / name, rows)
        gate = write_reports(stage, stats, changes, quotas, status, tests, authority, backups, pins)
        pins.check_again()
        files = {p.name: {"bytes": p.stat().st_size, "sha256": previous.aligned._sha(p)} for p in sorted(stage.iterdir())}
        manifest = {
            "schema": "c5a-review-import-global-recheck-v1", "date": "2026-11-21", "status": SOURCE_QA, "capacity_status": status,
            "next_gate": gate, "workbook": {"path": str(WORKBOOK), "sha256": WORKBOOK_SHA, "step4_template_sha256": discovery["outputs"][WORKBOOK.name]["sha256"],
                "decision_sheet": "REVIEW_QUEUE", "decision_fields": ["review_decision", "reviewed_canonical_text", "reviewer", "review_date"]},
            "accepted_source_ids": list(IDS), "canonical_changes": [CHANGED_ID], "backups": backups, "preserved_pool_hold_ids": sorted(held),
            "label_preservation": ASSUMPTION, "variant_semantic_validation": "UNVERIFIED", "solver_policy": POLICY, "budget": capacity.BUDGET,
            "marginals": MARGINALS, "source_cap": 2, "edge_limit": 64, "allocation": stats,
            "ordered_allocation_recipe_ids": selected_ids, "selected_new_recipe_ids": new_ids, "quota_marginals": quotas,
            "input_sha256": {str(path): digest for path, digest in sorted(pins.files.items())},
            "runtime": {"python": sys.version.split()[0], **{p: version(p) for p in ("openpyxl", "scipy", "pandas")}},
            "tests": tests, "qa": {"deterministic_native_regeneration": "PASS", "deterministic_native_solver": "PASS", "csv_readback": "PASS",
                                   "frozen_checksums_before_after": "PASS", "variant_semantic_validation": "UNVERIFIED"},
            "code": {name: previous.aligned._sha(ROOT / name) for name in ("scripts/c5a_recheck_reviewed_sources.py", "tests/test_c5a_recheck_reviewed_sources.py")},
            "outputs": files,
        }
        (stage / "review_import_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        require(all(previous.aligned._sha(stage / n) == spec["sha256"] for n, spec in files.items()), "Output SHA readback failed")
        stage.rename(output)
    return status, gate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=False, default=OUTPUT, type=Path)
    args = parser.parse_args()
    try:
        payload = checked_workbook(WORKBOOK)
    except (OSError, ValueError) as exc:
        sys.exit(f"BLOCKED: {exc}")
    test_args = ["-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_c5a_recheck_reviewed_sources.py",
                 "tests/test_c5a_source_expansion.py", "tests/test_c5_c3_aligned.py", "tests/test_c5_balanced_capacity.py"]
    result = subprocess.run([sys.executable, *test_args], cwd=ROOT, capture_output=True, encoding="utf-8")
    if result.returncode:
        sys.exit("QA_FAILED\n" + result.stdout + result.stderr)
    tests = {"summary": result.stdout.splitlines()[-1], "command": "python " + " ".join(test_args)}
    print(tests["summary"], flush=True)
    for gate in run(args.output.resolve(), payload, tests):
        print(gate, flush=True)


if __name__ == "__main__":
    main()
