"""Generate the full Owner-authorized Part 1 and Part 2 C5-B DEV cohorts."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from unicodedata import normalize

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import c5b_audit_clean_dev_coverage as previous
from src.data import c5b_coverage as audit, c5b_generation as gen, c5_train_candidates as c5

COVERAGE = previous.reconciliation.BASE / "20261119_c5b_clean_dev_coverage_v1"
COVERAGE_MANIFEST_SHA = "33a21bd7343e048d348a758ed3a2b2dad8fedb98df025eba3c7d012d7c171444"
COVERAGE_CSV_SHA = "53ff2dae1cd730985049a116783b74f4997e9dbf8cf11aec77d2d3285dd08e68"
DEFAULT_OUTPUT = previous.reconciliation.BASE / "20261120_c5b_perturbed_dev_v1"
P1_NAME = "c5b_dev_part1_perturbed.csv"
P2_NAME = "c5b_dev_part2_severity.csv"
BALANCED_NAME = "c5b_dev_balanced_sensitivity_ids.csv"
SUMMARY_NAME = "c5b_dev_generation_summary.md"
QA_NAME = "c5b_dev_generation_qa.md"
MANIFEST_NAME = "c5b_dev_generation_manifest.json"


def verify_inputs():
    sources, _, pins = previous.verify_input()
    path = COVERAGE / previous.MANIFEST_NAME
    manifest = json.loads(c5.pinned(path.read_bytes(), COVERAGE_MANIFEST_SHA, "Coverage Audit authority"))
    pins[path] = COVERAGE_MANIFEST_SHA
    if (manifest["input_status"] != "VERIFIED" or manifest["qa_status"] != "PASS"
            or manifest["semantic_gold_label_preservation"] != "NOT_ASSESSED"
            or manifest["input_order_sha256"] != previous.ORDER_SHA or manifest["frozen_c1_run_id"] != c5.RUN_ID
            or manifest["source_count"] != len(sources) or manifest["label_counts"] != previous.LABEL_COUNTS
            or manifest["track_profiles"] != [t.__dict__ for t in audit.TRACKS]
            or manifest["inputs"] != {p.as_posix(): h for p, h in pins.items() if p != path}
            or manifest["outputs"][previous.TABLE_NAME]["sha256"] != COVERAGE_CSV_SHA):
        raise ValueError("Coverage Audit authority does not match the Clean DEV or active profiles")
    pins.update({COVERAGE / name: entry["sha256"] for name, entry in manifest["outputs"].items()})
    pins.update({Path(p): sha for p, sha in manifest["method_dependencies"].items()})
    for artifact, digest in pins.items():
        c5.pinned(artifact.read_bytes(), digest, str(artifact))
    return sources, manifest, pins


def plan_cases(sources, authority):
    views, findings = audit.detect(sources, ROOT)
    cases, held, rejected = [], Counter(), Counter()
    actual_part1, actual_quartets = Counter(), Counter()
    checked = 0
    with (COVERAGE / previous.TABLE_NAME).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        for source in sources:
            sid = source["source_id"]
            view = views[sid]
            for expected in previous.one_source(source, view, findings):
                row = next(reader, None)
                if row != {field: str(value) for field, value in expected.items()}:
                    raise ValueError(f"Coverage replay drift at source {sid}, row {checked+1}")
                checked += 1
                if row["level"] != "PROFILE":
                    continue
                prof = row["profile"]
                bound = dict(part1=json.loads(row["part1_witness"]), nested=json.loads(row["nested_witness"]),
                             holds=json.loads(row["holds"]), positions=json.loads(row["position_evidence"]),
                             E=expected["severity_E"], part1_E=expected["part1_E"])
                case = gen.bind_case(source, view, audit.TRACK_BY_PROFILE[prof], bound,
                                     findings.get((sid, prof), ()), held, rejected)
                if case is None:
                    continue
                cases.append(case)
                actual_part1[prof, row["gold_label"]] += bool(case.part1)
                actual_quartets[prof, row["gold_label"]] += bool(case.severity)
        if next(reader, None) is not None or checked != authority["qa"]["checked_rows"]:
            raise ValueError("Coverage replay row population differs from pinned authority")
    for entry in authority["stats"]:
        prof, label = entry["profile"], entry["label"]
        if prof != "PHENOMENON" and label != "ALL":
            if (actual_part1[prof, label], actual_quartets[prof, label]) != (entry["part1_recipe"], entry["k3"]):
                raise ValueError(f"Sampling counts differ from full eligible/feasible coverage for {prof}/{label}")
    return cases, held, rejected, checked


class HashSink:
    def __init__(self):
        self.hash = hashlib.sha256(b"\xef\xbb\xbf")
        self.size = 3

    def write(self, value):
        data = value.encode("utf8")
        self.hash.update(data)
        self.size += len(data)


def projection(fields, factory):
    sink = HashSink()
    writer = csv.DictWriter(sink, fields)
    writer.writeheader()
    count = 0
    for entry in factory():
        writer.writerow(entry)
        count += 1
    return dict(rows=count, bytes=sink.size, sha256=sink.hash.hexdigest())


def check_row(row, name, seen, qa):
    if name == BALANCED_NAME:
        key = row["phenomenon"], row["source_id"]
        if key in seen:
            raise ValueError("Duplicate source ID in the balanced stratum")
        seen.add(key)
        return
    raw, text = row["canonical_text"], row["perturbed_text"]
    if audit.digest(raw) != row["canonical_sha256"] or audit.digest(text) != row["perturbed_sha256"]:
        raise ValueError("Canonical or output checksum mismatch")
    if row["split"] != "DEV" or row["gold_label"] != c5.LABELS[int(row["label_id"])]:
        raise ValueError("DEV split or label integrity failed")
    if name == P1_NAME:
        start, end, literal = row["original_start"], row["original_end"], row["replacement_text"]
        if (not 0 <= start < end <= len(raw) or row["original_position_id"] != f"{start}:{end}"
                or raw[:start] + literal + raw[end:] != text or text == raw
                or audit.digest(literal) != row["replacement_sha256"]):
            raise ValueError("Part 1 literal single-position edit failed")
        keys = [("variant", row["variant_id"]), ("cohort", row["source_id"], row["track"], row["perturbed_sha256"])]
        same_source = ("phenomenon", row["source_id"], row["phenomenon"], row["perturbed_sha256"])
        qa["part1_duplicate_literal_across_tracks_same_source_phenomenon"] += same_source in seen
        seen.add(same_source)
    else:
        selected = json.loads(row["selected_original_positions"])
        literals = json.loads(row["selected_replacement_text"])
        applied = json.loads(row["applied_original_positions"])
        hashes = json.loads(row["selected_replacement_sha256"])
        k = row["k"]
        spans = [p["original_span"] for p in selected]
        if (len(selected) != 3 or len(literals) != 3 or len(set(map(tuple, spans))) != 3
                or any(a[1] > b[0] for a, b in zip(spans, spans[1:])) or applied != selected[:k]
                or [audit.digest(t) for t in literals] != hashes
                or json.loads(row["applied_replacement_sha256"]) != hashes[:k]
                or row["prefix_sha256"] != row["perturbed_sha256"] or k > row["E"]
                or row["k_over_E"] != f"{k}/{row['E']}"):
            raise ValueError("Severity binding or nesting integrity failed")
        reconstructed = raw
        for (start, end), literal in reversed(list(zip(spans[:k], literals[:k], strict=True))):
            reconstructed = reconstructed[:start] + literal + reconstructed[end:]
        if reconstructed != text or (text == raw) != (k == 0):
            raise ValueError("Severity exact source reconstruction failed")
        keys = [("example", row["example_id"]), ("quartet-k", row["quartet_id"], k),
                ("quartet-output", row["quartet_id"], row["perturbed_sha256"])]
    if any(key in seen for key in keys):
        raise ValueError(f"Duplicate output identity or duplicate text within a source/track: {name}")
    seen.update(keys)
    qa[f"{name}_non_nfc_text_rows"] += normalize("NFC", text) != text


def write_and_verify(path, fields, factory, projected, qa):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(factory())
    digest = c5.descriptor(path)
    if (digest["bytes"], digest["sha256"]) != (projected["bytes"], projected["sha256"]):
        raise ValueError(f"Deterministic regeneration differs from preflight projection: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError(f"Written schema does not match: {path}")
        checked, seen = 0, set()
        for row, replay in zip(reader, factory(), strict=True):
            if row != {k: str(v) for k, v in replay.items()}:
                raise ValueError(f"CSV readback or deterministic replay failed: {path}")
            check_row(replay, path.name, seen, qa)
            checked += 1
        if checked != projected["rows"]:
            raise ValueError(f"Projected/output row count drift: {path}")
    return digest


def stats(cases, balanced, availability, blocked):
    p1, p2, denominator = defaultdict(Counter), Counter(), Counter()
    p1_sources, p2_sources = set(), set()
    labels = tuple(c5.LABELS.values())
    for case in cases:
        track, source = case.track, case.source
        sid = source["source_id"]
        key = track.profile, c5.LABELS[int(source["label_id"])]
        if case.part1:
            p1[key].update(tracks=1, variants=len(case.part1))
            p1_sources.add(sid)
            denominator[sid, track.phenomenon] += len(case.part1)
        if case.severity:
            p2[key] += 1
            p2_sources.add(sid)
    breakdown = [dict(phenomenon=t.phenomenon, profile=t.profile, subtype=t.subtype, gold_label=label,
                      part1_source_tracks=p1[t.profile, label]["tracks"], part1_variants=p1[t.profile, label]["variants"],
                      full_quartets=p2[t.profile, label], severity_rows_by_k={str(k): p2[t.profile, label] for k in range(4)})
                 for t in audit.TRACKS for label in labels]
    balanced_counts = Counter((row["phenomenon"], row["gold_label"]) for row in balanced)
    if any(balanced_counts[ph, label] != (0 if ph in blocked else gen.BALANCED_PER_LABEL)
           for ph in c5.PHENOMENA for label in labels):
        raise ValueError("Balanced sensitivity quota drift")
    return dict(part1_distinct_sources=len(p1_sources), part1_source_tracks=sum(r["part1_source_tracks"] for r in breakdown),
                part1_variants=sum(denominator.values()), part2_distinct_sources=len(p2_sources), full_quartets=sum(p2.values()),
                rows_by_k={str(k): sum(p2.values()) for k in range(4)},
                balanced_distinct_source_phenomena=len(balanced), balanced_blocked=blocked, balanced_available=availability,
                balanced_selected={ph: {label: balanced_counts[ph, label] for label in labels} for ph in c5.PHENOMENA},
                breakdown=breakdown), denominator


def summaries(counts, held, rejected, checks, projected, hashes):
    display = previous.table
    phen = []
    condition = []
    for name in c5.PHENOMENA:
        entries = [r for r in counts["breakdown"] if r["phenomenon"] == name]
        phen.append((name, *(sum(r[key] for r in entries) for key in ("part1_source_tracks", "part1_variants", "full_quartets"))))
    for track in audit.TRACKS:
        entries = [r for r in counts["breakdown"] if r["profile"] == track.profile]
        condition.append((track.phenomenon, track.subtype, track.profile,
                          *(sum(r[key] for r in entries) for key in ("part1_source_tracks", "part1_variants", "full_quartets"))))
    breakdown = [(r["phenomenon"], r["subtype"], r["profile"], r["gold_label"], r["part1_source_tracks"],
                  r["part1_variants"], r["full_quartets"], *(r["severity_rows_by_k"][str(k)] for k in range(4)))
                 for r in counts["breakdown"]]
    balance = [(ph, *(counts["balanced_selected"][ph][label] for label in c5.LABELS.values()),
                *(counts["balanced_available"][ph][label] for label in c5.LABELS.values())) for ph in c5.PHENOMENA]
    p2_t = counts["full_quartets"]
    summary = "\n".join([
        "# C5-B · Official Perturbed DEV Generation V1", "",
        "**INPUT VERIFIED · Generation complete · Automatic QA PASS.** Clean DEV có 2.222 nguồn, gồm 1.791 CLEAN, 187 OFFENSIVE, 244 HATE.", "",
        f"Part 1 có **{counts['part1_source_tracks']:,} source×track** trên **{counts['part1_distinct_sources']:,} source duy nhất**, "
        f"với **{counts['part1_variants']:,} variants**. Part 2 có **{p2_t:,} full quartets** trên "
        f"**{counts['part2_distinct_sources']:,} source duy nhất**, **{4*p2_t:,} rows** và **{p2_t:,} rows mỗi mức k0–k3**.", "",
        "## Cohorts và tracks", "",
        display(("Phenomenon", "Part 1 source×track", "Part 1 variants", "Part 2 quartets"), phen), "",
        display(("Phenomenon", "Subtype", "Track/condition", "Part 1 source×track", "Variants", "Full quartets"), condition), "",
        "Part 1 chọn vị trí constructible đầu tiên đã audit theo offset gốc và xuất mọi literal distinct qua guard tại vị trí đó. "
        "Các alternatives xuất theo thứ tự Unicode literal. Elongation Part 1 dùng EL51. Part 2 phát lại bindings và prefix digests "
        "của full witness cho mỗi source×condition. k0 dùng canonical nguyên văn. MERGE chỉ dùng cohesive spans đã duyệt.", "",
        "## Balanced sensitivity", "",
        display(("Phenomenon", "Chọn CLEAN", "Chọn OFFENSIVE", "Chọn HATE", "Pool CLEAN", "Pool OFFENSIVE", "Pool HATE"), balance), "",
        f"Seed `{gen.SEED}`. Xếp theo SHA-256 của tuple compact JSON `(seed, phenomenon, label_id, source_id)`, tie-break lexical source ID. "
        "Mỗi source×phenomenon trong subset tham chiếu các variants đã có ở Part 1 main. "
        + ("Các phenomenon bị chặn do thiếu quota gồm " + ", ".join(counts["balanced_blocked"]) + "."
           if counts["balanced_blocked"] else "Đủ 76 nguồn mỗi nhãn cho cả bảy phenomena."), "",
        "## Breakdown theo gold label và severity", "",
        display(("Phenomenon", "Subtype", "Profile", "Nhãn", "P1 source×track", "P1 variants", "Quartets", "k0", "k1", "k2", "k3"), breakdown), "",
        "## Provenance và giới hạn", "",
        "Owner chốt full eligible Part 1 và full feasible Part 2. DEV này dành cho đánh giá. Part 1 full cohort là đầu vào ranking sau này. "
        "Severity dành cho phân tích bổ sung. Cột `source_phenomenon_variant_count` ghi mẫu số theo từng source×phenomenon để dùng khi đánh giá Source-Balanced.", "",
        "TC/ABB v4, EL51 và MERGE giữ nhãn provenance shared diagnostic của Coverage Audit. Các profile structural C5-B giữ nguyên phạm vi audit. "
        "Gold labels được kế thừa theo giả định của transformations. Meaning và gold-label preservation từng generated variant "
        "chưa được independently human-verified. Owner review bộ dữ liệu trước khi mở bước inference.", "",
    ])
    qa = "\n".join([
        "# C5-B · Perturbed DEV Automatic QA", "", "**PASS** · lineage, coverage replay, recipe, CSV readback và checksum.", "",
        f"- Đã khớp {checks['coverage_rows_replayed']:,} dòng của Coverage Audit, gồm source ID, label, physical positions, rule/profile provenance và witness.",
        "- Part 1 mỗi source×track có một span chuẩn xác. Kiểm tra NFC view, grapheme seam, literal reconstruction và text distinct trong track.",
        "- Part 2 mỗi source×condition có đủ k0, k1, k2, k3, cùng subtype/profile, vị trí gốc không overlap, prefix bindings cố định và bốn text khác nhau.",
        "- Dữ liệu được tạo lại trong lượt dry-run checksum, lượt ghi và lượt readback. Hash và số dòng khớp ở cả ba lượt.",
        f"- Part 1 phát hiện {checks['part1_duplicate_literal_across_tracks_same_source_phenomenon']} literal lặp giữa các track "
        "cùng source×phenomenon. Identity được xác định trong cohort. Canonical k0 và text giống nhau ở source hoặc condition khác vẫn mang lineage riêng.",
        f"- Part 1 có {checks[P1_NAME+'_non_nfc_text_rows']} và Part 2 có {checks[P2_NAME+'_non_nfc_text_rows']} output ngoài NFC. "
        "Các chuỗi giữ nguyên biểu diễn canonical ngoài span edit. NFC view và exact-original grapheme mapping đã được đối chiếu.", "",
        "## Holds và loại trước khi xuất", "",
        display(("Lý do", "Số lượng"), sorted(held.items())) if held else "Không có detector holds.", "",
        "Held đếm hit đã được detector xuất và gắn lý do qua coverage replay.", "",
        display(("Lý do hoặc trạng thái cohort", "Số lượng"), sorted(rejected.items())) if rejected else "Không có reject bổ sung.", "",
        "Các dòng Part 2 thiếu quartet đếm source×profile. Các dòng P1 đếm alternatives ở đúng vị trí đã chọn. "
        "Các vị trí ngoài selection và token bị detector loại trước khi emit nằm ngoài số reject.", "",
        "## SHA-256 và quy mô đã kiểm tra", "",
        display(("CSV", "Projected rows", "Bytes", "SHA-256"),
                [(name, spec["rows"], spec["bytes"], hashes[name]["sha256"]) for name, spec in projected.items()]), "",
        "Meaning/gold-label preservation cấp biến thể giữ trạng thái `NOT_ASSESSED`.", "",
    ])
    return summary, qa


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    try:
        sources, authority, pins = verify_inputs()
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"INPUT FAIL: {error}") from error
    print(f"INPUT VERIFIED: {len(sources)} sources. Replaying pinned coverage positions and recipes.", flush=True)
    cases, held, rejected, checked = plan_cases(sources, authority)
    balanced, available, blocked = gen.balanced_ids(cases)
    counts, denominator = stats(cases, balanced, available, blocked)
    files = {
        P1_NAME: (gen.P1_FIELDS, lambda: gen.part1_rows(cases, denominator)),
        P2_NAME: (gen.P2_FIELDS, lambda: gen.severity_rows(cases)),
        BALANCED_NAME: (gen.BALANCED_FIELDS, lambda: iter(gen.balanced_ids(cases)[0])),
    }
    expected = {P1_NAME: counts["part1_variants"], P2_NAME: 4 * counts["full_quartets"], BALANCED_NAME: len(balanced)}
    print(c5.compact(dict(part1_source_tracks=counts["part1_source_tracks"], part1_variants=expected[P1_NAME],
                         quartets=counts["full_quartets"], severity_rows=expected[P2_NAME], balanced_ids=len(balanced))), flush=True)
    projected = {name: projection(fields, factory) for name, (fields, factory) in files.items()}
    if {name: prep["rows"] for name, prep in projected.items()} != expected:
        raise ValueError("Projected CSV rows disagree with the preflight plan")
    demand = sum(p["bytes"] for p in projected.values())
    output.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output.parent).free <= demand:
        raise SystemExit(f"BLOCKED projected size {demand} bytes exceeds workspace free space")
    print(f"Preflight complete: {demand:,} projected CSV bytes. Writing and verifying the full cohorts.", flush=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".c5b-perturb-dev-") as tmp:
        stage = Path(tmp) / "artifacts"
        stage.mkdir()
        checks = Counter(coverage_rows_replayed=checked)
        hashes = {}
        for name, (fields, factory) in files.items():
            hashes[name] = write_and_verify(stage / name, fields, factory, projected[name], checks)
        summary, qa = summaries(counts, held, rejected, checks, projected, hashes)
        for name, text in [(SUMMARY_NAME, summary), (QA_NAME, qa)]:
            (stage / name).write_text(text, encoding="utf8", newline="\n")
            hashes[name] = c5.descriptor(stage / name)
        for name, spec in hashes.items():
            spec["path"] = (output / name).as_posix()
        generation_code = (Path(__file__).resolve(), Path(gen.__file__).resolve())
        manifest = dict(schema="c5b-perturbed-dev-v1", run_id=output.name, input_status="VERIFIED", qa_status="PASS",
                        use="DEV_EVALUATION_ONLY", semantic_gold_label_preservation="NOT_ASSESSED",
                        frozen_c1_run_id=c5.RUN_ID, clean_dev_sources=len(sources), clean_dev_label_counts=previous.LABEL_COUNTS,
                        inputs={p.as_posix(): h for p, h in pins.items()}, coverage_profiles=authority["track_profiles"],
                        generation_code={p.as_posix(): c5.sha(p.read_bytes()) for p in generation_code},
                        policies=dict(seed=gen.SEED, part1_selection=gen.P1_POLICY, part1_positions_per_source_track=1,
                                      part1_alternative_order="ordinal Unicode text", part2_selection=gen.P2_POLICY,
                                      part2_profile_binding="one full audited quartet per source and profile",
                                      balanced_per_label=gen.BALANCED_PER_LABEL,
                                      balanced_order="compact JSON SHA-256(seed, phenomenon, integer label ID, source ID), then source ID",
                                      nfc="NFC detector coordinates projected onto exact canonical grapheme boundaries"),
                        projected=projected, stats=counts, holds=dict(held), rejections=dict(rejected), qa=dict(checks), outputs=hashes)
        (stage / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf8", newline="\n")
        for path, digest in pins.items():
            c5.pinned(path.read_bytes(), digest, str(path))
        if output.exists():
            raise FileExistsError(output)
        stage.rename(output)
    print(f"QA PASS: {output}", flush=True)


if __name__ == "__main__":
    main()
