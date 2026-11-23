"""Verify and freeze the existing C5-A V2 dataset without regenerating it."""
import argparse
from collections import Counter
from hashlib import file_digest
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

from scripts import c5a_generate_official_train_v2 as generation, c5a_recheck_reviewed_sources as review
from src.data import c5a_official_train as official
from src.data.c5a_source_expansion import method, require

RELEASE_ID = "20261121_c5a_official_augmented_train_v2_frozen"
RELEASE = ROOT / "data/releases/c5a_balanced" / RELEASE_ID
FAILURE = ROOT / "results/c5" / (RELEASE_ID + "_blocked")
APPROVAL = Path("C:/Users/pc/.codex/attachments/3e4063a7-62b4-4650-99f5-4f20a73d6690/Pasted text.txt")
GEN = generation.OUTPUT
GEN_MANIFEST = GEN / generation.GENERATION_MANIFEST
GEN_SHA = "23216bf05ad4abce2957b5fbb6cfaad47a1d39d9929cbee4a0dc557f0a74c925"
CSV_SHA = "8b62143a0bfc460f4aea4f88616a3c1f772c86b1e9a79b9089b2d059aacac421"
JSONL_SHA = "96312f52367a4b0f1c33c4877122d380e0c995ca994f8e48b101115628af3807"
RAW_SHA = "f6a2e991d5824d172ffd6084c14fa9c3e8ef2bc4978e72a07b1970588031a6a3"
COPY = (official.CSV, official.JSONL, generation.SCHEMA)
MANIFEST = "frozen_release_manifest.json"
SUMS = "SHA256SUMS.txt"
DOCS = ("freeze_qa_report.md", "freeze_gate.md", "dataset_card.md", "training_readiness_handoff.md", "owner_freeze_decision.md")
MEMBERS = {*COPY, *DOCS, MANIFEST, SUMS}
FROZEN = "C5A_DATASET_FROZEN"
QA_PASS = "C5A_OFFICIAL_DATASET_QA_PASS"
ROWS_PASS = "C5A_FROZEN_AUGMENTED_ROWS_6012_VERIFIED"
APPROVED = "C5A_DATASET_FREEZE_APPROVAL_GRANTED"
NEXT = "C5A_COMBINED_TRAIN_PREPARATION_PENDING"
VERIFY_COMMAND = "python -B -X utf8 scripts/c5a_freeze_official_train_v1.py --verify-release"
FREEZE_COMMAND = "python -B -X utf8 scripts/c5a_freeze_official_train_v1.py"


def sha(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def byte_equal(left, right):
    with left.open("rb") as a, right.open("rb") as b:
        for chunk in iter(lambda: a.read(1024 * 1024), b""):
            if b.read(len(chunk)) != chunk:
                return False
        return b.read(1) == b""


def input_check():
    require(sha(GEN_MANIFEST) == GEN_SHA, f"Generation manifest SHA mismatch: {GEN_MANIFEST}")
    manifest = json.loads(GEN_MANIFEST.read_bytes())
    require(manifest["status"] == generation.PASS and manifest["verification"] == generation.VERIFIED
            and manifest["file_qa"]["independent_reverse_byte_equality"] == "PASS" and manifest["tests"]["passed"] == 64,
            "Official generation QA authority differs from the approved gate")
    pins, allocation, specs, sources, _, originals, guard, c1, native = generation.pin_inputs()
    pins.check(GEN_MANIFEST, GEN_SHA)
    for key in ("input_sha256", "resource_pins", "method_pins"):
        for name, expected in manifest[key].items():
            pins.check(Path(name), expected)
    for name, expected in manifest["code_sha256"].items():
        pins.check(ROOT / name, expected)
    require(set(manifest["output_files"]) | {GEN_MANIFEST.name} == {p.name for p in GEN.iterdir()}, "Official generation file inventory changed")
    for name, spec in manifest["output_files"].items():
        path = pins.check(GEN / name, spec["sha256"])
        require(path.stat().st_size == spec["bytes"], f"Generated artifact byte count changed: {path}")
    train = c1["splits"]["train"]["local_input"]
    require(pins.files[GEN / official.CSV] == CSV_SHA and pins.files[GEN / official.JSONL] == JSONL_SHA
            and pins.files[Path(train["path"])] == train["sha256"] == RAW_SHA
            and pins.files[review.WORKBOOK] == manifest["review_workbook_sha256"] == review.WORKBOOK_SHA
            and manifest["allocation"]["manifest_sha256"] == generation.V2_MANIFEST_SHA
            and manifest["allocation"]["ordered_recipe_ids_sha256"] == generation.ALLOCATION_SHA
            and manifest["allocation"]["ordered_recipe_ids"] == allocation["ordered_allocation_recipe_ids"]
            and manifest["git"]["head"] == allocation["git_head"]
            and manifest["resource_pins"] == native["resource_pins"] and manifest["method_pins"] == native["method_pins"],
            "Frozen generation, Original TRAIN, reviewed XLSX or resource pins drifted")
    pins.check(APPROVAL, sha(APPROVAL))
    lineage = generation.review_provenance(pins)
    resources = generation.profile_resources(native, pins, specs)
    require(resources == manifest["profile_resources"], "Pinned output profile resources differ from the V2 authority")
    return pins, manifest, specs, sources, originals, lineage, resources, guard


def verify_schema(path):
    schema = json.loads(path.read_bytes())
    columns = [(field["name"], field["type"], field["description"]) for field in schema["columns"]]
    require(columns == [(name, *item) for name, item in official.FIELDS.items()] and schema["schema_id"] == official.VERSION
            and schema["training_input_text"] == "perturbed_text" and schema["label_ids"] == {str(k): v for k, v in official.c1.LABELS.items()},
            "Copied release schema or training contract mismatch")


def verify_row(row, spec, source, original, lineage, resources, revision):
    rid = spec["recipe_id"]
    profile = method.PROFILES[spec["profile"]]
    w = json.loads(spec["witness"])
    tags = {b["subtype"] for e in w["edits"] for b in e["bindings"] if b["subtype"]}
    subtype = profile.route or next(iter(tags), "") or (profile.operator if profile.phenomenon == "spacing_manipulation" else "")
    require(len(tags) <= 1 and row["subtype"] == subtype and row["resource_profile_id"] == row["track_or_profile"] == profile.id,
            f"Frozen profile or subtype drift: {rid}")
    expected_positions = [{"position_id": e["position_id"], "start": e["start"], "end": e["end"], "origin": e["origin"], "footprint": footprint}
                          for e, footprint in zip(w["edits"], json.loads(spec["footprints"]), strict=True)]
    bindings = [b for e in w["edits"] for b in e["bindings"]]
    expected_mapping = {"operator": profile.operator, "mapping_ids": sorted({b["mapping_id"] for b in bindings if b["mapping_id"]}),
                        "rule_ids": sorted({b["rule_id"] for b in bindings})}
    require(row["source_id"] == original["source_id"] == source.source_id and row["original_train_row_index"] == original["source_row_index"]
            and row["original_raw_text"] == original["original_text"] and row["gold_label_id"] == original["label_id"] == source.label_id
            and row["label_provenance"] == original["provenance"] and row["source_identity_sha256"] == spec["source_sha256"] == original["source_hash"]
            and row["canonical_text"] == source.canonical and row["canonical_text_sha256"] == spec["canonical_sha256"] == source.canonical_sha256
            and row["source_review_provenance"] == lineage and row["resource_authority_hashes_json"] == resources,
            f"Source, label or review lineage drift: {rid}")
    require(row["perturbed_text_sha256"] == spec["rendered_sha256"] == w["rendered_sha256"]
            and row["phenomenon"] == spec["phenomenon"] and row["severity_k"] == int(spec["k"])
            and row["edit_operations_json"] == w["edits"] and row["original_edit_positions_json"] == expected_positions
            and row["mapping_or_operator_ids_json"] == expected_mapping and row["generator_revision"] == revision
            and row["generation_run_id"] == generation.RUN and row["allocation_retention"] == spec["retention"]
            and row["recipe_origin"] == ("BASELINE" if spec["source_pool"] == "STEP3_BASELINE" else "STEP4_REVIEWED_EXPANSION"),
            f"Witness metadata or rendered SHA drift: {rid}")


def verify_dataset(folder, inputs):
    _, manifest, specs, sources, originals, lineage, resources, guard = inputs
    verify_schema(folder / generation.SCHEMA)

    def checked_records():
        stream = zip_longest(official.read_csv_dataset(folder / official.CSV), official.read_jsonl_dataset(folder / official.JSONL), specs)
        for number, (a, b, spec) in enumerate(stream, 1):
            require(a is not None and a == b and spec is not None, f"CSV/JSONL typed readback mismatch at row {number}")
            sid = spec["source_id"]
            verify_row(a, spec, sources[sid], originals[sid], lineage[sid], resources[spec["profile"]], manifest["git"]["head"])
            yield a

    allocation = manifest["allocation"]
    stats = official.verify_records(checked_records(), allocation["ordered_recipe_ids"], guard, allocation["ordered_recipe_ids_sha256"])
    require(json.loads(method.compact(stats)) == manifest["file_qa"]["observed"], "Readback metrics differ from Official Generation V2")
    return stats


def checksum_inventory(entries):
    return "".join(f"{digest}  {name}\n" for name, digest in sorted(entries.items())).encode("utf-8")


def verify_inventory(folder, expected=None):
    require({p.name for p in folder.iterdir()} == MEMBERS and all(p.is_file() and not p.is_symlink() for p in folder.iterdir()),
            "Release member set changed")
    manifest = json.loads((folder / MANIFEST).read_bytes())
    require(expected is None or manifest == json.loads(method.compact(expected)), "Manifest readback differs")
    require(manifest["release_id"] == RELEASE_ID and manifest["release_status"] == FROZEN
            and manifest["allocation"]["ordered_recipe_ids_sha256"] == generation.ALLOCATION_SHA
            and manifest["generation"]["manifest_sha256"] == GEN_SHA and manifest["approval"]["status"] == APPROVED
            and manifest["next_gate"] == NEXT and manifest["training_contract"]["text_column"] == "perturbed_text"
            and manifest["training_contract"]["label_column"] == "gold_label_id" and manifest["observed"]["rows"] == 6012,
            "Release manifest authority, status or loader contract mismatch")
    declared = manifest["release_files"]
    require(set(declared) == MEMBERS - {SUMS, MANIFEST}, "Manifest file inventory differs")
    for name, spec in declared.items():
        target = folder / name
        require(target.stat().st_size == spec["bytes"] and sha(target) == spec["sha256"], f"Release SHA-256 mismatch: {name}")
    require(declared[official.CSV]["sha256"] == CSV_SHA and declared[official.JSONL]["sha256"] == JSONL_SHA,
            "Reviewed dataset pins differ from the frozen payload")
    sums = checksum_inventory({**{name: spec["sha256"] for name, spec in declared.items()}, MANIFEST: sha(folder / MANIFEST)})
    require((folder / SUMS).read_bytes() == sums, "Release SHA256SUMS readback mismatch")
    return manifest


def verify_release(folder, inputs, *, expected=None):
    result = verify_inventory(folder, expected)
    for name in COPY:
        require(byte_equal(GEN / name, folder / name), f"Source-to-frozen byte equality failed: {name}")
    stats = verify_dataset(folder, inputs)
    require(result["observed"] == json.loads(method.compact(stats)), "Release stats differ from dataset readback")
    return result


def write_text(path, lines):
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def docs(stage, stats, generation_manifest, tests, owner_sha):
    axis_counts = [f"| {axis} | {', '.join(f'{key}={count}' for key, count in values.items())} |"
                   for axis, values in zip(("Hiện tượng", "Nhãn ID", "k"), stats["marginals"], strict=True)]
    write_text(stage / "owner_freeze_decision.md", ["# C5-A · Quyết định freeze của Owner", "", f"**{APPROVED}**", "",
        "Ngày phê duyệt 21/11/2026. Yêu cầu hiện tại, Mục 0, ghi rõ Giang và Tín đã duyệt freeze C5-A Official Balanced Augmented TRAIN V2.", "",
        "Quyết định cho phép kiểm tra cuối, sao chép byte-for-byte, kiểm định release và công bố hồ sơ. "
        "Phạm vi chỉ gồm 6.012 augmented TRAIN rows đã sinh. Quyền ghép TRAIN, fine-tune và TEST evaluation thuộc các bước riêng.", "",
        f"SHA-256 của yêu cầu Owner `{owner_sha}`. Locator `{APPROVAL.as_posix()}`. "
        "Bản ghi này dẫn lại quyết định trong hội thoại. SHA dùng để nhận diện nội dung yêu cầu."])
    write_text(stage / "freeze_qa_report.md", ["# C5-A · Release QA", "", f"**{QA_PASS} · {ROWS_PASS}**", "",
        "Cả bản gốc và bản release được đọc lại dưới schema pinned. CSV/JSONL khớp từng trường. "
        "6.012 row IDs và recipe IDs duy nhất, giữ nguyên thứ tự V2. Raw text, nhãn, canonical và evidence đều khớp nguồn TRAIN. "
        "Đối chiếu rendered SHA, Unicode offsets, subtype và mapping/operator với native V2 witnesses.", "",
        "| Kiểm tra | Kết quả |", "|---|---:|", "| CSV / JSONL | 6.012 / 6.012 |", "| Sources / cap | 3.010 / 2 |",
        "| Source-to-frozen byte equality cho CSV, JSONL, schema | PASS |", "| CSV, JSONL, schema và manifest readback | PASS |",
        "| Original TRAIN raw exact / technical-normalized | 0 / 0 |", "| Canonical pool / augmented duplicate / no-op | 0 / 0 / 0 |",
        "| Held-out DEV, TEST, C3 và canonical references | 0 |", "| HOLD / backup / stale / V1 blockers | 0 / 0 / 0 / 0 |",
        "| Input checksums trước và sau publication | PASS |", "| Member inventory và SHA256SUMS | PASS |", "",
        "| Axis | Observed |", "|---|---|", *axis_counts, "",
        f"Tests **{tests['passed']} PASS** từ `{tests['command']}`. Generation V2 ghi 64 tests PASS và hai lượt native render cho bytes giống nhau. "
        "Freeze xác minh lại dữ liệu, witness và checksum của cả hai bản, giữ nguyên text và thứ tự.", "",
        "Kết quả QA thuộc phạm vi kỹ thuật. `ASSUMED_LABEL_PRESERVATION` và `UNVERIFIED` tiếp tục áp dụng ở cấp biến thể."])
    write_text(stage / "dataset_card.md", ["# C5-A Balanced Augmented TRAIN V2", "", f"Release `{RELEASE_ID}`.", "",
        "## Mục đích và dữ liệu", "",
        "Dùng để huấn luyện và đối chiếu mô hình phát hiện harmful language tiếng Việt trong thí nghiệm cân bằng hiện tượng. "
        "Tập gồm **6.012 câu biến đổi** từ **3.010** nguồn Original ViHSD TRAIN qua canonicalization cấp nguồn và các quy tắc biến đổi deterministic. "
        "Các điều kiện và quota dùng `GLOBAL_MARGINAL_QUOTAS`, cap 2/source. `perturbed_text` là model input và `gold_label_id` là nhãn C1.", "",
        "| Axis | Phân bố |", "|---|---|", *axis_counts, "",
        "`k1`, `k2`, `k3` lần lượt sửa đúng một, hai hoặc ba vị trí vật lý trong canonical. Gold labels lần lượt là 0=CLEAN, 1=OFFENSIVE, 2=HATE.", "",
        "## Review và giới hạn", "",
        "Canonical source review theo evidence đã có, gồm 9 canonical bổ sung có ACCEPT của Giang và Tín. Metadata giữ nguyên provenance và trạng thái theo từng nguồn. "
        "Các variant không được review riêng. Nhãn được thừa kế từ Original TRAIN với `ASSUMED_LABEL_PRESERVATION`. Semantic verification là `UNVERIFIED`. "
        "Các biến thể tự động và nhãn kế thừa có thể có nhiễu ngữ nghĩa. Technical QA xác nhận lineage, transform, quota và collision rules.", "",
        "## Leakage và tái lập", "",
        "Chỉ nguồn TRAIN được biến đổi. Exact/technical-normalized collision guard chạy trên dữ liệu đọc lại với raw Original TRAIN, canonical pool và các tham chiếu held-out DEV/TEST/C3. "
        "Fingerprint và toàn bộ checksums nằm trong [freeze QA](freeze_qa_report.md) và [release manifest](frozen_release_manifest.json).", "",
        f"Allocation SHA-256 `{generation.ALLOCATION_SHA}`. Generator revision `{generation_manifest['git']['head']}`. "
        "Áp dụng TC/ABB v8, Obfuscation v7 và profile structural/extensions đã ghi trong manifest. "
        f"Generation command lịch sử `{generation_manifest['command']}`. Kiểm tra release với `{VERIFY_COMMAND}`.", "",
        "Tệp release chỉ đọc theo contract. Thay đổi dữ liệu, schema, thứ tự hoặc resource bindings phải tạo version mới."])
    write_text(stage / "training_readiness_handoff.md", ["# C5-A · Training preparation handoff", "", f"**{NEXT}**", "",
        "Bước kế tiếp cần chuẩn bị và QA input theo cả frozen Original TRAIN và C5-A frozen augmented TRAIN. "
        "Dùng exact `free_text` cho Original TRAIN và exact `perturbed_text` cho augmented TRAIN. "
        "Nhãn Original TRAIN là `label_id`. Nhãn augmentation là `gold_label_id`. Giữ ID nguồn, recipe ID và split để audit.", "",
        "| Thành phần | Số dòng dự kiến |", "|---|---:|", "| Original TRAIN | 24.048 |", "| Augmented TRAIN V2 frozen | 6.012 |",
        "| Combined TRAIN sau phê duyệt riêng | 30.060 |", "",
        "Đối chiếu byte và label mapping trước ghép. Giữ cùng training/evaluation contract cho so sánh C5-A với C5-B. "
        "Held-out DEV/TEST/C3 tiếp tục chỉ làm tập tham chiếu phù hợp scope. Kiểm tra thiếu/trùng key và số lượng sau khi ghép.", "",
        "Lượt freeze này bàn giao riêng 6.012 augmented rows. Việc ghép tập, fine-tuning, TEST evaluation và C5-B augmentation chờ bước riêng."])
    write_text(stage / "freeze_gate.md", ["# C5-A · Freeze Gate", "", f"**{APPROVED}**", "", f"**{QA_PASS}**", "", f"**{FROZEN}**", "",
        f"**{ROWS_PASS}**", "", f"**{NEXT}**", "", "Release freeze theo exact verified bytes và inventory. "
        "Chỉ tập augmented TRAIN 6.012 dòng thuộc phiên bản này. Sửa đổi tương lai cần release ID mới."])


def create_release(inputs, stats, tests):
    pins, upstream, *_ = inputs
    root = RELEASE.parent
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="c5a-freeze-", dir=root) as scratch:
        stage = Path(scratch) / "release"
        stage.mkdir()
        for name in COPY:
            shutil.copyfile(GEN / name, stage / name)
            require(sha(stage / name) == upstream["output_files"][name]["sha256"] and byte_equal(stage / name, GEN / name),
                    f"Staged copy differs: {name}")
        require(verify_dataset(stage, inputs) == stats, "Staged payload did not reproduce the validated generation records")
        docs(stage, stats, upstream, tests, pins.files[APPROVAL])
        entries = {p.name: {"bytes": p.stat().st_size, "sha256": sha(p)} for p in sorted(stage.iterdir())}
        allocation = upstream["allocation"]
        manifest = {"schema": "c5a-frozen-dataset-release-v1", "release_id": RELEASE_ID, "release_status": FROZEN,
                    "qa_status": QA_PASS, "rows_status": ROWS_PASS, "dataset_name": "C5-A Balanced Augmented TRAIN V2",
                    "release_directory": str(RELEASE), "strategy": "C5-A_BALANCED", "allocation_method": "GLOBAL_MARGINAL_QUOTAS",
                    "scope": "augmented TRAIN only", "next_gate": NEXT, "approval": {"status": APPROVED, "date_asia_saigon": "2026-11-21",
                    "owners": ["Giang", "Tín"], "source": "Owner-approved current pasted task, section 0", "request_path": str(APPROVAL),
                    "request_sha256": pins.files[APPROVAL], "record": "owner_freeze_decision.md"},
                    "allocation": {"path": allocation["path"], "manifest_sha256": allocation["manifest_sha256"],
                                   "ordered_recipe_ids_sha256": allocation["ordered_recipe_ids_sha256"], "row_count": allocation["row_count"]},
                    "generation": {"manifest_path": str(GEN_MANIFEST), "manifest_sha256": GEN_SHA, "run_id": upstream["run_id"],
                                   "command": upstream["command"], "git_revision": upstream["git"]["head"], "reproducibility": "PASS",
                                   "qa_report": str(GEN / "c5a_generation_v2_qa_report.md"),
                                   "qa_report_sha256": pins.files[GEN / "c5a_generation_v2_qa_report.md"],
                                   "native_regeneration_byte_identity": upstream["file_qa"]["independent_reverse_byte_equality"]},
                    "source_authority": upstream["source_authority"], "review_workbook": {"path": str(review.WORKBOOK), "sha256": review.WORKBOOK_SHA},
                    "canonical_review_evidence": {"scope": "source canonical only", "new_sources_manually_accepted": 9,
                         "existing_pool_path": str(generation.previous.POOL / "canonical_train_reconciled.csv"),
                         "existing_pool_sha256": pins.files[generation.previous.POOL / "canonical_train_reconciled.csv"],
                         "accepted_sources_path": str(review.OUTPUT / "accepted_canonical_sources.csv"),
                         "accepted_sources_sha256": pins.files[review.OUTPUT / "accepted_canonical_sources.csv"],
                         "record_field": "source_review_provenance"},
                    "training_contract": {"text_column": "perturbed_text", "label_column": "gold_label_id", "labels": official.c1.LABELS,
                         "schema_file": generation.SCHEMA, "split": "TRAIN", "ordering": "native V2 allocation_ordinal"},
                    "label_preservation_assumption": method.ASSUMPTION, "variant_semantic_validation": "UNVERIFIED",
                    "resource_versions": {"teencode": "v8", "abbreviation": "v8", "obfuscation": "sealed v7 with approved C5 structural extensions",
                        "elongation": "EL51 and approved general +3", "keyboard_error": "native KEY_DUP / KEY_IME v1", "missing_diacritics": "native v1",
                        "spacing_manipulation": "structural v2 / C5 MERGE_ANY_SPACE_v1 per selected profile"},
                    "resource_pins": upstream["resource_pins"], "method_pins": upstream["method_pins"], "profile_resources": upstream["profile_resources"],
                    "observed": stats, "output_qa": {"schema": "PASS", "typed_csv_jsonl_parity": "PASS", "source_to_frozen_bytes": "PASS",
                         "original_train_exact_collisions": 0, "original_train_technical_collisions": 0, "canonical_pool_collisions": 0,
                         "rendered_duplicates": 0, "held_out_collisions": 0, "publication_inventory": "PASS", "report": "freeze_qa_report.md"},
                    "release_files": entries, "checksum_inventory": SUMS, "input_sha256": {str(path): digest for path, digest in sorted(pins.files.items())},
                    "runtime": {"python": sys.version.split()[0], **{name: version(name) for name in ("pandas", "openpyxl", "regex")}},
                    "tests": tests, "freeze_command": FREEZE_COMMAND, "verify_command": VERIFY_COMMAND,
                    "code_sha256": {name: sha(ROOT / name) for name in ("scripts/c5a_freeze_official_train_v1.py", "tests/test_c5a_freeze_official_train.py")},
                    "immutability": {"policy": "read-only by contract", "filesystem_permissions_changed": False,
                        "future_change_policy": "new release version required", "combined_train_included": False}}
        generation.write_json(stage / MANIFEST, manifest)
        (stage / SUMS).write_bytes(checksum_inventory({**{name: spec["sha256"] for name, spec in entries.items()}, MANIFEST: sha(stage / MANIFEST)}))
        verify_inventory(stage, manifest)
        pins.check_again()
        require(not RELEASE.exists(), "Frozen release already exists")
        stage.rename(RELEASE)
        try:
            verify_release(RELEASE, inputs, expected=manifest)
            pins.check_again()
        except (OSError, ValueError, KeyError) as error:
            FAILURE.mkdir(exist_ok=False)
            RELEASE.rename(FAILURE / "quarantined_release")
            raise ValueError(f"Published readback failed. Release quarantined. {error}") from error
    return manifest


def stop(status, error):
    FAILURE.mkdir(exist_ok=True)
    with (FAILURE / "failure_evidence.json").open("x", encoding="utf-8", newline="\n") as handle:
        json.dump({"status": status, "reason": str(error), "generation_manifest": str(GEN_MANIFEST),
                   "release_published": RELEASE.exists()}, handle, ensure_ascii=False, indent=2)
    sys.exit(f"{status}: {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-release", action="store_true", help="Recheck the frozen release without writing files")
    verify_only = parser.parse_args().verify_release
    if verify_only:
        inputs = input_check()
        verify_release(RELEASE, inputs)
        inputs[0].check_again()
        print(f"{QA_PASS} {sha(RELEASE / MANIFEST)} {sha(RELEASE / SUMS)}", flush=True)
        return
    require(not RELEASE.exists() and not FAILURE.exists(), "Release or failure evidence already exists")
    try:
        inputs = input_check()
    except (OSError, ValueError, KeyError) as error:
        stop("C5A_DATASET_FREEZE_BLOCKED", error)
    try:
        stats = verify_dataset(GEN, inputs)
        print(f"Pre-freeze readback PASS: {stats['rows']} rows, {stats['unique_sources']} sources", flush=True)
        args = ("-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_c5a_freeze_official_train.py",
                "tests/test_c5a_official_train.py", "tests/test_c5a_allocation_repair.py", "tests/test_c5a_recheck_reviewed_sources.py",
                "tests/test_c5a_source_expansion.py", "tests/test_c5_c3_aligned.py", "tests/test_c5_balanced_capacity.py")
        result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding="utf-8")
        require(result.returncode == 0, f"Freeze test failure: {result.stdout}{result.stderr}")
        last = result.stdout.splitlines()[-1]
        print(last, flush=True)
        match = re.search(r"(\d+) passed", last)
        require(match is not None, "No passing test count")
        create_release(inputs, stats, {"passed": int(match.group(1)), "failed": 0, "command": "python " + " ".join(args)})
    except (OSError, ValueError, KeyError) as error:
        stop("C5A_DATASET_FREEZE_QA_FAILED", error)
    print(f"{FROZEN} {sha(RELEASE / MANIFEST)} {sha(RELEASE / SUMS)}", flush=True)


if __name__ == "__main__":
    main()
