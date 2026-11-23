"""Freeze exact C5-B S0 artifacts and verify the release without rendering."""
import argparse
from collections import Counter, defaultdict
from importlib.metadata import version
from itertools import zip_longest
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import c5b_generate_official_train_s0_v1 as gen
from src.data.c5a_source_expansion import method, require

base, dataset = gen.freeze, gen.dataset
sha, byte_equal = base.sha, base.byte_equal
RELEASE_ID = "20261121_c5b_official_augmented_train_s0_v1_frozen"
RELEASE = ROOT / "data/releases/c5b_targeted" / RELEASE_ID
FAILURE = ROOT / "results/c5" / (RELEASE_ID + "_blocked")
APPROVAL = Path("C:/Users/pc/.codex/attachments/fed1c41c-65d7-43f7-978b-98eae656a1a7/Pasted text.txt")
APPROVAL_SHA = "c3b6c98e74c801db6b2554bb3a5b80f868dc135e86247db4e1c78947b6b07c59"
GEN_MANIFEST = gen.OUTPUT / gen.MANIFEST
GEN_SHA = "b21315655c783f11a9c1aad903325ee0b896c650f7c1708c5a5c631401bf62e5"
CSV_SHA = "2ab5c62978debf4a852205fd06b3ed1e4eb976dfc6d9324e0a87a322792f67b5"
JSONL_SHA = "d837ab1ac674e749b702a93f101b1c390534de769f14443ef13ddf0817c54255"
COPY = (dataset.CSV, dataset.JSONL, gen.SCHEMA)
MANIFEST, SUMS = base.MANIFEST, base.SUMS
DOCS = base.DOCS
MEMBERS = {*COPY, *DOCS, MANIFEST, SUMS}
SCHEMA = "c5b-frozen-dataset-release-s0-v1"
FROZEN = "C5B_DATASET_FROZEN"
QA_PASS = "C5B_FROZEN_RELEASE_QA_PASS"
ROWS_PASS = "C5B_OFFICIAL_AUGMENTED_TRAIN_6012_ROWS_FROZEN"
APPROVED = "C5B_DATASET_FREEZE_APPROVAL_GRANTED"
BLOCKED = "C5B_DATASET_FREEZE_BLOCKED"
FAILED = "C5B_FROZEN_RELEASE_QA_FAILED"
NEXT = "C5B_COMBINED_TRAIN_PREPARATION_PENDING"
JOINT = "C5_JOINT_TRAINING_CONTRACT_PENDING_FINAL_ACCEPTANCE"
FINETUNING = "C5_FINETUNING_PENDING"
FREEZE_COMMAND = "python -B -X utf8 scripts/c5b_freeze_official_train_s0_v1.py"
VERIFY_COMMAND = f"{FREEZE_COMMAND} --verify-release"
TESTS = (*gen.TESTS, "test_c5b_freeze_official_train_s0.py")


def input_check():
    require(sha(APPROVAL) == APPROVAL_SHA and sha(GEN_MANIFEST) == GEN_SHA, "Owner freeze approval or official generation manifest SHA-256 mismatch")
    require(sha(gen.OUTPUT / dataset.CSV) == CSV_SHA and sha(gen.OUTPUT / dataset.JSONL) == JSONL_SHA,
            "Approved C5-B CSV or JSONL SHA-256 mismatch")
    upstream = gen.verify_inventory(gen.OUTPUT)
    approved_hashes = {dataset.CSV: CSV_SHA, dataset.JSONL: JSONL_SHA}
    require(upstream["schema"] == "c5b-official-train-generation-s0-v1" and upstream["dataset_schema"] == dataset.VERSION
            and upstream["strategy"] == "C5-B Targeted" and upstream["scenario"] == "S0" and upstream["source_cap"] == 2
            and upstream["output_hashes"] == {"forward": approved_hashes, "reverse": approved_hashes}
            and upstream["file_qa"]["independent_reverse_byte_equality"] == "PASS" and upstream["file_qa"]["csv_jsonl_typed_disk_readback"] == "PASS"
            and upstream["file_qa"]["input_rehash_before_and_after"] == "PASS" and upstream["tests"]["failed"] == 0,
            "Official generation QA evidence differs from the approved release input")
    auth = gen.authority()
    pins = auth.pins
    for name, expected in upstream["input_sha256"].items():
        pins.check(Path(name), expected)
    for name, entry in upstream["output_files"].items():
        pins.check(gen.OUTPUT / name, entry["sha256"])
    pins.check(APPROVAL, APPROVAL_SHA)
    pins.check(GEN_MANIFEST, GEN_SHA)
    pins.check(gen.OUTPUT / gen.freeze.SUMS, sha(gen.OUTPUT / gen.freeze.SUMS))
    for path in (Path(__file__), ROOT / "tests/test_c5b_freeze_official_train_s0.py"):
        pins.check(path, sha(path))
    allocation = upstream["allocation"]
    require(allocation["ordered_recipe_ids"] == auth.allocation["ordered_recipe_ids"]
            and allocation["ordered_recipe_ids_sha256"] == gen.ALLOCATION_SHA and allocation["count"] == 6012
            and allocation["ordered_witness_rows_sha256"] == auth.allocation["ordered_witness_rows_sha256"]
            and allocation["allocation_manifest_sha256"] == pins.files[gen.ALLOCATION_MANIFEST]
            and allocation["candidate_csv_sha256"] == pins.files[gen.ALLOCATION]
            and allocation["capacity_manifest_sha256"] == pins.files[gen.B2_MANIFEST]
            and upstream["profile_resources"] == auth.resources and upstream["git"]["head"] == auth.revision
            and upstream["resource_pins"] == auth.upstream["resource_pins"] and upstream["method_pins"] == auth.upstream["method_pins"]
            and upstream["marginals"] == json.loads(method.compact(gen.b2.MARGINALS))
            and upstream["label_preservation"] == method.ASSUMPTION and upstream["variant_semantic_validation"] == "UNVERIFIED",
            "S0 lineage, selected authority or ordered recipe identity changed")
    return auth, upstream


def verify_row(row, spec, auth):
    sid, rid = spec["source_id"], spec["recipe_id"]
    source, original = auth.sources[sid], auth.originals[sid]
    witness = json.loads(spec["witness"])
    edits = witness["edits"]
    positions = [{"position_id": e["position_id"], "start": e["start"], "end": e["end"], "origin": e["origin"], "footprint": fp}
                 for e, fp in zip(edits, json.loads(spec["footprints"]), strict=True)]
    bindings = [b for edit in edits for b in edit["bindings"]]
    expected = dict(recipe_id=rid, source_id=sid, split="TRAIN", original_train_row_index=original["source_row_index"],
                    original_raw_text=original["original_text"], canonical_text=source.canonical, gold_label_id=original["label_id"],
                    label_provenance=original["provenance"], source_identity_sha256=original["source_hash"],
                    canonical_text_sha256=source.canonical_sha256, perturbed_text_sha256=witness["rendered_sha256"],
                    source_review_provenance=auth.lineage[sid], resource_authority_hashes_json=auth.resources[spec["profile"]],
                    phenomenon=spec["phenomenon"], subtype=spec["subtype"], severity_k=spec["k"], track_or_profile=spec["profile"],
                    resource_profile_id=spec["profile"], edit_operations_json=edits, original_edit_positions_json=positions,
                    mapping_or_operator_ids_json=dict(operator=witness["operator"], mapping_ids=sorted({b["mapping_id"] for b in bindings if b["mapping_id"]}),
                                                       rule_ids=sorted({b["rule_id"] for b in bindings})),
                    recipe_origin="STEP4_REVIEWED_EXPANSION" if sid in auth.approved else "BASELINE",
                    allocation_retention=spec["retention"], generator_revision=auth.revision, generation_run_id=gen.RUN)
    require(all(row[key] == value for key, value in expected.items()) and original["split"] == "TRAIN"
            and witness["rendered_sha256"] == spec["rendered_sha256"], f"S0 source or witness metadata mismatch: {rid}")
    intervals = sorted(tuple(p["footprint"] or (p["start"], p["end"])) for p in positions)
    require(all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:]))
            and all(0 <= e["start"] < e["end"] <= len(source.canonical)
                    and source.canonical[e["start"]:e["end"]] == e["original"] for e in edits),
            f"S0 original edit geometry mismatch: {rid}")


def verify_dataset(folder, auth, upstream):
    require(json.loads((folder / gen.SCHEMA).read_bytes()) == json.loads(method.compact(gen.schema())), "Frozen schema or training columns changed")
    saved = []

    def checked_rows():
        csv_rows = dataset.official.read_csv_dataset(folder / dataset.CSV)
        jsonl_rows = dataset.official.read_jsonl_dataset(folder / dataset.JSONL)
        for number, (a, b, spec) in enumerate(zip_longest(csv_rows, jsonl_rows, auth.specs), 1):
            require(a is not None and a == b and spec is not None, f"CSV/JSONL/spec readback mismatch at row {number}")
            verify_row(a, spec, auth)
            saved.append(a)
            yield a

    stats = dataset.verify_records(checked_rows(), auth.allocation["ordered_recipe_ids"], auth.guard, gen.ALLOCATION_SHA,
                                   gen.b2.MARGINALS, auth.c5a_usage)
    require(json.loads(method.compact(stats)) == upstream["file_qa"]["observed"], "Dataset counts differ from generation QA")
    comparison = compare(auth.c5a_rows, saved)
    require(comparison == upstream["reference_c5a"]["comparison"], "Frozen C5-A comparison differs from generation QA")
    return stats, comparison


def compare(c5a_rows, c5b_rows):
    groups = (defaultdict(Counter), defaultdict(Counter))
    for group, rows in zip(groups, (c5a_rows, c5b_rows), strict=True):
        for row in rows:
            group[row["source_id"]][row["severity_k"]] += 1
    require({sid: sum(counts.values()) for sid, counts in groups[0].items()} ==
            {sid: sum(counts.values()) for sid, counts in groups[1].items()}, "C5-A/C5-B source usage mismatch")
    a, b = ({r["recipe_id"] for r in rows} for rows in (c5a_rows, c5b_rows))
    ha, hb = ({r["perturbed_text_sha256"] for r in rows} for rows in (c5a_rows, c5b_rows))
    require(len(a & b) == 4919, "Expected matched-strategy recipe overlap differs")
    _, deltas, changed = gen.comparison_quotas(c5a_rows, c5b_rows)
    return dict(shared_sources=len(groups[0]), identical_source_usage=True,
                source_k_counts_changed=sum(groups[0][sid] != groups[1][sid] for sid in groups[0]),
                shared_recipe_ids=len(a & b), c5a_only_recipe_ids=len(a - b), c5b_only_recipe_ids=len(b - a),
                shared_rendered_text_hashes=len(ha & hb), joint_cells_changed=changed, joint_cells_total=63, phenomenon_comparison=deltas)


def release_metadata(auth, upstream, stats, comparison):
    def pinned(path):
        return {"path": str(path), "sha256": auth.pins.files[path]}

    review = gen.repair.review
    return dict(schema=SCHEMA, release_id=RELEASE_ID, release_status=FROZEN, qa_status=QA_PASS, rows_status=ROWS_PASS,
                dataset_name="C5-B Targeted Augmented TRAIN S0 V1", release_directory=str(RELEASE), strategy="C5-B Targeted",
                scenario="S0", allocation_method=gen.b2.POLICY, scope="augmented TRAIN only", next_gate=NEXT,
                pending_milestones=[NEXT, JOINT, FINETUNING],
                approval={"status": APPROVED, "decision": "GO — Dataset Freeze", "date_asia_saigon": "2026-11-21", "approver": "Giang",
                          "evidence": "user-confirmed Owner decision, section 0", "request": pinned(APPROVAL), "record": "owner_freeze_decision.md",
                          "scope": "technical freeze and release after QA PASS"},
                allocation={"manifest": pinned(gen.ALLOCATION_MANIFEST), "capacity_manifest": pinned(gen.B2_MANIFEST),
                            "candidate_csv": pinned(gen.ALLOCATION), "ordered_recipe_ids_sha256": gen.ALLOCATION_SHA,
                            "ordered_witness_rows_sha256": auth.allocation["ordered_witness_rows_sha256"], "row_count": 6012},
                generation={"manifest": pinned(GEN_MANIFEST), "run_id": gen.RUN, "command": upstream["generation_command"],
                            "git_revision": auth.revision, "resource_and_method_qa": "PASS",
                            "qa_report": pinned(gen.OUTPUT / gen.QA), "reproducibility_report": pinned(gen.OUTPUT / gen.REPRO),
                            "gate_decision": pinned(gen.OUTPUT / gen.GATE), "checksums": pinned(gen.OUTPUT / SUMS),
                            "original_files": {name: pinned(gen.OUTPUT / name) for name in COPY},
                            "independent_reverse_byte_equality": upstream["file_qa"]["independent_reverse_byte_equality"]},
                source_authority=upstream["original_train_authority"], source_counts={"original_train": 24048, **upstream["canonical_authority"]},
                canonical_review_evidence={"scope": "source canonical only", "workbook": pinned(review.WORKBOOK),
                                           "reconciled_pool": pinned(gen.repair.previous.POOL / "canonical_train_reconciled.csv"),
                                           "step4_accepted_sources": pinned(review.OUTPUT / "accepted_canonical_sources.csv"),
                                           "record_field": "source_review_provenance"},
                reference_c5a={"release_manifest": pinned(base.RELEASE / base.MANIFEST), "frozen_csv": pinned(base.RELEASE / base.official.CSV),
                               "comparison": comparison},
                training_contract={"schema_file": gen.SCHEMA, "schema_id": dataset.VERSION, "text_column": "perturbed_text",
                                   "label_column": "gold_label_id", "labels": gen.b2.LABELS, "split": "TRAIN",
                                   "ordering": "S0 allocation_ordinal", "expected_future_combined_rows": 30060},
                label_preservation_assumption=method.ASSUMPTION, variant_semantic_validation="UNVERIFIED", source_cap=2,
                marginals=gen.b2.MARGINALS, resource_pins=upstream["resource_pins"], method_pins=upstream["method_pins"],
                profile_resources=upstream["profile_resources"], observed=stats,
                output_qa={"schema": "PASS", "typed_csv_jsonl_parity": "PASS", "source_to_frozen_bytes": "PASS", "quota_deficits": 0,
                           "original_train_exact_collisions": 0, "original_train_technical_normalized_collisions": 0,
                           "canonical_pool_collisions": 0, "held_out_collisions": 0, "rendered_duplicates": 0, "no_ops": 0,
                           "duplicate_ids": 0, "excluded_source_or_recipe_hits": 0, "publication_inventory": "PASS",
                           "pinned_inputs_before_and_after": "PASS", "report": "freeze_qa_report.md"},
                checksum_inventory=SUMS, freeze_command=FREEZE_COMMAND, verify_command=VERIFY_COMMAND,
                git={"head": auth.revision, "generation_branch": upstream["git"]["branch"]},
                immutability={"policy": "read-only by release contract", "future_changes": "new release version",
                              "filesystem_permissions_changed": False, "combined_train_included": False})


def verify_inventory(folder):
    require({p.name for p in folder.iterdir()} == MEMBERS and all(p.is_file() and not p.is_symlink() for p in folder.iterdir()),
            "Frozen C5-B member inventory changed")
    manifest = json.loads((folder / MANIFEST).read_bytes())
    files = manifest["release_files"]
    require(set(files) == MEMBERS - {MANIFEST, SUMS} and manifest["schema"] == SCHEMA
            and manifest["release_id"] == RELEASE_ID and manifest["release_status"] == FROZEN,
            "Frozen C5-B manifest or payload member inventory changed")
    require(files[dataset.CSV]["sha256"] == CSV_SHA and files[dataset.JSONL]["sha256"] == JSONL_SHA,
            "Frozen CSV/JSONL differ from Owner approved hashes")
    for name, entry in files.items():
        target = folder / name
        require(target.stat().st_size == entry["bytes"] and sha(target) == entry["sha256"], f"Frozen C5-B SHA-256 mismatch: {name}")
    sums = base.checksum_inventory({**{name: entry["sha256"] for name, entry in files.items()}, MANIFEST: sha(folder / MANIFEST)})
    require((folder / SUMS).read_bytes() == sums, "Frozen C5-B SHA256SUMS mismatch")
    return manifest


def verify_release(folder, auth, upstream, expected=None):
    manifest = verify_inventory(folder)
    for name in COPY:
        require(byte_equal(folder / name, gen.OUTPUT / name), f"Official-to-frozen byte equality failed: {name}")
    stats, comparison = verify_dataset(folder, auth, upstream)
    metadata = json.loads(method.compact(release_metadata(auth, upstream, stats, comparison)))
    require(all(manifest[key] == value for key, value in metadata.items()), "Frozen release contract or authority references changed")
    require(manifest["input_sha256"] == {str(path): checksum for path, checksum in auth.pins.files.items()},
            "Frozen input pin inventory changed")
    require(manifest["tests"]["failed"] == 0 and manifest["tests"]["passed"] > 0, "Freeze regression evidence differs")
    require(expected is None or manifest == json.loads(method.compact(expected)), "Frozen manifest disk readback changed")
    return stats, comparison


def reports(stage, auth, stats, comparison, tests):
    write = base.write_text
    axes = [f"| {axis} | {', '.join(f'{key}={values[key]}' for key in quotas)} |"
            for axis, values, quotas in zip(("Hiện tượng", "Nhãn ID", "Severity k"), stats["marginals"], gen.b2.MARGINALS, strict=True)]
    hashes = [f"- CSV SHA-256 `{CSV_SHA}`.", f"- JSONL SHA-256 `{JSONL_SHA}`.",
              f"- Schema SHA-256 `{auth.pins.files[gen.OUTPUT / gen.SCHEMA]}`."]
    write(stage / "owner_freeze_decision.md", ["# C5-B · Quyết định freeze của Owner", "", f"**{APPROVED}**", "",
        "Ngày 21/11/2026, Giang xác nhận **GO — Dataset Freeze** cho C5-B Targeted S0 gồm 6.012 augmented TRAIN rows từ 3.010 canonical source IDs. Quyết định cho phép kiểm tra integrity, sao chép nguyên byte và công bố release sau QA PASS.", "",
        f"- Ordered S0 allocation digest `{gen.ALLOCATION_SHA}`.", *hashes[:2], f"- SHA-256 của yêu cầu Owner `{APPROVAL_SHA}`.",
        f"- Bằng chứng phê duyệt trong yêu cầu hiện tại, mục 0, tại `{APPROVAL.as_posix()}`.", "",
        "Bản ghi phản ánh xác nhận của Giang trong hội thoại. Hồ sơ này không xác lập chữ ký riêng của Tín hay phê duyệt cấp cơ sở."])
    write(stage / "dataset_card.md", ["# C5-B Targeted Augmented TRAIN S0 V1", "", f"Release `{RELEASE_ID}`.", "",
        "## Mục đích", "",
        "Dùng để xây tập huấn luyện cho thí nghiệm tăng độ bền của mô hình phát hiện harmful language tiếng Việt. S0 gồm 6.012 câu biến đổi từ 3.010 canonical source IDs của frozen Original ViHSD TRAIN, cùng source và số lượt dùng như C5-A Balanced.", "",
        f"Frozen Original TRAIN có 24.048 dòng, SHA-256 `{base.RAW_SHA}`. S0 dùng `GLOBAL_MARGINAL_QUOTAS`. Ordered allocation digest `{gen.ALLOCATION_SHA}`. 8 source dùng một lần, 3.002 source dùng hai lần, cap 2.", "",
        "| Trục | Phân bổ |", "|---|---|", *axes, "",
        "`perturbed_text` là đầu vào mô hình và `gold_label_id` là nhãn kế thừa. Mapping là 0=CLEAN, 1=OFFENSIVE, 2=HATE. Severity k đếm số vị trí vật lý khác nhau của một biến thể.", "",
        "## So sánh và giới hạn", "",
        f"S0 có {comparison['shared_recipe_ids']:,} recipe IDs chung với C5-A. Phân bố k thay đổi ở {comparison['source_k_counts_changed']} source và {comparison['joint_cells_changed']}/63 ô giao. Tổng quota label, k và số lượt theo source khớp C5-A. Phân bổ phenomenon căn cứ DEV Part 1 PRIMARY. Kết quả sensitivity có thứ tự khác và chênh lệch ranking chưa có kiểm định ý nghĩa thống kê.", "",
        "Canonical review xác nhận nguồn tham chiếu theo hồ sơ hiện có. Gold label cấp variant mang `ASSUMED_LABEL_PRESERVATION` và semantic validation là `UNVERIFIED`. Dữ liệu có thể chứa nhiễu ngữ nghĩa. Tập chỉ dành cho training trong thí nghiệm, không dùng làm tập đo độc lập hay bằng chứng semantic certification.", "",
        "## Tài nguyên và integrity", "",
        f"Generation revision `{auth.revision}`. Profile dùng TC/ABB v8, Obfuscation sealed v7, và các profile structural/C5 đã pin. Source, canonical review, resource và method pins nằm trong [release manifest]({MANIFEST}).", "", *hashes, "",
        f"Kiểm tra bằng `{VERIFY_COMMAND}`. Chính sách bất biến theo release version. Mọi thay đổi tạo bản phát hành mới."])
    write(stage / "freeze_qa_report.md", ["# C5-B · Frozen release QA", "", f"**{QA_PASS} · {ROWS_PASS}**", "",
        "Đã đối chiếu exact bytes của CSV, JSONL và schema với bản official. Bộ đọc UTF-8 kiểm tra từng field, thứ tự S0, nhãn, raw/canonical lineage, resource bindings và tọa độ edit từ witness đã pin. SHA-256 của text xuất khớp witness. Evidence hai lượt generation giống nhau từng byte được xác minh qua manifest nguồn.", "",
        "| Kiểm tra | Kết quả |", "|---|---:|", "| CSV / JSONL records | 6.012 / 6.012 |", "| Source IDs / cap | 3.010 / 2 |",
        "| Exact matched per-source usage | PASS |", "| Original TRAIN exact / technical-normalized overlap | 0 / 0 |",
        "| Forbidden canonical TRAIN / held-out DEV, TEST, C3 overlap | 0 / 0 |", "| Render duplicates / no-op / duplicate IDs | 0 / 0 / 0 |",
        "| HOLD / pending backup / stale or excluded selection | 0 / 0 / 0 |", "| Quota deficits | 0 |",
        f"| Input pins checked before and after publication | {len(auth.pins.files)} |", "| Schema and SHA256SUMS | PASS |", "",
        f"Đã chạy `{tests['command']}`.", "", "```text", tests["summary"], "```", "",
        f"Warnings **{tests['warnings']}**. Có thể tái kiểm tra release độc lập bằng `{VERIFY_COMMAND}`."])
    write(stage / "training_readiness_handoff.md", ["# C5-B · Training readiness handoff", "", *(f"**{s}**" for s in (NEXT, JOINT, FINETUNING)), "",
        "| Frozen augmented file | Path |", "|---|---|", f"| CSV | `{(RELEASE / dataset.CSV).as_posix()}` |",
        f"| JSONL | `{(RELEASE / dataset.JSONL).as_posix()}` |", "", *hashes, "",
        f"Schema chính xác gồm {len(dataset.official.FIELDS)} trường, kiểu dữ liệu và quy tắc UTF-8 tại [{gen.SCHEMA}]({gen.SCHEMA}). Dùng `perturbed_text` và `gold_label_id` cho augmented TRAIN. Giữ `source_id`, `original_train_row_index`, `split`, `recipe_id`, `augmented_row_id`, `source_identity_sha256`, `canonical_text_sha256` và `source_review_provenance` để audit lineage.", "",
        f"Với Original TRAIN dùng exact `free_text` và `label_id` theo C1. Frozen CSV SHA-256 `{base.RAW_SHA}`. 24.048 Original TRAIN + 6.012 augmented TRAIN = **30.060 dòng** sau bước ghép được duyệt.", "",
        "C5-A và C5-B cần dùng cùng Original TRAIN, schema và label mapping, cùng số lượt dùng source, cùng cap và cùng training/evaluation contract. Hai chiến lược có quota phenomenon riêng và được huấn luyện riêng.", "",
        "Nhãn augmented là `ASSUMED_LABEL_PRESERVATION`. Semantic cấp variant là `UNVERIFIED`. Bước tiếp theo thuộc quy trình chuẩn bị TRAIN và duyệt hợp đồng huấn luyện chung."])
    write(stage / "freeze_gate.md", ["# C5-B · Freeze Gate", "", *(f"**{s}**" for s in (APPROVED, FROZEN, QA_PASS, ROWS_PASS, NEXT, JOINT, FINETUNING)), "",
        "Phát hành freeze đúng payload của C5-B Targeted S0 đã duyệt. CSV, JSONL và schema giữ exact bytes. Release tuân theo phiên bản bất biến.", "", f"Xác minh độc lập bằng `{VERIFY_COMMAND}`."])


def run_tests():
    args = ["-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", *(f"tests/{name}" for name in TESTS)]
    result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    summary = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    passed = re.search(r"(\d+) passed", summary)
    warnings = re.search(r"(\d+) warnings?", summary)
    require(result.returncode == 0 and passed is not None, f"Freeze regression tests failed:\n{result.stdout}\n{result.stderr}")
    print(summary, flush=True)
    return dict(command="python " + " ".join(args), passed=int(passed[1]), failed=0,
                warnings=int(warnings[1]) if warnings else 0, summary=summary, stdout=result.stdout.strip(), stderr=result.stderr.strip())


def publish(auth, upstream, stats, comparison, tests):
    RELEASE.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".c5b-s0-freeze-", dir=RELEASE.parent) as scratch:
        stage = Path(scratch) / "release"
        stage.mkdir()
        for name in COPY:
            original = gen.OUTPUT / name
            shutil.copyfile(original, stage / name)
            require(sha(stage / name) == auth.pins.files[original] and byte_equal(stage / name, original),
                    f"Staged payload changed while copying {name}")
        reports(stage, auth, stats, comparison, tests)
        entries = gen.inventory(stage)
        manifest = {**release_metadata(auth, upstream, stats, comparison), "release_files": entries,
                    "input_sha256": {str(path): checksum for path, checksum in sorted(auth.pins.files.items())},
                    "runtime": {"python": sys.version.split()[0], **{name: version(name) for name in ("pandas", "openpyxl", "regex", "numpy", "scipy", "pytest")}},
                    "tests": tests}
        gen.evidence.write_json(stage / MANIFEST, manifest)
        (stage / SUMS).write_bytes(base.checksum_inventory({**{name: e["sha256"] for name, e in entries.items()}, MANIFEST: sha(stage / MANIFEST)}))
        verify_release(stage, auth, upstream, expected=manifest)
        auth.pins.check_again()
        require(not RELEASE.exists(), "Frozen release already exists")
        stage.rename(RELEASE)
        try:
            verify_release(RELEASE, auth, upstream, expected=manifest)
            auth.pins.check_again()
        except (OSError, ValueError, KeyError) as error:
            FAILURE.mkdir(parents=True, exist_ok=True)
            RELEASE.rename(FAILURE / "quarantined_release")
            raise ValueError(f"Published disk readback failed. Release quarantined. {error}") from error


def stop(status, exc, *, write_evidence):
    if write_evidence:
        FAILURE.mkdir(parents=True, exist_ok=True)
        path = FAILURE / "failure_evidence.json"
        if not path.exists():
            gen.evidence.write_json(path, {"status": status, "reason": str(exc), "generation_manifest": str(GEN_MANIFEST),
                                           "release_published": RELEASE.exists()})
    raise SystemExit(f"{status}: {exc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-release", action="store_true", help="Verify the published release without writing files")
    verify_only = parser.parse_args().verify_release
    if not verify_only and RELEASE.exists():
        stop(BLOCKED, "Release already exists. Use --verify-release.", write_evidence=False)
    try:
        auth, upstream = input_check()
    except (OSError, ValueError, KeyError) as exc:
        stop(BLOCKED, exc, write_evidence=not verify_only)
    try:
        if verify_only:
            stats, _ = verify_release(RELEASE, auth, upstream)
            auth.pins.check_again()
        else:
            stats, comparison = verify_dataset(gen.OUTPUT, auth, upstream)
            print(f"Pre-freeze typed readback PASS: {stats['rows']} rows, {stats['unique_sources']} sources", flush=True)
            publish(auth, upstream, stats, comparison, run_tests())
    except (OSError, ValueError, KeyError) as exc:
        stop(FAILED, exc, write_evidence=not verify_only)
    print(f"{FROZEN}\n{QA_PASS}\n{ROWS_PASS}\n{NEXT}\n{JOINT}\n{FINETUNING}", flush=True)
    print(f"Manifest SHA-256 {sha(RELEASE / MANIFEST)}\nSHA256SUMS SHA-256 {sha(RELEASE / SUMS)}", flush=True)


if __name__ == "__main__":
    main()
