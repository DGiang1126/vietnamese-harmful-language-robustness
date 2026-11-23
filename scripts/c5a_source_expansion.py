"""Discover Original TRAIN candidates for the Owner-confirmed C5-A GLOBAL policy."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import c5a_import_tin_canonical_review as tin, c5b_audit_clean_dev_coverage as clean
from src.data import c3_part1_v2_frozen as c3p1, c3_part2_frozen as c3p2
from src.data import c5_c3_aligned_io as aligned, c5_c3_aligned_positions as resource
from src.data.c5_canonical_review import dispositions
from src.data import c5_dev_preparation as near_method, c5_phase2, c5_train_candidates as c1
from src.data import c5a_source_expansion as step
from src.data.c5a_source_expansion import method, require

BASE = ROOT / "data/interim/c5_coverage"
OUTPUT = BASE / "20261121_c5a_global_source_expansion_v1"
POOL = ROOT / aligned.TRAIN_DIR
V3 = BASE / "20261120_c5a_c3_aligned_step3_coverage_v3"
V3_SUMMARY = ROOT / "results/c5/20261120_c3_aligned_step3_coverage_v3"
C1_ROOT = Path("C:/Users/pc/Downloads/C1_V2_OFFICIAL_BASELINE_FOR_TIN")
REVIEW_ROOT = ROOT / "data/interim/c5_preparation/20261119_canonical_review_v1"
HISTORY = BASE / "20261119_c5_train_coverage_v1"
START_PINS = {
    V3_SUMMARY / "input_output_manifest.json": "a8070a2cbbba9e0a0b4a15d01e1d644ab8ca069a29ae6c64a8dd99de988dcc92",
    POOL / "manifest.json": "dd82b005e41cb5bf2f2464e82cdf024f9cabeed77137d19225a108e73db97c29",
    REVIEW_ROOT / "c5_canonical_review_qa.json": "65a88c5dc22cbdd249fea4be21ed1f0e8648514e5444b99cd23a43f78501286e",
    HISTORY / "c5_coverage_manifest.json": "cd2d80595d59741dee30eaba915394e10b8dbac6a9851401c5b1db7613469497",
    BASE / "20261119_c5a_balanced_v2/c5_collision_resolution.csv": "caafbd709a03ab8cab6eab0f76cf8514ffa28373aaa88c046d8e3910f4ce7825",
}


class Pins:
    def __init__(self):
        self.files = {}

    def check(self, path, expected):
        if path not in self.files:
            _, actual = resource.verify_pin(path, expected)
            self.files[path] = actual
        require(self.files[path] == expected, f"Conflicting authority for {path}")
        return path

    def read(self, path, expected):
        return json.loads(self.check(path, expected).read_bytes())

    def check_again(self):
        for path, checksum in self.files.items():
            resource.verify_pin(path, checksum)


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def inputs(pins):
    for path, checksum in START_PINS.items():
        pins.check(path, checksum)
    summary = json.loads((V3_SUMMARY / "input_output_manifest.json").read_bytes())
    require(summary["authority"] == "STEP3B_HOTFIX_V1" and summary["qa_status"]["TRAIN"] == "PASS",
            "Step 3 V3 TRAIN gate or authority mismatch")
    for name in ("pre_run_evidence.json", "qa_decision.md"):
        path = V3_SUMMARY / name
        pins.check(path, summary["outputs"]["SUMMARY"][str(path.relative_to(ROOT))]["sha256"])
    pre = json.loads((V3_SUMMARY / "pre_run_evidence.json").read_bytes())
    for path, checksum in pre["protected"].items():
        pins.check(Path(path), checksum)
    for name, spec in summary["outputs"]["TRAIN"].items():
        pins.check(ROOT / name, spec["sha256"])
    native = json.loads((V3 / "manifest.json").read_bytes())
    for group in ("method_pins", "resource_pins", "source_pins"):
        for name, checksum in native[group].items():
            pins.check(Path(name), checksum)
    require(native["capacity"][step.POLICY]["selected"] == step.BASELINE
            and native["capacity"][step.POLICY]["budget"] == step.capacity.BUDGET
            and native["solver_index"]["edge_limit_per_source_cell"] == 64 and step.CAP == 2,
            "Step 3 V3 budget, cap or solver index changed")
    pool_meta = json.loads((POOL / "manifest.json").read_bytes())
    for spec in pool_meta["outputs"].values():
        pins.check(Path(spec["path"]), spec["sha256"])
    for path, checksum in pool_meta["inputs"].items():
        pins.check(Path(path), checksum)
    train, dev, test, c1_info = c1.verify_inputs(C1_ROOT, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    for spec in c1_info["splits"].values():
        pins.check(Path(spec["local_input"]["path"]), spec["local_input"]["sha256"])
    for key in ("dataset_manifest", "source_provenance", "label_contract", "executed_training_script"):
        pins.check(Path(c1_info[key]["path"]), c1_info[key]["sha256"])
    originals = c1.prepare_train(train, dev, test, c1_info)
    usable, _ = aligned.load_population(ROOT, "TRAIN")
    require(aligned.source_digest(usable) == native["source_digest"] == summary["population_source_digests"]["TRAIN"],
            "Step 3 V3 ordered source identity changed")
    pool = {r["source_id"]: r for r in csv_rows(POOL / "canonical_train_reconciled.csv")}
    held = {r["source_id"]: r for r in csv_rows(POOL / "source_hold_ledger.csv")}
    require(len(originals) == 24048 and len(pool) == 3008 and set(held) == set(summary["hold_ids"]) and len(held) == 6,
            "Reconciled pool or held identities changed")
    for sid, row in pool.items():
        authoritative = originals[sid]
        require(all(str(authoritative[f]) == row[f] for f in ("source_id", "source_row_index", "split", "label_id", "original_text", "source_hash"))
                and row["canonical_sha256"] == method.digest(row["label_normalized_text"]), f"Canonical pool identity mismatch: {sid}")
    workbook, = (Path(name) for name in pool_meta["inputs"] if name.endswith("NORMALIZED.xlsx"))
    tin_rows = tin.read_workbook(workbook, tin.expected_rows())
    require(len(tin_rows) == 1570 and set(tin_rows) == {sid for sid, r in pool.items() if r["pool"] == "TIN_WORKBOOK_1570"},
            "Returned workbook ID coverage mismatch")
    for sid, ((text, kind), (note, note_kind)) in tin_rows.items():
        require(text == pool[sid]["label_normalized_text"] and (note or "") == pool[sid]["review_note"]
                and kind not in {"f", "e"} and note_kind not in {"f", "e"}, f"Returned workbook cell mismatch: {sid}")
    require({r["review_status"] for r in pool.values()} == {"TIN_REVIEW_REPORTED", "TEAM_CANONICAL_REVIEW_REPORTED", "REVIEWED_WITH_UNCERTAINTY"}
            and all(r["variant_validation_status"] in {"NOT_ASSESSED", "PENDING_CONTEXTUAL_VALIDATION"} for r in pool.values()),
            "Review acceptance evidence changed. Reconcile it explicitly before proceeding.")
    return originals, train, dev, test, c1_info, pool, held, usable, pool_meta


def held_out(pins, dev, test, pool_meta):
    dev_clean, _, dev_pins = clean.verify_input()
    for path, checksum in dev_pins.items():
        pins.check(path, checksum)
    stage_i, = ((Path(p), sha) for p, sha in pool_meta["inputs"].items() if p.endswith("STAGE_I_FREEZE_MANIFEST.json"))
    stage = pins.read(*stage_i)
    require(stage["status"] == "STAGE_I_FINAL_FREEZE_READY" and len(stage["frozen_sources"]) == 2313, "Stage I authority mismatch")
    pilot, = (Path(p) for p in pool_meta["inputs"] if p.endswith("pilot200_canonical_final_v1.csv"))
    part1 = c3p1.load_official(resource.ARCHIVE / "PART1_V2_BENCHMARK_FREEZE_20261113_V1")
    first_records = [(s.record_id, s.input_text) for s in part1.samples]
    for name, sha in part1.hashes.items():
        pins.check(part1.root / name, sha)
    del part1
    part2 = c3p2.load_official(resource.ARCHIVE)
    second_records = [(f"{s.package_id}/{s.record_id}", s.input_text) for s in part2.samples]
    for file in part2.verified_files:
        pins.check(file.path, file.sha256)
    return {"ORIGINAL_DEV": [(f"dev_{i:06d}", text) for i, text, _ in dev],
            "ORIGINAL_TEST": [(f"test_{i:06d}", text) for i, text, _ in test],
            "CLEAN_CANONICAL_DEV": [(r["source_id"], r["label_normalized_text"]) for r in dev_clean],
            "STAGE_I_CANONICAL_TEST": [(r["source_id"], r["final_canonical"]) for r in stage["frozen_sources"]],
            "PILOT200_CANONICAL_TEST": [(r["source_id"], r["final_canonical"]) for r in csv_rows(pilot)],
            "C3_PART1_FROZEN_RECORD": first_records, "C3_PART2_FROZEN_RECORD": second_records}


def historical(pins, originals):
    review_manifest = json.loads((REVIEW_ROOT / "c5_canonical_review_qa.json").read_bytes())
    name = "c5_candidate_exclusion_hold_ledger.csv"
    review = pins.check(REVIEW_ROOT / name, review_manifest["outputs_sha256"][name])
    earlier = {row["source_id"]: row for row in csv_rows(review)}
    computed = dispositions(originals)
    require(len(earlier) == review_manifest["row_counts"]["ledger"] and all(
        row["source_hash"] == originals[sid]["source_hash"] and row["source_disposition"] == computed[sid][0]
        for sid, row in earlier.items()), "Historical discovery ledger identity drift")
    old = json.loads((HISTORY / "c5_coverage_manifest.json").read_bytes())
    name = "c5_exclusion_hold_ledger.csv"
    ledger = pins.check(HISTORY / name, old["output_sha256"][name])
    blocked = defaultdict(list)
    for row in csv_rows(ledger):
        if row["source_id"] and row["disposition"] in {"EXCLUDE", "HOLD_SOURCE"}:
            blocked[row["source_id"]].append(row["disposition"])
    for row in csv_rows(BASE / "20261119_c5a_balanced_v2/c5_collision_resolution.csv"):
        if row["disposition"] in {"MERGED_ALIAS", "EXCLUDE_DEV_TEST_OVERLAP"}:
            blocked[row["source_id"]].append(row["disposition"])
    return {sid: (disposition, sid in earlier) for sid, (disposition, _) in computed.items()}, dict(blocked)


def evidence_index(references):
    index = defaultdict(list)
    for tag, rows in references.items():
        for sid, text in rows:
            if technical := c1.technical_text(text):
                index[technical].append((tag, sid, text))
    return index


def hits(text, index):
    return [{"reference": tag, "target_id": sid, "match": "EXACT" if text == ref else "TECHNICAL"}
            for tag, sid, ref in index.get(c1.technical_text(text), ())]


def near_flags(eligible, refs, pool):
    refs = {**refs, "CANONICAL_TRAIN_POOL": [(r["source_id"], r["label_normalized_text"]) for r in pool.values()],
            "NEW_TARGET_CANDIDATE": [(sid, found.recipes[0].source.canonical) for sid, found in eligible.items()]}
    query = {sid: (f.recipes[0].source.label_id, f.recipes[0].source.canonical, f.recipes[0].source.canonical)
             for sid, f in eligible.items()}
    _, flags = near_method.collect_matches(query, {tag: [(i, text) for i, (_, text) in enumerate(rows)] for tag, rows in refs.items()})
    return {sid: [{"reference": name, "target_id": refs[name][int(idx.rsplit("_", 1)[1])][0], "match": match}
                  for (name, idx), match in sorted(f.items())] for sid, f in flags.items()}


def write_csv(path, rows):
    fields = list(rows[0])
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    require(list(csv_rows(path)) == [{k: str(v) for k, v in row.items()} for row in rows], f"CSV round trip failed: {path.name}")


def discovery(originals, train, pool, held, blocked, earlier, references, baseline, occupancy, slack):
    all_holdout = evidence_index(references)
    pool_text = evidence_index({"EXISTING_TRAIN_CANONICAL": [(sid, r["label_normalized_text"]) for sid, r in pool.items()],
                                "EXISTING_TRAIN_RAW": [(sid, r["original_text"]) for sid, r in pool.items()]})
    original_text = evidence_index({"ORIGINAL_TRAIN_RAW": [(f"train_{i:06d}", text) for i, text, _ in train]})
    baseline_hashes = {method.digest(r.rendered) for r in baseline}
    occurrences = {}
    candidates = []
    for sid, row in originals.items():
        raw, text, label = (row[k] for k in ("original_text", "scan_text", "label_id"))
        review = pool[sid]["review_status"] if sid in pool else "PENDING_CANONICAL_REVIEW"
        proof = hits(raw, all_holdout) if sid not in pool else []
        same = hits(text, pool_text) if sid not in pool else []
        prior, in_ledger = earlier[sid]
        if sid in held:
            status = "HOLD_EXISTING_CANONICAL_POOL"
            proof = json.loads(held[sid]["hold_reasons"])
        elif sid in pool:
            status = "EXISTING_CAP_USED" if occupancy[sid] == step.CAP else "EXISTING_NO_UNUSED_DISTINCT_RECIPE"
        elif proof:
            status = "EXCLUDE_HELDOUT_OVERLAP"
        elif sid in blocked:
            status = "HOLD_HISTORICAL_DISPOSITION"
            proof = blocked[sid]
        elif same:
            status, proof = "EXCLUDE_EXISTING_TRAIN_TEXT_COLLISION", same
        elif prior not in {"AVAILABLE", "DUPLICATE_REPRESENTATIVE"}:
            status = prior
        elif label not in step.LIMITS:
            status = "OUT_OF_TARGET_HATE"
        else:
            status = "TO_DETECT"
            candidates.append(method.Source(sid, label, text))
        occurrences[sid] = dict(source_id=sid, split="TRAIN", source_row_index=row["source_row_index"],
            gold_label_id=label, gold_label_name=c1.LABELS[label], raw_text=raw, source_hash=row["source_hash"],
            source_provenance=row["provenance"], existing_canonical_text=pool.get(sid, {}).get("label_normalized_text", ""),
            provisional_canonical_text=text if status == "TO_DETECT" else "", canonical_review_status=review,
            in_pool=int(sid in pool), source_precedence=prior, in_historical_disposition_ledger=int(in_ledger), source_flags=method.compact(row["flags"]),
            eligibility_status=status, overlap_or_hold_evidence=method.compact(proof), near_duplicate_flags="[]",
            physical_k1_positions="", distinct_valid_k1_variants_count="", used_slots=occupancy[sid],
            remaining_source_cap=0 if sid in held else step.CAP - occupancy[sid],
            existing_unused_distinct_k1_edges=slack.get(sid, (0, 0, 0))[2],
            admitted_targets="[]", admitted_mapping_ids="[]", position_evidence="[]", variant_witnesses="[]",
            rejected_variants="[]", guard_holds="[]", rank="", candidate_tier="")

    def reject_rendered(text):
        if method.digest(text) in baseline_hashes:
            return [{"match": "EXACT", "reference": "EXISTING_GLOBAL_RENDERED_TEXT"}]
        return hits(text, all_holdout) or hits(text, pool_text) or hits(text, original_text)

    rules = c5_phase2.load_tc_abb(ROOT / "configs/perturbations", "v8")
    doc = json.loads(next(rule.candidate_config_json for rule in rules if rule.phenomenon == step.ABB.phenomenon))
    catalog = {r["mapping_id"]: r["canonical"] for r in doc["candidate_scope"]["identities"]}
    require(len(catalog) == 692, "Abbreviation v8 authority catalog drift")
    eligible = {}
    for start in range(0, len(candidates), step.BATCH):
        batch = candidates[start:start + step.BATCH]
        found = step.detect_abb(batch, rules, catalog, reject_rendered)
        for source in batch:
            sid = source.source_id
            f = found.get(sid, step.Finding())
            row = occurrences[sid]
            if not f.recipes:
                status = ("NO_ABB_V8_MATCH" if not f.positions else "HOLD_FOR_REVIEW_GUARD" if f.holds or not f.rejected
                          else "EXCLUDE_ALL_RENDERED_TEXT_OVERLAP")
                row.update(eligibility_status=status, guard_holds=method.compact(f.holds),
                           rejected_variants=method.compact(f.rejected), physical_k1_positions=0,
                           distinct_valid_k1_variants_count=0)
                continue
            ids = {m for r in f.recipes for m in r.edits[0].literal.mapping_ids}
            variants = [r.witness() for r in f.recipes]
            row.update(eligibility_status="PROVISIONAL_TECHNICALLY_ELIGIBLE", physical_k1_positions=len(f.valid_positions),
                       distinct_valid_k1_variants_count=len(variants), admitted_targets=method.compact(sorted({catalog[m] for m in ids})),
                       admitted_mapping_ids=method.compact(sorted(ids)), position_evidence=method.compact(f.valid_positions),
                       variant_witnesses=method.compact(variants), rejected_variants=method.compact(f.rejected),
                       guard_holds=method.compact(f.holds))
            eligible[sid] = f
        if start % (5 * step.BATCH) == 0:
            print(f"ABB v8 batches: {min(start + step.BATCH, len(candidates))}/{len(candidates)}; provisional sources {len(eligible)}", flush=True)
    near = near_flags(eligible, references, pool)
    for sid, flags in near.items():
        occurrences[sid]["near_duplicate_flags"] = method.compact(flags)
    review = step.shortlist(eligible, near, originals)
    rerun = step.detect_abb([variants[0].source for _, variants in review], rules, catalog, reject_rendered)
    for sid, recipes in review:
        require([r.witness() for r in rerun[sid].recipes] == [r.witness() for r in eligible[sid].recipes]
                and tuple(r.id for r in step.previews(rerun[sid])) == tuple(r.id for r in recipes), f"Non-deterministic variants: {sid}")
    return occurrences, eligible, near, review, len(candidates)


def stage_inputs():
    pins = Pins()
    originals, train, dev, test, authority, pool, holds, usable, meta = inputs(pins)
    refs = held_out(pins, dev, test, meta)
    prior, blocked = historical(pins, originals)
    baseline = step.load_baseline(V3, usable)
    deficit = {(r["quota_type"], r["quota_key"]): r["deficit_before"] for r in step.deficits(baseline, baseline) if r["deficit_before"]}
    require(deficit == {("TOTAL", "ALL"): 18, ("PHENOMENON", "abbreviation"): 18, ("LABEL", "CLEAN"): 16,
                        ("LABEL", "OFFENSIVE"): 2, ("K", 1): 18}, "The replay baseline differs from the confirmed deficits")
    global_csv = [r for r in csv_rows(V3 / "quota_deficits.csv") if r["policy"] == step.POLICY and r["quota_type"] != "JOINT_CELL"
                  and int(r["deficit"]) > 0]
    require({(r["quota_type"], int(r["quota_key"]) if r["quota_type"] == "K" else r["quota_key"]): int(r["deficit"])
             for r in global_csv} == deficit,
            "Pinned V3 quota file disagrees with GLOBAL replay")
    occupancy, slack, upper, count = step.audit_existing(V3 / "capacity_edges.jsonl", baseline, usable)
    require(all(used == total and abb == 0 for sid, (used, total, abb) in slack.items() if originals[sid]["label_id"] in step.LIMITS),
            "Unreconciled spare capacity in the existing V3 deficit labels")
    print(f"Baseline {len(baseline)} replayed, {count} indexed edges checked, slack {slack}", flush=True)
    return pins, originals, train, authority, pool, holds, refs, prior, blocked, baseline, occupancy, slack, upper, count


def review_tables(review, chosen, solved, audit, near):
    from scripts import c5a_step4_review_workbook as excel

    chosen_rids = {r.id for r in solved}
    queue, variants = [], []
    by_priority = sorted(review, key=lambda pair: pair[0] not in chosen)
    for i, (sid, recipes) in enumerate(by_priority, 1):
        review_id = "C5A4-" + sid.removeprefix("train_")
        tier = "01_SOLVER_SELECTED" if sid in chosen else "02_BACKUP"
        # Present the recipes picked by the solver first, so first-pass review sees the witness.
        recipes = sorted(recipes, key=lambda r: r.id not in chosen_rids)
        row = audit[sid]
        row.update(rank=i, candidate_tier=tier)
        warnings = sorted({w for r in recipes for b in r.edits[0].literal.bindings for w in b.warnings})
        queue.append(dict(review_id=review_id, candidate_rank=i, candidate_tier=tier, source_id=sid,
            gold_label_id=row["gold_label_id"], gold_label_name=row["gold_label_name"], raw_text=row["raw_text"],
            existing_canonical_text=row["existing_canonical_text"], proposed_canonical_text=row["provisional_canonical_text"],
            matched_abbreviation_targets=", ".join(json.loads(row["admitted_targets"])),
            matched_mapping_ids=", ".join(json.loads(row["admitted_mapping_ids"])), eligible_k1_positions=row["physical_k1_positions"],
            distinct_valid_k1_variants_count=row["distinct_valid_k1_variants_count"], remaining_source_cap=step.CAP,
            expected_capacity_contribution=sum(r.id in chosen_rids for r in recipes), preview_variant_1=recipes[0].rendered,
            preview_variant_2=recipes[1].rendered if len(recipes) == 2 else "", canonical_review_status=row["canonical_review_status"],
            leakage_check="PASS_EXACT_AND_TECHNICAL", duplicate_check="NEAR_DUPLICATE_FLAG" if near.get(sid) else "PASS_NO_MATCH",
            guard_check="PASS_V8_ON_PREVIEWS", eligibility_status=row["eligibility_status"],
            qa_notes=" | ".join([*warnings, *(f"Near: {f['reference']}/{f['target_id']}" for f in near.get(sid, ()))]),
            **dict.fromkeys(excel.QUEUE_EDIT, "")))
        for ordinal, recipe in enumerate(recipes, 1):
            edit, = recipe.edits
            variants.append(dict(review_id=review_id, source_id=sid, gold_label=row["gold_label_name"],
                canonical_text=recipe.source.canonical, variant_id=recipe.id, variant_text=recipe.rendered,
                phenomenon="Abbreviation", severity="k=1", mapping_id=", ".join(edit.literal.mapping_ids),
                original_edit_position=f"[{edit.position.start},{edit.position.end})", variant_qa_status="TECHNICAL_PASS · HUMAN_PENDING",
                source_review_tier=tier, preview_order=ordinal, **dict.fromkeys(excel.PREVIEW_EDIT, "")))
    return queue, variants


EXCLUSION_EXPLANATIONS = {
    "HOLD_EXISTING_CANONICAL_POOL": "Disposition HOLD đã ghi trong pool 3.008 ID.",
    "EXISTING_CAP_USED": "Nguồn đã dùng cap 2 ở nghiệm V3.",
    "EXISTING_NO_UNUSED_DISTINCT_RECIPE": "Nghiệm V3 đã dùng hết rendered recipe distinct của nguồn này.",
    "EXCLUDE_HELDOUT_OVERLAP": "Exact hoặc technical-normalized overlap với split hoặc record giữ riêng.",
    "HOLD_HISTORICAL_DISPOSITION": "Disposition trước đây chưa được Owner thay đổi.",
    "EXCLUDE_EXISTING_TRAIN_TEXT_COLLISION": "Trùng raw/canonical text trong pool hiện tại.",
    "HOLD_TRAIN_LABEL_CONFLICT": "Nhóm văn bản TRAIN trùng có nhãn xung đột.",
    "HOLD_DUPLICATE_PEER": "Nguồn khác đã đại diện cho nhóm TRAIN trùng.",
    "HOLD_FORMAT_REVIEW": "Tồn tại ký tự hoặc khoảng trắng cần review.",
    "EXCLUDE_EMPTY_SOURCE": "Văn bản trống sau xử lý kỹ thuật.",
    "OUT_OF_TARGET_HATE": "HATE đủ quota trong GLOBAL baseline.",
    "NO_ABB_V8_MATCH": "Không tìm thấy target Abbreviation v8 trên văn bản kỹ thuật.",
    "HOLD_FOR_REVIEW_GUARD": "Abbreviation v8 có hit nhưng chưa có recipe vượt guard hoặc renderer.",
    "EXCLUDE_ALL_RENDERED_TEXT_OVERLAP": "Tất cả recipe render trùng text theo QA của Step 4.",
}


def exclusions_for_excel(audit):
    rows = []
    for row in audit.values():
        status = row["eligibility_status"]
        if status not in EXCLUSION_EXPLANATIONS:
            continue
        tags = []
        for name in ("overlap_or_hold_evidence", "guard_holds", "source_flags"):
            if row[name] not in ("[]", "{}"):
                tags.append(f"{name} {row[name]}")
        evidence = " | ".join(tags)
        if len(evidence) > 540:
            evidence = evidence[:520] + "… Xem audit CSV."
        rows.append(dict(source_id=row["source_id"], gold_label_name=row["gold_label_name"], disposition=status,
                         reason=EXCLUSION_EXPLANATIONS[status], historical_disposition=row["source_precedence"], evidence=evidence))
    return rows


def run(output, test_result):
    from scripts import c5a_step4_review_workbook as excel

    if output.exists():
        raise FileExistsError(output)
    pins, originals, train, authority, pool, held, refs, prior, blocked, baseline, occupancy, slack, bound, edges = stage_inputs()
    audit, eligible, near, review, detected = discovery(originals, train, pool, held, blocked, prior, refs, baseline, occupancy, slack)
    solved, all_shortlist_solve, chosen = step.simulate(baseline, review)
    budget = step.capacity.BUDGET
    outcome = "PROVISIONAL_GLOBAL_CAPACITY_6012_OF_6012" if len(solved) == budget else "CAPACITY_STILL_SHORT"
    labels = Counter(f.recipes[0].source.label_id for f in eligible.values())
    single = Counter(f.recipes[0].source.label_id for f in eligible.values() if len(f.recipes) == 1)
    rows_by_status = Counter(r["eligibility_status"] for r in audit.values())
    require(len(audit) == len(originals) == sum(rows_by_status.values()) and "TO_DETECT" not in rows_by_status, "Incomplete discovery scan")
    stats = dict(dispositions=dict(rows_by_status), detected_abb_sources=detected, candidates=dict(labels), single_valid_variant=dict(single),
                 near_duplicate_sources=len(near), shortlisted=len(review), selected=len(chosen),
                 backup=len(review) - len(chosen), baseline=len(baseline), solved=len(solved), verified_existing_variant_capacity_reused=0,
                 selected_by_label=dict(Counter(r.source.label_id for r in solved if r.source.source_id in chosen)),
                 unrestricted_shortlist_sources=len({r.source.source_id for r in all_shortlist_solve if r.source.source_id not in pool}))
    queue, variants = review_tables(review, chosen, solved, audit, near)
    comparison = step.deficits(baseline, solved)
    capacity = [dict(metric=r["quota_type"], key=r["quota_key"], target=r["target"], baseline=r["before"], provisional=r["after"],
                     remaining_deficit=r["deficit_after"], detail="Quota GLOBAL đã chốt") for r in comparison]
    capacity.extend(dict(metric=metric, key=key, target="", baseline="", provisional=value, remaining_deficit="", detail=detail)
                    for metric, key, value, detail in (
        ("SOLVER", step.POLICY, outcome, "Solver native, replay baseline + preview edges, cap 2."),
        ("INPUT", "Existing usable sources", len(pool) - len(held), "Chỉ đọc pool canonical pinned."),
        ("SUBSET", "Review queue sources", len(review), "Bao gồm nguồn solver chọn và nguồn dự phòng."),
        ("SUBSET", "Selected sources", len(chosen), f"Witness subset solve {len(solved)}/{budget}."),
        ("SUBSET", "Full shortlist solver selection", stats["unrestricted_shortlist_sources"], "Nghiệm trên full shortlist có thể phân bổ lại baseline."),
        ("SUBSET", "Backup sources", len(review) - len(chosen), "Chờ Tín human review."),
        ("SOURCE_CAP", "Maximum variants/source", max(Counter(r.source.source_id for r in solved).values()), "Cap toàn C5-A bằng 2."),
        ("HUMAN_ACCEPTANCE", "New accepted capacity", 0, "Mọi preview hiện chờ review. Current variant evidence chưa xác nhận semantic capacity.")))
    capacity.extend(dict(metric="CANDIDATE", key=row["source_id"], target="", baseline=0, provisional=row["expected_capacity_contribution"],
                         remaining_deficit="", detail=f"{row['candidate_tier']} · {row['gold_label_name']} · Abbreviation k1") for row in queue)
    exclude_rows = exclusions_for_excel(audit)
    report_exclusions = Counter(r["disposition"] for r in exclude_rows)
    minimum_proven = len(solved) == budget and len(chosen) == (budget - step.BASELINE + step.CAP - 1) // step.CAP
    stats.update(minimum_proven=minimum_proven, shortlist_near=sum(bool(near.get(sid)) for sid, _ in review),
                 shortlist_by_label=dict(Counter(row["gold_label_name"] for row in queue)),
                 shortlist_one_variant=sum(row["distinct_valid_k1_variants_count"] == 1 for row in queue),
                 excluded_or_not_routed=sum(n for key, n in report_exclusions.items() if not key.startswith("EXISTING_")),
                 humans_pending=len(queue))
    verify_selection(queue, variants, originals, pool, refs, baseline, solved)
    print(f"Discovery summary: {stats}", flush=True)
    with TemporaryDirectory(prefix="c5a-step4-", dir=output.parent) as tmp:
        stage = Path(tmp) / "deliverables"
        stage.mkdir()
        write_csv(stage / "candidate_eligibility_audit.csv", list(audit.values()))
        write_csv(stage / "quota_deficits_before_after.csv", comparison)
        write_csv(stage / "candidate_capacity_simulation.csv", capacity)
        workbook = stage / "C5A_STEP4_TIN_REVIEW.xlsx"
        readback = excel.create(workbook, queue, variants, capacity, exclude_rows, outcome)
        write_reports(stage, stats, readback, outcome, authority, held, slack, bound, edges, test_result, refs, variants, chosen, solved)
        pins.check_again()
        manifest = {"schema": "c5a-global-source-expansion-v1", "date": "2026-11-21", "status": "DISCOVERY_QA_PASS",
                    "outcome": outcome, "human_review": "TIN_HUMAN_REVIEW_PENDING", "canonical_merge": "PENDING_OWNER_ACCEPTANCE",
                    "official_train_generation": "NO_GO", "git_head": git("rev-parse", "HEAD"), "git_branch": git("branch", "--show-current"),
                    "solver": {"policy": step.POLICY, "budget": budget, "max_per_source": step.CAP, "marginals": step.MARGINALS,
                               "existing_rows": step.BASELINE, "preview_edges": len(variants), "full_v3_edge_index_verified": edges,
                               "replayed_pool_distinct_per_label": bound, "existing_slack_sources": slack, "subset_minimum_proven": minimum_proven,
                               "new_recipe_ids": [r.id for r in solved if r.source.source_id in chosen]},
                    "discovery": stats, "workbook_qa": readback, "rules": {"profile": step.ABB.id, "version": "v8", "catalog_ids": 692,
                    "batch_size": step.BATCH, "shortlist_targets": step.LIMITS, "scope": "Original C1 V2 TRAIN", "k": 1,
                    "parent_authority": "STEP3B_HOTFIX_V1", "preprocessing": "Existing c5_train_candidates.technical_text",
                    "near_duplicates": "Existing c5_dev_preparation.collect_matches; flagged only"},
                    "c1_authority": authority, "held_out_reference_counts": {k: len(v) for k, v in refs.items()}, "tests": test_result,
                    "inputs_sha256": {str(path): checksum for path, checksum in sorted(pins.files.items())},
                    "new_code": {path: aligned._sha(ROOT / path) for path in (
                        "scripts/c5a_source_expansion.py", "scripts/c5a_step4_review_workbook.py", "src/data/c5a_source_expansion.py",
                        "tests/test_c5a_source_expansion.py")},
                    "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": aligned._sha(p)} for p in sorted(stage.iterdir())}}
        (stage / "source_expansion_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        require(all(aligned._sha(stage / n) == info["sha256"] for n, info in manifest["outputs"].items()), "Output checksum readback failed")
        stage.rename(output)
    return manifest


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf-8").strip()


def verify_selection(queue, variants, originals, pool, refs, baseline, solved):
    index = evidence_index(refs)
    ids = {row["source_id"]: row for row in queue}
    texts = {c1.technical_text(row["label_normalized_text"]) for row in pool.values()}
    require(len(ids) == len(queue) and len({r["review_id"] for r in queue}) == len(queue)
            and len({r["variant_id"] for r in variants}) == len(variants), "Shortlist key collision")
    for sid, row in ids.items():
        source = originals[sid]
        require(sid not in pool and row["raw_text"] == source["original_text"] and row["gold_label_id"] == source["label_id"]
                and row["proposed_canonical_text"] == source["scan_text"] not in texts
                and not hits(row["raw_text"], index) and not hits(row["proposed_canonical_text"], index),
                f"Raw/canonical shortlist lineage or leakage failure for {sid}")
        texts.add(row["proposed_canonical_text"])
    for row in variants:
        source = ids[row["source_id"]]
        require(source["review_id"] == row["review_id"] and row["variant_text"] == source[f"preview_variant_{row['preview_order']}"]
                and row["canonical_text"] == source["proposed_canonical_text"] and not hits(row["variant_text"], index),
                "Preview readback, linkage or leakage failure")
    baseline_ids = {r.id for r in baseline}
    selected = {r.id for r in solved}
    preview = {row["variant_id"] for row in variants}
    require(selected <= baseline_ids | preview, "Unknown edge in GLOBAL solve")


def write_reports(root, stats, qa, outcome, authority, held, slack, bound, edges, tests, refs, variants, chosen, solved):
    pool = 3008
    labels = stats["candidates"]
    single = stats["single_valid_variant"]
    sh = stats["shortlist_by_label"]
    picked = Counter(r.source.label_id for r in solved if r.source.source_id in chosen)
    capacity_pct = f"{len(solved)}/{step.capacity.BUDGET}"
    report = ["# C5-A Step 4 · Targeted TRAIN expansion", "",
        f"**DISCOVERY_QA_PASS · {outcome} · TIN_HUMAN_REVIEW_PENDING**", "",
        f"GLOBAL_MARGINAL_QUOTAS được Owner chọn. Pool {pool:,} IDs, gồm {len(held)} HOLD. "
        "Bộ usable 3.002 nguồn gồm 2.481 CLEAN, 201 OFFENSIVE và 320 HATE. Workbook canonical của Tín có 1.570 dòng khớp pool, "
        "với 41 ghi chú được bảo toàn. Existing canonicalization ghi nhận 1.529 TIN_REVIEW_REPORTED, "
        "1.438 TEAM_CANONICAL_REVIEW_REPORTED và 41 REVIEWED_WITH_UNCERTAINTY. Evidence hiện có chưa cấp acceptance cho variant.", "",
        f"Step 3 V3 TRAIN technical QA PASS. Replay 5.994 exact witnesses với source profiles và đọc lại {edges:,} indexed edges. "
        f"Có {pool - len(held) - len(slack):,} nguồn đã dùng đủ cap. {len(slack)} nguồn còn chỗ theo số học gồm "
        + ", ".join(f"`{sid}` (đã dùng {used}, distinct tối đa {distinct}, ABB k1 thêm {abb})" for sid, (used, distinct, abb) in sorted(slack.items()))
        + ". Cận distinct trên trần nhãn xác nhận 5.994. Tái sử dụng 0 slot mới từ pool và 0 variant có verdict human đã chấp nhận.", "",
        f"Kiểm kê đủ **24.048** Original TRAIN rows. Detector Abbreviation v8 chạy trên **{stats['detected_abb_sources']:,}** "
        "dòng CLEAN/OFFENSIVE ngoài pool qua lọc split, identity, duplicate, format và HOLD. Tệp audit giữ một dòng cho mọi source TRAIN. "
        f"Nguồn C1 `{authority['run_id']}`, revision `{authority['splits']['train']['revision']}`. Raw C1, DEV và TEST được xác minh bằng ordered row, CSV và JSONL digests.", "",
        "| Nhãn | Nguồn khả thi kỹ thuật | Đúng 1 variant | 2+ variants | Trong XLSX | Slot được chọn |",
        "|---|---:|---:|---:|---:|---:|",
        *(f"| {c1.LABELS[label]} | {labels.get(label, 0)} | {single.get(label, 0)} | {labels.get(label, 0)-single.get(label, 0)} | {sh.get(c1.LABELS[label],0)} | {picked[label]} |" for label in step.LIMITS), "",
        "## Lọc và ưu tiên", "",
        "- Exact và technical-normalized match đối chiếu Original DEV/TEST, Clean Canonical DEV, Stage I, Pilot200 và frozen C3 Part 1/2 records. "
        "Held-out chỉ cung cấp ID và text tham chiếu. Đồng thời đối chiếu raw/canonical của pool và rendered text với raw TRAIN, pool, held-out và baseline GLOBAL đã chọn.",
        "- Detector đọc cặp TC/ABB v8 do profile yêu cầu, chỉ admit Abbreviation. C3 single-word overlap guard Step 3B, lexical boundaries, NFC/original offsets, mapping HOLD/DISABLED, protected spans và native k1 renderer được giữ. Các lời nhắc contextual ở binding được ghi cho Tín.",
        "- Văn bản provisional dùng đúng technical preprocessing, gồm NFC, trim, newline/tab và ký tự vô hình được phép. Gold label lấy từ C1. Đếm recipe distinct theo rendered text. Trước shortlist, cờ near-duplicate dùng detector hiện có và giữ ở dạng flag. Ưu tiên hai variant, ít cờ và cảnh báo, nguyên văn, đa dạng target và câu dễ đọc.", "",
        "| Disposition | Rows |", "|---|---:|", *(f"| {key} | {count} |" for key, count in sorted(stats["dispositions"].items())), "",
        "## GLOBAL simulation", "",
        f"Mô phỏng **{capacity_pct}**. Solver native dùng exact caps và marginals cũ. Overlay chỉ thêm {len(variants)} preview edges ngoài pool "
        f"vào 5.994 baseline witnesses đã replay. Nghiệm trên toàn shortlist dùng {stats['unrestricted_shortlist_sources']} nguồn mới. "
        f"Nghiệm thu gọn sử dụng **{len(chosen)} nguồn mới**, có **{stats['backup']} nguồn dự phòng**. "
        "Tập nguồn được chọn đã được chạy lại qua cùng solver. CSV quota_before_after lưu số dư theo từng marginal.", "",
        ("Chín nguồn là tối thiểu theo cận cap 2 và có witness kỹ thuật trong overlay. " if stats["minimum_proven"] else "Số nguồn được chọn là witness của overlay hiện tại. ")
        + "Khi đủ budget, nghiệm trên tập cạnh này cũng chứng minh feasibility theo đúng marginals mà không cần build lại toàn bộ Step 3. "
        "Bằng chứng vẫn provisional vì canonical và preview đang chờ human review.", "",
        "## Evidence pins", "",
        f"- Original TRAIN file dùng trong repo `{authority['splits']['train']['local_input']['sha256']}`.",
        f"- C1 frozen TRAIN CSV `{authority['splits']['train']['csv_sha256']}`.",
        f"- Canonical pool `{aligned.DATA_PINS[aligned.TRAIN_DIR + '/canonical_train_reconciled.csv']}`.",
        f"- Step 3 V3 manifest `{START_PINS[V3_SUMMARY / 'input_output_manifest.json']}`.",
        f"- ABB YAML v8 `{resource.RULE_PINS['configs/perturbations/abbreviation_v8_candidate.yaml']}`.",
        f"- TC/ABB v8 authority `{resource.RULE_PINS['data/manifests/g2/tc_abb_candidate_authority_v8.json']}`."]
    (root / "discovery_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    qa_lines = ["# C5-A Step 4 · QA", "", "**DISCOVERY_QA_PASS**", "",
                f"- Tests thực thi `{tests['summary']}` từ `{tests['command']}`.",
                "- PASS exact input pins trước/sau, pool identity và Tín normalized workbook, C3 frozen readers, baseline replay, 2.094.674 edge locators, CSV readback, deterministic ABB shortlist regeneration và GLOBAL subset re-solve.",
                f"- XLSX readback **{qa['status']}** qua openpyxl. {qa['queue_rows']} queue rows, {qa['preview_rows']} preview rows, "
                f"{qa['qa_exclusion_rows']} exclusion rows. Kiểm tra stable key joins, full Unicode, text tĩnh, 8 trường dropdown, 0 formulas, human cells trống và ZIP serialization reproducible.",
                f"- XLSX SHA-256 `{aligned._sha(root / 'C5A_STEP4_TIN_REVIEW.xlsx')}`.",
                f"- Near-duplicate flag trên {stats['near_duplicate_sources']} nguồn provisional, trong đó {stats['shortlist_near']} nguồn trong workbook. "
                "Near review reuse token-window hiện có và không suy ra tương đương ngữ nghĩa.",
                "- Baseline và overlay là khả thi kỹ thuật. Nếu canonical đổi, cần replay và review variant mới. "
                "Số slot review PASS chưa được xác nhận. Baseline witness scope được bảo toàn và C1/C3 giữ nguyên byte."]
    (root / "qa_report.md").write_text("\n".join(qa_lines) + "\n", encoding="utf-8")
    next_lines = ["# C5-A Step 4 · Next gate", "", f"**{outcome} · TIN_HUMAN_REVIEW_PENDING**", "",
        f"Tín mở `C5A_STEP4_TIN_REVIEW.xlsx`. Review {len(chosen)} nguồn `01_SOLVER_SELECTED` trước và dùng {stats['backup']} backup khi cần. "
        "Trong `REVIEW_QUEUE` điền review_decision, reviewed_canonical_text, meaning/gold-label cho canonical và từng preview, reviewer_notes, reviewer và review_date. "
        "Trong `VARIANT_PREVIEW` điền human_variant_decision và ghi chú. Nếu sửa canonical, đánh dấu HOLD cho preview cũ.", "",
        "Sau khi nhận XLSX, dùng cặp review_id/source_id đối chiếu raw, label, canonical và recipe IDs với manifest. Chỉ nhập bản được Owner chấp thuận, giữ nguyên lineage "
        "và đưa ra ngoài các ca blank, HOLD, REJECT hoặc verdict mâu thuẫn. Kiểm tra collision/overlap trên canonical mới, chạy lại Abbreviation v8, "
        "review biến thể nếu canonical hoặc preview thay đổi và giữ đúng meaning/gold label.", "",
        "Chạy lại GLOBAL trên các recipe đủ bằng chứng với cap 2 và đúng marginals. Khi kết quả đạt 6.012/6.012 với acceptance theo authority và QA PASS, "
        "Owner mới chốt quyền chuẩn bị official C5-A augmented TRAIN. Sáu HOLD và nguồn deferred từ Step 3 giữ disposition hiện tại."]
    (root / "next_gate_decision.md").write_text("\n".join(next_lines) + "\n", encoding="utf-8")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--output", type=Path, default=OUTPUT)
    parsed = args.parse_args()
    test_files = ("tests/test_c5a_source_expansion.py", "tests/test_c5_c3_aligned.py", "tests/test_c5_balanced_capacity.py",
                  "tests/test_c5a_import_tin_canonical_review.py")
    test_args = ("-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", *test_files)
    result = subprocess.run([sys.executable, *test_args], cwd=ROOT, capture_output=True, encoding="utf-8")
    if result.returncode:
        sys.exit(result.stdout + result.stderr)
    test_result = {"summary": result.stdout.splitlines()[-1], "command": "python " + " ".join(test_args)}
    print(test_result["summary"], flush=True)
    manifest = run(parsed.output.resolve(), test_result)
    print(manifest["outcome"], manifest["outputs"]["C5A_STEP4_TIN_REVIEW.xlsx"], flush=True)


if __name__ == "__main__":
    main()
