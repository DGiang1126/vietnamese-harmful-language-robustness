"""Replay the approved C5-B DEV V1 witnesses and publish only after full QA."""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import mkdtemp
from time import sleep
import traceback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data import c5b_official_dev as official


PASS_GATES = (
    "PART1_OFFICIAL_DATASET", "PART2_OFFICIAL_DATASET", "EXACT_REPLAY_AND_HASHES",
    "RECORD_IDENTITY", "MATCHED_COHORT_QA", "SENSITIVITY_MEMBERSHIP",
    "FULL_DATASET_READBACK", "OFFICIAL_DEV_GENERATION",
)


def write_text(path, text):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text.rstrip() + "\n")


def git_state():
    def run(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()
    return dict(branch=run("branch", "--show-current"), head=run("rev-parse", "HEAD"),
                tracked_status=run("status", "--porcelain=v1", "--untracked-files=no"))


def write_package_docs(staged):
    common = """## Trường chung

JSONL UTF-8 không BOM, LF, một object mỗi dòng. Các trường text là chuỗi Unicode. Giải mã JSON rồi lấy exact UTF-8 của input_text và so SHA-256 chữ thường với input_sha256. Mọi whitespace gốc, bao gồm newline được escape trong JSON, được giữ nguyên khi parse. Giá trị đã decode của input_text là đầu vào logic trước tokenizer.

| Trường | Ý nghĩa |
|---|---|
| dataset_version, split | c5b-official-dev-v1, DEV. |
| record_id, source_id | ID record đã freeze và ViHSD DEV source ID. ID record unique toàn hai phần. |
| gold_label_id, gold_label | 0 CLEAN, 1 OFFENSIVE, 2 HATE. |
| input_text, input_sha256, canonical_sha256 | Exact logical text và hai digest UTF-8. |
| phenomenon_id, operator, subtype | Frozen registry. subtype rỗng nếu registry không chỉ định ở cấp track/condition. Chi tiết trên từng binding giữ ở edits. |
| branch, k | CLEAN ở k=0 hoặc PERTURBED với k>0. |
| weight_numerator, weight_denominator | Trọng số hữu tỉ kiểu integer. |
| label_preservation, semantic_validation | ASSUMED_LABEL_PRESERVATION, UNVERIFIED. Technical-only admission. |
| source_row_index | Zero-based data record trong canonical DEV CSV pinned. Join với source_lineage.jsonl. |
| source_profile_line, witness_line | 1-based dòng trong source_profiles.jsonl và witness stream tương ứng của Step 3. witness_line null cho Part 1 clean. |
| edits | Exact frozen array theo thứ tự áp dụng k. start/end là offsets Unicode code point trong canonical gốc, dạng half-open. Mỗi edit giữ position_id, original, origin F/G, replacement và toàn bộ bindings. |
"""
    write_text(staged / "part1_schema.md", """# Official DEV Part 1 · Primary inference inputs

part1_inference_inputs.jsonl gồm 13.254 CLEAN và 26.834 PERTURBED records, 8 tracks. Khóa matched cohort là (source_id, track_id). Giữ thứ tự canonical DEV đã pin, rồi registry track. Mỗi cặp xuất CLEAN trước và PERTURBED theo đúng witness order.

| Trường bổ sung | Ý nghĩa |
|---|---|
| track_id | profile Part 1 từ frozen protocol. |
| position_id | Physical position đã chọn, dùng chung cho cặp. |
| selected_distinct_variants | m từ frozen evidence. Clean 1/1, mỗi variant 1/m. |
| variant_id, recipe_id | Null cho CLEAN. Với PERTURBED cả hai bằng frozen recipe_id. |

CLEAN record_id lấy prefix c5b_p1_clean_ cộng SHA-256 của compact JSON array ["c5b-dev-p1-clean-v1", source_id, track_id, canonical_sha256], UTF-8, ensure_ascii=False, separators=(",", ":"), allow_nan=False. PERTURBED record_id dùng nguyên recipe_id. Clean edits rỗng. PERTURBED giữ đúng một edit ở selected position.

Các record logic khác nguồn hoặc track được giữ riêng dù input_text giống nhau. Spacing SPLIT và MERGE là hai cohort riêng. File part1_merge_eligibility.jsonl giữ trạng thái toàn DEV và ledger cho các nguồn MERGE bị loại.

""" + common)
    write_text(staged / "part2_schema.md", """# Official DEV Part 2 · Required supplementary severity inputs

part2_inference_inputs.jsonl gồm 65.732 records và 16.433 complete quartets qua 10 conditions. Khóa quartet là (source_id, condition_id). Giữ thứ tự canonical DEV, registry condition, rồi k=0,1,2,3. Một gold label gốc và weight 1/1/source/level áp dụng trong cả quartet.

| Trường bổ sung | Ý nghĩa |
|---|---|
| condition_id | profile Part 2 từ frozen protocol. OBF SEP, LEET và MASK giữ riêng. |
| recipe_id | Frozen recipe_id ở mỗi k, đồng thời là record_id, kể cả k0. |
| E, actual_severity | Eligible position count và giá trị k/E gốc từ witness. |
| position_footprints | Footprints gốc từ source_profiles cùng thứ tự với edits, null nếu position dùng start/end làm footprint. |

k0 có exact canonical text và edits rỗng. k1/k2/k3 giữ cumulative prefixes của k3 và exact replacement của từng position. Không dùng Part 2 records cho ranking Top 3.

""" + common)
    write_text(staged / "TRANSFER.md", """# Chuyển official C5-B DEV V1 sang Google Colab

Chuyển nguyên byte của thư mục này. Từ thư mục nhận, dùng sha256sum -c SHA256SUMS.txt. Đối chiếu SHA-256 của chính SHA256SUMS.txt với official_generation_manifest.json trong run evidence package trước khi dùng danh sách này. Tên trong checksum là đường dẫn tương đối, độc lập với Windows hay Colab.

Inference inputs là hai tệp part1_inference_inputs.jsonl và part2_inference_inputs.jsonl. Mở UTF-8, parse một object mỗi dòng, giữ input_text và mọi metadata. Xác minh SHA-256 của input_text.encode("utf-8") bằng input_sha256. Giữ nguyên record_id và thứ tự, kể cả khi nhiều record cùng có một text. Model-specific tokenization thực hiện sau khi xác minh exact logical input text và có GO riêng.

- source_lineage.jsonl là danh mục 2.222 canonical DEV sources với text, SHA-256, gold label và index gốc.
- record_hash_inventory.jsonl là index 105.820 records theo tệp, dòng 1-based và lineage. source_profile_line/witness_line trỏ vào Step 3 pinned evidence. Dữ liệu replay nằm trong source_lineage và edits của các input records.
- part1_merge_eligibility.jsonl liệt kê 2.222 MERGE dispositions và trạng thái SPLIT riêng. exclusion là object nguyên trường từ frozen ledger hoặc null. Các source ngoài matched MERGE cohort chỉ nằm trong evidence này.
- part1_sensitivity_membership.json giữ nguyên ordered membership trong protocol freeze. Đây là metadata phụ để tham chiếu đầy đủ alternatives từ Part 1 chính.

Google Colab GPU là đích inference do Owner xác nhận. Ba bundle C1 V2 phải khớp authority-binding hashes sau transfer. Contract tương lai dùng slow tokenizer, max_length=128, FP32 và direct-text preprocessing. Việc kiểm runtime, dependencies, model transfer và bounded smoke/parity ở Colab cần verification và GO riêng.
""")


def inventory_and_checksums(staged, stats):
    inventory = {path.name: official.file_pin(path) for path in sorted(staged.iterdir())}
    for name, count in stats["rows"].items():
        inventory[name]["records"] = count
    write_text(staged / "SHA256SUMS.txt", "\n".join(f"{m['sha256']}  {name}" for name, m in inventory.items()))
    inventory["SHA256SUMS.txt"] = official.file_pin(staged / "SHA256SUMS.txt")
    return inventory


def verify_inventory(folder, inventory):
    official.require(set(inventory) == {p.name for p in folder.iterdir()}, f"Output inventory differs: {folder}")
    for name, entry in inventory.items():
        official.require(official.file_pin(folder / name) == {k: entry[k] for k in ("sha256", "bytes")},
                         f"Changed package bytes: {folder / name}")


def publish(staged, output):
    official.require(staged.resolve().parent == output.parent.resolve(), "Unsafe publication target")
    for attempt in range(4):
        official.require(not output.exists(), f"Destination already exists: {output}")
        try:
            staged.rename(output)
            return
        except PermissionError:
            if attempt == 3:
                raise
            sleep(2)


def qa_text(stats):
    lines = ["# C5-B Official DEV V1 · Generation QA", "",
        "**PASS** · CPU exact witness replay và full UTF-8 binary readback.", "",
        "| Part 1 track | Matched clean | Perturbed |",
        "|---|---:|---:|"]
    for track, values in stats["part1_by_track"].items():
        all_labels = values["ALL"]
        lines.append(f"| {track} | {all_labels['clean']} | {all_labels['perturbed']} |")
    lines.extend(("", "| Part 2 condition | k0 | k1 | k2 | k3 |", "|---|---:|---:|---:|---:|"))
    for condition, values in stats["part2_by_condition"].items():
        r = values["ALL"]
        lines.append(f"| {condition} | {r['k0']} | {r['k1']} | {r['k2']} | {r['k3']} |")
    merge = stats["merge_census"]["ALL"]
    sens = stats["sensitivity"]
    lines.extend(("", f"- {stats['canonical_sources']} canonical DEV sources và {stats['logical_record_ids']} record IDs "
        "unique toàn hai phần. Hash của tập ID khớp protocol freeze. Mỗi input_text đọc lại khớp exact UTF-8 SHA-256.",
        f"- MERGE có {merge['matched_merge_cohort']} matched, {merge['unavailable_cases']} unavailable và "
        f"{merge['without_position']} no-position/no-error. Trong unavailable có "
        f"{merge['unavailable_with_valid_split']} nguồn có SPLIT witness. Tất cả exclusions giữ đúng lineage.",
        f"- Sensitivity có {sens['strata']} strata và {sens['source_track_pairs']} source × track pairs với "
        f"{sens['perturbed_witness_references']} variant references. Membership, thứ tự và SHA-256 khớp protocol freeze.",
        "- Lượt đọc lại chạy một pass replay độc lập trên toàn bộ evidence. So sánh từng dòng byte-for-byte, kiểm "
        "weights hữu tỉ, đầy đủ paired branches và complete k0–k3. SHA-256 của package đã được kiểm lại sau publication.",
        "- Technical-only admission. ASSUMED_LABEL_PRESERVATION và UNVERIFIED được giữ ở cấp record.",
        "- Đích inference là Google Colab GPU. Bước này chỉ tạo dữ liệu model-independent và QA trên CPU."))
    return "\n".join(lines)


def run(args):
    output, evidence = args.output.resolve(), args.evidence.resolve()
    official.require(output != evidence and not output.is_relative_to(evidence) and not evidence.is_relative_to(output)
                     and not output.exists() and not evidence.exists(), "Use two new, disjoint output paths")
    authorization = args.authorization.resolve(strict=True)
    evidence.mkdir(parents=True)
    staged = None
    status = {key: "BLOCKED" for key in PASS_GATES}
    status.update(READY_FOR_REAL_SMOKE="REQUIRES_SEPARATE_GO", READY_FOR_FULL_INFERENCE="REQUIRES_SEPARATE_GO")
    try:
        before = git_state()
        official.require(before["branch"] == "Giang", "Expected branch Giang")
        inputs = official.load_inputs(ROOT)
        auth_pin = official.file_pin(authorization)
        protected = {Path(r["path"]): {k: r[k] for k in ("sha256", "bytes")} for r in inputs.pins.values()}
        protected[authorization] = auth_pin
        code = {path: official.file_pin(path) for path in (Path(__file__).resolve(), Path(official.__file__).resolve())}
        print("Pinned Step 3 V3, protocol, DEV and C1 binding verified", flush=True)
        output.parent.mkdir(parents=True, exist_ok=True)
        staged = Path(mkdtemp(prefix=".c5b-dev-v1-", dir=output.parent))
        official.materialize(inputs, staged)
        print("Official DEV records staged; starting exhaustive binary readback", flush=True)
        stats = official.verify_readback(inputs, staged)
        official.require(git_state() == before and all(official.file_pin(path) == pin
                         for path, pin in {**protected, **code}.items()), "Input, code or Git state changed during run")
        write_package_docs(staged)
        inventory = inventory_and_checksums(staged, stats)
        verify_inventory(staged, inventory)
        publish(staged, output)
        verify_inventory(output, inventory)
    except Exception as exc:
        write_text(evidence / "official_generation_gate.md", f"# C5-B generation blocked\n\n{exc}\n\n"
                   + "\n".join(f"- {k} {v}" for k, v in status.items()))
        write_text(evidence / "official_generation_qa.md", traceback.format_exc()
                   + f"\nStaging path {staged}\n")
        raise

    status.update({key: "PASS" for key in PASS_GATES})
    qa = evidence / "official_generation_qa.md"
    gate = evidence / "official_generation_gate.md"
    write_text(qa, qa_text(stats))
    write_text(gate, "# C5-B Official DEV V1 · Final Gate\n\n| Gate | Kết quả |\n|---|---|\n"
               + "\n".join(f"| {k} | **{v}** |" for k, v in status.items())
               + "\n\nGO đã thực hiện cho generation và data QA trên CPU. Google Colab GPU đã được chỉ định làm đích "
               "inference. Runtime, dependencies, model transfer, bounded smoke/parity và execution vẫn cần GO riêng.")
    run_report = dict(schema="c5b-official-dev-generation-manifest-v1", dataset_version=official.VERSION,
        created_utc=datetime.now(timezone.utc).isoformat(), date_asia_saigon="2026-11-20", git=before,
        command=sys.argv, generation_code={str(p): pin for p, pin in code.items()},
        frozen_replay_code=json.loads(inputs.paths["manifest.json"].read_bytes())["method_pins"],
        authorization=dict(owner_instruction=str(authorization), **auth_pin, scope="OFFICIAL_DEV_GENERATION_AND_QA_ONLY"),
        input_pins=inputs.pins, output_directory=str(output), dataset_outputs=inventory,
        report_outputs={p.name: official.file_pin(p) for p in (qa, gate)}, status=status,
        expected_counts=inputs.protocol["verified_counts"], actual=stats,
        label_preservation="ASSUMED_LABEL_PRESERVATION", semantic_validation="UNVERIFIED",
        generation_contract=dict(split="DEV", format="UTF-8 JSONL with LF, exact whole-file SHA-256 and decoded-text SHA-256",
                                 profiles=list(official.method.PROFILES), python=platform.python_version(), regex=version("regex"),
                                 recompute_eligibility=False, select_positions=False, regenerate_sensitivity=False),
        future_inference=dict(environment="Google Colab GPU (Owner confirmed)", baseline_id="C1_V2_20261115_234902_a582dece",
            owner_confirmed_primary_directories=inputs.c1["owner_confirmed_primary_directories"],
            model_loading_policy="exact verified C1 V2 bundle paths and component identities; no historical fallback",
            use_fast=False, max_length=128, fp32=True, preprocessing="EXACT_TEXT_NO_EXTERNAL_PREPROCESSING",
            requires_separate_verification=["runtime", "dependencies", "model transfer", "bounded smoke/parity"],
            actual_runtime_verified=False),
        execution_scope=dict(local_cpu_generation=True, model_loads=0, tokenizer_loads=0, inference_calls=0,
                             real_metrics=False, top3_selection=False, colab_configured=False))
    manifest = evidence / "official_generation_manifest.json"
    write_text(manifest, json.dumps(run_report, ensure_ascii=False, indent=2, sort_keys=True))
    official.require(json.loads(manifest.read_bytes()) == run_report, "Run manifest readback drift")
    print(json.dumps(dict(status="PASS", rows=stats["rows"], manifest=official.file_pin(manifest),
                          output=str(output), evidence=str(evidence)), ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--authorization", required=True, type=Path)
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
