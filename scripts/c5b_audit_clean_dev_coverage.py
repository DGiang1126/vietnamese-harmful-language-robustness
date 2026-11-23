"""Audit Part 1 and nested Part 2 recipes on the pinned C5-B Clean DEV."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import c5b_reconcile_canonical_dev as reconciliation
from src.data import c5b_coverage as coverage, c5_train_candidates as c5

CLEAN = reconciliation.BASE / "20261119_c5b_clean_dev_ranking_v1"
CSV_NAME = "c5b_clean_dev_ranking.csv"
CSV_SHA = "17ecff89134db8033eb6fa403dfbd5d8ab5320aac14bcae7e98b2beecf9c8546"
CLEAN_MANIFEST_SHA = "e03ae07a65469cb1ca16b6370b16d698b1d36412147c55b8601941f3efed71ba"
ORDER_SHA = "e9326b36603f04c492ec37421b61ebff786ff5bc30c0e3f261bcc9639951d7ef"
LABEL_COUNTS = {"0": 1791, "1": 187, "2": 244}
TABLE_NAME = "c5b_dev_source_coverage.csv"
REPORT_NAME = "c5b_dev_coverage_summary.md"
QA_NAME = "c5b_dev_coverage_qa.md"
MANIFEST_NAME = "c5b_dev_coverage_manifest.json"
METRICS = ("part1_E", "part1_recipe", "severity_E", "severity_E_union", "nested_max_k",
           "operator_only_part1_E", "operator_only_part1_recipe", "operator_only_severity_E", "operator_only_nested_max_k")


def verify_input():
    manifest_path = CLEAN / "c5b_clean_dev_manifest.json"
    manifest = json.loads(c5.pinned(manifest_path.read_bytes(), CLEAN_MANIFEST_SHA, "Clean DEV manifest"))
    expected_qa = dict(source_ids_verified=2222, unique_source_ids=2222, raw_overlap_rows=0,
                       canonical_overlap_rows=0, unresolved_conflicts=0, csv_round_trip="PASS")
    if manifest["status"] != "PASS" or manifest["c1_run_id"] != c5.RUN_ID or manifest["qa"] != expected_qa:
        raise ValueError("Clean DEV gate or frozen C1 lineage mismatched")
    if manifest["outputs"][CSV_NAME]["sha256"] != CSV_SHA or manifest["retained_source_ids_sha256"] != ORDER_SHA:
        raise ValueError("Clean DEV manifest does not bind the expected CSV and source order")
    pins = {manifest_path: CLEAN_MANIFEST_SHA}
    for name, spec in manifest["outputs"].items():
        pins[CLEAN / name] = spec["sha256"]
    for path, sha in pins.items():
        c5.pinned(path.read_bytes(), sha, str(path))
    rows = reconciliation.csv_records(c5.pinned((CLEAN / CSV_NAME).read_bytes(), CSV_SHA, CSV_NAME),
                                       reconciliation.OUTPUT_FIELDS)
    ids = [row["source_id"] for row in rows]
    if (len(rows) != 2222 or len(set(ids)) != len(rows) or c5.sha(c5.compact(ids).encode("utf8")) != ORDER_SHA
            or Counter(row["label_id"] for row in rows) != LABEL_COUNTS):
        raise ValueError("Clean DEV row count, label distribution or ordered ID coverage mismatched")
    if not (CLEAN / "c5b_clean_dev_filter_report.md").read_text(encoding="utf8").startswith("# C5-B"):
        raise ValueError("Unexpected Clean DEV filter report")

    authority = Path(manifest["c1_dataset_manifest"]["path"])
    contract = authority.parents[1] / "protocol/LABEL_PREPROCESSING_CONTRACT.json"
    pins.update({authority: c5.DATASET_SHA, contract: c5.LABEL_CONTRACT_SHA})
    frozen = json.loads(c5.pinned(authority.read_bytes(), c5.DATASET_SHA, "C1 dataset authority"))["splits"]["validation"]
    labels = json.loads(c5.pinned(contract.read_bytes(), c5.LABEL_CONTRACT_SHA, "C1 label authority"))["labels"]
    if labels != {str(i): label for i, label in c5.LABELS.items()}:
        raise ValueError("Frozen gold labels differ from C5 mapping")
    spec = manifest["frozen_splits"]["validation"]
    if any(spec[k] != v for k, v in frozen.items()):
        raise ValueError("Clean DEV Validation source disagrees with C1 authority")
    dev = ROOT / "data/raw/dev.csv"
    pins[dev] = spec["local_input"]["sha256"]
    c5.pinned(dev.read_bytes(), pins[dev], "Local Original DEV bytes")
    dev_rows, _ = c5.verify_split(dev, frozen, frozen=False)
    dev_by_id = {f"dev_{i:06d}": (text, str(label)) for i, text, label in dev_rows}

    raw_path = reconciliation.BASE / "20261119_c5b_dev_source_reconciliation_v1/c5b_canonical_dev_with_source_id.csv"
    pins[raw_path] = manifest["inputs"][raw_path.resolve().as_posix()]
    reconciliation_rows = reconciliation.csv_records(c5.pinned(raw_path.read_bytes(), pins[raw_path], str(raw_path)),
                                                      reconciliation.OUTPUT_FIELDS)
    reconciliation_keys = {r["source_id"] for r in rows}
    if [row for row in reconciliation_rows if row["source_id"] in reconciliation_keys] != rows:
        raise ValueError("Canonical text or source order changed between reconciliation and Clean DEV")
    if any(dev_by_id.get(r["source_id"]) != (r["free_text"], r["label_id"])
           or not c5.technical_text(r["label_normalized_text"]) for r in rows):
        raise ValueError("Clean DEV raw text, gold label or canonical authority mismatched")
    return rows, manifest, pins


def scope_metrics(details, tracks):
    part1 = set()
    part1_recipe = False
    severity = set()
    E, max_k = 0, 0
    for track in tracks:
        item = details[track.profile]
        positions = {p["position_id"] for p in item["positions"]}
        E = max(E, len(positions))
        severity.update(positions)
        max_k = max(max_k, len(item["severity"]["position_ids"]))
        if track.part1:
            part1.update(positions)
            part1_recipe |= item["part1"] is not None
    return len(part1), int(part1_recipe), E, len(severity), max_k


def metrics(details, tracks):
    overall = scope_metrics(details, tracks)
    op = scope_metrics(details, [t for t in tracks if t.operator_only])
    return dict(zip(METRICS, (*overall, op[0], op[1], op[2], op[4]), strict=True))


def one_source(row, view, findings):
    sid, raw = row["source_id"], row["label_normalized_text"]
    detail = {t.profile: coverage.audit_track(raw, view, findings.get((sid, t.profile), ()), t)
              for t in coverage.TRACKS}
    keys = dict(source_id=sid, label_id=row["label_id"], gold_label=c5.LABELS[int(row["label_id"])],
                canonical_sha256=coverage.digest(raw))
    for ph, tracks in coverage.PH_TRACKS.items():
        yield dict(keys, level="PHENOMENON", phenomenon=ph, subtype="", profile="", provenance="UNION_BY_SOURCE",
                   **metrics(detail, tracks), position_evidence="", holds="", part1_witness="", nested_witness="",
                   meaning_label_evidence="NOT_ASSESSED")
        for track in tracks:
            item = detail[track.profile]
            yield dict(keys, level="PROFILE", phenomenon=ph, subtype=track.subtype, profile=track.profile,
                       provenance="OPERATOR_ONLY" if track.operator_only else "SHARED_RESOURCE_DIAGNOSTIC",
                       **metrics(detail, [track]), position_evidence=c5.compact(item["positions"]),
                       holds=c5.compact(item["holds"]), part1_witness=c5.compact(item["part1"]),
                       nested_witness=c5.compact(item["severity"]), meaning_label_evidence="NOT_ASSESSED")


def accumulate(counts, fields):
    counts.update(population=1, part1_eligible=fields["part1_E"] > 0, part1_positions=fields["part1_E"],
                  part1_recipe=fields["part1_recipe"], severity_positions=fields["severity_E_union"],
                  operator_part1=fields["operator_only_part1_recipe"], operator_quartets=fields["operator_only_nested_max_k"] >= 3)
    for k in (1, 2, 3):
        counts[f"E{k}"] += fields["severity_E"] >= k
        counts[f"k{k}"] += fields["nested_max_k"] >= k


def verify_row(record, raw, evidence):
    item = json.loads(record["position_evidence"])
    nested = json.loads(record["nested_witness"])
    part1 = json.loads(record["part1_witness"])
    try:
        actual = evidence[record["profile"]]
    except KeyError as error:
        raise ValueError("Missing or repeated coverage profile") from error
    if (item != actual["positions"] or nested != actual["severity"] or part1 != actual["part1"]
            or json.loads(record["holds"]) != actual["holds"]):
        raise ValueError("CSV recipe readback mismatch")
    positions = {p["position_id"]: tuple(p["original_span"]) for p in item}
    keys = nested["position_ids"]
    spans = [positions[key] for key in keys]
    if (len(positions) != len(item) or any(not 0 <= start < end <= len(raw) for start, end in positions.values())
            or len(keys) != len(set(keys)) or len(keys) != len(nested["replacement_sha256"]) or len(keys) > 3
            or any(a[1] > b[0] for a, b in zip(spans, spans[1:]))
            or len(set(nested["prefix_sha256"])) != len(keys)+1 or nested["prefix_sha256"][0] != coverage.digest(raw)
            or (part1 and (part1["position_id"] not in positions or part1["prefix_sha256"] == coverage.digest(raw)))):
        raise ValueError("Coverage recipe violates physical geometry or prefix constraints")


def write_audit(path, sources, views, findings):
    summary, qa = defaultdict(Counter), Counter()
    profiles = len(coverage.TRACKS)
    total_rows = 0
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = None
        for r in sources:
            records = list(one_source(r, views[r["source_id"]], findings))
            if writer is None:
                writer = csv.DictWriter(stream, tuple(records[0]))
                writer.writeheader()
            writer.writerows(records)
            total_rows += len(records)
            qa["non_nfc_canonical_sources"] += views[r["source_id"]][0] != r["label_normalized_text"]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        checked = 0
        for r in sources:
            raw = r["label_normalized_text"]
            replay = list(one_source(r, views[r["source_id"]], findings))
            evidence = {x["profile"]: {name: json.loads(x[field]) for name, field in (
                ("positions", "position_evidence"), ("holds", "holds"), ("part1", "part1_witness"),
                ("severity", "nested_witness"))} for x in replay if x["level"] == "PROFILE"}
            for expected in replay:
                row = next(reader)
                if row != {k: str(v) for k, v in expected.items()}:
                    raise ValueError("Coverage CSV lineage, order or metric changed on readback")
                if row["level"] == "PROFILE":
                    verify_row(row, raw, evidence)
                    qa["physical_positions_checked"] += len(evidence[row["profile"]]["positions"])
                    qa["nested_full_witnesses_checked"] += expected["nested_max_k"] == 3
                    qa["profiles_with_holds"] += bool(evidence[row["profile"]]["holds"])
                for label in ("ALL", row["gold_label"]):
                    accumulate(summary[row["phenomenon"], row["profile"], label], expected)
                checked += 1
        if next(reader, None) is not None or checked != total_rows or checked != len(sources)*(profiles+len(c5.PHENOMENA)):
            raise ValueError("Unexpected source-level coverage table population")
    qa["checked_rows"] = total_rows
    return summary, qa


def table(headers, rows):
    return "\n".join("| " + " | ".join(map(str, fields)) + " |"
                     for fields in (headers, ["---"]*len(headers), *rows))


def summary_report(summary):
    overall = [(ph, summary[ph, "", "ALL"]) for ph in c5.PHENOMENA]
    rows = [(ph, counts["part1_eligible"], counts["population"]-counts["part1_eligible"], counts["part1_positions"],
             counts["part1_recipe"], counts["E1"], counts["E2"], counts["E3"], counts["k1"], counts["k2"],
             counts["k3"], counts["operator_part1"], counts["operator_quartets"]) for ph, counts in overall]
    breakdown = []
    for (ph, profile, label), m in summary.items():
        if label == "ALL":
            continue
        track = coverage.TRACK_BY_PROFILE.get(profile)
        name = f"{track.subtype} / {profile}" if track else "Phenomenon total"
        part1 = track is None or track.part1
        breakdown.append((ph, name, label, m["population"], m["part1_eligible"] if part1 else "—",
                          m["part1_positions"] if part1 else "—", m["part1_recipe"] if part1 else "—",
                          m["E1"], m["E2"], m["E3"], m["k1"], m["k2"], m["k3"]))
    breakdown.sort(key=lambda row: (c5.PHENOMENA.index(row[0]), row[1] != "Phenomenon total", row[1], row[2]))
    gaps = []
    for ph, _ in overall:
        per_label = [(label, summary[ph, "", label]) for label in c5.LABELS.values()]
        least1 = min(per_label, key=lambda p: (p[1]["part1_recipe"]/p[1]["population"], p[0]))
        least3 = min(per_label, key=lambda p: (p[1]["k3"]/p[1]["population"], p[0]))
        a, b = least1[1], least3[1]
        gaps.append((ph, least1[0], f"{a['part1_recipe']}/{a['population']}", least3[0], f"{b['k3']}/{b['population']}"))
    zero_part1 = [(ph, profile or "PHENOMENON", label) for (ph, profile, label), m in summary.items()
                  if label != "ALL" and not m["part1_recipe"] and
                  (not profile or coverage.TRACK_BY_PROFILE[profile].part1)]
    zero_quartets = [(ph, profile or "PHENOMENON", label) for (ph, profile, label), m in summary.items()
                     if label != "ALL" and not m["k3"]]
    return "\n".join([
        "# C5-B · Clean DEV Coverage Audit", "",
        "**INPUT VERIFIED · 2.222 nguồn DEV**. CLEAN 1.791, OFFENSIVE 187, HATE 244. "
        "**QA PASS** cho phạm vi kỹ thuật của audit. **Meaning/gold-label preservation của variants chưa được thẩm định.**", "",
        "## Tổng hợp theo phenomenon", "",
        table(("Phenomenon", "P1 source eligible", "P1 non-eligible", "P1 positions", "P1 recipe k1", "P2 E≥1", "E≥2", "E≥3",
               "P2 k1", "k2", "Quartet k0–k3", "P1 k1 operator-only", "Quartet operator-only"), rows), "",
        "P1 eligible đếm source có ít nhất một span qua guard với một replacement khả dụng ở cấp local. P1 recipe k1 kiểm tra "
        "thêm câu sau một edit. P2 E là số span distinct trong một profile/subtype. Hàng phenomenon xét max E trên các profile "
        "và đếm mỗi source một lần. P1 positions hợp nhất span giống hệt giữa các track cùng phenomenon. "
        "P2 k1/k2/k3 đếm source có một prefix chain tới k tương ứng. Một quartet có đủ bốn mức trong cùng profile/subtype. "
        "Số nguồn trong các cột phenotype có thể giao nhau giữa phenomena.", "",
        "## Phân bố gold label và subtype/profile", "",
        table(("Phenomenon", "Subtype / Profile", "Nhãn", "N", "P1 eligible", "P1 positions", "P1 recipe k1", "P2 E≥1", "E≥2", "E≥3",
               "P2 k1", "k2", "Quartet"), breakdown), "",
        "Dấu `—` biểu thị profile chỉ dùng cho severity. Số non-eligible trong từng stratum bằng N trừ P1 eligible.", "",
        "## Coverage thấp và strata trống", "",
        table(("Phenomenon", "Nhãn thấp nhất P1", "P1 recipe / N", "Nhãn thấp nhất quartet", "Quartet / N"), gaps), "",
        "Zero P1 recipe gồm " + (", ".join("/".join(t) for t in sorted(zero_part1)) if zero_part1 else "không có stratum") + ".", "",
        "Zero quartet gồm " + (", ".join("/".join(t) for t in sorted(zero_quartets)) if zero_quartets else "không có stratum") + ".", "",
        "Các tỷ lệ chỉ mô tả mẫu hiện có. Gate QA xác nhận lineage và phép đo, chưa áp ngưỡng coverage để quyết định tuyển chọn.", "",
        "## Provenance và phạm vi phiên bản", "",
        table(("Profile", "Subtype", "Phạm vi audit", "Nguồn hiện có"), [
            (t.profile, t.subtype, "Operator-only" if t.operator_only else "Shared diagnostic", t.provenance)
            for t in coverage.TRACKS]), "",
        "TC/ABB v4 và EL51 v2 dùng tài nguyên lexical dùng chung. MERGE dùng đúng allowlist cohesive spans đóng băng và workbook "
        "Span Review khớp checksum. Tính độc lập với TEST của việc chọn lexical targets/spans chưa đủ bằng chứng cho bốn profile này. "
        "Chúng chỉ đóng góp vào cột diagnostic. Cột operator-only phản ánh các profile chạy bằng phép biến đổi và guard hiện có, "
        "không nạp positive lexicon hay bảng chọn occurrence C3 TEST. Điều này không chứng minh toàn bộ lịch sử thiết kế guard độc lập với TEST.", "",
        "OBF dùng v1 SEP/LEET/M9E MASK trên token qua structural guard 3–20 graphemes của C5 V3. "
        "EL_GENERAL_DEV giữ +3 literal terminal grapheme cho severity và tách profile khỏi EL51. C5-B chạy hai nhánh structural "
        "trên DEV với positive/negative TEST lexicon tắt. Các kết quả là phép đo C5-B, không tương đương C3 frozen. "
        "KEY_DUP được giữ như profile riêng đã có trong C5. TC/ABB không nạp v8 TEST-selected. Spacing không chạy MERGE_ANY_SPACE. "
        "C3 TEST scores, rankings và predictions không tham gia.", "",
        "## Recipe và giới hạn", "",
        "Detectors đọc view NFC. Audit chiếu các boundary về chuỗi canonical nguyên văn, giữ nội dung ngoài edit, kiểm tra seam "
        "grapheme, NFC equivalence và phép khôi phục ở mỗi prefix. P2 dùng một replacement local hợp lệ cố định mỗi span, "
        "ưu tiên SPLIT phải nhất rồi dùng thứ tự literal cho các track khác. Tìm chain tăng dần theo offset, dùng lại bindings "
        "ở mỗi mức, kiểm tra outputs phân biệt. Kết quả chưa tìm thấy chain là giới hạn của selection policy đã audit. "
        "Source-level CSV lưu hash witness và positions, không chứa câu perturbed.", "",
        "**PENDING Owner** · Xác nhận provenance cho lexical resources, xem strata thiếu quartet và kiểm tra contextual validity, "
        "intended meaning và gold label ở từng occurrence trước khi dùng variants chính thức. Canonical đã chốt và mechanical recipe "
        "là hai bằng chứng riêng. Audit giữ nguyên cả các nguồn DEV có cờ near-duplicate trong manifest đầu vào.", "",
    ])


def qa_report(qa):
    return "\n".join([
        "# C5-B · Coverage QA", "", "**PASS · input, coordinate mapping, nested prefix và CSV readback.**", "",
        "- Kiểm tra SHA-256 Clean DEV, manifest, các artifact của bước lọc và C1 Validation authority. "
        "Khớp cả 2.222 cặp raw text/gold label với source ID C1, khớp canonical và thứ tự với reconciliation.",
        f"- Đã kiểm tra {qa['non_nfc_canonical_sources']} canonical ngoài NFC bằng mapping grapheme đến chuỗi gốc.",
        f"- CSV round-trip và chạy lại recipe audit trên {qa['checked_rows']} dòng source-level. "
        f"Soát {qa['physical_positions_checked']} positions theo profile và {qa['nested_full_witnesses_checked']} quartet witnesses "
        "theo profile. Mỗi witness dùng position distinct, không overlap, giữ bindings qua prefixes k0–k3 và có bốn SHA-256 khác nhau.",
        f"- {qa['profiles_with_holds']} cặp source × profile có ít nhất một hit bị hold. "
        "Case pending hoặc không có literal hợp lệ không đi vào E.",
        "- Các TSV/CSV benchmark frozen, model outputs và gold labels giữ nguyên. CSV coverage chỉ lưu kết quả chẩn đoán và digest.",
        "- Semantic/label preservation `NOT_ASSESSED`. QA kỹ thuật không cấp human approval.", "",
    ])


def resource_pins():
    selected = [Path("configs/perturbations") / f"{name}.yaml" for name in
                ("teencode", "abbreviation", "elongation_targets", "obfuscation_substitution", "spacing_split_targets", "spacing_merge")]
    selected += [Path("data/manifests/g2/tc_abb_candidate_authority_v4.json"),
                 Path("data/interim/spacing_target_review_final.xlsx"), Path("data/interim/leet_char_mapping_review.xlsx"),
                 Path("docs/master_pipeline_part1_v2_20261113.md"), Path("docs/master_pipeline.md"),
                 Path("src/data/c3_part2_frozen.py"), Path("src/data/c5_balanced_v3.py"),
                 Path("src/eligibility/obf_whole_span_policy.py")]
    selected += [Path("docs/rules") / f"{name}.md" for name in ("teencode", "abbreviation", "keyboard_error", "elongation_v2",
                                                               "missing_diacritics", "obfuscation", "spacing")]
    selected += [Path("src/eligibility") / f"{name}.py" for name in ("mapping_detector", "candidate_utils", "keyboard_detector",
        "elongation_detector", "missing_diacritics_detector", "obfuscation_detector", "spacing_detector", "spacing_structural_v2")]
    selected += [Path("src/perturbations") / f"{name}.py" for name in ("keyboard", "elongation", "obfuscation", "spacing", "spacing_structural_v2")]
    pins = {ROOT / path: c5.sha((ROOT / path).read_bytes()) for path in selected}
    pins[Path(coverage.__file__).resolve()] = c5.sha(Path(coverage.__file__).read_bytes())
    pins[Path(__file__).resolve()] = c5.sha(Path(__file__).read_bytes())
    merge_review = ROOT / "data/interim/spacing_target_review_final.xlsx"
    c5.pinned(merge_review.read_bytes(), "76bafe3a8da96ce46ece872f6a216e92726e0dbe2ed9bd3ebfc89b2f3bea8076",
              "Frozen MERGE span review workbook")
    return pins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="20261119_c5b_clean_dev_coverage_v1")
    args = parser.parse_args()
    if not args.run_id.isascii() or not args.run_id.replace("_", "").isalnum():
        parser.error("Run ID must use ASCII letters, digits and underscores")
    output = reconciliation.BASE / args.run_id
    if output.exists():
        raise FileExistsError(output)
    try:
        sources, clean, pins = verify_input()
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"INPUT FAIL: {error}") from error
    print(f"INPUT VERIFIED: {len(sources)} unique C1 DEV sources", flush=True)
    dependencies = resource_pins()
    views, findings = coverage.detect(sources, ROOT)
    print("DEV detectors complete. Checking geometry and nested recipes", flush=True)
    with tempfile.TemporaryDirectory(dir=reconciliation.BASE, prefix=".c5b-dev-coverage-") as work:
        stage = Path(work) / "artifacts"
        stage.mkdir()
        summary, qa = write_audit(stage / TABLE_NAME, sources, views, findings)
        (stage / REPORT_NAME).write_text(summary_report(summary), encoding="utf8", newline="\n")
        (stage / QA_NAME).write_text(qa_report(qa), encoding="utf8", newline="\n")
        manifest = dict(schema="c5b-clean-dev-coverage-v1", run_id=args.run_id, input_status="VERIFIED", qa_status="PASS",
                        semantic_gold_label_preservation="NOT_ASSESSED", source_count=len(sources), label_counts=LABEL_COUNTS,
                        input_order_sha256=ORDER_SHA, frozen_c1_run_id=clean["c1_run_id"],
                        inputs={path.as_posix(): digest for path, digest in pins.items()},
                        method_dependencies={path.as_posix(): digest for path, digest in dependencies.items()},
                        track_profiles=[t.__dict__ for t in coverage.TRACKS], qa=dict(qa),
                        near_duplicate_flags_carried=len(clean["near_duplicate_flags"]),
                        stats=[dict(phenomenon=ph, profile=profile or "PHENOMENON", label=label, **dict(m))
                               for (ph, profile, label), m in summary.items()],
                        outputs={name: c5.descriptor(output / name, (stage / name).read_bytes())
                                 for name in (TABLE_NAME, REPORT_NAME, QA_NAME)})
        (stage / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf8", newline="\n")
        for path, expected in (pins | dependencies).items():
            c5.pinned(path.read_bytes(), expected, str(path))
        stage.rename(output)
    print(f"QA PASS: {qa['checked_rows']} source-level rows in {output}")


if __name__ == "__main__":
    main()
