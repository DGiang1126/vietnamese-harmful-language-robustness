"""Prepare or independently verify both Owner-approved C5 Combined TRAIN releases."""
import argparse
from collections import Counter
import io
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_pin_joint_training_contract_v1 as pin, c5b_freeze_official_train_s0_v1 as freeze
from src.data import c5_combined_train as data
from src.data.c5a_source_expansion import c1, method, require

RUN = "20261121_c5_combined_train_v1"
OUTPUT = ROOT / "data/processed/c5_training" / RUN
OWNER = Path("C:/Users/pc/.codex/attachments/d2e54f93-542b-449d-b555-47c36ee94c50/Pasted text.txt")
OWNER_SHA = "1c1886777740e28a7398576b97bab6f70aa8c40cc7769aef6c5b82cc560c54b0"
ACCEPTANCE_SHA = "80baf2d9e8a7806a2ffde73abd5766518420605ac607b93dbf310905bec2b602"
TRAIN_SHA = "f6a2e991d5824d172ffd6084c14fa9c3e8ef2bc4978e72a07b1970588031a6a3"
C1_TRAIN_SHA = "3ca5c4cf4bbbb0f689e566e050a7e5e3d07862eb5cf0d491dcfa242490d4f253"
APPROVED_CSV = {"C5_A": "8b62143a0bfc460f4aea4f88616a3c1f772c86b1e9a79b9089b2d059aacac421",
                "C5_B": "2ab5c62978debf4a852205fd06b3ed1e4eb976dfc6d9324e0a87a322792f67b5"}
COMMAND = "python -B -X utf8 scripts/c5_prepare_combined_train_v1.py"
VERIFY = f"{COMMAND} --verify"
MANIFEST, SCHEMA, QA, SUMS = "combined_train_manifest.json", "combined_train_schema.json", "combined_train_qa_report.md", "SHA256SUMS.txt"
ROOT_MANIFEST, COMPARE, GATE, HANDOFF = "preparation_manifest.json", "c5_paired_comparison.md", "preparation_gate.md", "colab_training_input_handoff.md"
BLOCKED = "C5_COMBINED_TRAIN_PREPARATION_BLOCKED"
GATES = ("C5_COMBINED_TRAIN_PREPARATION_QA_PASS", "C5_A_COMBINED_TRAIN_30060_ROWS_VERIFIED", "C5_B_COMBINED_TRAIN_30060_ROWS_VERIFIED",
         "C5_PAIRED_TRAINING_DATA_FAIRNESS_QA_PASS", "C5_COMBINED_TRAIN_PREPARED_RELEASES_PUBLISHED")
NEXT = "C5_COLAB_L4_FP16_SMOKE_QA_PENDING_SEPARATE_GO"
SPLIT_LABELS = {data.ORIGINAL: {0: 19886, 1: 1606, 2: 2556}, data.AUGMENTED: {0: 4972, 1: 401, 2: 639}}
TESTS = ("test_c5_combined_train.py", "test_c5b_freeze_official_train_s0.py", "test_c5a_freeze_official_train.py",
         "test_c5b_official_train.py", "test_c5a_official_train.py", "test_c5a_allocation_repair.py")
sha = pin.sha


def jsonable(value):
    return json.loads(method.compact(value))


def verify_authority():
    pin.check(OWNER, OWNER_SHA)
    accepted = pin.RELEASE / pin.SNAPSHOT
    pin.check(accepted, pin.APPROVED_SHA)
    pin.check(pin.RELEASE / pin.MANIFEST, ACCEPTANCE_SHA)
    acceptance = pin.verify_snapshot(pin.RELEASE)
    contract = yaml.safe_load(accepted.read_bytes())
    authority = pin.verify_frozen_authorities(contract)
    require(acceptance["frozen_authority_verification"] == authority, "Accepted frozen authorities changed")
    train = contract["datasets"]["original_train"]
    require(train["source_projection_sha256"] == TRAIN_SHA and train["c1_csv_sha256"] == C1_TRAIN_SHA
            and contract["datasets"]["original_dev"]["rows"] == 2672, "Original TRAIN or DEV authority differs from approved contract")
    for strategy, expected in APPROVED_CSV.items():
        require(contract["datasets"]["frozen_augmentation"][strategy]["files"]["csv"]["sha256"] == expected,
                f"Approved augmentation SHA mismatch for {strategy}")
    auth, upstream = freeze.input_check()
    _, comparison = freeze.verify_release(freeze.RELEASE, auth, upstream)
    for path in (OWNER, *pin.RELEASE.iterdir(), Path(__file__), Path(data.__file__), *(ROOT / "tests" / name for name in TESTS)):
        auth.pins.check(path, sha(path))
    return contract, auth, authority, comparison


def c1_original_records(contract, auth):
    spec = contract["datasets"]["original_train"]
    manifest_path = pin.DOWNLOADS / contract["authority"]["transfer_bundle"] / "models/datasets/DATASET_MANIFEST.json"
    train_path = ROOT / spec["source_projection_path"]
    pin.check(train_path, TRAIN_SHA)
    rows, verified = c1.verify_split(train_path, json.loads(manifest_path.read_bytes())["splits"]["train"], frozen=False)
    require(verified["canonical_row_sha256"] == spec["ordered_c1_record_sha256"] and len(rows) == 24048, "C1 ordered TRAIN proof mismatch")
    frame = c1.pd.DataFrame(rows, columns=("source_row_index", "free_text", "label_id"))
    payload = frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
    require(c1.sha(payload) == C1_TRAIN_SHA, "Historical C1 indexed TRAIN CSV does not match")
    executed = c1.pd.read_csv(io.BytesIO(payload), keep_default_na=False)
    require(list(executed.itertuples(index=False, name=None)) == [tuple(row) for row in rows], "C1 model-facing text differs from checked projection")
    raw = c1.split_csv(train_path.read_bytes(), with_index=False, universal_newlines=False)
    require(len(raw) == len(rows), "Original raw TRAIN count mismatch")
    crlf = []
    for before, after in zip(raw, rows, strict=True):
        idx, text, label = after
        require((before[0], before[1].replace("\r\n", "\n"), before[2]) == (idx, text, label), f"Unexpected Original TRAIN raw difference at {idx}")
        if before != after:
            crlf.append(idx)
    original, historical_overlap = [], Counter()
    for idx, text, label in rows:
        source = auth.originals[f"train_{idx:06d}"]
        require((source["source_row_index"], source["original_text"], source["label_id"], source["split"]) == (idx, text, label, "TRAIN"),
                f"Original TRAIN lineage changed at {idx}")
        original.append(data.original_record(source))
        matches = {(corpus, match) for corpus, _, match, _ in auth.guard.check(text, source["source_id"])
                   if corpus not in ("ORIGINAL_TRAIN", "CANONICAL_TRAIN")}
        historical_overlap.update(f"{corpus}:{match}" for corpus, match in matches)
    pairs = {(r["free_text"], r["label_id"]) for r in original}
    empties = [r["source_row_index"] for r in original if r["free_text"] == ""]
    require(len(crlf) == 26 and empties == [10950, 20880] and len(original) - len(pairs) == 1356, "Original TRAIN fidelity counts changed")
    return original, {"crlf_difference_source_indices": crlf, "empty_input_source_indices": empties, "duplicate_text_label_rows": len(original) - len(pairs),
                      "historical_original_heldout_overlap_by_corpus_and_match": dict(sorted(historical_overlap.items())),
                      "model_input_text_label_and_order": "EXACT C1 model-input projection"}


def build_records(contract, auth):
    original, fidelity = c1_original_records(contract, auth)
    rows = {}
    for strategy, release in contract["datasets"]["frozen_augmentation"].items():
        spec = release["files"]["csv"]
        source_csv = ROOT / spec["path"]
        pin.check(source_csv, APPROVED_CSV[strategy])
        frozen = list(freeze.dataset.official.read_csv_dataset(source_csv))
        require(len(frozen) == len({r["recipe_id"] for r in frozen}) == len({r["augmented_row_id"] for r in frozen}) == 6012
                and [r["allocation_ordinal"] for r in frozen] == list(range(1, 6013)), f"Source augmentation identity or ordinal drift for {strategy}")
        aug = (data.augmented_record(r, auth.originals[r["source_id"]], strategy, release["release_id"]) for r in frozen)
        rows[strategy] = [*original, *data.ordered_augmentation(list(aug))]
    return rows, fidelity


def run_tests():
    args = ["-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", *(f"tests/{name}" for name in TESTS)]
    result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    summary = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    passed, warnings = re.search(r"(\d+) passed", summary), re.search(r"(\d+) warnings?", summary)
    require(result.returncode == 0 and passed is not None, f"Preparation tests failed:\n{result.stdout}\n{result.stderr}")
    print(summary, flush=True)
    return {"command": "python " + " ".join(args), "passed": int(passed[1]), "failed": 0, "warnings": int(warnings[1]) if warnings else 0,
            "summary": summary, "negative_cases": ["text mutation", "label mutation", "deleted row", "swapped source slots", "wrong contract pin",
                                                        "missing manifest", "missing checksum inventory", "prohibited augmentation overlap"]}


def read_pair(folder, rows, guard, contract):
    actual, stats = {}, {}
    for strategy in data.STRATEGIES:
        actual[strategy], stats[strategy] = data.verify_payload(folder / strategy, rows[strategy], guard)
        result = stats[strategy]
        require(result["rows"] == 30060 and result["record_counts"] == {data.ORIGINAL: 24048, data.AUGMENTED: 6012}
                and result["labels_by_record_type"] == SPLIT_LABELS and result["combined_labels"] == {0: 24858, 1: 2007, 2: 3195},
                f"Written row counts or label counts mismatch for {strategy}")
    a, b = (actual[strategy] for strategy in data.STRATEGIES)
    pair = data.verify_pair(a, b, 24048, contract["datasets"]["proposed_augmented_source_slot_hash"])
    shared = len({r["recipe_id"] for r in a[24048:]} & {r["recipe_id"] for r in b[24048:]})
    require(pair["shared_augmented_sources"] == 3010 and pair["aligned_augmented_slots"] == 6012 and pair["source_usage_histogram"] == {1: 8, 2: 3002}
            and shared == 4919, "Paired source identity, usage or recipe overlap differs from frozen S0 contract")
    return stats, {**pair, "shared_recipe_ids": shared}


def write_json(path, obj):
    path.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def write_md(path, lines):
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def descriptors(folder, names):
    return {name: {"bytes": (folder / name).stat().st_size, "sha256": sha(folder / name)} for name in sorted(names)}


def checksum_bytes(files):
    return freeze.base.checksum_inventory({name: spec["sha256"] for name, spec in files.items()})


def common_strategy_metadata(strategy, contract, stats):
    datasets = contract["datasets"]
    return {"schema_id": data.SCHEMA_ID, "run_id": RUN, "strategy": strategy, "accepted_contract_sha256": pin.APPROVED_SHA,
            "contract_acceptance_manifest_sha256": ACCEPTANCE_SHA, "original_train": datasets["original_train"], "original_dev": datasets["original_dev"],
            "frozen_augmentation": datasets["frozen_augmentation"][strategy], "prepared_schema": data.SCHEMA, "ordering_tie_policy": "Reject any duplicate ordering key",
            "variant_label_preservation": method.ASSUMPTION, "variant_semantic_validation": "UNVERIFIED", "observed": stats,
            "verification_command": VERIFY, "qa_status": GATES[0], "replay_check": "BYTE_IDENTICAL_CSV_AND_JSONL_IN_FRESH_DIRECTORY"}


def verify_members(folder, strategy, expected=None):
    names = {data.CSV, data.JSONL, SCHEMA, QA}
    require({p.name for p in folder.iterdir()} == names | {MANIFEST, SUMS}, f"{strategy} missing manifest, checksum or release file")
    manifest = json.loads((folder / MANIFEST).read_bytes())
    require(manifest["accepted_contract_sha256"] == pin.APPROVED_SHA, f"{strategy} accepted contract SHA mismatch")
    require(manifest["strategy"] == strategy and manifest["schema_id"] == data.SCHEMA_ID and manifest["prepared_schema"] == data.SCHEMA,
            f"{strategy} prepared manifest schema or strategy mismatch")
    require(json.loads((folder / SCHEMA).read_bytes()) == data.SCHEMA, f"{strategy} physical schema mismatch")
    contents = descriptors(folder, names)
    require(contents == manifest["files"], f"{strategy} prepared file hashes or sizes mismatch")
    require((folder / SUMS).read_bytes() == checksum_bytes({**contents, **descriptors(folder, [MANIFEST])}), f"{strategy} checksum inventory mismatch")
    if expected is not None:
        require(all(manifest[key] == value for key, value in jsonable(expected).items()), f"{strategy} manifest provenance, counts or ordering changed")
    return manifest


def shared_metadata(auth, authority, stats, pair, fidelity, comparison):
    return {"schema": "c5-combined-train-preparation-release-v1", "run_id": RUN, "status": list(GATES), "next_gate": NEXT,
            "approval": {"owner": "Giang", "date": "2026-11-21", "decision": "GO — C5 Combined TRAIN Preparation V1", "request_sha256": OWNER_SHA},
            "strategy_observed": stats, "paired": pair, "original_fidelity": fidelity, "frozen_strategy_comparison": comparison,
            "accepted_yaml_sha256": pin.APPROVED_SHA, "acceptance_manifest_sha256": ACCEPTANCE_SHA, "frozen_authority": authority,
            "git_head": auth.revision, "build_command": COMMAND, "verify_command": VERIFY,
            "input_sha256": {str(path): digest for path, digest in sorted(auth.pins.files.items())}}


def verify_release(folder, contract, auth, authority, comparison, fidelity, rows):
    reports = {COMPARE, GATE, HANDOFF}
    require({p.name for p in folder.iterdir()} == reports | {ROOT_MANIFEST, SUMS, *data.STRATEGIES}, "Combined TRAIN paired release inventory mismatch")
    for strategy in data.STRATEGIES:
        verify_members(folder / strategy, strategy)
    stats, pair = read_pair(folder, rows, auth.guard, contract)
    for strategy in data.STRATEGIES:
        verify_members(folder / strategy, strategy, common_strategy_metadata(strategy, contract, stats[strategy]))
    manifest = json.loads((folder / ROOT_MANIFEST).read_bytes())
    expected = jsonable(shared_metadata(auth, authority, stats, pair, fidelity, comparison))
    require(all(manifest[key] == value for key, value in expected.items()) and manifest["tests"]["passed"] > 0 and manifest["tests"]["failed"] == 0,
            "Paired release manifest disagrees with checked evidence")
    files = descriptors(folder, reports | {f"{s}/{SUMS}" for s in data.STRATEGIES})
    require(manifest["files"] == files and (folder / SUMS).read_bytes() == checksum_bytes({**files, **descriptors(folder, [ROOT_MANIFEST])}),
            "Paired release inventory checksum changed")
    return manifest


def write_evidence(stage, contract, auth, authority, comparison, fidelity, stats, pair, tests):
    for strategy in data.STRATEGIES:
        folder = stage / strategy
        write_json(folder / SCHEMA, data.SCHEMA)
        write_md(folder / QA, [f"# {strategy} · Combined TRAIN V1 QA", "", f"**{GATES[0]}**", "",
            "Typed readback CSV/JSONL khớp từng trường với nguồn. Mỗi tệp có 24.048 Original và 6.012 augmented rows theo thứ tự Owner duyệt.", "",
            "| Kiểm tra | Kết quả |", "|---|---:|", "| Tổng rows | 30.060 |", "| CLEAN / OFFENSIVE / HATE | 24.858 / 2.007 / 3.195 |",
            "| Original duplicate text/label rows giữ nguyên | 1.356 |", "| Original empty inputs giữ nguyên | 2 |",
            "| Original raw CRLF records khớp C1 trained representation | 26 |", "| Số mismatch text, nhãn, source và thứ tự | 0 |",
            "| Augmented overlap bị cấm với TRAIN/canonical và DEV/TEST/C3 | 0 |", "| Augmented no-op / exact duplicate | 0 / 0 |",
            "| CSV/JSONL cùng bytes qua replay độc lập trong thư mục mới | PASS |", "",
            "Original TRAIN giữ trọn C1, gồm các overlap có sẵn trong dữ liệu lịch sử. Combined TRAIN không thêm DEV hoặc TEST records. C5 chỉ thêm các row frozen từ nguồn TRAIN qua collision guard đã pin.", "",
            "Gold label variant là `ASSUMED_LABEL_PRESERVATION` và semantic validation là `UNVERIFIED`.", "", f"Verifier `{VERIFY}`."])
        files = descriptors(folder, [data.CSV, data.JSONL, SCHEMA, QA])
        manifest = {**common_strategy_metadata(strategy, contract, stats[strategy]), "git_head": auth.revision, "python_version": sys.version.split()[0],
                    "pandas_version": c1.pd.__version__, "files": files, "tests": tests,
                    "source_integrity": "PASS", "scope": "Prepared data only"}
        write_json(folder / MANIFEST, manifest)
        (folder / SUMS).write_bytes(checksum_bytes({**files, **descriptors(folder, [MANIFEST])}))
    write_md(stage / COMPARE, ["# C5 V1 · Paired Combined TRAIN comparison", "",
        f"**{GATES[3]}**", "", "Hai file có cùng 24.048 Original records, gồm tất cả audit columns. Original dùng `strategy=SHARED` trong cả hai file để bảo toàn prefix giống nhau. Manifest xác định membership của mỗi dataset, còn augmented rows mang mã chiến lược.", "",
        f"Cùng {pair['shared_augmented_sources']:,} source ID và số lượt dùng. Tất cả {pair['aligned_augmented_slots']:,} augmented slot khớp source tại cùng thứ tự. Slot hash `{pair['source_slot_sha256']}`.", "",
        "Mỗi nhánh có 30.060 rows và nhãn CLEAN/OFFENSIVE/HATE là 24.858/2.007/3.195. 4.919 recipe IDs chung theo thiết kế, với text biến đổi riêng theo chiến lược.", "",
        "| Phenomenon | C5-A | C5-B |", "|---|---:|---:|",
        *(f"| {ph} | {v['c5a']} | {v['c5b']} |" for ph, v in comparison["phenomenon_comparison"].items()), "",
        f"Phân bố k theo source khác ở {comparison['source_k_counts_changed']} source và {comparison['joint_cells_changed']}/63 ô phenomenon × label × k. Các khác biệt này thuộc thiết kế so sánh. Semantic validation cấp variant vẫn là `UNVERIFIED`."])
    write_md(stage / GATE, ["# C5 · Combined TRAIN preparation gate", "", *(f"**`{gate}`**" for gate in GATES), "", f"**`{NEXT}`**", "",
        f"Owner GO của Giang ngày 21/11/2026. Evidence request SHA-256 `{OWNER_SHA}`. Training contract SHA-256 `{pin.APPROVED_SHA}`.", "",
        f"Regressions chạy bằng `{tests['command']}`.", "", "```text", tests["summary"], "```", "",
        f"{len(auth.pins.files)} input pins và các frozen authority inventories khớp khi kiểm tra lại trước publication. Hai strategy publish atomically sau paired QA.", "",
        f"Xác minh cả hai strategy bằng `{VERIFY}`. Stage kế tiếp là Colab L4 FP16 smoke QA sau GO riêng."])
    dev = contract["datasets"]["original_dev"]
    dataset_lines = []
    for strategy in data.STRATEGIES:
        for name in (data.CSV, data.JSONL):
            dataset_lines.append(f"| {strategy} | `{(OUTPUT / strategy / name).as_posix()}` | `{sha(stage / strategy / name)}` |")
    write_md(stage / HANDOFF, ["# C5 · Colab training input handoff", "",
        "| Strategy | Local path | SHA-256 |", "|---|---|---|", *dataset_lines, "",
        "Mỗi strategy có 30.060 rows với CLEAN/OFFENSIVE/HATE là 24.858/2.007/3.195. Dùng `free_text` string và `label_id` integer. Đọc UTF-8 với parser CSV giữ exact newline trong field, quoted empty strings và literal text, hoặc đọc typed JSONL. `free_text` có hai chuỗi rỗng hợp lệ trong Original TRAIN. Schema đầy đủ nằm trong từng strategy.", "",
        f"Original DEV checkpoint selection dùng 2.672 dòng theo `{dev['source_projection_path']}` SHA-256 `{dev['source_projection_sha256']}`. C1 indexed DEV projection SHA-256 `{dev['c1_csv_sha256']}`. Giữ DEV riêng khỏi TRAIN.", "",
        f"Training contract dùng `{(pin.RELEASE / pin.SNAPSHOT).as_posix()}` SHA-256 `{pin.APPROVED_SHA}`. Giữ `C5_A` cho Balanced và `C5_B` cho Targeted S0. Dùng `{VERIFY}` trước transfer.", "",
        f"Bố cục Drive sau bước upload được duyệt là `MyDrive/KLTN_C5/datasets/{RUN}/C5_A/` và `MyDrive/KLTN_C5/datasets/{RUN}/C5_B/`. Sao chép nguyên byte, verify SHA inventory sau upload và sau download. Xác minh riêng checksum contract, Original DEV và input đúng strategy trước khi notebook đọc.", "",
        "Variant labels giữ `ASSUMED_LABEL_PRESERVATION` và semantic validation `UNVERIFIED`."])


def publish(contract, auth, authority, comparison, rows, fidelity, tests):
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT.parent, prefix=".c5-combined-v1-") as temp:
        stage, replay = Path(temp) / "release", Path(temp) / "fresh_replay"
        stage.mkdir()
        replay.mkdir()
        replay_rows, replay_fidelity = build_records(contract, auth)
        require(replay_fidelity == fidelity, "Original fidelity audit drift on replay")
        for strategy in data.STRATEGIES:
            (stage / strategy).mkdir()
            (replay / strategy).mkdir()
            data.write_payload(stage / strategy, rows[strategy])
            data.write_payload(replay / strategy, replay_rows[strategy])
            for name in (data.CSV, data.JSONL):
                require(freeze.byte_equal(stage / strategy / name, replay / strategy / name), f"Fresh replay bytes differ for {strategy}/{name}")
        stats, pair = read_pair(stage, rows, auth.guard, contract)
        print(f"Physical readback PASS: {stats['C5_A']['rows']} and {stats['C5_B']['rows']}; paired slots {pair['aligned_augmented_slots']}", flush=True)
        write_evidence(stage, contract, auth, authority, comparison, fidelity, stats, pair, tests)
        files = descriptors(stage, {COMPARE, GATE, HANDOFF, *(f"{s}/{SUMS}" for s in data.STRATEGIES)})
        manifest = {**shared_metadata(auth, authority, stats, pair, fidelity, comparison), "tests": tests, "files": files}
        write_json(stage / ROOT_MANIFEST, manifest)
        (stage / SUMS).write_bytes(checksum_bytes({**files, **descriptors(stage, [ROOT_MANIFEST])}))
        auth.pins.check_again()
        require(pin.verify_frozen_authorities(contract) == authority, "Frozen authority changed after preparation")
        verify_release(stage, contract, auth, authority, comparison, fidelity, rows)
        require(not OUTPUT.exists(), "Prepared release already exists")
        stage.rename(OUTPUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Independently re-read both prepared releases without writing")
    verify_only = parser.parse_args().verify
    try:
        require(verify_only or not OUTPUT.exists(), "Prepared release already exists. Use --verify.")
        contract, auth, authority, comparison = verify_authority()
        rows, fidelity = build_records(contract, auth)
        print("Accepted contract, frozen augmentation and C1 input authorities PASS", flush=True)
        if verify_only:
            verify_release(OUTPUT, contract, auth, authority, comparison, fidelity, rows)
            auth.pins.check_again()
        else:
            publish(contract, auth, authority, comparison, rows, fidelity, run_tests())
    except (OSError, ValueError, KeyError, yaml.YAMLError) as exc:
        raise SystemExit(f"{BLOCKED}: {exc}") from exc
    print("\n".join((*GATES, NEXT)), flush=True)
    for strategy in data.STRATEGIES:
        for name in (data.CSV, data.JSONL, MANIFEST):
            path = OUTPUT / strategy / name
            print(f"{strategy}/{name} {sha(path)}", flush=True)
    print(f"{ROOT_MANIFEST} {sha(OUTPUT / ROOT_MANIFEST)}", flush=True)


if __name__ == "__main__":
    main()
