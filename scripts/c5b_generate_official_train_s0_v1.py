"""Replay the Owner-approved C5-B S0 allocation and publish after typed file QA."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from importlib.metadata import version
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import c5b_plan_targeted_capacity as b2, c5b_targeted_capacity_evidence as evidence
from src.data import c5b_official_train as dataset
from src.data.c5a_source_expansion import method, require

freeze, generation, repair = b2.freeze, b2.generation, b2.repair
RUN = "20261121_c5b_official_train_s0_v1"
OUTPUT = ROOT / "data/processed/c5b_targeted" / RUN
FAILURE = ROOT / "results/c5" / (RUN + "_blocked")
OWNER = Path("C:/Users/pc/.codex/attachments/86beaf7f-7f0e-43f0-8c03-8ed2cb996180/Pasted text.txt")
OWNER_SHA = "23566ee506db303d318d2e45fd2ac3e642277a2ee4927e94eee6e2c2a86afcfa"
B2_MANIFEST = b2.REPORTS / "c5b_capacity_manifest.json"
B2_SHA = "aeb449949bbe1ef6281e78bb5fbeff91947f876f91c4e18783b3418a69989e8e"
ALLOCATION = b2.DATA / "c5b_targeted_allocation_candidate.csv"
ALLOCATION_MANIFEST = b2.DATA / "c5b_targeted_allocation_manifest.json"
ALLOCATION_SHA = "6684ad46c45758fe96532385e20ecca13418ac2143fa5d9d28b321670146d650"
MANIFEST = "c5b_generation_s0_v1_manifest.json"
SCHEMA = "c5b_augmented_train_s0_v1_schema.json"
QA = "c5b_generation_s0_v1_qa_report.md"
REPRO = "c5b_generation_s0_v1_reproducibility.md"
GATE = "c5b_generation_s0_v1_gate.md"
QUOTAS = "c5b_quota_counts_s0_v1.csv"
USAGE = "c5b_source_usage_audit_s0_v1.csv"
COMPARISON = "c5b_c5a_comparison_audit.md"
OVERLAP = "c5b_c5a_recipe_overlap_s0_v1.csv"
PASS = "C5B_OFFICIAL_TRAIN_GENERATION_S0_QA_PASS"
VERIFIED = "C5B_TARGETED_AUGMENTED_TRAIN_6012_ROWS_VERIFIED"
PENDING = "C5B_DATASET_FREEZE_APPROVAL_PENDING"
BLOCKED = "C5B_OFFICIAL_GENERATION_BLOCKED"
FAILED = "C5B_OFFICIAL_TRAIN_GENERATION_S0_QA_FAILED"
COMMAND = "python -B -X utf8 scripts/c5b_generate_official_train_s0_v1.py"
TESTS = (*b2.QA_TESTS, "test_c5a_recheck_reviewed_sources.py", "test_c5a_source_expansion.py", "test_c5b_official_train.py")


@dataclass
class Authority:
    pins: object
    allocation: dict
    specs: list
    sources: dict
    originals: dict
    lineage: dict
    resources: dict
    approved: dict
    guard: object
    c5a_rows: list
    c5a_usage: Counter
    upstream: dict
    revision: str


def pinned_b2(pins):
    manifest = pins.read(B2_MANIFEST, B2_SHA)
    require(manifest["schema"] == "c5b-targeted-capacity-b2-v1" and manifest["status"] == b2.PASS
            and manifest["capacity"] == b2.FULL and manifest["selected_scenario"] == "S0"
            and manifest["selected_ordered_recipe_ids_sha256"] == ALLOCATION_SHA
            and manifest["scenarios"]["S0"]["selected"] == 6012
            and manifest["scenarios"]["S0"]["changed_source_counts"] == 0
            and manifest["ranking"]["owner_scientific_acceptance"] == "CONFIRMED"
            and manifest["reference_frozen_manifest_sha256"] == b2.RELEASE_SHA
            and manifest["reference_frozen_csv_sha256"] == freeze.CSV_SHA,
            "Gate B2 is not the approved S0 authority")
    for rel, item in manifest["outputs"].items():
        path = pins.check(ROOT / rel, item["sha256"])
        require(path.stat().st_size == item["bytes"], f"Gate B2 output length changed: {rel}")
    for name, sha in manifest["code_sha256"].items():
        pins.check(ROOT / name, sha)
    for name, sha in manifest["input_sha256"].items():
        path = Path(name)
        if path == ROOT / "tmp/c5b_b2_part1_primary_and_sensitivity.json":
            # The unchanged, inventoried copy is the durable ranking authority.
            require(pins.files[b2.DATA / "c5b_dev_part1_primary_and_sensitivity.json"] == sha == b2.RANKING_SHA,
                    "Gate B2 ranking copy is not byte-identical to its input")
        else:
            pins.check(path, sha)
    require(ALLOCATION in pins.files and ALLOCATION_MANIFEST in pins.files, "Missing S0 allocation in Gate B2 inventory")
    return manifest


def allocation_rows(path, allocation):
    fields = ("allocation_ordinal", "original_train_row_index", "gold_label_id", "k", "same_recipe_as_c5a")
    rows = [{**r, **{k: int(r[k]) for k in fields}} for r in repair.previous.csv_rows(path)]
    ids = [r["recipe_id"] for r in rows]
    require(ids == allocation["ordered_recipe_ids"] and len(ids) == len(set(ids)) == allocation["count"] == 6012
            and [r["allocation_ordinal"] for r in rows] == list(range(1, 6013))
            and method.digest(method.compact(ids)) == allocation["ordered_recipe_ids_sha256"] == ALLOCATION_SHA
            and method.digest(method.compact(rows)) == allocation["ordered_witness_rows_sha256"],
            "S0 recipe order, identity, cardinality or witness digest changed")
    return rows


def checked_specs(rows, sources, originals, approved, c5a_rows, forbidden_recipes, forbidden_sources):
    base_ids = {r["recipe_id"] for r in c5a_rows}
    require(not forbidden_sources.intersection(r["source_id"] for r in rows)
            and not forbidden_recipes.intersection(r["recipe_id"] for r in rows), "HOLD, pending, stale or excluded recipe in S0")
    specs = []
    for r in rows:
        sid, rid = r["source_id"], r["recipe_id"]
        source, original = sources[sid], originals[sid]
        profile = method.PROFILES[r["profile"]]
        require((r["split"], r["original_train_row_index"], r["original_source_hash"], r["gold_label_id"], r["canonical_sha256"]) ==
                (original["split"], original["source_row_index"], original["source_hash"], original["label_id"], source.canonical_sha256)
                and original["split"] == "TRAIN" and r["gold_label_id"] == source.label_id
                and r["gold_label"] == b2.LABELS[source.label_id] and r["same_recipe_as_c5a"] == int(rid in base_ids)
                and r["label_preservation"] == method.ASSUMPTION and r["variant_semantic_status"] == "UNVERIFIED"
                and (r["phenomenon"], r["operator"], r["route"]) == (profile.phenomenon, profile.operator, profile.route),
                f"Frozen source identity, recipe class or label drift: {rid}")
        specs.append({**r, "label_id": str(source.label_id), "source_sha256": original["source_hash"],
                      "source_pool": "STEP4_REVIEWED_EXPANSION" if sid in approved else "STEP3_BASELINE",
                      "retention": "SHARED_C5A_RECIPE" if rid in base_ids else "C5B_ONLY_RECIPE"})
    return specs


def authority():
    require(freeze.sha(OWNER) == OWNER_SHA and freeze.sha(B2_MANIFEST) == B2_SHA, "Owner GO or capacity manifest SHA-256 mismatch")
    ranking = b2.DATA / "c5b_dev_part1_primary_and_sensitivity.json"
    release_inputs = freeze.input_check()
    pins, upstream, c5a_specs, sources, originals, lineage, _, guard = release_inputs
    release = pins.read(freeze.RELEASE / freeze.MANIFEST, b2.RELEASE_SHA)
    freeze.verify_release(freeze.RELEASE, release_inputs, expected=release)
    for name, item in release["release_files"].items():
        pins.check(freeze.RELEASE / name, item["sha256"])
    pins.check(freeze.RELEASE / freeze.SUMS, "001f27b55873f2531f135c0821bd8aa04f966dee9ded3bdc62b11da4adcd3dbe")
    pins.check(OWNER, OWNER_SHA)
    b2.verify_ranking(json.loads(pins.check(ranking, b2.RANKING_SHA).read_bytes()))
    report = pinned_b2(pins)
    allocation = json.loads(ALLOCATION_MANIFEST.read_bytes())
    require(allocation["schema"] == "c5b-targeted-capacity-allocation-v1" and allocation["status"] == "DRY_RUN_ONLY"
            and allocation["scenario"] == "S0" and allocation["policy"] == b2.POLICY and allocation["source_cap"] == 2
            and allocation["csv_sha256"] == pins.files[ALLOCATION] and allocation["marginals"] == json.loads(method.compact(b2.MARGINALS))
            and allocation["c5a_reference_allocation_sha256"] == generation.ALLOCATION_SHA
            and allocation["label_preservation"] == method.ASSUMPTION and allocation["variant_semantic_status"] == "UNVERIFIED",
            "S0 allocation manifest contract drift")
    rows = allocation_rows(ALLOCATION, allocation)
    c5a_rows = list(dataset.official.read_csv_dataset(pins.check(freeze.RELEASE / dataset.official.CSV, freeze.CSV_SHA)))
    c5a_usage = Counter(r["source_id"] for r in c5a_rows)
    usage = Counter(r["source_id"] for r in rows)
    require(Counter(usage.values()) == dataset.USAGE and usage == allocation["selected_source_usage"] == c5a_usage
            and sum(r["same_recipe_as_c5a"] for r in rows) == 4919 and len(originals) == 24048 and len(sources) == 3011,
            "S0 source matching or frozen cohort drift")
    for column, marginal in zip(("phenomenon", "gold_label_id", "k"), b2.MARGINALS, strict=True):
        require(Counter(r[column] for r in rows) == marginal, f"S0 allocation marginal drift: {column}")
    prior = json.loads(generation.V2_PATH.read_bytes())
    review = json.loads(repair.V1.read_bytes())
    forbidden_recipes = set(prior["v1_blocker_recipe_ids"])
    forbidden_recipes.update(r["recipe_id"] for r in repair.previous.csv_rows(repair.OUT / "excluded_collision_recipes.csv"))
    forbidden_recipes.update(rid for r in repair.previous.csv_rows(repair.review.OUTPUT / "canonical_change_ledger.csv")
                             for rid in json.loads(r["invalidated_step4_recipe_ids"]))
    holds, backups = set(review["preserved_pool_hold_ids"]), {r["source_id"] for r in review["backups"]}
    require(len(holds) == 6 and len(backups) == 24, "Historical exclusion authority changed")
    approved = {r["source_id"]: sources[r["source_id"]] for r in c5a_specs if r["source_pool"] == "STEP4_REVIEWED_EXPANSION"}
    require(len(approved) == 9, "Reviewed expansion source authority drift")
    specs = checked_specs(rows, sources, originals, approved, c5a_rows, forbidden_recipes, holds | backups)
    resources = generation.profile_resources(upstream, pins, specs)
    require(resources == allocation["profile_resources"] and len(resources) == 18, "S0 profile resource binding drift")
    resources = {profile: {**item, "c5b_s0_allocation_manifest": pins.files[ALLOCATION_MANIFEST]}
                 for profile, item in resources.items()}
    revision = repair.previous.git("rev-parse", "HEAD")
    require(revision == report["git_head"] == upstream["git"]["head"], "Git revision changed from frozen authority")
    return Authority(pins, allocation, specs, sources, originals, lineage, resources, approved, guard, c5a_rows, c5a_usage, upstream, revision)


def materialize(auth, specs):
    bound = generation.bind_all(specs, auth.sources, auth.approved)
    for spec in specs:
        sid = spec["source_id"]
        yield dataset.materialize(spec, auth.sources[sid], auth.originals[sid], auth.lineage[sid], auth.resources[spec["profile"]],
                                  bound[spec["recipe_id"]], allocation_sha=ALLOCATION_SHA, revision=auth.revision, run_id=RUN)


def compare(folder, c5a_rows, c5b_rows):
    before, after = ({r["recipe_id"]: r for r in rows} for rows in (c5a_rows, c5b_rows))
    shared = before.keys() & after.keys()
    require(len(before) == len(after) == 6012 and len(shared) == 4919, "Unexpected C5-A/C5-B recipe overlap")
    for rid in shared:
        require(all(before[rid][field] == after[rid][field] for field in (*dataset.AXIS_FIELDS, "source_id", "subtype", "track_or_profile",
                    "original_edit_positions_json", "edit_operations_json", "canonical_text_sha256", "perturbed_text")),
                f"Cross-strategy recipe changed exact text or native geometry: {rid}")
    recipe_rows = []
    for rid in sorted(before.keys() | after.keys()):
        a, b = before.get(rid), after.get(rid)
        row = a or b
        recipe_rows.append(dict(recipe_id=rid, source_id=row["source_id"], phenomenon=row["phenomenon"], gold_label_id=row["gold_label_id"],
                                k=row["severity_k"], perturbed_text_sha256=row["perturbed_text_sha256"],
                                disposition="SHARED" if rid in shared else "C5A_ONLY" if a else "C5B_ONLY",
                                c5a_allocation_ordinal=a["allocation_ordinal"] if a else "", c5b_allocation_ordinal=b["allocation_ordinal"] if b else ""))
    evidence.write_csv(folder / OVERLAP, recipe_rows)
    groups = (defaultdict(list), defaultdict(list))
    for group, rows in zip(groups, (c5a_rows, c5b_rows), strict=True):
        for r in rows:
            group[r["source_id"]].append(r)
    require(groups[0].keys() == groups[1].keys(), "Frozen C5A source ID mismatch")
    source_rows = []
    for sid, a in sorted(groups[0].items()):
        b = groups[1][sid]
        ak, bk = (Counter(r["severity_k"] for r in rows) for rows in (a, b))
        require(len(a) == len(b) and all((r["source_identity_sha256"], r["canonical_text_sha256"], r["gold_label_id"]) ==
                    (a[0]["source_identity_sha256"], a[0]["canonical_text_sha256"], a[0]["gold_label_id"]) for r in a + b),
                f"Frozen C5-A/C5-B lineage or usage mismatch: {sid}")
        source_rows.append(dict(source_id=sid, original_train_row_index=b[0]["original_train_row_index"], split=b[0]["split"],
                                gold_label_id=b[0]["gold_label_id"], gold_label=b[0]["gold_label_name"], origin=b[0]["recipe_origin"],
                                source_identity_sha256=b[0]["source_identity_sha256"], canonical_text_sha256=b[0]["canonical_text_sha256"],
                                c5a_rows=len(a), c5b_rows=len(b), max_per_source=2, usage_delta=len(b) - len(a), k_distribution_changed=int(ak != bk),
                                c5a_k_counts=method.compact({k: ak[k] for k in (1, 2, 3)}), c5b_k_counts=method.compact({k: bk[k] for k in (1, 2, 3)}),
                                c5a_recipe_ids=method.compact([r["recipe_id"] for r in a]), c5b_recipe_ids=method.compact([r["recipe_id"] for r in b])))
    evidence.write_csv(folder / USAGE, source_rows)
    quotas, phenomenon_deltas, cells_changed = comparison_quotas(c5a_rows, c5b_rows)
    evidence.write_csv(folder / QUOTAS, quotas)
    rendered_a, rendered_b = ({r["perturbed_text_sha256"] for r in rows} for rows in (c5a_rows, c5b_rows))
    return dict(shared_sources=len(source_rows), identical_source_usage=True, source_k_counts_changed=sum(r["k_distribution_changed"] for r in source_rows),
                shared_recipe_ids=len(shared), c5a_only_recipe_ids=len(before.keys() - after.keys()), c5b_only_recipe_ids=len(after.keys() - before.keys()),
                shared_rendered_text_hashes=len(rendered_a & rendered_b), joint_cells_changed=cells_changed, joint_cells_total=63,
                phenomenon_comparison=phenomenon_deltas)


def comparison_quotas(c5a_rows, c5b_rows):
    def row(scope, ph, label, k, subtype, target, a, b):
        return dict(scope=scope, phenomenon=ph, gold_label_id=label, severity_k=k, subtype=subtype, expected_s0=target,
                    c5a_frozen=a, c5b_s0=b, delta=b - a, deficit=target - b if isinstance(target, int) else "")

    exact, phenomenon_deltas = [], {}
    for idx, (scope, key, targets) in enumerate(zip(evidence.AXES, dataset.AXIS_FIELDS, b2.MARGINALS, strict=True)):
        a, b = (Counter(r[key] for r in rows) for rows in (c5a_rows, c5b_rows))
        require(b == targets and (idx == 0 or a == b), f"Readback failed hard quota: {scope}")
        for value, target in targets.items():
            coordinates = ["", "", ""]
            coordinates[idx] = value
            exact.append(row(scope, *coordinates, "", target, a[value], b[value]))
            if idx == 0:
                phenomenon_deltas[value] = {"c5a": a[value], "c5b": b[value], "delta": b[value] - a[value]}
    axes = dataset.AXIS_FIELDS
    a, b = (Counter(tuple(r[k] for k in axes) for r in rows) for rows in (c5a_rows, c5b_rows))
    joint = list(product(*b2.MARGINALS))
    exact.extend(row("JOINT_63_OBSERVED", *cell, "", "", a[cell], b[cell]) for cell in joint)
    axes = (*axes, "subtype")
    a_sub, b_sub = (Counter(tuple(r[k] for k in axes) for r in rows) for rows in (c5a_rows, c5b_rows))
    exact.extend(row("JOINT_SUBTYPE_OBSERVED", *cell, "", a_sub[cell], b_sub[cell]) for cell in sorted(a_sub.keys() | b_sub.keys()))
    return exact, phenomenon_deltas, sum(a[cell] != b[cell] for cell in joint)


def schema():
    descriptions = dict(allocation_ordinal="One-based row in the Owner-approved S0 allocation", recipe_id="Exact selected native S0 recipe ID",
                        augmented_row_id="Stable C5-B ID derived from schema version, S0 allocation digest and recipe ID",
                        phenomenon="Native C5-B phenomenon", track_or_profile="Pinned native C5 TRAIN track/condition ID",
                        allocation_retention="SHARED_C5A_RECIPE or C5B_ONLY_RECIPE based on frozen C5-A recipe membership",
                        generation_run_id="Versioned C5-B generation run identity")
    return dict(schema_id=dataset.VERSION, columns=[dict(name=name, type=kind, description=descriptions.get(name, detail))
                for name, (kind, detail) in dataset.official.FIELDS.items()],
                csv={"encoding": "UTF-8 no BOM", "line_terminator": "LF", "quoting": "all fields", "array_and_object_encoding": "compact UTF-8 JSON"},
                jsonl={"encoding": "UTF-8 no BOM", "line_terminator": "LF", "array_and_object_encoding": "native JSON values"},
                stable_order="allocation_ordinal from S0", training_input_text="perturbed_text", training_label="gold_label_id",
                label_ids=b2.LABELS, severity_basis="distinct original physical edit positions")


def run_tests():
    args = ["-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", *(f"tests/{name}" for name in TESTS)]
    result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    lines = result.stdout.strip().splitlines()
    summary = lines[-1] if lines else ""
    passed = re.search(r"(\d+) passed", summary)
    warnings = re.search(r"(\d+) warnings?", summary)
    require(result.returncode == 0 and passed is not None, f"Generation tests failed:\n{result.stdout}\n{result.stderr}")
    print(summary, flush=True)
    return dict(command="python " + " ".join(args), passed=int(passed[1]), failed=0,
                warnings=int(warnings[1]) if warnings else 0, summary=summary, stdout=result.stdout.strip(), stderr=result.stderr.strip())


def write_reports(stage, stats, comparison, forward_hashes, tests, auth):
    evidence.write_md(stage / QA, [
        "# C5-B · Official S0 TRAIN QA", "", f"**{PASS}**", "",
        "CSV và JSONL được mở lại từ đĩa bằng bộ đọc UTF-8 nghiêm ngặt. 6.012 record của mỗi tệp khớp từng trường với native replay, đúng thứ tự S0, đúng source canonical, nhãn, subtype, k, tọa độ và provenance.", "",
        "| Kiểm tra trên payload | Kết quả |", "|---|---:|", "| Original TRAIN exact overlap | 0 |",
        "| Original TRAIN technical-normalized overlap | 0 |", "| Canonical TRAIN forbidden overlap | 0 |",
        "| Frozen DEV/TEST/C3 overlap | 0 |", "| Rendered duplicates / no-op / duplicate IDs | 0 / 0 / 0 |",
        "| HOLD / backup pending / stale or banned recipes | 0 / 0 / 0 |", "| Quota deficits | 0 |",
        "| Source IDs | 3.010, khớp C5-A |", "| Số lượt dùng theo source | Khớp C5-A, cap 2 |",
        "| Source dùng một lần / hai lần | 8 / 3.002 |", "| CSV/JSONL typed parity | PASS |",
        "| Independent forward/reverse bytes | PASS |", f"| Input, method và resource pins rehashed | PASS ({len(auth.pins.files)}) |", "",
        f"Tests chạy bằng `{tests['command']}`.", "", "```text", tests["stdout"], tests["stderr"], "```", "",
        "Gold label lấy từ frozen Original TRAIN và mang `ASSUMED_LABEL_PRESERVATION`. Semantic validation cấp variant là `UNVERIFIED`.",
        f"C5-A và C5-B dùng chung {comparison['shared_recipe_ids']:,} recipe IDs theo thiết kế S0. Guard dùng các tập tham chiếu bị cấm đã phê duyệt.",
    ])
    evidence.write_md(stage / REPRO, [
        "# C5-B · Official S0 TRAIN reproducibility", "",
        "Hai lượt bind và render độc lập xử lý specs theo thứ tự xuôi và ngược. Sau khi sắp theo `allocation_ordinal`, hai lượt khớp về native text, toàn bộ metadata, CSV bytes và JSONL bytes.", "",
        f"- Reproduce trong checkout cùng input pins và với thư mục đích mới bằng `{COMMAND}`.",
        f"- Kiểm tra lại thư mục đã sinh bằng `{COMMAND} --verify-existing`.",
        f"- Git revision `{auth.revision}`.",
        f"- Owner GO SHA-256 `{OWNER_SHA}`.",
        f"- Gate B2 capacity manifest SHA-256 `{B2_SHA}`.",
        f"- Gate B2 S0 allocation manifest SHA-256 `{auth.pins.files[ALLOCATION_MANIFEST]}`.",
        f"- Ordered recipe ID digest `{ALLOCATION_SHA}`.",
        f"- Official CSV SHA-256 `{forward_hashes[dataset.CSV]}`.",
        f"- Official JSONL SHA-256 `{forward_hashes[dataset.JSONL]}`.",
        f"- Original C1 TRAIN CSV SHA-256 `{freeze.RAW_SHA}`.",
        f"- Frozen C5-A CSV SHA-256 `{freeze.CSV_SHA}`.", "",
        "Hai định dạng dùng UTF-8 không BOM và LF giữa các record. Dùng `perturbed_text` và `gold_label_id` theo schema. Manifest lưu runtime, code, resource và C1/canonical authority pins.",
    ])
    evidence.write_md(stage / GATE, ["# C5-B · Official S0 TRAIN generation gate", "", f"**`{PASS}`**", "", f"**`{VERIFIED}`**", "",
        f"**`{PENDING}`**", "", f"Đã xác minh {stats['rows']:,} record từ allocation Owner GO ngày 2026-11-21.",
        "Bước tiếp theo là Owner xem xét phê duyệt dataset freeze riêng."])
    evidence.write_md(stage / COMPARISON, [
        "# C5-A Balanced và C5-B Targeted S0", "",
        f"Hai tập có {comparison['shared_sources']:,} source chung và khớp số record ở từng source. "
        f"Có {comparison['shared_recipe_ids']:,} recipe ID chung, {comparison['c5a_only_recipe_ids']:,} riêng C5-A và {comparison['c5b_only_recipe_ids']:,} riêng C5-B. "
        f"Có {comparison['shared_rendered_text_hashes']:,} exact rendered-text hash chung. Đây là hai chiến lược huấn luyện riêng theo thiết kế S0.", "",
        "| Phenomenon | C5-A | C5-B | C5-B − C5-A |", "|---|---:|---:|---:|",
        *(f"| {p} | {c['c5a']} | {c['c5b']} | {c['delta']:+d} |" for p, c in comparison["phenomenon_comparison"].items()), "",
        f"Phân bố k thay đổi ở {comparison['source_k_counts_changed']} source và {comparison['joint_cells_changed']}/63 ô phenomenon × label × k thay đổi. "
        "Tổng quota label và k, source cap, source identity và canonical đều khớp. Cùng một recipe giữ nguyên native positions và rendered text giữa hai chiến lược.", "",
        "Kết luận về độ bền vững cần kết quả thực nghiệm. Cả hai tập dùng giả định kế thừa nhãn và giữ trạng thái semantic variant `UNVERIFIED`.", "",
        f"[Recipe IDs]({OVERLAP}) · [Source usage]({USAGE}) · [Marginals và 63 ô giao]({QUOTAS})"
    ])


def inventory(folder):
    return {item.name: {"sha256": freeze.sha(item), "bytes": item.stat().st_size} for item in sorted(folder.iterdir())}


def verify_inventory(folder):
    manifest = json.loads((folder / MANIFEST).read_bytes())
    files = manifest["output_files"]
    names = {dataset.CSV, dataset.JSONL, SCHEMA, QA, REPRO, GATE, QUOTAS, USAGE, COMPARISON, OVERLAP}
    require(set(files) == names and {p.name for p in folder.iterdir()} == names | {MANIFEST, freeze.SUMS}
            and manifest["status"] == PASS and manifest["verification"] == VERIFIED and manifest["next_gate"] == PENDING
            and manifest["allocation"]["ordered_recipe_ids_sha256"] == ALLOCATION_SHA,
            "Official C5-B inventory, allocation or gate mismatch")
    for name, spec in files.items():
        path = folder / name
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == spec["bytes"] and freeze.sha(path) == spec["sha256"],
                f"Official S0 checksum or length mismatch: {name}")
    sums = freeze.checksum_inventory({**{name: spec["sha256"] for name, spec in files.items()}, MANIFEST: freeze.sha(folder / MANIFEST)})
    require((folder / freeze.SUMS).read_bytes() == sums, "Official S0 SHA256SUMS mismatch")
    require(json.loads((folder / SCHEMA).read_bytes()) == json.loads(method.compact(schema())), "Official S0 schema drift")
    return manifest


def publish(auth, tests):
    ids = auth.allocation["ordered_recipe_ids"]
    rows = list(materialize(auth, auth.specs))
    opposite = sorted(materialize(auth, tuple(reversed(auth.specs))), key=lambda row: row["allocation_ordinal"])
    require(rows == opposite, "Independent forward/reverse native replays differ")
    print(f"Independent native replays PASS: {len(rows)} rows", flush=True)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".c5b-official-s0-", dir=OUTPUT.parent) as scratch:
        stage, reverse = Path(scratch) / "delivery", Path(scratch) / "reverse"
        stage.mkdir()
        reverse.mkdir()
        dataset.write_datasets(stage, rows)
        dataset.write_datasets(reverse, opposite)
        forward_hashes = {name: freeze.sha(stage / name) for name in dataset.FILE_NAMES.values()}
        reverse_hashes = {name: freeze.sha(reverse / name) for name in dataset.FILE_NAMES.values()}
        require(forward_hashes == reverse_hashes and all(freeze.byte_equal(stage / name, reverse / name) for name in forward_hashes),
                "Independent forward/reverse CSV or JSONL bytes differ")
        read, stats = dataset.readback(stage, rows, ids, auth.guard, ALLOCATION_SHA, b2.MARGINALS, auth.c5a_usage)
        print(f"Typed disk readback PASS: CSV={stats['rows']}, JSONL={stats['rows']}, sources={stats['unique_sources']}", flush=True)
        comparison = compare(stage, auth.c5a_rows, read)
        evidence.write_json(stage / SCHEMA, schema())
        write_reports(stage, stats, comparison, forward_hashes, tests, auth)
        auth.pins.check_again()
        files = inventory(stage)
        upstream = auth.upstream
        manifest = dict(schema="c5b-official-train-generation-s0-v1", dataset_schema=dataset.VERSION, status=PASS, verification=VERIFIED,
                        next_gate=PENDING, run_id=RUN, strategy="C5-B Targeted", scenario="S0", solver_policy=b2.POLICY,
                        owner_authority={"go_date_asia_saigon": "2026-11-21", "request_path": str(OWNER), "request_sha256": OWNER_SHA,
                                         "scope": "official generation and automatic QA"}, output_path=str(OUTPUT),
                        allocation={"capacity_manifest": str(B2_MANIFEST), "capacity_manifest_sha256": B2_SHA,
                                    "allocation_manifest": str(ALLOCATION_MANIFEST), "allocation_manifest_sha256": auth.pins.files[ALLOCATION_MANIFEST],
                                    "candidate_csv": str(ALLOCATION), "candidate_csv_sha256": auth.pins.files[ALLOCATION],
                                    "ordered_recipe_ids_sha256": ALLOCATION_SHA, "ordered_recipe_ids": ids, "count": len(ids),
                                    "ordered_witness_rows_sha256": auth.allocation["ordered_witness_rows_sha256"]},
                        original_train_authority=upstream["source_authority"], original_train_rows=24048,
                        canonical_authority={"accepted_sources": len(auth.sources), "step4_accepted_sources": len(auth.approved),
                                             "historical_hold_sources": 6, "review_pending_backups": 24,
                                             "step4_review_workbook_sha256": upstream["review_workbook_sha256"],
                                             "reconciled_canonical_pool_sha256": auth.pins.files[repair.previous.POOL / "canonical_train_reconciled.csv"],
                                             "accepted_step4_csv_sha256": auth.pins.files[repair.review.OUTPUT / "accepted_canonical_sources.csv"]},
                        reference_c5a={"release_path": str(freeze.RELEASE), "manifest_sha256": b2.RELEASE_SHA, "csv_sha256": freeze.CSV_SHA,
                                       "comparison": comparison}, source_cap=2, marginals=b2.MARGINALS,
                        resource_pins=upstream["resource_pins"], method_pins=upstream["method_pins"], profile_resources=auth.resources,
                        label_preservation=method.ASSUMPTION, variant_semantic_validation="UNVERIFIED", file_qa={"observed": stats,
                        "input_rehash_before_and_after": "PASS", "csv_jsonl_typed_disk_readback": "PASS", "independent_reverse_byte_equality": "PASS",
                        "exact_original_train_collisions": 0, "technical_normalized_original_train_collisions": 0,
                        "forbidden_canonical_collisions": 0, "held_out_collisions": 0, "duplicate_rendered_texts": 0, "render_no_ops": 0,
                        "duplicate_augmented_row_ids": 0, "duplicate_recipe_ids": 0, "excluded_source_or_recipe_hits": 0},
                        output_hashes={"forward": forward_hashes, "reverse": reverse_hashes}, output_files=files,
                        git={"head": auth.revision, "branch": repair.previous.git("branch", "--show-current")},
                        runtime={"python": sys.version.split()[0], **{p: version(p) for p in ("pandas", "regex", "openpyxl", "scipy", "numpy", "pytest")}},
                        input_sha256={str(p): h for p, h in sorted(auth.pins.files.items())}, tests=tests,
                        generation_command=COMMAND, verification_command=f"{COMMAND} --verify-existing")
        evidence.write_json(stage / MANIFEST, manifest)
        (stage / freeze.SUMS).write_bytes(freeze.checksum_inventory({**{name: entry["sha256"] for name, entry in files.items()},
                                                                   MANIFEST: freeze.sha(stage / MANIFEST)}))
        verify_inventory(stage)
        require(not OUTPUT.exists(), "Official S0 output appeared during generation")
        stage.rename(OUTPUT)
        try:
            verify_inventory(OUTPUT)
            dataset.readback(OUTPUT, rows, ids, auth.guard, ALLOCATION_SHA, b2.MARGINALS, auth.c5a_usage)
        except (OSError, ValueError, KeyError):
            OUTPUT.rename(stage)
            raise
    return manifest


def stop(status, exc):
    FAILURE.mkdir(parents=True, exist_ok=True)
    path = FAILURE / "failure_evidence.json"
    if not path.exists():
        evidence.write_json(path, {"status": status, "reason": str(exc), "allocation_sha256": ALLOCATION_SHA,
                                   "b2_manifest": str(B2_MANIFEST), "official_output_present": OUTPUT.exists()})
    raise SystemExit(f"{status}: {exc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-existing", action="store_true")
    args = parser.parse_args()
    if not args.verify_existing and OUTPUT.exists():
        raise SystemExit(f"{BLOCKED}: Official run exists at {OUTPUT}. Use --verify-existing.")
    try:
        auth = authority()
        for path in (Path(__file__), Path(dataset.__file__), *(ROOT / "tests" / name for name in TESTS)):
            auth.pins.check(path, freeze.sha(path))
        print(f"S0 authority PASS: {len(auth.specs)} recipes and {len(auth.c5a_usage)} C5-A-matched sources", flush=True)
    except (OSError, ValueError, KeyError) as exc:
        stop(BLOCKED, exc)
    try:
        if args.verify_existing:
            manifest = verify_inventory(OUTPUT)
            _, stats = dataset.readback(OUTPUT, materialize(auth, auth.specs), auth.allocation["ordered_recipe_ids"],
                                        auth.guard, ALLOCATION_SHA, b2.MARGINALS, auth.c5a_usage)
            require(json.loads(method.compact(stats)) == manifest["file_qa"]["observed"], "Existing output QA summaries differ")
            auth.pins.check_again()
        else:
            manifest = publish(auth, run_tests())
    except (OSError, ValueError, KeyError) as exc:
        stop(FAILED, exc)
    print(f"{PASS}\n{VERIFIED}\n{PENDING}", flush=True)
    for name, sha in manifest["output_hashes"]["forward"].items():
        print(f"{name} {sha}", flush=True)


if __name__ == "__main__":
    main()
