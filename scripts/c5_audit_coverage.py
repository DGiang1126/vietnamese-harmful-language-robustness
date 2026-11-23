"""Audit supplied canonical TRAIN sources without producing augmented examples."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data import c5_coverage as audit
from src.data import c5_train_candidates as c5


PRIOR = ROOT / "data/interim/c5_preparation/20261119_v2"
TRAIN_REVIEW = ROOT / "data/interim/c5_preparation/20261119_canonical_review_v1"
DEV_REVIEW = ROOT / "data/interim/c5_dev_preparation/20261119_c5b_dev_v1"
PRIOR_SHA = "073573ac1d3dfef8d65fbec5fa2548e53172eca900ba183da4f0f46d34fb6553"
SCOPES = ("DIAGNOSTIC", "STRUCTURAL_DIAGNOSTIC", "OFFICIAL_VERIFIED")
IDENTITY = ("source_id", "source_row_index", "supplied_id", "vihsd_id", "smalllex_id", "label_id",
            "split", "canonical_sha256", "source_hash", "source_identity_status", "canonical_review_status")
CSV_SCHEMAS = {
    "c5_source_eligibility.csv": (
        *IDENTITY, "phenomenon", "source_disposition", "eligible", "E", "official_k_feasible",
        "official_variant_capacity", "diagnostic_eligible", "diagnostic_E", "diagnostic_k_feasible",
        "diagnostic_recipe_caps_by_k", "structural_k_feasible", "structural_recipe_caps_by_k",
        "position_profiles", "diagnostic_positions", "alias_candidates", "flags", "hold_reasons",
    ),
    "c5_coverage_matrix.csv": ("scope", "phenomenon", "label_id", "label", "k",
                               "unique_sources_feasible", "positions_in_feasible_sources", "recipe_capacity",
                               "interpretation"),
    "c5_exclusion_hold_ledger.csv": (
        *IDENTITY, "disposition", "label_method", "match_method", "input_differs_from_upstream",
        "canonical_differs_from_upstream_output", "flags", "overlap_targets", "collision_members",
        "official_hold_reason",
    ),
}


def load_csv(path, required):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        headers = reader.fieldnames or []
        if not required <= set(headers) or len(headers) != len(set(headers)):
            raise ValueError(f"Missing or duplicate CSV columns: {path}")
        rows = list(reader)
    if not rows or any(None in row or None in row.values() for row in rows):
        raise ValueError(f"Empty input or malformed row: {path}")
    return rows


def base_pins():
    path = PRIOR / "c5_input_manifest.json"
    payload = c5.pinned(path.read_bytes(), PRIOR_SHA, "C5 preliminary TRAIN manifest")
    prior = json.loads(payload)
    descriptors = [c5.descriptor(path, payload)]
    for name in ("c5_candidate_summary.md", "c5_preliminary_eligibility_audit.csv"):
        path = PRIOR / name
        descriptors.append(c5.descriptor(path, c5.pinned(path.read_bytes(), prior["outputs"][name]["sha256"], name)))
    for name in [*(f"configs/perturbations/{n}" for n in c5.RESOURCES),
                 "data/manifests/g2/tc_abb_candidate_authority_v4.json",
                 "src/data/c5_train_candidates.py", "src/eligibility/candidate_utils.py",
                 "src/eligibility/mapping_detector.py", "src/eligibility/tc_abb_release.py",
                 *(f"src/eligibility/{name}_detector.py" for name in
                   ("elongation", "keyboard", "missing_diacritics", "obfuscation", "spacing")),
                 "src/eligibility/spacing_structural_v2.py",
                 *(f"src/perturbations/{name}.py" for name in
                   ("elongation", "keyboard", "obfuscation", "spacing", "spacing_structural_v2"))]:
        path = ROOT / name
        descriptors.append(c5.descriptor(path, c5.pinned(path.read_bytes(), prior["repo_file_pins"][name], name)))
    return prior, descriptors


def make_audit(rows, findings, aliases):
    eligible_rows = []
    matrix_counts = defaultdict(Counter)
    budgets = defaultdict(list)
    ledger = []
    for row in rows:
        sid, label = row["source_id"], row["label_id"]
        base = {field: row[field] for field in IDENTITY}
        grouped_capacity = dict.fromkeys(audit.KS, 0)
        ledger.append(dict(
            base, flags=c5.compact(row["flags"]), overlap_targets=c5.compact(row["overlap_targets"]),
            collision_members=c5.compact(row["collision_members"]),
            **{field: row[field] for field in ("disposition", "label_method", "match_method",
                                             "input_differs_from_upstream", "canonical_differs_from_upstream_output")},
            official_hold_reason="CANONICAL_HUMAN_REVIEW_PROVENANCE_UNVERIFIED",
        ))
        for ph in c5.PHENOMENA:
            positions = sorted(findings.get((sid, ph), ()),
                               key=lambda hit: (hit["start"], hit["end"], hit["subtype"], hit["rule_id"]))
            alias = aliases.get((sid, ph), [])
            profiles = audit.count_recipes(positions)
            structural = audit.count_recipes([hit for hit in positions if hit["resource"] in audit.STRUCTURAL])
            caps = {}
            size = {}
            for scope, subset, tracks in (
                ("DIAGNOSTIC", positions, profiles),
                ("STRUCTURAL_DIAGNOSTIC", [hit for hit in positions if hit["resource"] in audit.STRUCTURAL], structural),
            ):
                caps[scope] = {k: max((v["caps"][k] for v in tracks.values()), default=0) for k in audit.KS}
                size[scope] = len({(hit["start"], hit["end"]) for hit in subset if hit["replacements"]})
                for k in audit.KS:
                    count = caps[scope][k]
                    if count:
                        supporting = {track for track, d in tracks.items() if d["caps"][k]}
                        span_count = len({(hit["start"], hit["end"]) for hit in subset
                                          if hit["replacements"] and (hit["subtype"] or "DEFAULT") in supporting})
                        matrix_counts[scope, ph, label, k].update(
                            unique_sources_feasible=1, positions_in_feasible_sources=span_count, recipe_capacity=count)
            tech = caps["DIAGNOSTIC"]
            for k in audit.KS:
                grouped_capacity[k] = max(grouped_capacity[k], tech[k])
            holds = {"CANONICAL_HUMAN_REVIEW_PROVENANCE_UNVERIFIED"}
            if row["disposition"] != "DIAGNOSTIC_ONLY":
                holds.update(row["flags"])
            elif any(hit["resource"] not in audit.STRUCTURAL for hit in positions):
                holds.add("LEXICAL_RESOURCE_INDEPENDENCE_UNVERIFIED")
            if row["disposition"] == "DIAGNOSTIC_ONLY" and not tech[1]:
                holds.add("NO_DIAGNOSTIC_POSITION_WITH_REPLACEMENT")
            holds.update(reason for hit in positions for reason in hit["holds"])
            if alias:
                holds.add("ALIAS_REVIEW_ONLY")
            eligible_rows.append(dict(
                base, phenomenon=ph, source_disposition=row["disposition"], eligible=False, E=0,
                official_k_feasible="[]", official_variant_capacity=0,
                diagnostic_eligible=bool(tech[1]), diagnostic_E=size["DIAGNOSTIC"],
                diagnostic_k_feasible=c5.compact([k for k, n in tech.items() if n]),
                diagnostic_recipe_caps_by_k=c5.compact(tech),
                structural_k_feasible=c5.compact([k for k, n in caps["STRUCTURAL_DIAGNOSTIC"].items() if n]),
                structural_recipe_caps_by_k=c5.compact(caps["STRUCTURAL_DIAGNOSTIC"]),
                position_profiles=c5.compact(profiles), diagnostic_positions=c5.compact(positions),
                alias_candidates=c5.compact(alias), flags=c5.compact(row["flags"]),
                hold_reasons=c5.compact(sorted(holds)),
            ))
        if row["disposition"] == "DIAGNOSTIC_ONLY":
            budgets[label].append(grouped_capacity)
    matrix = []
    for scope in SCOPES:
        for ph in c5.PHENOMENA:
            for label, name in c5.LABELS.items():
                for k in audit.KS:
                    counts = matrix_counts[scope, ph, label, k]
                    matrix.append(dict(
                        scope=scope, phenomenon=ph, label_id=label, label=name, k=k,
                        **{field: counts[field] for field in
                           ("unique_sources_feasible", "positions_in_feasible_sources", "recipe_capacity")},
                        interpretation=("VERIFIED_CAPACITY_NOT_ESTABLISHED" if scope == "OFFICIAL_VERIFIED"
                                        else "NONOVERLAPPING_EDIT_RECIPES_UNREVIEWED"),
                    ))
    return eligible_rows, matrix, ledger, budgets


def qa_report(rows):
    dispositions = Counter(row["disposition"] for row in rows)
    overlap = Counter((target["basis"], target["split"]) for row in rows
                      for target in {tuple(sorted(x.items())): x for x in row["overlap_targets"]}.values())
    no_overlap = sum(not row["overlap_targets"] for row in rows)
    flags = Counter(flag for row in rows for flag in row["flags"])
    lines = [
        "# C5 Pre-coverage QA",
        "",
        "**Gate A BLOCKED cho official coverage.** QA kỹ thuật PASS. Hai CSV khớp theo id và projection, "
        "source TRAIN cùng nhãn đều đối chiếu exact với C1 V2. Chưa có hồ sơ review cấp nguồn xác nhận "
        "label_normalized_text, bao gồm người review, quyết định, và bằng chứng bảo toàn nghĩa và nhãn.",
        "",
        "| Kiểm tra | Kết quả |",
        "| --- | ---: |",
        f"| Dòng và identity TRAIN đã đối chiếu | {len(rows)} |",
        f"| Không trùng DEV/TEST theo raw hoặc canonical | {no_overlap} |",
        f"| EXCLUDE vì overlap | {dispositions['EXCLUDE']} |",
        f"| HOLD_SOURCE vì collision/duplicate/đầu vào trống | {dispositions['HOLD_SOURCE']} |",
        f"| Nguồn quét detector chẩn đoán | {dispositions['DIAGNOSTIC_ONLY']} |",
        f"| Raw source ID / Small-LexNorm ID trùng | {flags['SOURCE_ID_DUPLICATE']} / {flags['SMALLLEX_ID_DUPLICATE']} |",
        f"| Raw text duplicate sau đối chiếu kỹ thuật | {flags['RAW_TEXT_DUPLICATE']} |",
        f"| Canonical collisions | {flags['CANONICAL_COLLISION']} dòng |",
        f"| Label conflict trong nhóm trùng | {flags['LABEL_CONFLICT']} dòng |",
        "",
        "Overlap raw/canonical được kiểm tra theo chuỗi exact và technical_text của C5 TRAIN audit. "
        "Ledger giữ ID split tham chiếu và phương thức. Toàn bộ các nguồn cùng nhóm trùng hoặc collision được hold "
        "để nhóm đối chiếu trước khi quyết định có thể giữ đại diện. Những dòng overlap có EXCLUDE ưu tiên.",
        "",
        f"- Raw DEV/TEST hợp nhất theo nguồn → {sum(any(t['basis'] == 'RAW' for t in row['overlap_targets']) for row in rows)} nguồn.",
        f"- Canonical DEV/TEST theo cặp dòng match → {overlap['CANONICAL', 'DEV']} DEV và {overlap['CANONICAL', 'TEST']} TEST.",
        "- Train:N sử dụng ordinal 1-based. source_id dùng index 0-based của C1 V2. "
        "Small-LexNorm train_data.json được đọc từ Git blob và so cả hai mảng token với input_raw_json/output_raw_json. "
        "Độ tin cậy của source identity là VERIFIED. Độ tin cậy review của canonical là PROVISIONAL.",
        "",
        "## Ba tập cần rà riêng",
        "",
        "| Tập | Số dòng | Canonical giống raw | Khác output Small-LexNorm | Dãy chữ số đổi | Exclude / hold nguồn |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for flag in ("TRAIN_ORIGINAL_RESTORED_TEXT_REVIEW", "CANONICAL_SELECTION_ALIGNMENT_REVIEW",
                 "CANONICAL_EQUALS_RAW_REVIEW"):
        group = [row for row in rows if flag in row["flags"]]
        lines.append(f"| {flag} | {len(group)} | {sum(r['canonical'] == r['original_text'] for r in group)} | "
                     f"{sum(r['canonical_differs_from_upstream_output'] for r in group)} | "
                     f"{sum('NUMERIC_SEQUENCES_CHANGED' in r['flags'] for r in group)} | "
                     f"{sum(r['disposition'] != 'DIAGNOSTIC_ONLY' for r in group)} |")
    lines += [
        "",
        "Ba tập có thể giao nhau. Với TRAIN_ORIGINAL, cột input khớp raw C1 và mảng input_raw_json vẫn giữ "
        "căn cứ Small-LexNorm cũ. Nhãn lấy từ đúng dòng frozen. Với CANONICAL_SELECTION, khóa source và "
        "gold label đã khớp C1. Kiểm tra ngữ cảnh để xác nhận đây là lựa chọn phù hợp. "
        "Canonical bằng raw là một kết quả có thể chấp nhận sau review. Dãy chữ số đổi là cờ kiểm tra.",
        "",
        "Toàn bộ nguồn có mặt trong [ledger](c5_exclusion_hold_ledger.csv), bao gồm các dòng chỉ hold vì thiếu "
        "review provenance. Detector đọc label_normalized_text ở NFC. Cột output chỉ dùng để đối chiếu provenance.",
        "",
    ]
    return "\n".join(lines)


def summary(rows, matrix, budgets, aliases):
    n_diag = sum(row["disposition"] == "DIAGNOSTIC_ONLY" for row in rows)
    cells = {(r["scope"], r["phenomenon"], r["label_id"], r["k"]): r["unique_sources_feasible"] for r in matrix}
    lines = [
        "# C5 Eligibility and Coverage Audit",
        "",
        f"**Gate B BLOCKED cho Official Verified Coverage.** Diagnostic audit PASS trên {n_diag} nguồn. "
        "Official verified capacity hiện ghi 0 vì chưa xác minh được canonical review và resource authority độc lập.",
        "",
        "## Số nguồn chẩn đoán theo k",
        "",
        "Mỗi ô theo thứ tự k=1 / k=2 / k=3. Một nguồn có thể xuất hiện ở nhiều k và phenomenon.",
        "",
        "| Phenomenon | CLEAN | OFFENSIVE | HATE |",
        "| --- | ---: | ---: | ---: |",
    ]
    for ph in c5.PHENOMENA:
        values = [" / ".join(str(cells["DIAGNOSTIC", ph, label, k]) for k in audit.KS) for label in c5.LABELS]
        lines.append(f"| {ph} | {' | '.join(values)} |")
    lines += [
        "",
        "TC/ABB v4, EL51 v2, OBF v2 với M9E-refined MASK và Spacing MERGE v1 chỉ dùng cho chẩn đoán. "
        "Keyboard KEY_DUP/KEY_IME, Missing Diacritics và Spacing v2 SPLIT có cột structural riêng. "
        "MERGE nội từ qua segmenter chưa được đo. Label và context của từng biến thể còn chờ review.",
        "",
        "E diagnostic là số span vật lý có ít nhất một replacement kỹ thuật. Profile giữ E riêng theo subtype. "
        "k cần k span không giao nhau trong cùng profile. Phép đếm bão hòa ở 2 edit recipes từng k, "
        "lấy tối đa theo profile. Variants hợp lệ về nghĩa, nhãn hoặc duy nhất theo câu cuối cần xác minh sau. "
        "Báo cáo lưu replacement của từng span, chưa dựng câu perturbed. Các capacity theo k không cộng trực tiếp.",
        "",
        f"Có {sum(map(len, aliases.values()))} gợi ý alias ở {len({sid for sid, ph in aliases})} nguồn. "
        "Chỉ gợi ý dạng đổi vị trí dấu thanh hoặc case/khoảng trắng đã được matcher ghi pending. "
        "Alias không mang replacement và không tăng E hay capacity.",
        "",
        "## Khả năng đáp ứng ngân sách",
        "",
        f"Mẫu số phân tích là Original TRAIN 24.048. Trần tuyệt đối trên pool chẩn đoán hiện tại là "
        f"{2*n_diag} variants theo cap 2. Cả hai mục tiêu vượt trần kể cả khi toàn bộ nguồn qua review.",
        "",
        "Kịch bản quota giữ tỷ lệ nhãn Original TRAIN và tỷ lệ k 60/30/10. Làm tròn theo phần dư lớn nhất "
        "và giữ đúng tổng label, tổng k. Mô phỏng dùng cùng cap 2 trên mỗi nguồn xuyên k và phenomenon, "
        "lấy capacity lớn nhất của một phenomenon/profile cho mỗi nguồn × k. Đây là phân tích kế hoạch. "
        "Tài liệu chiến lược C5 riêng chưa tìm thấy để đối chiếu quota nhãn và mẫu số.",
        "",
        "| Mục tiêu | Nhãn | Quota k=1 / k=2 / k=3 | Recipe chẩn đoán có thể phân bổ | Thiếu | Ít nhất nguồn bổ sung nếu mỗi nguồn cho 2 recipes |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for scenario in budgets:
        for row in scenario["labels"]:
            quota = " / ".join(str(row["k_quotas"][k]) for k in audit.KS)
            lines.append(f"| {scenario['percentage']}% ({scenario['goal']}) | {c5.LABELS[row['label_id']]} | "
                         f"{quota} | {row['quota_reachable_diagnostic_recipes']} | {row['diagnostic_shortfall']} | "
                         f"{row['min_additional_sources_at_cap_2']} |")
    lines += [
        "",
        "## Bổ sung từ Original TRAIN",
        "",
        "Ưu tiên canonical có nhiều vị trí tách biệt cho k=3. Những ô ít nguồn chẩn đoán nhất ở k=3 là:",
        "",
    ]
    scarcity = sorted((cells["DIAGNOSTIC", ph, label, 3], ph, label) for ph in c5.PHENOMENA for label in c5.LABELS)
    for count, ph, label in scarcity[:8]:
        lines.append(f"- {ph} · {c5.LABELS[label]} · {count} nguồn có k=3.")
    lines += [
        "",
        "Với lexical phenomena, xây hoặc xác minh resource TRAIN-only trước khi chọn thêm nguồn. "
        "Đối chiếu quota từng nhãn vì thiếu nguồn tổng và thiếu k cao có thể xảy ra cùng lúc. "
        "Chỉ xác nhận coverage và ngân sách sau canonical review và kiểm tra contextual eligibility.",
        "",
    ]
    return "\n".join(lines)


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        if reader.fieldnames != list(fields):
            raise ValueError(f"Invalid output header: {path}")
        for got, expected in zip(reader, rows, strict=True):
            if got != {key: str(value) for key, value in expected.items()}:
                raise ValueError(f"CSV round-trip mismatch: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simple", required=True, type=Path)
    parser.add_argument("--full", required=True, type=Path)
    parser.add_argument("--smalllex", default=ROOT.parent / "Small-LexNormViHSD", type=Path)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not args.run_id.isascii() or not args.run_id.replace("_", "").isalnum():
        parser.error("Use a run ID containing only ASCII letters, digits and underscores")
    output = ROOT / "data/interim/c5_coverage" / args.run_id
    if output.exists():
        raise FileExistsError(output)
    prior, pins = base_pins()
    bundle = Path(prior["c1_v2"]["dataset_manifest"]["path"]).parents[2]
    train, dev, test, c1 = c5.verify_inputs(bundle, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    if prior["c1_v2"] != c1:
        raise ValueError("C1 lineage changed")
    c1["splits"]["train"]["role"] = "source_identity_authority"
    for name in ("validation", "test"):
        c1["splits"][name]["role"] = "overlap_only"
    pins.extend(split["local_input"] for split in c1["splits"].values())
    pins.extend(c1[key] for key in ("dataset_manifest", "source_provenance", "label_contract", "executed_training_script"))
    pins.extend(c1["model_manifests"].values())
    commit = subprocess.check_output(["git", "-C", str(args.smalllex), "rev-parse", "HEAD"], text=True).strip()
    upstream = subprocess.check_output(["git", "-C", str(args.smalllex), "show", f"{commit}:train_data.json"])
    upstream_path = args.smalllex / "train_data.json"
    c5.pinned(upstream_path.read_bytes(), c5.sha(upstream), "Small-LexNorm TRAIN Git blob")
    pins.extend(c5.descriptor(p) for p in (
        args.simple, args.full, upstream_path, Path(__file__), Path(audit.__file__),
        ROOT / "docs/master_pipeline.md", ROOT / "docs/eligibility.md",
        TRAIN_REVIEW / "c5_canonical_review_triage_summary.md", DEV_REVIEW / "c5_dev_filter_summary.md",
    ))
    rows = audit.audit_sources(load_csv(args.full, audit.FULL_REQUIRED), load_csv(args.simple, audit.SIMPLE_REQUIRED),
                               train, dev, test, json.loads(upstream))
    print(f"Verified C1 and input source lineage for {len(rows)} rows", flush=True)
    findings, aliases = audit.detection(rows, ROOT)
    eligible, matrix, ledger, capacities = make_audit(rows, findings, aliases)
    labels = {int(key): val for key, val in c1["splits"]["train"]["label_counts"].items()}
    budget = audit.budgets(len(train), labels, capacities)
    if (len(eligible) != len(rows) * len(c5.PHENOMENA)
            or any(row["eligible"] or row["E"] for row in eligible)
            or any(item["diagnostic_positions"] != "[]" for item in eligible if item["source_disposition"] != "DIAGNOSTIC_ONLY")):
        raise ValueError("Eligibility status or exclusion check failed")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".c5-audit-") as temp:
        stage = Path(temp) / output.name
        stage.mkdir()
        for (name, fields), data in zip(CSV_SCHEMAS.items(), (eligible, matrix, ledger)):
            write_csv(stage / name, fields, data)
        (stage / "c5_precoverage_qa_summary.md").write_text(qa_report(rows), encoding="utf-8", newline="\n")
        (stage / "c5_coverage_summary.md").write_text(summary(rows, matrix, budget, aliases),
                                                      encoding="utf-8", newline="\n")
        for item in pins:
            c5.pinned(Path(item["path"]).read_bytes(), item["sha256"], item["path"])
        manifest = {
            "schema": "c5-canonical-coverage-audit-v1", "run_id": args.run_id,
            "gate_A": "BLOCKED", "gate_A_technical_qa": "PASS", "gate_B": "BLOCKED",
            "gate_B_diagnostic": "PASS", "official_verified_coverage": "NOT_ESTABLISHED",
            "canonical_field": "label_normalized_text", "c1_v2": c1,
            "source_identity_basis": "Train:N is 1-based ordinal; train_NNNNNN is zero-based C1 row",
            "position_coordinate_basis": "half-open code-point indices in NFC(label_normalized_text)",
            "smalllex_upstream": {"commit": commit, "train": c5.descriptor(upstream_path)},
            "inputs_and_implementation": pins, "source_count": len(rows),
            "dispositions": dict(Counter(row["disposition"] for row in rows)),
            "alias_records": sum(map(len, aliases.values())), "budget_scenarios": budget,
            "resource_scope": {**audit.RESOURCE_RULES, "spacing_manipulation": ["SPACING_SPLIT_V2", "SPACING_MERGE_V1"]},
            "structural_rule_profiles": sorted(audit.STRUCTURAL),
            "qa": {"csv_round_trip": "PASS", "input_hash_recheck": "PASS", "scope_isolation": "PASS"},
            "output_sha256": {p.name: c5.sha(p.read_bytes()) for p in sorted(stage.iterdir())},
        }
        (stage / "c5_coverage_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8", newline="\n")
        if output.exists():
            raise FileExistsError(output)
        stage.rename(output)
    print(f"Saved {len(eligible)} source-phenomenon and {len(matrix)} matrix rows to {output}", flush=True)


if __name__ == "__main__":
    main()
