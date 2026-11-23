"""Build the C5-B ranking subset from reconciled DEV and frozen text references."""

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

from scripts import c5b_reconcile_canonical_dev as prior
from scripts.c5_prepare_dev_pool import write_csv
from src.data import c5_dev_preparation as prep, c5_train_candidates as c1

INPUT_DIR = prior.BASE / "20261119_c5b_dev_source_reconciliation_v1"
CANON_TRAIN = prior.INTERIM / "c5_coverage/20261119_c5a_balanced_v2/c5_filtered_source_pool.csv"
PILOT_TEST = prior.INTERIM / "canonical_review/final/pilot200_canonical_final_v1.csv"
STAGE_I = (Path.home() / "Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT"
           / "STAGE_I_FINAL_REVALIDATION_20261113_V1/STAGE_I_FREEZE_MANIFEST.json")
PINS = {
    INPUT_DIR / "c5b_canonical_dev_with_source_id.csv": "20b28c2f683f3852a977df7e5b7c6ed4b969b7e3967ee910a5938fa6ba883f29",
    INPUT_DIR / "c5b_dev_exclusion_ledger.csv": "c1a6f520d0807650965b53c74bd2f1ac775145bcc1f23960a3e6091d7a1d6244",
    CANON_TRAIN: "741dc71289537c8443e5951b042ad4a5a319109f70b350c7bbda1e4800ecd205",
    PILOT_TEST: "9973040492bf6a9e6fbb2f87c1c6f9694ea433471400e4b55b85bbc5c5b3e028",
}
STAGE_I_SHA = "5fb79ad54bb60bdc0ae7faed0e344c330ff2cdd2e248b1243d17be49ae799736"
TRAIN_FIELDS = ("source_id", "source_row_index", "split", "label_id", "original_text", "label_normalized_text",
                "source_hash", "canonical_sha256", "supplied_id", "vihsd_id", "smalllex_id", "canonical_review_basis",
                "variant_validation_status", "eligibility_provenance", "merged_source_ids", "diagnostic_slots_assigned")
LEDGER_FIELDS = ("input_record_number", "source_id", "label_id", "step", "reason", "candidate_source_ids",
                 "retained_source_id", "evidence")
STEPS = ("RAW_OVERLAP", "CANONICAL_OVERLAP", "SOURCE_ID_UNRESOLVED", "EXACT_DUPLICATE", "CANONICAL_COLLISION")
RAW_NAMES = ("ORIGINAL_TRAIN", "ORIGINAL_TEST")


def inputs(stage_path):
    pins = {**PINS, stage_path: STAGE_I_SHA, prior.PREP_RUN / "c5_dev_input_manifest.json": prior.PREP_SHA}
    manifest = json.loads(c1.pinned((prior.PREP_RUN / "c5_dev_input_manifest.json").read_bytes(), prior.PREP_SHA,
                                   "C5-B preparation manifest"))
    lineage = manifest["c1_v2"]
    bundle = Path(lineage["dataset_manifest"]["path"]).parents[2]
    train, dev, test, verified = c1.verify_inputs(bundle, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    if verified["splits"]["validation"]["canonical_row_sha256"] != lineage["splits"]["validation"]["canonical_row_sha256"]:
        raise ValueError("Frozen DEV does not match the reconciliation authority")
    bodies = {p.name: c1.pinned(p.read_bytes(), digest, str(p)) for p, digest in pins.items()}
    rows = prior.csv_records(bodies["c5b_canonical_dev_with_source_id.csv"], prior.OUTPUT_FIELDS)
    ledger = prior.csv_records(bodies["c5b_dev_exclusion_ledger.csv"], prior.LEDGER_FIELDS)
    if len(rows) != prior.EXPECTED_ROWS:
        raise ValueError("Expected 2,650 reconciled DEV records")
    refs = {name: [(prep.source_id(split, i), text) for i, text, _ in population]
            for name, split, population in (("ORIGINAL_TRAIN", "TRAIN", train), ("ORIGINAL_TEST", "TEST", test))}

    canon_train = prior.csv_records(bodies[CANON_TRAIN.name], TRAIN_FIELDS)
    if len(canon_train) != 1438:
        raise ValueError("Canonical TRAIN pool has changed")
    for row in canon_train:
        i = int(row["source_row_index"])
        index, raw, label = train[i]
        if (row["split"] != "TRAIN" or row["source_id"] != prep.source_id("TRAIN", index)
                or (row["original_text"], row["label_id"]) != (raw, str(label))
                or row["source_hash"] != c1.sha(c1.compact([index, raw, label]).encode("utf8"))
                or row["canonical_sha256"] != c1.sha(row["label_normalized_text"].encode("utf8"))):
            raise ValueError(f"Invalid canonical TRAIN lineage: {row['source_id']}")
    refs["CANONICAL_TRAIN_C5A"] = [(r["source_id"], r["label_normalized_text"]) for r in canon_train]

    stage = json.loads(bodies[stage_path.name])
    frozen = stage["frozen_sources"]
    if stage["status"] != "STAGE_I_FINAL_FREEZE_READY" or len(frozen) != 2313:
        raise ValueError("Invalid C3 Stage I canonical authority")
    for row in frozen:
        sid = row["source_id"]
        # C3 uses one-based ORDINAL IDs. Check the raw hash before using the canonical.
        i = int(sid.removeprefix("test_")) - 1
        if not 0 <= i < len(test):
            raise ValueError(f"C3 Stage I ID out of bounds: {sid}")
        _, raw, label = test[i]
        if (sid != f"test_{i+1:06d}" or c1.LABELS[label] != row["label"]
                or row["raw_sha256_utf8"] != c1.sha(raw.encode("utf8"))
                or row["canonical_sha256_utf8"] != c1.sha(row["final_canonical"].encode("utf8"))):
            raise ValueError(f"Invalid Stage I canonical TEST lineage: {sid}")
    refs["CANONICAL_TEST_STAGE_I"] = [(r["source_id"], r["final_canonical"]) for r in frozen]

    pilot = prior.csv_records(bodies[PILOT_TEST.name], ("source_id", "raw_text", "label", "final_canonical", "review_status"))
    for row in pilot:
        i = int(row["source_id"].removeprefix("test_")) - 1
        if (not 0 <= i < len(test) or row["review_status"] != "HUMAN_APPROVED"
                or (row["raw_text"], row["label"]) != (test[i][1], str(test[i][2]))):
            raise ValueError(f"Invalid Pilot200 canonical TEST lineage: {row['source_id']}")
    refs["CANONICAL_TEST_PILOT200"] = [(r["source_id"], r["final_canonical"]) for r in pilot]
    for name, refs_in_corpus in refs.items():
        if len(refs_in_corpus) != len({sid for sid, _ in refs_in_corpus}):
            raise ValueError(f"Duplicate reference source ID in {name}")
    for split in verified["splits"].values():
        spec = split["local_input"]
        pins[Path(spec["path"])] = spec["sha256"]
    return rows, ledger, dev, refs, verified, pins


def reference_indexes(refs):
    indexes = {}
    for corpus, records in refs.items():
        keyed = defaultdict(list)
        for sid, text in records:
            keyed[c1.technical_text(text)].append((sid, text))
        indexes[corpus] = keyed
    return indexes


def text_hits(text, indexes, names):
    key = c1.technical_text(text)
    return {name: [{"source_id": sid, "match_method": prep.EXACT if text == raw else prep.TECHNICAL}
                   for sid, raw in indexes[name].get(key, ())] for name in names if key in indexes[name]}


def old_events(ledger, event):
    return {json.loads(row["input_record_numbers"])[0]: row for row in ledger if row["event"] == event}


def filter_rows(rows, ledger, dev, refs):
    pairs = defaultdict(list)
    for index, text, label in dev:
        pairs[text, str(label)].append(prep.source_id("DEV", index))
    old_raw = old_events(ledger, "RAW_CROSS_SPLIT_OVERLAP")
    old_ambiguous = old_events(ledger, "AMBIGUOUS")
    old_unmatched = old_events(ledger, "UNMATCHED")
    candidates = {}
    for i, row in enumerate(rows, 1):
        ids = candidates[i] = pairs[row["free_text"], row["label_id"]]
        if row["source_id"] and ids != [row["source_id"]]:
            raise ValueError(f"Invalid assigned DEV lineage at input record {i}")
        if not row["source_id"]:
            event = old_ambiguous.get(i) or old_unmatched.get(i)
            if event is None or ids != json.loads(event["candidate_source_ids"]) or len(ids) == 1:
                raise ValueError(f"Unresolved lineage disagrees with the reconciliation ledger at {i}")
    if {i for i, ids in candidates.items() if len(ids) != 1} != old_ambiguous.keys() | old_unmatched.keys():
        raise ValueError("Prior unresolved lineage records do not reconcile")

    indexes = reference_indexes(refs)
    active = dict(enumerate(rows, 1))
    excluded, stages, overlaps = [], [], {}
    reasons = Counter()

    def remove(i, step, reason, evidence, retained=""):
        row = active.pop(i)
        excluded.append(dict(input_record_number=i, source_id=row["source_id"], label_id=row["label_id"],
                             step=step, reason=reason, candidate_source_ids=c1.compact(candidates[i]),
                             retained_source_id=retained, evidence=c1.compact(evidence)))
        reasons[reason] += 1

    def stage(step, action):
        before = len(active)
        action()
        stages.append(dict(step=step, before=before, excluded=before-len(active), after=len(active)))

    def overlap_step(step, field, names):
        hits_by_row = {i: hits for i, row in active.items() if (hits := text_hits(row[field], indexes, names))}
        if step == STEPS[0]:
            if hits_by_row.keys() != old_raw.keys():
                raise ValueError("Raw overlap row set differs from pinned reconciliation ledger")
            for i, hits in hits_by_row.items():
                for name, field_name in zip(RAW_NAMES, ("train_matches", "test_matches"), strict=True):
                    order = lambda records: sorted((h["source_id"], h["match_method"]) for h in records)
                    if order(hits.get(name, ())) != order(json.loads(old_raw[i][field_name])):
                        raise ValueError(f"Raw overlap targets differ from reconciliation ledger at {i}")
        summary = {name: {"exact": 0, "technical_only": 0, "total": 0} for name in names}
        both, raw_union, supplementary_only = 0, 0, 0
        for i, hits in hits_by_row.items():
            for name, targets in hits.items():
                method = "exact" if any(t["match_method"] == prep.EXACT for t in targets) else "technical_only"
                summary[name][method] += 1
                summary[name]["total"] += 1
            both += all(name in hits for name in RAW_NAMES)
            raw_union += any(name in hits for name in RAW_NAMES)
            supplementary_only += not any(name in hits for name in RAW_NAMES)
            remove(i, step, step, {"field": field, "matches": hits})
        overlaps[step] = dict(corpora=summary, union=len(hits_by_row), original_train_test_both=both,
                              original_train_test_union=raw_union, supplementary_only=supplementary_only)

    stage(STEPS[0], lambda: overlap_step(STEPS[0], "free_text", RAW_NAMES))
    stage(STEPS[1], lambda: overlap_step(STEPS[1], "label_normalized_text", tuple(refs)))

    def unresolved():
        for i, row in list(active.items()):
            if not row["source_id"]:
                reason = "AMBIGUOUS_SOURCE_ID" if candidates[i] else "UNMATCHED_SOURCE_ID"
                remove(i, STEPS[2], reason, {"prior_event": reason.removesuffix("_SOURCE_ID"),
                                             "source_id_basis": "frozen DEV exact raw+label"})

    stage(STEPS[2], unresolved)

    def duplicate_groups(step, key):
        groups = defaultdict(list)
        for i, row in active.items():
            groups[key(row)].append(i)
        for members in groups.values():
            if len(members) < 2:
                continue
            labels = {active[i]["label_id"] for i in members}
            first = min(members, key=lambda i: (active[i]["source_id"], i))
            different = len(labels) > 1
            target = "" if different else active[first]["source_id"]
            group = [dict(input_record_number=i, source_id=active[i]["source_id"], label_id=active[i]["label_id"])
                     for i in members]
            surfaces = {i: active[i]["label_normalized_text"] for i in members}
            label_by_record = {i: active[i]["label_id"] for i in members}
            for i in members:
                if different or i != first:
                    if different:
                        exact = any(surfaces[i] == surfaces[j] and label_by_record[i] != label_by_record[j]
                                    for j in members)
                    else:
                        exact = surfaces[i] == surfaces[first]
                    reason = step if step == STEPS[3] else f"{step}_{'CROSS_LABEL' if different else 'SAME_LABEL'}"
                    remove(i, step, reason, {"group": group, "match_method": prep.EXACT if exact else prep.TECHNICAL}, target)

    stage(STEPS[3], lambda: duplicate_groups(STEPS[3], lambda r: tuple(r[k] for k in prior.FIELDS)))
    stage(STEPS[4], lambda: duplicate_groups(STEPS[4], lambda r: c1.technical_text(r["label_normalized_text"])))
    result = list(active.values())
    ids = {row["source_id"] for row in result}
    if (len(ids) != len(result) or "" in ids or len(result) + len(excluded) != len(rows)
            or len({row["input_record_number"] for row in excluded}) != len(excluded)):
        raise ValueError("Final DEV lineage or stage accounting failed")
    labels_by_raw = defaultdict(set)
    for row in result:
        labels_by_raw[row["free_text"]].add(row["label_id"])
        if (not c1.technical_text(row["label_normalized_text"])
                or text_hits(row["free_text"], indexes, RAW_NAMES)
                or text_hits(row["label_normalized_text"], indexes, tuple(refs))):
            raise ValueError(f"Final DEV contains an invalid canonical or overlap: {row['source_id']}")
    if any(len(labels) > 1 for labels in labels_by_raw.values()) or len(result) != len({
            c1.technical_text(row["label_normalized_text"]) for row in result}):
        raise ValueError("Unresolved DEV label conflict or canonical collision")
    return result, excluded, stages, overlaps, reasons


def near_flags(rows, refs):
    flags = defaultdict(list)
    for field, corpora in (("free_text", {name: refs[name] for name in RAW_NAMES}),
                           ("label_normalized_text", refs)):
        queries = {i: (int(row["label_id"]), row[field], c1.technical_text(row[field]))
                   for i, row in enumerate(rows)}
        references = dict(corpora, DEV_RANKING=[(row["source_id"], row[field]) for row in rows])
        # The existing near-duplicate audit uses integer reference indexes. Restore
        # frozen IDs in evidence, including the distinct C3 TEST ID convention.
        _, near = prep.collect_matches(queries, {name: [(i, text) for i, (_, text) in enumerate(records)]
                                                   for name, records in references.items()})
        for i, matches in near.items():
            for (name, index_id), method in sorted(matches.items()):
                sid, _ = references[name][int(index_id.rsplit("_", 1)[1])]
                flags[rows[i]["source_id"]].append(dict(field=field, reference=name, source_id=sid,
                                                        match_method=method))
    return dict(sorted(flags.items()))


def report(manifest):
    stats = manifest["stats"]
    steps, reasons = stats["steps"], stats["exclusion_reasons"]
    lines = ["# C5-B · Tập DEV sạch cho ranking", "",
             f"**PASS** · Giữ {stats['retained_rows']} nguồn DEV có ID duy nhất. "
             "Canonical của Tín, nhãn và thứ tự tương đối được giữ nguyên.", "",
             "| Bước | Trước | Loại ở bước | Sau |", "| --- | ---: | ---: | ---: |"]
    titles = ("Raw overlap với Original TRAIN/TEST", "Canonical overlap với các nguồn tham chiếu",
              "Source ID chưa giải được", "Exact duplicate theo ba trường", "Canonical collision")
    for title, step in zip(titles, steps, strict=True):
        lines.append(f"| {title} | {step['before']} | {step['excluded']} | {step['after']} |")
    lines.extend(["", "Mỗi bản ghi chỉ được loại ở bước đầu tiên khớp chính sách. Ledger ghi một lý do chính "
                  "cho mỗi dòng và giữ các ID đối chiếu. Số bản ghi trong ledger bắt đầu từ 1 sau header.", "",
                  "## Overlap theo nguồn tham chiếu", "",
                  "Exact so sánh nguyên văn. Normalized-only áp dụng NFC, trim hai đầu, đổi CRLF/CR/LF/tab thành "
                  "khoảng trắng và bỏ U+200B/U+FEFF. Cả hai cách so sánh phân biệt hoa thường. "
                  "Mỗi dòng chỉ tính một lần trong từng cột nguồn. Các cột nguồn có thể giao nhau.", "",
                  "| DEV field | Tham chiếu | Exact | Normalized-only | Tổng |",
                  "| --- | --- | ---: | ---: | ---: |"])
    for step, field in zip(STEPS[:2], ("Raw", "Canonical"), strict=True):
        view = stats["overlap"][step]
        for name, counts in view["corpora"].items():
            lines.append(f"| {field} | {name} | {counts['exact']} | {counts['technical_only']} | {counts['total']} |")
    raw = stats["overlap"][STEPS[0]]
    canonical = stats["overlap"][STEPS[1]]
    lines.extend(["", f"- Raw overlap trùng cả Original TRAIN và TEST có **{raw['original_train_test_both']} dòng**. "
                  f"Đối chiếu lại đủ **{raw['union']} dòng** cùng ID tham chiếu và phương thức trong ledger reconciliation.",
                  f"- Sau bước raw, canonical overlap với Original TRAIN hoặc TEST có **{canonical['original_train_test_union']} dòng**, "
                  f"trong đó **{canonical['original_train_test_both']}** trùng cả hai. Canonical TRAIN/TEST xác minh bổ sung "
                  f"thêm **{canonical['supplementary_only']} dòng** ngoài các overlap này.",
                  "- Tham chiếu canonical gồm 1.438 source TRAIN của C5-A V2 đã chốt, 2.313 source TEST Stage I "
                  "và 200 source TEST Pilot200. Hai tập canonical TEST có thể chung source. Các tập này chỉ dùng văn bản để kiểm tra overlap.",
                  "", "## Lineage, duplicate và QA", "",
                  f"- **{reasons.get('AMBIGUOUS_SOURCE_ID', 0)} ambiguous** bị loại ở bước ID. "
                  f"**{stats['ambiguous_removed_at_overlap_steps']} ambiguous** đã được tính ở bước overlap. "
                  f"**{reasons.get('UNMATCHED_SOURCE_ID', 0)} unmatched** bị loại ở bước ID.",
                  f"- Exact duplicate loại **{reasons.get('EXACT_DUPLICATE', 0)} dòng** sau khi gán lineage. "
                  f"Canonical collision loại **{reasons.get('CANONICAL_COLLISION_SAME_LABEL', 0)}** dòng cùng nhãn và "
                  f"**{reasons.get('CANONICAL_COLLISION_CROSS_LABEL', 0)}** dòng khác nhãn.",
                  f"- Near-duplicate FLAG trên **{stats['near_flagged_sources']} source** được giữ. "
                  "Manifest lưu ID tham chiếu, trường văn bản và loại tín hiệu. Không có dòng bị loại vì near-duplicate.",
                  f"- Source ID coverage **{stats['retained_rows']}/{stats['retained_rows']} (100%)**. "
                  "QA sau lọc xác nhận 0 raw overlap với Original TRAIN/TEST, 0 canonical overlap với Original và các tập canonical tham chiếu "
                  "theo cả exact và normalized, 0 conflict chưa giải quyết. CSV đọc lại giữ đúng nội dung của các dòng được chọn.",
                  "", "| Gold label | Số nguồn |", "| --- | ---: |"])
    lines.extend(f"| {label} | {count} |" for label, count in stats["retained_gold_labels"].items())
    lines.extend(["", f"SHA-256 của subset CSV `{manifest['outputs']['c5b_clean_dev_ranking.csv']['sha256']}`. "
                  f"SHA-256 của danh sách source ID có thứ tự `{manifest['retained_source_ids_sha256']}`.", "",
                  "## Kế hoạch Coverage Audit", "",
                  "1. Part 1 lập coverage k=1 theo đủ bảy phenomena và gold label. Ghi source ID, vị trí đủ điều kiện và rule provenance.",
                  "2. Part 2 đếm source có E ≥ 1, E ≥ 2 và E ≥ 3 theo label, phenomenon và subtype. "
                  "Kiểm tra riêng khả năng tạo quartet k0/k1/k2/k3 trên cùng source với vị trí lồng nhau và không giao nhau. "
                  "Báo cáo coverage theo k và phân biệt khả thi kỹ thuật với meaning và label preservation đã xác minh.",
                  "3. Audit SEP, SUB_LEET và MASK riêng trong Obfuscation. Audit SPLIT và MERGE riêng trong Spacing. "
                  "Khi tổng hợp phenomenon, đếm source duy nhất và giữ subtype trong từng quartet.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="20261119_c5b_clean_dev_ranking_v1")
    parser.add_argument("--stage-i", type=Path, default=STAGE_I)
    args = parser.parse_args()
    if not args.run_id.isascii() or not args.run_id.replace("_", "").isalnum():
        parser.error("Run ID must use ASCII letters, digits and underscores")
    output = prior.BASE / args.run_id
    if output.exists():
        raise FileExistsError(output)
    rows, ledger, dev, refs, verified, pins = inputs(args.stage_i)
    retained, excluded, stages, overlaps, reasons = filter_rows(rows, ledger, dev, refs)
    flags = near_flags(retained, refs)
    labels = Counter(row["label_id"] for row in retained)
    ambiguous = old_events(ledger, "AMBIGUOUS")
    ids = [row["source_id"] for row in retained]
    stats = dict(input_rows=len(rows), retained_rows=len(retained), excluded_rows=len(excluded), steps=stages,
                 overlap=overlaps, exclusion_reasons=dict(reasons), near_flagged_sources=len(flags),
                 ambiguous_input_rows=len(ambiguous),
                 ambiguous_removed_at_overlap_steps=sum(e["step"] in STEPS[:2] and e["input_record_number"] in ambiguous
                                                       for e in excluded),
                 retained_gold_labels={label: labels[str(i)] for i, label in c1.LABELS.items()})
    with tempfile.TemporaryDirectory(dir=prior.BASE, prefix=".clean-dev-") as directory:
        stage = Path(directory) / "artifacts"
        stage.mkdir()
        subset = stage / "c5b_clean_dev_ranking.csv"
        audit = stage / "c5b_clean_dev_exclusion_ledger.csv"
        write_csv(subset, prior.OUTPUT_FIELDS, retained)
        write_csv(audit, LEDGER_FIELDS, sorted(excluded, key=lambda row: row["input_record_number"]))
        removed = {row["input_record_number"] for row in excluded}
        if prior.csv_records(subset.read_bytes(), prior.OUTPUT_FIELDS) != [
                row for i, row in enumerate(rows, 1) if i not in removed]:
            raise ValueError("Readback differs from the original ordered retained records")
        manifest = dict(schema="c5b-clean-dev-ranking-v1", run_id=args.run_id, status="PASS",
                        c1_run_id=verified["run_id"], c1_dataset_manifest=verified["dataset_manifest"],
                        frozen_splits=verified["splits"], inputs={p.resolve().as_posix(): sha for p, sha in pins.items()},
                        source_id_basis="dev_NNNNNN from zero-based frozen C1 Validation index; verified by exact raw and label",
                        reference_corpora={name: len(population) for name, population in refs.items()},
                        reference_usage="Overlap and near-duplicate text comparison only",
                        filtering_config=dict(order=STEPS, overlap_key="Exact or c5_train_candidates.technical_text",
                            normalized_key="NFC, trim, CRLF/CR/LF/tab to space, remove U+200B/U+FEFF; case-sensitive",
                            raw_overlap_references=RAW_NAMES, canonical_overlap_references=list(refs),
                            exact_duplicate_key=prior.FIELDS, collision_key="technical_text(label_normalized_text)",
                            tie_break="smallest verified source ID, then original record for repeated identical IDs",
                            collision_cross_label="exclude all", ambiguous_unproven="exclude from ranking",
                            near_duplicates={"action": "FLAG_ONLY", "methods": [prep.NEAR_FORMAT, prep.NEAR_TOKEN],
                                             "min_tokens": prep.NEAR_MIN_TOKENS, "max_tokens": prep.NEAR_MAX_TOKENS,
                                             "scope": "Raw/original and canonical/original+canonical, plus retained DEV within each view"}),
                        stats=stats, near_duplicate_flags=flags,
                        qa=dict(source_ids_verified=len(ids), unique_source_ids=len(set(ids)), raw_overlap_rows=0,
                                canonical_overlap_rows=0, unresolved_conflicts=0, csv_round_trip="PASS"),
                        retained_source_ids_sha256=c1.sha(c1.compact(ids).encode("utf8")), outputs={})
        for path in (subset, audit):
            manifest["outputs"][path.name] = c1.descriptor(output / path.name, path.read_bytes())
        report_path = stage / "c5b_clean_dev_filter_report.md"
        report_path.write_text(report(manifest), encoding="utf8", newline="\n")
        manifest["outputs"][report_path.name] = c1.descriptor(output / report_path.name, report_path.read_bytes())
        (stage / "c5b_clean_dev_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                                         encoding="utf8", newline="\n")
        for path, digest in pins.items():
            c1.pinned(path.read_bytes(), digest, str(path))
        stage.rename(output)
    print(c1.compact(stats))
    print(f"PASS: {output}")


if __name__ == "__main__":
    main()
