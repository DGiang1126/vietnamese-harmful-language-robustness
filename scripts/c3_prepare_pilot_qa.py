"""Sample complete candidate positions for PILOT_QA_ONLY independent review.

This is a workflow test, not Stage H source sampling or Part 1 selection.
Reads existing review items only; never invokes detectors or generates variants.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile

import c3_prepare_review_preview as preview

ROOT = preview.ROOT
DEFAULT_INPUT = ROOT / "tmp/c3_review_tooling_v1/full_items.csv"
DEFAULT_OUTPUT = ROOT / "tmp/c3_pilot_qa_v1"
DEFAULT_CANONICAL = ROOT / "data/interim/canonical_review/final/pilot200_canonical_final_v1.csv"
POLICY_VERSION = "c3-pilot-qa-v1"
DEFAULT_SEED = 20261008
NOTICE = "PILOT_QA_ONLY — NOT OFFICIAL HUMAN VALIDATION"
OUTPUT_NAMES = (
    "pilot_qa_items.csv", "pilot_qa_Giang.xlsx", "pilot_qa_Tin.xlsx",
    "pilot_qa_manifest.json", "PILOT_QA_README.md",
)
POLICY = (
    "Group by (source_id, phenomenon, numeric start_char, numeric end_char); "
    "retain every subtype/alternative in each selected group. Sort group keys, "
    "shuffle once with Python random.Random(seed). Include every Spacing group "
    "for rare-phenomenon QA. Cover every feasible phenomenon x label, then every "
    "observed phenomenon x subtype. Include a Missing Diacritics/KEY_IME shared "
    "source/span and a multiple-alternative group. Fill toward 80 items: choose "
    "the phenomenon with fewest selected items, then its least represented "
    "available label, breaking ties by seeded group order. Add only whole groups "
    "that strictly reduce distance to target; ties prefer no overshoot. "
    "Keyboard items must not exceed 25% of the QA sample. Require 60–100 items; "
    "fail rather than silently relax coverage or group completeness."
)


class PilotQAError(preview.PreviewError):
    """Invalid input or infeasible QA coverage: do not publish outputs."""


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_reference_items(items):
    """Validate typed clean rows without normalizing any text or changing IDs."""
    if not items:
        raise PilotQAError("Empty review set")
    sources, positions, spans = {}, {}, {}
    for row in items:
        if tuple(row) != preview.ITEM_COLUMNS:
            raise PilotQAError("Expected exactly the 18 Review Schema columns in order")
        for name in preview.ITEM_COLUMNS:
            if name not in ("start_char", "end_char") and not isinstance(row[name], str):
                raise PilotQAError(f"{name} must be literal text")
        for name in preview.ITEM_COLUMNS[:14]:
            if name != "subtype" and isinstance(row[name], str) and not row[name].strip():
                raise PilotQAError(f"Empty immutable reference: {name}")
        p, st = row["phenomenon"], row["subtype"]
        if p not in preview.PHENOMENA or row["label"] not in ("0", "1", "2"):
            raise PilotQAError("Unsupported phenomenon or label")
        allowed = {"keyboard_error": ("KEY_DUP", "KEY_IME"),
                   "spacing_manipulation": ("SPLIT", "MERGE")}.get(p, ("",))
        if st not in allowed:
            raise PilotQAError("Invalid phenomenon/subtype combination")
        a, b = row["start_char"], row["end_char"]
        if (type(a) is not int or type(b) is not int
                or not 0 <= a < b <= len(row["canonical_text"])):
            raise PilotQAError("Invalid character offsets")
        if row["variant"] == row["matched_surface"]:
            raise PilotQAError("No-op variant")
        sid = row["source_id"]
        ref = row["canonical_text"], row["label"]
        if sources.setdefault(sid, ref) != ref:
            raise PilotQAError("Conflicting canonical text/label within source")
        identity = sid, row["position_id"]
        if positions.setdefault(identity, (p, a, b)) != (p, a, b):
            raise PilotQAError("Conflicting position_id lineage")
        span = preview.physical_key(row)
        if spans.setdefault(span, row["position_id"]) != row["position_id"]:
            raise PilotQAError("Same physical span has conflicting position IDs")
    # Reuse Tin's exact ID, reconstruction and blank-review checks.
    preview.validate_items(items)


def read_items(path, *, require_pilot=True):
    payload = Path(path).read_bytes()
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""))
    if tuple(reader.fieldnames or ()) != preview.ITEM_COLUMNS:
        raise PilotQAError("Expected exactly the 18 Review Schema columns in order")
    items = list(reader)
    for row in items:
        if None in row or any(v is None for v in row.values()):
            raise PilotQAError("Malformed CSV row width")
        for name in ("start_char", "end_char"):
            if not re.fullmatch(r"0|[1-9][0-9]*", row[name]):
                raise PilotQAError(f"{name} must be a non-negative base-10 integer")
            row[name] = int(row[name])
    validate_reference_items(items)
    if require_pilot:
        observed = (len(items), len({i["source_id"] for i in items}),
                    len({preview.physical_key(i) for i in items}))
        if (observed != (6587, 196, 4511)
                or dict(Counter(i["phenomenon"] for i in items)) != preview.EXPECTED_VARIANTS):
            raise PilotQAError(f"Frozen Pilot regression mismatch: {observed}; stop and report to Giang")
    return items, hashlib.sha256(payload).hexdigest()


def validate_canonical_references(items, path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"source_id", "final_canonical", "label"} <= set(reader.fieldnames or ()):
            raise PilotQAError("Missing frozen canonical reference columns")
        rows = list(reader)
    references = {r["source_id"]: r for r in rows}
    if len(rows) != 200 or len(references) != 200:
        raise PilotQAError("Expected 200 unique frozen canonical sources")
    for item in items:
        ref = references.get(item["source_id"])
        if ref is None or (item["canonical_text"], item["label"]) != (ref["final_canonical"], ref["label"]):
            raise PilotQAError("Review references differ from frozen canonical/label")


def group_items(items):
    groups = defaultdict(list)
    for item in items:
        groups[preview.physical_key(item)].append(item)
    return {key: sorted(rows, key=preview.sort_key) for key, rows in sorted(groups.items())}


def coverage_report(items, selected):
    groups, chosen = group_items(items), group_items(selected)
    feasible = {(i["phenomenon"], i["label"]) for i in items}
    covered = {(i["phenomenon"], i["label"]) for i in selected}
    subtypes = {(i["phenomenon"], i["subtype"]) for i in selected}
    md = {preview.physical_key(i, False) for i in selected if i["phenomenon"] == "missing_diacritics"}
    ime = {preview.physical_key(i, False) for i in selected
           if i["phenomenon"] == "keyboard_error" and i["subtype"] == "KEY_IME"}
    selected_ids = [i["review_id"] for i in selected]
    expected_ids = {i["review_id"] for key in chosen for i in groups.get(key, [])}
    original = {i["review_id"]: i for i in items}
    keyboard = sum(i["phenomenon"] == "keyboard_error" for i in selected)
    multiple = [list(key) for key, rows in chosen.items()
                if any(n > 1 for n in Counter((i["subtype"], i["rule_id"]) for i in rows).values())]
    checks = dict(
        item_count_60_to_100=60 <= len(selected) <= 100,
        all_six_phenomena={i["phenomenon"] for i in selected} == set(preview.PHENOMENA),
        all_three_labels={i["label"] for i in selected} == {"0", "1", "2"},
        all_feasible_phenomenon_label=covered == feasible,
        keyboard_both_subtypes={("keyboard_error", "KEY_DUP"), ("keyboard_error", "KEY_IME")} <= subtypes,
        spacing_both_subtypes={("spacing_manipulation", "SPLIT"), ("spacing_manipulation", "MERGE")} <= subtypes,
        multiple_alternative_variants=bool(multiple),
        missing_diacritics_key_ime_shared_offsets=bool(md & ime),
        all_spacing_positions_retained={k for k in chosen if k[1] == "spacing_manipulation"}
            == {k for k in groups if k[1] == "spacing_manipulation"},
        keyboard_at_most_25_percent=4 * keyboard <= len(selected),
        complete_position_groups=len(selected_ids) == len(set(selected_ids))
            and set(selected_ids) == expected_ids,
        immutable_reference_preservation=all(i == original.get(i["review_id"]) for i in selected),
        reviewer_fields_blank=all(i[c] == "" for i in selected for c in preview.REVIEW_FIELDS),
    )
    all_cells = {(p, label) for p in preview.PHENOMENA for label in ("0", "1", "2")}
    return dict(checks=checks, all_passed=all(checks.values()),
                feasible_phenomenon_label=[list(k) for k in sorted(feasible)],
                unavailable_phenomenon_label=[list(k) for k in sorted(all_cells - feasible)],
                missing_feasible_phenomenon_label=[list(k) for k in sorted(feasible - covered)],
                shared_missing_diacritics_key_ime_spans=[list(k) for k in sorted(md & ime)],
                multiple_alternative_positions=multiple)


def sample_groups(items, *, seed=DEFAULT_SEED, target=80):
    validate_reference_items(items)
    if type(seed) is not int or not 60 <= target <= 100:
        raise PilotQAError("Integer seed and target in [60, 100] required")
    groups = group_items(items)
    order = list(groups)
    random.Random(seed).shuffle(order)
    ranks = {key: n for n, key in enumerate(order)}
    selected = set()

    def add(key):
        selected.add(key)
        if sum(len(groups[k]) for k in selected) > 100:
            raise PilotQAError("Coverage requires more than 100 items; no constraint relaxed")

    def choose(predicate, description):
        candidates = [k for k in order if predicate(groups[k])]
        if not candidates:
            raise PilotQAError(f"Required coverage unavailable: {description}")
        if not any(k in selected for k in candidates):
            add(candidates[0])

    for key in order:
        if key[1] == "spacing_manipulation":
            add(key)
    for p, label in sorted({(i["phenomenon"], i["label"]) for i in items}):
        choose(lambda rows, p=p, label=label: rows[0]["phenomenon"] == p and rows[0]["label"] == label,
               f"{p}/{label}")
    for p, st in sorted({(i["phenomenon"], i["subtype"]) for i in items}):
        choose(lambda rows, p=p, st=st: any(i["phenomenon"] == p and i["subtype"] == st for i in rows),
               f"{p}/{st}")
    ime_spans = {preview.physical_key(i, False) for i in items
                 if i["phenomenon"] == "keyboard_error" and i["subtype"] == "KEY_IME"}
    pairs = [(k, (k[0], "keyboard_error", k[2], k[3])) for k in order
             if k[1] == "missing_diacritics" and (k[0], k[2], k[3]) in ime_spans]
    if not pairs:
        raise PilotQAError("No Missing Diacritics/KEY_IME shared source/span available")
    if not any(a in selected and b in selected for a, b in pairs):
        # Prefer an already partially covered pair; seeded order breaks ties.
        a, b = min(pairs, key=lambda pair: (sum(k not in selected for k in pair), ranks[pair[0]]))
        add(a)
        add(b)
    choose(lambda rows: any(n > 1 for n in Counter((i["subtype"], i["rule_id"])
                                                   for i in rows).values()), "multiple alternatives")

    while True:
        rows = [i for k in selected for i in groups[k]]
        total = len(rows)
        counts = Counter(i["phenomenon"] for i in rows)
        cells = Counter((i["phenomenon"], i["label"]) for i in rows)
        candidates = []
        for key in order:
            if key in selected:
                continue
            n = total + len(groups[key])
            if n > 100 or abs(n - target) >= abs(total - target):
                continue
            kb = counts["keyboard_error"] + (len(groups[key]) if key[1] == "keyboard_error" else 0)
            if key[1] == "keyboard_error" and 4 * kb > n:
                continue
            label = groups[key][0]["label"]
            candidates.append(key)
        if not candidates:
            break
        key = min(candidates, key=lambda k: (counts[k[1]], cells[k[1], groups[k][0]["label"]],
                    abs(total + len(groups[k]) - target), total + len(groups[k]) > target, ranks[k]))
        add(key)
    sample = sorted((i for k in selected for i in groups[k]), key=preview.sort_key)
    report = coverage_report(items, sample)
    if not report["all_passed"]:
        failed = [k for k, passed in report["checks"].items() if not passed]
        raise PilotQAError(f"QA coverage infeasible under policy: {failed}; no constraint relaxed")
    return sample, report


def provenance():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    files = (Path(__file__).resolve(), ROOT / "scripts/c3_prepare_review_preview.py",
             ROOT / "docs/c3_sixphenom_human_review_protocol.md", ROOT / "docs/master_pipeline.md")
    return dict(base_commit=git("rev-parse", "HEAD"), branch=git("branch", "--show-current"),
                python_version=sys.version.split()[0],
                file_sha256={str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in files},
                sampler_committed=False)


def build_manifest(items, sample, report, *, input_path, input_sha256, seed, target, code_provenance):
    groups = group_items(sample)
    counter = Counter((i["phenomenon"], i["label"], i["subtype"]) for i in sample)
    return dict(scope=NOTICE, official_human_validation=False,
                input=dict(path=str(Path(input_path).resolve()), sha256=input_sha256,
                           items=len(items), sources=len({i["source_id"] for i in items}),
                           phenomenon_positions=len(group_items(items))),
                sampling=dict(policy_version=POLICY_VERSION, specification=POLICY,
                              seed=seed, target_items=target, allowed_items=[60, 100]),
                provenance=code_provenance, selected_review_ids=[i["review_id"] for i in sample],
                selected_source_ids=sorted({i["source_id"] for i in sample}),
                selected_phenomenon_positions=[dict(source_id=k[0], phenomenon=k[1],
                    start_char=k[2], end_char=k[3], position_id=rows[0]["position_id"],
                    review_ids=[i["review_id"] for i in rows]) for k, rows in groups.items()],
                counts=dict(total_items=len(sample), total_sources=len({i["source_id"] for i in sample}),
                            total_phenomenon_positions=len(groups),
                            phenomenon_label_subtype=[dict(phenomenon=p, label=label, subtype=st, items=n)
                                for (p, label, st), n in sorted(counter.items())]), coverage=report)


def create_qa_workbook(path, items, reviewer, *, seed):
    from openpyxl import load_workbook
    preview.create_workbook(path, items, reviewer)
    book = load_workbook(path)
    try:
        overview = book["Overview"]
        overview.merge_cells("A1:B1")
        overview["A1"] = NOTICE + "\nC3 Pilot Human Review QA (PREVIEW_ONLY)"
        overview.row_dimensions[1].height = 60
        overview["A2"] = "Bản Pilot QA độc lập dành cho"
        overview["B12"] = "Chỉ kiểm tra workflow; decisions không tự động thành Human-Approved official set."
        overview["B14"] = "pilot_qa_items.csv; pilot_qa_manifest.json; protocol §§3–4, 7–13"
        overview.append(["Sampling", f"{POLICY_VERSION}; seed={seed}; nguyên nhóm position; không phải Stage H."])
        overview.append(["Bước tiếp theo", "Importer/reconciliation/finalization sẽ được kiểm tra ở task sau."])
        from copy import copy
        for row in (15, 16):
            for col in (1, 2):
                overview.cell(row, col)._style = copy(overview.cell(14, col)._style)
            overview.row_dimensions[row].height = 32
        book.save(path)
    finally:
        book.close()
    preview.validate_workbook(path, items)
    validate_qa_workbook(path, items)


def validate_qa_workbook(path, items):
    from openpyxl import load_workbook
    preview.validate_workbook(path, items)
    book = load_workbook(path, data_only=False)
    try:
        sheet = book["Review Items"]
        if NOTICE not in book["Overview"]["A1"].value:
            raise PilotQAError("Missing PILOT_QA_ONLY notice")
        expected_range = f"O2:O{len(items) + 1}"
        if not any(v.type == "list" and v.formula1 == '"eligible,uncertain,rejected"'
                   and str(v.sqref) == expected_range and v.showErrorMessage
                   for v in sheet.data_validations.dataValidation):
            raise PilotQAError("Missing decision dropdown for every review row")
        table = next(iter(sheet.tables.values()))
        if table.ref != f"A1:R{len(items) + 1}" or sheet.freeze_panes != "C2":
            raise PilotQAError("Review filter/freeze range mismatch")
    finally:
        book.close()


def readme(manifest):
    lines = [f"# {NOTICE}", "", "Mục tiêu: kiểm tra end-to-end Human Review Workflow trên Pilot QA.",
             "Đây không phải official benchmark hoặc Official Stage H Source Sampling.", "",
             f"- Input: `{manifest['input']['path']}`.", f"- SHA-256: `{manifest['input']['sha256']}`.",
             f"- Policy: `{POLICY_VERSION}`; seed={manifest['sampling']['seed']}; target={manifest['sampling']['target_items']}.",
             f"- Sample: {manifest['counts']['total_items']} items; {manifest['counts']['total_sources']} sources; "
             f"{manifest['counts']['total_phenomenon_positions']} phenomenon-level positions.", "", POLICY, "",
             "## Cách dùng", "",
             "Giang dùng pilot_qa_Giang.xlsx; Tín dùng pilot_qa_Tin.xlsx. Hai bản có cùng references/IDs.",
             "Hai reviewers review độc lập toàn bộ sample, không xem/copy decisions hoặc reasons của nhau.",
             "Chỉ sửa reviewer_decision, reviewer_reason, reviewer, review_date (bốn cột vàng).",
             "Ghi decision eligible/uncertain/rejected và reason theo đúng phenomenon rulebook/context.",
             "Không sửa/xóa references, labels, offsets hoặc variants. Giữ bản review riêng làm evidence.", "",
             "## Giới hạn và bước sau", "",
             "Reviewer decisions không tự động trở thành Human-Approved official set.",
             "Results chỉ dùng kiểm tra importer/reconciliation/finalization ở task sau; task này chưa triển khai các bước đó.",
             "Không áp dụng Stable Hash trước Human Validation; sampler không gọi Part 1 Builder.",
             "Không dùng model predictions/confidence/performance, không đánh giá semantic eligibility tự động.",
             "Đây là sample có coverage chủ đích và giữ đủ Spacing; không suy rộng acceptance rate hoặc label distribution.",
             "Phenomenon × label không có trong input được ghi unavailable trong manifest, không tạo thêm candidate.",
             "Resource Assessment/freeze, official audit 6.680 và official sampling/review nằm ngoài task này.",
             "Không ghi đè output đã có. Rerun dùng --output-dir mới; manifest không có timestamp/output path để tái lập.", "",
             "## Tái tạo", "", "```powershell",
             f"python scripts/c3_prepare_pilot_qa.py --seed {manifest['sampling']['seed']} --target-items {manifest['sampling']['target_items']}",
             "python -m pytest tests/test_c3_prepare_pilot_qa.py -q",
             "python -m pytest tests/test_c3_prepare_review_preview.py tests/test_c3_resource_hit_matrix.py -q", "```", ""]
    return "\n".join(lines)


def generate_qa(input_path=DEFAULT_INPUT, output_dir=DEFAULT_OUTPUT, *, seed=DEFAULT_SEED,
                target=80, require_pilot=True, canonical_path=DEFAULT_CANONICAL):
    items, digest = read_items(input_path, require_pilot=require_pilot)
    if canonical_path is not None:
        validate_canonical_references(items, canonical_path)
    sample, report = sample_groups(items, seed=seed, target=target)
    output = preview.check_output_directory(output_dir, OUTPUT_NAMES, [input_path])
    # A directory-level publish prevents partial deliveries and preserves all old outputs.
    if output.exists():
        raise PilotQAError("Output directory already exists; choose a new versioned directory")
    code = provenance()
    if canonical_path is not None:
        code["canonical_reference"] = dict(path=str(Path(canonical_path).resolve()), sha256=sha256(canonical_path))
    manifest = build_manifest(items, sample, report, input_path=input_path, input_sha256=digest,
                              seed=seed, target=target, code_provenance=code)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".c3-pilot-qa-", dir=output.parent) as directory:
        stage = Path(directory)
        preview.write_csv(stage / "pilot_qa_items.csv", sample)
        for name in ("Giang", "Tin"):
            create_qa_workbook(stage / f"pilot_qa_{name}.xlsx", sample,
                               "Tín" if name == "Tin" else name, seed=seed)
        roundtrip, _ = read_items(stage / "pilot_qa_items.csv", require_pilot=False)
        if roundtrip != sample:
            raise PilotQAError("QA CSV round-trip changed immutable references")
        (stage / "pilot_qa_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (stage / "PILOT_QA_README.md").write_text(readme(manifest), encoding="utf-8")
        if sha256(input_path) != digest:
            raise PilotQAError("Input changed during sampling/export; stop")
        if canonical_path is not None and sha256(canonical_path) != code["canonical_reference"]["sha256"]:
            raise PilotQAError("Frozen canonical changed during export; stop")
        stage.rename(output)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--target-items", type=int, default=80)
    args = parser.parse_args(argv)
    try:
        manifest = generate_qa(args.input, args.output_dir, seed=args.seed, target=args.target_items)
    except (OSError, ValueError, ImportError, subprocess.SubprocessError) as error:
        print(f"FAIL CLOSED: {error}", file=sys.stderr)
        return 2
    print(f"PASS {NOTICE}: {manifest['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
