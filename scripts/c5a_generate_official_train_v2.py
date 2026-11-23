"""Generate the official C5-A augmented TRAIN dataset from the pinned V2 only."""
from collections import Counter, defaultdict
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import c5a_repair_allocation_v2 as repair, c5a_recheck_reviewed_sources as review, c5a_source_expansion as previous
from src.data import c5_c3_aligned_positions as geometry, c5_phase2, c5a_official_train as official
from src.data.c5a_source_expansion import ABB, MARGINALS, decode_position, method, require
from src.data.c5b_coverage import coordinate_map
from src.eligibility.mapping_detector import detect_mapping_candidates

RUN = "20261121_c5a_official_train_v2"
OUTPUT = ROOT / "data/processed/c5a_balanced" / RUN
FAILURE = ROOT / "results/c5" / (RUN + "_blocked")
OWNER = Path("C:/Users/pc/.codex/attachments/f5b94fb7-535d-4b45-b73a-26993187daa6/Pasted text.txt")
V2_PATH = repair.OUT / "c5a_allocation_v2_manifest.json"
V2_MANIFEST_SHA = "2fd547c9410097dcfeecb41dda92cb2589ba4c0499ba2202db4d4647defe567e"
ALLOCATION_SHA = "7beeda83405a5b476598f1e33cff3c38cda9480c25df704ad0b92927e2deb4c0"
GENERATION_MANIFEST = "c5a_generation_v2_manifest.json"
SCHEMA = "c5a_augmented_train_v2_schema.json"
PASS = "C5A_OFFICIAL_TRAIN_GENERATION_V2_QA_PASS"
VERIFIED = "C5A_AUGMENTED_TRAIN_6012_ROWS_VERIFIED"
PENDING = "C5A_DATASET_FREEZE_APPROVAL_PENDING"


def pin_inputs():
    pins, blocker, review_manifest, sources, approved, guard, originals, c1 = repair.inputs()
    allocation = pins.read(V2_PATH, V2_MANIFEST_SHA)
    require(allocation["status"] == "C5A_ALLOCATION_REPAIR_V2_QA_PASS" and allocation["next_gate"] == "C5A_OFFICIAL_TRAIN_GENERATION_V2_READY"
            and allocation["allocation_v2_sha256"] == ALLOCATION_SHA and allocation["solver"]["policy"] == repair.POLICY,
            "V2 gate, allocation hash or strategy drift")
    for name, sha in allocation["input_sha256"].items():
        pins.check(Path(name), sha)
    for name, spec in allocation["outputs"].items():
        pins.check(Path(name), spec["sha256"])
    for name, sha in allocation["code"].items():
        pins.check(ROOT / name, sha)
    for name, sha in allocation["resource_pins"].items():
        pins.check(Path(name), sha)
    pins.check(OWNER, previous.aligned._sha(OWNER))
    ids = allocation["ordered_allocation_recipe_ids"]
    specs = list(previous.csv_rows(repair.OUT / "c5a_global_allocation_v2.csv"))
    require(len(ids) == len(set(ids)) == len(specs) == 6012 and method.digest(method.compact(ids)) == ALLOCATION_SHA
            and [row["recipe_id"] for row in specs] == ids
            and [int(row["allocation_ordinal"]) for row in specs] == list(range(1, 6013)), "V2 CSV or ordered native recipe IDs mismatch")
    excluded = {r["recipe_id"] for r in previous.csv_rows(repair.OUT / "excluded_collision_recipes.csv")}
    stale = {rid for r in previous.csv_rows(review.OUTPUT / "canonical_change_ledger.csv") for rid in json.loads(r["invalidated_step4_recipe_ids"])}
    banned = excluded | stale | set(allocation["v1_blocker_recipe_ids"])
    require(not banned.intersection(ids) and len(stale) == 2 and len(blocker["failures"]) == 4, "Excluded or stale identity in V2")
    held = set(review_manifest["preserved_pool_hold_ids"])
    backups = {r["source_id"] for r in review_manifest["backups"]}
    require(len(held) == 6 and len(backups) == 24 and not ((held | backups) & {r["source_id"] for r in specs}), "HOLD or pending source in V2")
    require(all((r["source_id"] in approved) == (r["source_pool"] == "STEP4_REVIEWED_EXPANSION")
                and r["source_pool"] in {"STEP3_BASELINE", "STEP4_REVIEWED_EXPANSION"} for r in specs), "V2 source pool binding drift")
    require({r["recipe_id"] for r in specs if r["retention"] == "REPLACEMENT"} == set(allocation["added_recipe_ids"])
            and Counter(r["retention"] for r in specs) == {"REPLACEMENT": 4, "RETAINED_V1": 6008}, "V2 delta evidence drift")
    native = json.loads((previous.V3 / "manifest.json").read_bytes())
    require(native["resource_pins"] == allocation["resource_pins"], "V2 resource bindings differ from Step 3")
    return pins, allocation, specs, sources, approved, originals, guard, c1, native


def review_provenance(pins):
    pool_path = previous.POOL / "canonical_train_reconciled.csv"
    accepted_path = review.OUTPUT / "accepted_canonical_sources.csv"
    pool_manifest = json.loads((previous.POOL / "manifest.json").read_bytes())
    normalized_book, = (sha for name, sha in pool_manifest["inputs"].items() if name.endswith("NORMALIZED.xlsx"))
    result = {r["source_id"]: {"pool": r["pool"], "recorded_canonical_status": r["review_status"],
                               "recorded_variant_status": r["variant_validation_status"], "review_note": r["review_note"],
                               "canonical_pool_sha256": pins.files[pool_path], "canonical_pool_source_id": r["source_id"],
                               "prior_lineage": r["prior_lineage"],
                               **({"review_workbook_sha256": normalized_book} if r["pool"] == "TIN_WORKBOOK_1570" else {})}
              for r in previous.csv_rows(pool_path)}
    for r in previous.csv_rows(accepted_path):
        result[r["source_id"]] = {"pool": "STEP4_REVIEWED_EXPANSION", "accepted_canonical_sources_sha256": pins.files[accepted_path],
                                  **{key: r[key] for key in ("review_id", "review_decision", "reviewer", "review_date", "review_date_original",
                                                            "workbook_sha256", "evidence_sheet", "evidence_row", "review_scope")}}
    return result


def profile_resources(native, pins, specs):
    active = {Path(name).name: sha for name, sha in {**native["resource_pins"], **native["method_pins"]}.items()
              if "obf_sealed_snapshot" not in name}
    authority = {Path(name).name: sha for name, sha in native["resource_pins"].items()
                 if "obf_sealed_snapshot" in name and "authority" in Path(name).name}
    lexical = ("teencode_v8_candidate.yaml", "abbreviation_v8_candidate.yaml", "tc_abb_candidate_authority_v8.json", "mapping_detector.py")
    groups = {"teencode": lexical, "abbreviation": lexical,
              "keyboard_error": ("keyboard_detector.py", "keyboard.py"), "elongation": ("elongation_targets.yaml", "elongation_detector.py", "elongation.py"),
              "missing_diacritics": ("missing_diacritics_detector.py",),
              "obfuscation": ("obfuscation_targets_v7_candidate.yaml", "obfuscation_substitution.yaml"),
              "spacing_manipulation": ("spacing_structural_v2.py",)}
    result = {}
    for pid in sorted({r["profile"] for r in specs}):
        profile = method.PROFILES[pid]
        names = groups[profile.phenomenon]
        if pid == "Spacing_v2_MERGE":
            names += ("VnCoreNLP-1.2.jar", "wordsegmenter.rdr", "vi-vocab", "java.exe")
        result[pid] = {"allocation_v2_manifest": V2_MANIFEST_SHA, "step3_source_profiles": pins.files[repair.PROFILE_PATH],
                       "step3_v3_manifest": pins.files[previous.V3 / "manifest.json"],
                       **{name: active[name] for name in (*names, "c5_c3_aligned.py", "c5_c3_aligned_positions.py", "c5b_coverage.py")},
                       **(authority if profile.phenomenon == "obfuscation" else {})}
    return result


def expansion_positions(approved):
    rules = c5_phase2.load_tc_abb(ROOT / "configs/perturbations", "v8")
    cfg = json.loads(next(r.candidate_config_json for r in rules if r.phenomenon == ABB.phenomenon))
    catalog = {r["mapping_id"]: r["canonical"] for r in cfg["candidate_scope"]["identities"]}
    require(len(catalog) == 692, "Reviewed ABB v8 catalog drift")
    frame = pd.DataFrame([(s.source_id, s.canonical, s.label_id) for s in approved.values()], columns=("source_id", "text", "label"))
    result = defaultdict(list)
    for row in detect_mapping_candidates(frame, rules, text_col="text").itertuples(index=False):
        if row.phenomenon == ABB.phenomenon:
            source = approved[row.source_id]
            result[source.source_id].append(geometry.lexical_position(source, row, coordinate_map(source.canonical)))
    for sid, positions in result.items():
        geometry._check_lexical_components(approved[sid], ABB.id, positions, catalog)
    return {sid: {p.id: p for p in method.consolidate(positions)} for sid, positions in result.items()}


def bind_all(specs, sources, approved):
    wanted, bindings = defaultdict(list), {}

    def bind(spec, positions):
        source = sources[spec["source_id"]]
        rid, profile = spec["recipe_id"], method.PROFILES[spec["profile"]]
        try:
            require(rid not in bindings, f"Repeated recipe binding: {rid}")
            bindings[rid] = official.bound_edits(source, profile, json.loads(spec["witness"]), positions, json.loads(spec["footprints"]))
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Selected profile binding unavailable: {rid}/{source.source_id}: {exc}") from exc

    accepted = expansion_positions(approved)
    for spec in specs:
        sid, profile = spec["source_id"], spec["profile"]
        if sid in approved:
            require(profile == ABB.id, f"Expansion profile drift: {spec['recipe_id']}")
            bind(spec, accepted[sid])
        else:
            wanted[sid, profile].append(spec)
    with repair.PROFILE_PATH.open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["source_id"], row["profile"]
            requested = wanted.pop(key, ())
            if requested:
                repair.check_profile(row, sources[key[0]])
                required_ids = {edit["position_id"] for s in requested for edit in json.loads(s["witness"])["edits"]}
                positions = {p["id"]: decode_position(p) for p in row["positions"] if p["id"] in required_ids}
                for spec in requested:
                    bind(spec, positions)
    require(not wanted and len(bindings) == len(specs), f"Missing selected profiles: {[r['recipe_id'] for rs in wanted.values() for r in rs]}")
    return bindings


def write_json(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    require(json.loads(path.read_bytes()) == json.loads(method.compact(data)), f"JSON readback failed: {path.name}")


def write_counts(stage, rows):
    tallies = []
    for index, (axis, key, targets) in enumerate(zip(("PHENOMENON", "LABEL", "K"), ("phenomenon", "gold_label_id", "severity_k"), MARGINALS, strict=True)):
        counts = Counter(row[key] for row in rows)
        tallies.extend(dict(scope=axis, phenomenon=value if index == 0 else "", label_id=value if index == 1 else "",
                            subtype="", severity_k=value if index == 2 else "", expected=target, observed=counts[value], deficit=target-counts[value])
                      for value, target in targets.items())
    joint = Counter((r["phenomenon"], r["gold_label_id"], r["severity_k"], r["subtype"]) for r in rows)
    tallies.extend(dict(scope="JOINT_SUBTYPE", phenomenon=ph, label_id=label, subtype=subtype, severity_k=k, expected="", observed=count, deficit="")
                   for (ph, label, k, subtype), count in sorted(joint.items()))
    previous.write_csv(stage / "c5a_phenomenon_label_severity_counts.csv", tallies)
    groups = defaultdict(list)
    for row in rows:
        groups[row["source_id"]].append(row)
    uses = [dict(source_id=sid, source_index=items[0]["original_train_row_index"], label_id=items[0]["gold_label_id"],
                 gold_label=items[0]["gold_label_name"], source_identity_sha256=items[0]["source_identity_sha256"],
                 canonical_sha256=items[0]["canonical_text_sha256"], origin=items[0]["recipe_origin"],
                 selected_rows=len(items), cap=2, recipe_ids=method.compact([r["recipe_id"] for r in items])) for sid, items in sorted(groups.items())]
    previous.write_csv(stage / "c5a_source_usage_audit.csv", uses)


def verify_files(stage, expected, ids, guard):
    csv_rows = list(official.read_csv_dataset(stage / official.CSV))
    json_rows = list(official.read_jsonl_dataset(stage / official.JSONL))
    require(len(csv_rows) == len(json_rows) == len(expected), "Dataset file row count mismatch")
    for a, b, e in zip(csv_rows, json_rows, expected, strict=True):
        require(a == b == e, f"CSV/JSONL typed record mismatch: {e['recipe_id']}")
    stats = official.verify_records(csv_rows, ids, guard, ALLOCATION_SHA)
    require(stats == official.verify_records(json_rows, ids, guard, ALLOCATION_SHA), "CSV/JSONL file QA disagrees")
    require(stats["origin"] == {"BASELINE": 5994, "STEP4_REVIEWED_EXPANSION": 18}
            and stats["allocation_retention"] == {"RETAINED_V1": 6008, "REPLACEMENT": 4}, "Allocation origin/delta counts differ")
    return stats, json_rows


def write_reports(stage, stats, digests, tests, review_pin, original_pin, revision, command):
    qa = ["# C5-A · Official TRAIN V2 QA", "", f"**{PASS} · {VERIFIED}**", "",
          "Đã xác minh payload qua cả CSV và JSONL, mỗi file 6.012 record với 3.010 source và cap 2. "
          "Hai format khớp từng trường với native render. Thứ tự và recipe IDs giữ theo allocation V2.", "",
          "| Phép kiểm tra trên dữ liệu đọc lại | Kết quả |", "|---|---:|",
          "| Original TRAIN exact collisions | 0 |", "| Original TRAIN technical-normalized collisions | 0 |",
          "| Original TRAIN same-source / cross-source collisions | 0 / 0 |", "| Forbidden canonical pool collisions | 0 |",
          "| Held-out DEV, TEST, C3 và các canonical references | 0 |", "| Rendered duplicates / no-op / identity collision | 0 / 0 / 0 |",
          "| V1 blockers, stale recipe IDs, HOLD và backup pending | 0 |", "| Native edit, provenance, source cap và marginal QA | PASS |",
          "| CSV và JSONL exact-text readback | PASS |", "", "| Axis | Quotas đọc lại |", "|---|---|",
          *[f"| {axis} | {', '.join(f'{k}={v}' for k, v in quotas.items())} |" for axis, quotas in zip(("Phenomenon","Gold label ID","k"), stats["marginals"], strict=True)], "",
          f"Test suite **{tests['passed']} passed** từ `{tests['command']}`.", "",
          "Canonical source provenance được giữ theo ledger hiện có. Biến thể mang `ASSUMED_LABEL_PRESERVATION` và semantic status `UNVERIFIED`. "
          "Schema xác định `perturbed_text` là model input khi bước training được duyệt."]
    repair.write_text(stage / "c5a_generation_v2_qa_report.md", qa)
    repair.write_text(stage / "c5a_generation_v2_reproducibility.md", ["# C5-A · Official TRAIN V2 Reproducibility", "", "**PASS**", "",
        "Replay native độc lập theo thứ tự xuôi và ngược của V2, rồi xuất hai bản theo `allocation_ordinal`. "
        "Recipe IDs, Unicode text, label, subtype, positions, lineage và file bytes trùng khớp. Serialization dùng UTF-8, không BOM, LF và compact JSON trong trường cấu trúc.", "",
        f"- Ordered allocation SHA-256 `{ALLOCATION_SHA}`.",
        f"- V2 allocation manifest SHA-256 `{V2_MANIFEST_SHA}`.",
        f"- CSV SHA-256 `{digests[official.CSV]['sha256']}`.",
        f"- JSONL SHA-256 `{digests[official.JSONL]['sha256']}`.",
        f"- Original TRAIN source file SHA-256 `{original_pin}`.",
        f"- Step 4 reviewed XLSX SHA-256 `{review_pin}`.",
        f"- Git revision `{revision}`.", f"- Lệnh `{command}`.", "",
        "Manifest ghi runtime, toàn bộ input/resource và output checksums. Rehash input trước và sau khi đọc lại dữ liệu xuất đều khớp."])
    repair.write_text(stage / "c5a_generation_v2_gate.md", ["# C5-A · Official TRAIN V2 Gate", "", f"**{PASS}**", "", f"**{VERIFIED}**", "", f"**{PENDING}**", "",
        "Bộ augmented TRAIN 6.012 rows đã sẵn sàng trình Owner xem xét dataset freeze. Quyền generation trong yêu cầu hiện tại đã được áp dụng cho đúng V2.", "",
        "Dự kiến khi có phê duyệt riêng, 24.048 Original TRAIN + 6.012 augmented TRAIN = 30.060 dòng. "
        "Lượt này kết thúc sau generation và file QA, trước freeze, ghép tập training, fine-tune và TEST evaluation."])


def publish(tests, inputs, bound):
    pins, allocation, specs, sources, _, originals, guard, c1, native = inputs
    lineage = review_provenance(pins)
    resources = profile_resources(native, pins, specs)
    revision = allocation["git_head"]
    require(revision == previous.git("rev-parse", "HEAD"), "Git revision changed from V2")
    command = "python -B -X utf8 scripts/c5a_generate_official_train_v2.py"
    ids = allocation["ordered_allocation_recipe_ids"]
    def records(specs):
        for spec in specs:
            sid, rid = spec["source_id"], spec["recipe_id"]
            yield official.materialize(spec, sources[sid], originals[sid], lineage[sid], resources[spec["profile"]], bound[rid],
                                      allocation_sha=ALLOCATION_SHA, revision=revision, run_id=RUN)

    rows = list(records(specs))
    opposite = sorted(records(reversed(specs)), key=lambda row: row["allocation_ordinal"])
    require(rows == opposite, "Native forward/reverse materializations differ")
    official.verify_records(rows, ids, guard, ALLOCATION_SHA)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="c5a-official-v2-", dir=OUTPUT.parent) as scratch:
        stage, reverse = Path(scratch) / "delivery", Path(scratch) / "reverse"
        stage.mkdir()
        reverse.mkdir()
        official.write_datasets(stage, rows)
        official.write_datasets(reverse, opposite)
        sha = previous.aligned._sha
        datasets = {p.name: {"bytes": p.stat().st_size, "sha256": sha(p)} for p in stage.iterdir()}
        require(all(sha(reverse / name) == spec["sha256"] and (reverse / name).stat().st_size == spec["bytes"]
                    for name, spec in datasets.items()), "Forward/reverse serialized datasets differ")
        del opposite
        stats, readback = verify_files(stage, rows, ids, guard)
        print(f"Readback PASS: CSV={stats['rows']}, JSONL={stats['rows']}, sources={stats['unique_sources']}", flush=True)
        write_counts(stage, readback)
        write_json(stage / SCHEMA, {"schema_id": official.VERSION, "columns": [{"name": name, "type": kind, "description": description}
                    for name, (kind, description) in official.FIELDS.items()], "csv": {"encoding": "UTF-8 no BOM", "line_terminator": "LF",
                    "quoting": "all fields", "array_and_object_encoding": "compact UTF-8 JSON in the column"},
                    "jsonl": {"encoding": "UTF-8 no BOM", "line_terminator": "LF", "array_and_object_encoding": "native JSON values"},
                    "stable_order": "allocation_ordinal (unchanged V2 order)", "training_input_text": "perturbed_text", "label_ids": official.c1.LABELS,
                    "canonical_text_use": "provenance and QA", "severity_basis": "distinct original physical edit positions"})
        write_reports(stage, stats, datasets, tests, review.WORKBOOK_SHA, c1["splits"]["train"]["local_input"]["sha256"], revision, command)
        pins.check_again()
        files = {p.name: {"bytes": p.stat().st_size, "sha256": sha(p)} for p in sorted(stage.iterdir())}
        manifest = {"schema": "c5a-official-train-v2-generation-manifest", "date_asia_saigon": "2026-11-21", "status": PASS,
                    "verification": VERIFIED, "next_gate": PENDING, "run_id": RUN, "output_directory": str(OUTPUT),
                    "owner_authority": {"source": "current Owner pasted request, section 0", "request_sha256": pins.files[OWNER],
                                        "scope": "Official generation and file QA of the pinned V2 allocation"},
                    "allocation": {"path": str(V2_PATH), "manifest_sha256": V2_MANIFEST_SHA, "ordered_recipe_ids_sha256": ALLOCATION_SHA,
                                   "row_count": len(ids), "ordered_recipe_ids": ids, "excluded_v1_blocker_recipe_ids": allocation["v1_blocker_recipe_ids"]},
                    "source_authority": c1, "review_workbook_sha256": review.WORKBOOK_SHA,
                    "strategy": repair.POLICY, "source_cap": 2, "label_preservation": method.ASSUMPTION, "variant_semantic_validation": "UNVERIFIED",
                    "resource_pins": native["resource_pins"], "method_pins": native["method_pins"], "profile_resources": resources,
                    "input_sha256": {str(path): digest for path, digest in sorted(pins.files.items())}, "dataset_format": SCHEMA,
                    "output_files": files, "file_qa": {"observed": stats, "csv_jsonl_parity": "PASS", "independent_reverse_byte_equality": "PASS",
                    "exact_original_train_collisions": 0, "technical_original_train_collisions": 0, "same_source_raw_collisions": 0,
                    "cross_source_raw_collisions": 0, "canonical_pool_collisions": 0, "held_out_collisions": 0, "duplicate_rendered_texts": 0,
                    "pinned_inputs_unchanged": "PASS"}, "git": {"head": revision, "branch": previous.git("branch", "--show-current")},
                    "runtime": {"python": sys.version.split()[0], **{p: version(p) for p in ("pandas", "regex", "openpyxl")}},
                    "command": command, "tests": tests, "code_sha256": {name: sha(ROOT / name) for name in
                        ("src/data/c5a_official_train.py", "scripts/c5a_generate_official_train_v2.py", "tests/test_c5a_official_train.py")}}
        write_json(stage / GENERATION_MANIFEST, manifest)
        require(all(sha(stage / name) == spec["sha256"] for name, spec in files.items()), "Final staged output hash readback failed")
        require(not OUTPUT.exists(), "Official output appeared during publication")
        stage.rename(OUTPUT)
    print(PASS, sha(OUTPUT / GENERATION_MANIFEST), files[official.CSV], files[official.JSONL], flush=True)


def failure(status, error):
    FAILURE.mkdir(exist_ok=False)
    write_json(FAILURE / "failure_evidence.json", {"status": status, "reason": str(error), "allocation_sha256": ALLOCATION_SHA,
               "allocation_manifest_path": str(V2_PATH), "official_output_present": OUTPUT.exists()})
    sys.exit(f"{status}: {error}")


def main():
    require(not OUTPUT.exists() and not FAILURE.exists(), "V2 run directory already exists")
    try:
        inputs = pin_inputs()
        _, _, specs, sources, approved, _, _, _, _ = inputs
        bound = bind_all(specs, sources, approved)
    except (OSError, ValueError, KeyError) as exc:
        failure("BLOCKED", exc)
    print(f"V2 verified and bound: {len(bound)} selected recipes", flush=True)
    args = ("-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_c5a_official_train.py",
            "tests/test_c5a_allocation_repair.py", "tests/test_c5a_recheck_reviewed_sources.py", "tests/test_c5a_source_expansion.py",
            "tests/test_c5_c3_aligned.py", "tests/test_c5_balanced_capacity.py")
    result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding="utf-8")
    if result.returncode:
        failure("C5A_OFFICIAL_TRAIN_GENERATION_V2_QA_FAILED", ValueError(result.stdout + result.stderr))
    count = re.search(r"(\d+) passed", result.stdout.splitlines()[-1])
    require(count is not None, "Test output did not report a pass count")
    tests = {"command": "python " + " ".join(args), "passed": int(count.group(1))}
    print(result.stdout.splitlines()[-1], flush=True)
    try:
        publish(tests, inputs, bound)
    except (OSError, ValueError, KeyError) as exc:
        failure("C5A_OFFICIAL_TRAIN_GENERATION_V2_QA_FAILED", exc)


if __name__ == "__main__":
    main()
