"""Audit and repair the pinned C5-A allocation. Writes witnesses, never TRAIN rows."""
from collections import Counter, defaultdict
import csv
from importlib import util
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import c5a_recheck_reviewed_sources as review, c5a_source_expansion as previous
from src.data import c5_c3_aligned_positions as geometry, c5_phase2, c5b_official_dev as native
from src.data.c5a_allocation_repair import CollisionGuard, RAW, phased_fill, residuals
from src.data.c5a_source_expansion import ABB, CAP, MARGINALS, POLICY, capacity, decode_position, deficits, edge, method, replay, require
from src.data.c5b_coverage import coordinate_map
from src.eligibility.mapping_detector import detect_mapping_candidates

RUN = "20261121_c5a_allocation_repair_v2"
OUT = previous.BASE / RUN
REPORTS = ROOT / "results/c5" / RUN
V1 = review.OUTPUT / "review_import_manifest.json"
V1_SHA = "d5ca0b6bf4df412c947a9c7f5c6bdea913704bc44728bf697635aa852dd87c3a"
V1_ORDER = "5d8f62ff21c4edeb8d74fdaaec5bc6e3be8cbf9971be48ea6b4c018c5595e6fd"
BLOCKER_DIR = ROOT / "results/c5/20261121_c5a_official_train_generation_v1_blocked"
BLOCKER_PINS = {"c5a_blocker_evidence.json": "bc0def7009ae7a342d4b2cf10fb412929c3c365abb339a3595c67f495d40b4bd",
                "c5a_official_generation_gate.md": "75bcd68a2e15190712ad36c200d7ed782988d12fb51ac9ddf0366cea705843cc"}
INDEX_WORKER = previous.V3_SUMMARY / "train_index_execution.py"
INDEX_WORKER_SHA = "94d0afb55e3e8a2df8fcdadd99fbafdf2bd96276c80061955c0bc2d527bc5b7c"
OWNER = Path("C:/Users/pc/.codex/attachments/25edb646-f0e8-4591-88ea-badfea2d6552/Pasted text.txt")
PROFILE_PATH = previous.V3 / "source_profiles.jsonl"


def inputs():
    pins = previous.Pins()
    for name, sha in BLOCKER_PINS.items():
        pins.check(BLOCKER_DIR / name, sha)
    blocker = json.loads((BLOCKER_DIR / "c5a_blocker_evidence.json").read_bytes())
    allocation = pins.read(V1, V1_SHA)
    ids = allocation["ordered_allocation_recipe_ids"]
    require(allocation["solver_policy"] == POLICY and allocation["source_cap"] == CAP == 2 and len(ids) == len(set(ids)) == capacity.BUDGET
            and allocation["allocation"]["ordered_allocation_sha256"] == blocker["allocation"]["ordered_allocation_sha256"]
            == V1_ORDER == method.digest(method.compact(ids)), "V1 source or allocation digest changed")
    require(json.loads(method.compact(MARGINALS)) == allocation["marginals"], "GLOBAL marginal authority drift")
    for group in (blocker, allocation):
        for path, sha in group["input_sha256"].items():
            pins.check(Path(path), sha)
    for name, spec in allocation["outputs"].items():
        pins.check(review.OUTPUT / name, spec["sha256"])
    for name, sha in allocation["code"].items():
        pins.check(ROOT / name, sha)
    _, audit, _ = review.step4_inputs(pins)
    originals, train, dev, test, authority, pool, held, usable, meta = previous.inputs(pins)
    accepted, backups = review.import_review(review.queue_rows(review.checked_workbook(review.WORKBOOK)), audit, originals)
    require([{k: str(v) for k, v in r.items()} for r in accepted] == list(previous.csv_rows(review.OUTPUT / "accepted_canonical_sources.csv"))
            and len(accepted) == 9 and len(backups) == 24 and sorted(held) == allocation["preserved_pool_hold_ids"],
            "Accepted or held identity drift")
    pins.check(INDEX_WORKER, INDEX_WORKER_SHA)
    approved = {r["source_id"]: method.Source(r["source_id"], r["gold_label_id"], r["reviewed_canonical_text"]) for r in accepted}
    source_map = {**{s.source_id: s for s in usable}, **approved}
    require(len(source_map) == 3011 and not source_map.keys() & held.keys(), "Unexpected canonical pool population")
    for sid, s in source_map.items():
        require(s.label_id == originals[sid]["label_id"] and originals[sid]["split"] == "TRAIN", f"Source lineage drift: {sid}")
    refs = previous.held_out(pins, dev, test, meta)
    guard = CollisionGuard({**refs, RAW: [(f"train_{i:06d}", t) for i, t, _ in train],
              "CANONICAL_TRAIN": [(sid, r["label_normalized_text"]) for sid, r in pool.items()] + [(sid, s.canonical) for sid, s in approved.items()]})
    pins.check(OWNER, previous.aligned._sha(OWNER))
    return pins, blocker, allocation, source_map, approved, guard, originals, authority


def check_profile(row, source):
    require(row["source_id"] == source.source_id and row["label_id"] == source.label_id
            and row["canonical_sha256"] == source.canonical_sha256, "Step 3 profile source drift")


def baseline_replay(sources, original_ids):
    requested = defaultdict(list)
    with (previous.V3 / "capacity_witnesses.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            r = json.loads(line)
            if r["policy"] == POLICY:
                requested[r["source_id"], r["profile"]].append(r)
    recipes, offsets = {}, defaultdict(dict)
    with PROFILE_PATH.open("rb") as handle:
        offset = 0
        for line in handle:
            row = json.loads(line)
            sid, profile = row["source_id"], row["profile"]
            require(profile not in offsets[sid], "Repeated source/profile row")
            offsets[sid][profile] = offset
            offset += len(line)
            witnesses = requested.pop((sid, profile), ())
            if not witnesses:
                continue
            source = sources[sid]
            check_profile(row, source)
            wanted = {e["position_id"] for r in witnesses for e in r["edits"]}
            pos = {r["id"]: decode_position(r) for r in row["positions"] if r["id"] in wanted}
            for r in witnesses:
                recipe = replay(source, pos, r)
                require(recipe.id not in recipes, "Duplicate baseline witness")
                recipes[recipe.id] = recipe
    require(not requested and recipes.keys() == original_ids and len(recipes) == 5994, "Baseline replay identity mismatch")
    return recipes, offsets


def expansion_replay(approved, selected_ids):
    rules = c5_phase2.load_tc_abb(ROOT / "configs/perturbations", "v8")
    cfg = json.loads(next(r.candidate_config_json for r in rules if r.phenomenon == ABB.phenomenon))
    catalog = {r["mapping_id"]: r["canonical"] for r in cfg["candidate_scope"]["identities"]}
    require(len(catalog) == 692, "ABB authority catalog changed")
    frame = pd.DataFrame([(s.source_id, s.canonical, s.label_id) for s in approved.values()], columns=("source_id", "text", "label"))
    positions = defaultdict(list)
    for row in detect_mapping_candidates(frame, rules, text_col="text").itertuples(index=False):
        if row.phenomenon == ABB.phenomenon:
            s = approved[row.source_id]
            positions[row.source_id].append(geometry.lexical_position(s, row, coordinate_map(s.canonical)))
    for sid, rows in positions.items():
        geometry._check_lexical_components(approved[sid], ABB.id, rows, catalog)
    by_source = {sid: {r.id: r for r in method.consolidate(rows)} for sid, rows in positions.items()}
    recipes, confirmed = {}, set()
    for row in previous.csv_rows(review.OUTPUT / "regenerated_candidate_qa.csv"):
        if row["indexed"] != "1":
            continue
        sid, rid = row["source_id"], row["recipe_id"]
        witness = json.loads(row["witness"])
        recipe = replay(approved[sid], by_source[sid], {**witness, "quota_cell": [ABB.phenomenon, approved[sid].label_id, 1]})
        require(recipe.id == rid and recipe.rendered == row["rendered_text"] and rid not in recipes, "Expansion witness drift")
        recipes[rid] = recipe
        if row["selected"] == "1":
            confirmed.add(rid)
    require(confirmed == selected_ids and len(recipes) == 70, "Expansion index changed")
    return recipes


def render_check(r, source_map):
    source = source_map[r.source.source_id]
    require(source == r.source and r.k in (1, 2, 3) and r.profile in (method.PART1 if r.k == 1 else method.PART2), "Recipe profile or lineage drift")
    positions = tuple(e.position for e in r.edits)
    method._check_route(r.profile, positions)
    require(len({(p.start, p.end) for p in positions}) == r.k and method._compatible(positions), "Missing or overlapping physical edits")
    text = method._render(source, r.profile, r.edits)
    require(text == r.rendered and text != source.canonical, "Native renderer, canonical no-op or exact text drift")
    return method.digest(text)


def load_worker():
    spec = util.spec_from_file_location("c5a_pinned_v3_index_worker", INDEX_WORKER)
    worker = util.module_from_spec(spec)
    sys.modules[spec.name] = worker
    spec.loader.exec_module(worker)
    return worker


def screen_index(guard, occupancy, margins):
    """Screen every frozen edge by exact SHA, and capture all residual families."""
    possible, failures = defaultdict(dict), []
    counters = Counter()
    with (previous.V3 / "capacity_edges.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            sid, sha, cell = row["source_id"], row["rendered_sha256"], tuple(row["quota_cell"])
            counters["indexed_candidates_checked"] += 1
            hits = guard.exact_hashes.get(sha, ())
            if hits:
                details = tuple((corpus, target, "EXACT", corpus == RAW and target == sid) for corpus, target in hits)
                failures.append((row, details))
                for corpus in {c for c, _ in hits}:
                    counters[f"exact_{corpus}"] += 1
                raw_ids = [target for corpus, target in hits if corpus == RAW]
                if raw_ids:
                    counters["exact_raw_same_source"] += sid in raw_ids
                    counters["exact_raw_cross_source"] += any(target != sid for target in raw_ids)
            if occupancy.get(sid, 0) < CAP and all(q[value] > 0 for q, value in zip(margins, cell, strict=True)):
                possible[sid, cell][sha] = row["recipe_id"]
    require(counters["indexed_candidates_checked"] == 2094674, "Frozen index record count changed")
    return possible, failures, counters


def recover_indexed(possible, offsets, sources):
    worker = load_worker()
    result = {}
    with PROFILE_PATH.open("rb") as handle:
        for (sid, cell), indexed in sorted(possible.items()):
            source = sources[sid]
            specs = method.PART1 if cell[2] == 1 else method.PART2
            positions = []
            for profile in specs:
                if profile.phenomenon == cell[0]:
                    handle.seek(offsets[sid][profile.id])
                    row = json.loads(handle.readline())
                    check_profile(row, source)
                    require(row["profile"] == profile.id, "Profile locator changed")
                    positions.append((profile, tuple(decode_position(r) for r in row["positions"])))
            recovered, _ = worker.collect_cell(source, positions, cell[2], 64)
            require({sha: r.id for sha, r in recovered.items()} == indexed, f"Exact indexed family could not be replayed: {sid}/{cell}")
            result.update({r.id: r for r in recovered.values()})
    return result


def decision_row(rid, sid, cell, sha, scope, matches=(), retained_render_conflict=False):
    return dict(recipe_id=rid, source_id=sid, phenomenon=cell[0], label_id=cell[1], k=cell[2], rendered_sha256=sha,
                audit_scope=scope, exclusion="CORPUS_COLLISION" if matches else "FIXED_RENDER_DUPLICATE" if retained_render_conflict else "",
                exact_original_train=int(any(c == RAW and t == "EXACT" for c, _, t, _ in matches)),
                technical_only_original_train=int(any(c == RAW and t == "TECHNICAL_ONLY" for c, _, t, _ in matches)),
                raw_train_same_source=int(any(same for _, _, _, same in matches)),
                raw_train_cross_source=int(any(c == RAW and not same for c, _, _, same in matches)),
                match_details=method.compact([dict(corpus=c, target_id=target, match=t, self_original_train=same)
                                              for c, target, t, same in matches]))


def inspect_graph(graph, v1, new, retained, source_map, guard):
    fixed = {edge(r)[0] for r in retained}
    ledger, eligible = {}, []
    for rid, recipe in sorted(graph.items()):
        sha = render_check(recipe, source_map)
        scope = "V1_SELECTED" if rid in v1 else "STEP4_REVIEWED_INDEX" if rid in new else "STEP3_RESIDUAL_FAMILY"
        recorded = decision_row(rid, recipe.source.source_id, recipe.cell, sha, scope,
                                guard.check(recipe.rendered, recipe.source.source_id), rid not in v1 and sha in fixed)
        ledger[rid] = recorded
        if not recorded["exclusion"]:
            eligible.append(recipe)
    return ledger, eligible


def verify_materialization(recipes, source_map, guard):
    result, unique_render = {}, set()
    for r in recipes:
        sha = render_check(r, source_map)
        require(r.id not in result and sha not in unique_render and not guard.check(r.rendered, r.source.source_id), f"Final collision or duplication: {r.id}")
        result[r.id] = (sha, r.witness(), [e.position.footprint for e in r.edits], r.profile.route)
        unique_render.add(sha)
    return result


def write_text(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def reports(folder, stats, four, removed, added, axes, tests, data_pins, allocation_digest):
    write_text(folder / "collision_root_cause_report.md", ["# C5-A V2 · Root cause và phạm vi audit", "",
        "Step 3 kiểm tra recipe replay và giới hạn edge/source/cell nhưng chưa so rendered text với raw Original TRAIN. "
        "GLOBAL áp cap, uniqueness theo exact rendered SHA trong tập augmentation và quotas. Nó không tra cứu raw TRAIN. "
        "Review Import Step 4 lọc 70 candidate mới với raw TRAIN nhưng đưa 5.994 baseline witnesses vào solver nguyên trạng. "
        "V1 giữ bốn recipe vì chúng hoàn toàn replay được và thỏa các constraint lúc đó.", "",
        "- `src/data/c5_balanced_capacity.py:112` và `:143` lưu rendered SHA và cap/quota, chưa lọc corpus collision.",
        "- `scripts/c5a_recheck_reviewed_sources.py:134` và `:183` so novelty trên candidate mới, sau đó cộng các V1 baseline edges đã pin.",
        "- `src/data/c5a_allocation_repair.py:17` áp dụng guard dùng exact text và view kỹ thuật C5 trên toàn bộ graph được phép chọn của V2. Guard không đổi renderer hay tài nguyên.", "",
        f"Đã replay độc lập {len(four)} lỗi V1. Từng `rendered_sha256` khớp raw row SHA và match đúng source. "
        "Raw text trong references dùng cho loại collision. Các mục tiêu đã pin tiếp tục làm cơ sở sinh variant.", "",
        f"Exact SHA screening trên **{stats['indexed_candidates_checked']:,}** cạnh Step 3 frozen tìm thấy "
        f"**{stats['raw_exact_index']:,}** edge trùng raw TRAIN, gồm **{stats['exact_raw_same_source']:,}** same-source và "
        f"**{stats['exact_raw_cross_source']:,}** cross-source. Hai nhóm có thể giao nhau. "
        f"Lọc rộng thêm {stats['all_exact_index_collision_edges']:,} edge hit ít nhất một corpus, tính cả raw TRAIN.", "",
        f"Graph được phép chọn có **{stats['graph_candidates']:,}** candidate và được replay cùng kiểm tra exact/technical trên raw TRAIN, canonical pool, held-out và fixed rendered text. "
        f"Loại **{stats['graph_excluded']:,}**, còn **{stats['graph_valid']:,}** vượt guard. Graph gồm toàn bộ V1, 70 edge Step 4 đã review ở cấp canonical, "
        "và mọi family trong index Step 3 có source còn cap và cả ba marginal còn thiếu nếu giữ các V1 rows hợp lệ. "
        "Candidates ngoài graph được screen exact bằng SHA và nằm ngoài solver. Các recipe occurrences vượt cap 64 gốc nằm ngoài frozen index.", "",
        "Technical view C5 là NFC, xử lý CR/LF/tab, bỏ U+200B/U+FEFF và trim hai đầu. Không áp thêm near-duplicate hay semantic heuristic. "
        "Ledger `full_candidate_collision_audit.csv` giữ toàn bộ graph đã kiểm tra native. `excluded_collision_recipes.csv` giữ mọi edge bị loại trong graph cùng exact index hits ngoài graph."])
    write_text(folder / "c5a_v2_materialization_dryrun_qa.md", ["# C5-A V2 · Materialization dry-run", "", "**PASS**", "",
        f"Đã replay đủ **{stats['v2_rows']:,}** recipe trong bộ nhớ. Xác minh đúng text, canonical/source lineage, subtype, mapping/operator, original Unicode offsets và k. "
        f"Có {stats['used_sources']:,} source. Cap tối đa {CAP} trên toàn allocation.", "",
        "Zero duplicates trong rendered text. Zero exact/technical collision với Original TRAIN, canonical pool và frozen held-out DEV/TEST/C3. "
        "Sáu HOLD, 24 backup pending và hai recipe stale từ canonical cũ của `train_003213` nằm ngoài V2. "
        "Gold label giữ từ C1 TRAIN với `ASSUMED_LABEL_PRESERVATION` ở cấp variant.", "",
        f"V2 có {stats['retained']:,} recipe V1 và {len(added)} replacement. Loại {len(removed)} recipe. "
        f"Số source có usage count thay đổi là **{stats['changed_source_usage']}**. Quota của cả ba axes khớp `quota_deficits_v2.csv`."])
    write_text(folder / "reproducibility_report.md", ["# C5-A V2 · Reproducibility", "", "**PASS**", "",
        f"V1 ordered recipe ID digest `{V1_ORDER}`.", f"V2 ordered recipe ID digest `{allocation_digest}`.", "",
        "V2 sắp theo native key `(rendered SHA-256, source_id, quota_cell)`. Cùng compact UTF-8 JSON list như V1. "
        "Hai lượt residual GLOBAL đảo thứ tự V1 và candidate input, rồi so toàn bộ sorted recipe IDs. "
        "Hai lượt renderer xử lý xuôi/ngược cho cùng rendered hash, label, positions, footprint, route và binding metadata. "
        "Native GLOBAL trên graph chứng minh đã chọn cũng trả đủ cùng 6.012 IDs.", "",
        "Đối chiếu exact index families với SHA/recipe IDs frozen. Rehash input trước/sau và readback CSV/JSON. "
        "Digest V2 định danh allocation. Lượt này không tạo official TRAIN file."])
    write_text(folder / "qa_report.md", ["# C5-A V2 · QA", "", "**C5A_ALLOCATION_REPAIR_V2_QA_PASS**", "",
        f"- `{tests['summary']}` từ `{tests['command']}`.",
        f"- Reproduce {len(four)} lỗi V1, exact hash screen toàn Step 3 index, complete native graph audit và replay cả 6.012 row V2.",
        f"- Giữ {stats['retained']:,} recipe hợp lệ của V1. Vì 4 recipe gốc không hợp lệ, đây là mức retention tối đa. "
        f"Tối ưu source-usage đạt {stats['changed_source_usage']}. Tiebreak dùng tổng rank native key tăng dần sau khi cố định optimum.",
        "- Kiểm tra thứ tự đảo, source cap, marginals, candidate collision, subtype, Unicode offsets và unchanged authority PASS.",
        "- Scripts `scripts/c5a_repair_allocation_v2.py`, `src/data/c5a_allocation_repair.py`, `tests/test_c5a_allocation_repair.py`. "
        "Module persistent `CollisionGuard` dùng cho V2 và có thể tái sử dụng khi materialize official.",
        "- Semantics của variant vẫn là assumption theo contract."])
    write_text(folder / "next_gate_decision.md", ["# C5-A V2 · Gate", "", "**C5A_OFFICIAL_TRAIN_GENERATION_V2_READY**", "",
        "Allocation V2 đủ 6.012 rows ở mức dry-run, quota chính xác và zero forbidden collisions. "
        "Bước generation sau cần lấy selected recipe IDs và witness từ V2, kiểm tra lại guard trên exact native render và chỉ phát hành dataset sau QA của bước đó.", "",
        "Dataset chưa freeze. Lượt này xuất allocation và evidence, không xuất official TRAIN, inference hoặc fine-tune."])


def run(tests):
    require(not OUT.exists() and not REPORTS.exists(), "Repair V2 output already exists")
    pins, blocker, v1, sources, approved, guard, originals, authority = inputs()
    current = v1["ordered_allocation_recipe_ids"]
    expansion_ids = set(v1["selected_new_recipe_ids"])
    baseline, offsets = baseline_replay(sources, set(current) - expansion_ids)
    expansion = expansion_replay(approved, expansion_ids)
    selected = {rid: baseline[rid] if rid in baseline else expansion[rid] for rid in current}
    bad = {r["recipe_id"]: r for r in blocker["failures"]}
    found = {rid: guard.check(r.rendered, r.source.source_id) for rid, r in selected.items()}
    require({rid for rid, matches in found.items() if matches} == bad.keys(), "V1 collision membership differs from the four pinned failures")
    for rid, evidence in bad.items():
        r = selected[rid]
        sid = r.source.source_id
        require((RAW, sid, "EXACT", True) in found[rid] and originals[sid]["original_text"] == r.rendered
                and evidence["rendered_sha256"] == render_check(r, sources), f"V1 blocker does not reproduce: {rid}")
    retained = tuple(r for rid, r in selected.items() if rid not in bad)
    occupancy, missing = residuals(retained)
    families, index_bad, index_stats = screen_index(guard, occupancy, missing)
    recovered = recover_indexed(families, offsets, sources)
    graph = {**recovered, **expansion, **selected}
    audit, eligible = inspect_graph(graph, selected, expansion, retained, sources, guard)
    print(f"Index exact screen {index_stats['indexed_candidates_checked']:,}, graph native audit {len(graph):,}", flush=True)
    repaired = phased_fill(retained, eligible, selected)
    require(repaired is not None, f"Retention-first V2 graph infeasible. Residual marginals {missing}")
    final, objective = repaired
    reversed_run = phased_fill(tuple(reversed(retained)), reversed(eligible), dict(reversed(list(selected.items()))))
    final = sorted(final, key=edge)
    require(reversed_run is not None and objective == reversed_run[1]
            and [r.id for r in final] == [r.id for r in sorted(reversed_run[0], key=edge)], "Repair solver order dependence")
    require([r.id for r in final] == [r.id for r in capacity.solve_recipe_edges({edge(r): r for r in final}, POLICY)], "Native GLOBAL check disagrees")
    materialized = verify_materialization(final, sources, guard)
    require(materialized == verify_materialization(reversed(final), sources, guard), "Native dry-run order dependence")
    ids = [r.id for r in final]
    removed, added = set(current) - set(ids), set(ids) - set(current)
    require(removed == bad.keys() and len(added) == 4 and not removed & set(ids), "Unexpected V1 to V2 delta")
    stale = {rid for row in previous.csv_rows(review.OUTPUT / "canonical_change_ledger.csv") for rid in json.loads(row["invalidated_step4_recipe_ids"])}
    require(not stale & set(ids), "Stale canonical recipe leaked into V2")
    quotas = deficits(tuple(selected.values()), final)
    require(not any(r["deficit_after"] for r in quotas), "GLOBAL deficit after dry-run")
    v2_sha = method.digest(method.compact(ids))
    require(v2_sha != V1_ORDER, "V2 allocation still has V1 digest")
    allocation_rows, delta_rows = [], []
    for i, r in enumerate(final, 1):
        rid = r.id
        allocation_rows.append(dict(allocation_ordinal=i, recipe_id=rid, source_id=r.source.source_id, split="TRAIN",
             phenomenon=r.profile.phenomenon, label_id=r.source.label_id, k=r.k, profile=r.profile.id, operator=r.profile.operator,
             route=r.profile.route, source_sha256=originals[r.source.source_id]["source_hash"], canonical_sha256=r.source.canonical_sha256,
             rendered_sha256=materialized[rid][0], source_pool="STEP4_REVIEWED_EXPANSION" if r.source.source_id in approved else "STEP3_BASELINE",
             retention="REPLACEMENT" if rid in added else "RETAINED_V1", label_preservation=method.ASSUMPTION,
             witness=method.compact(materialized[rid][1]), footprints=method.compact(materialized[rid][2])))
    for status, recipes in (("REMOVED_ORIGINAL_TRAIN_COLLISION", [selected[r] for r in current if r in removed]),
                            ("ADDED_REPLACEMENT", [r for r in final if r.id in added])):
        for r in recipes:
            delta_rows.append(dict(status=status, recipe_id=r.id, source_id=r.source.source_id, phenomenon=r.profile.phenomenon,
                                   label_id=r.source.label_id, k=r.k, profile=r.profile.id, rendered_sha256=edge(r)[0]))
    excluded = {rid: row for rid, row in audit.items() if row["exclusion"]}
    for row, matches in index_bad:
        rid = row["recipe_id"]
        if rid not in audit:
            excluded[rid] = decision_row(rid, row["source_id"], row["quota_cell"], row["rendered_sha256"], "STEP3_WIDE_EXACT_ONLY", matches)
    stats = {**dict(index_stats), "raw_exact_index": index_stats[f"exact_{RAW}"], "all_exact_index_collision_edges": len(index_bad),
        "graph_candidates": len(audit), "graph_excluded": len(audit)-len(eligible), "graph_valid": len(eligible),
        "graph_exact_raw": sum(r["exact_original_train"] for r in audit.values()),
        "graph_technical_only_raw": sum(r["technical_only_original_train"] for r in audit.values()),
        "excluded_ledger_rows": len(excluded), "retained": len(current)-len(removed), "v2_rows": len(ids), "changed_source_usage": objective,
        "changed_recipe_source_ids": sorted({r["source_id"] for r in delta_rows}), "used_sources": len({r.source.source_id for r in final})}
    marginal_counts = [{value: sum(r.cell[i]==value for r in final) for value in q} for i,q in enumerate(MARGINALS)]
    print(f"Repair PASS {len(ids)}/6012, retained {stats['retained']}, changed source usage {objective}", flush=True)
    with TemporaryDirectory(prefix="c5a-repair-v2-", dir=OUT.parent) as staging:
        stage = Path(staging) / "interim"; stage.mkdir()
        report_stage = Path(staging) / "reports"; report_stage.mkdir()
        for filename, rows in (("full_candidate_collision_audit.csv", list(audit.values())),
                               ("excluded_collision_recipes.csv", list(excluded.values())), ("allocation_v1_v2_diff.csv", delta_rows),
                               ("c5a_global_allocation_v2.csv", allocation_rows), ("quota_deficits_v2.csv", quotas)):
            previous.write_csv(stage / filename, rows)
        reports(report_stage, stats, bad, removed, added, marginal_counts, tests, pins, v2_sha)
        pins.check_again()
        files = {str(target / p.name): {"bytes": p.stat().st_size, "sha256": previous.aligned._sha(p)}
                 for folder,target in ((stage,OUT),(report_stage,REPORTS)) for p in sorted(folder.iterdir())}
        manifest = dict(schema="c5a-global-allocation-repair-v2", date_asia_saigon="2026-11-21", status="C5A_ALLOCATION_REPAIR_V2_QA_PASS",
            next_gate="C5A_OFFICIAL_TRAIN_GENERATION_V2_READY", owner_go={"source":"Owner pasted task section 0", "sha256":pins.files[OWNER]},
            original_train=authority["splits"]["train"], v1_sha=V1_ORDER, allocation_v2_sha256=v2_sha,
            order="ascending native edge key (rendered SHA256, source ID, quota cell)", ordered_v1_recipe_ids=current,
            ordered_allocation_recipe_ids=ids, v1_blocker_recipe_ids=sorted(bad), removed_recipe_ids=sorted(removed), added_recipe_ids=sorted(added),
            stats=stats, solver=dict(policy=POLICY, phase="fix eligible V1, minimize changed source usage, minimize sum of native edge ranks",
                 quotas=marginal_counts, budget=capacity.BUDGET, cap=CAP, scipy=version("scipy")),
            label_preservation=method.ASSUMPTION, git_head=previous.git("rev-parse","HEAD"), git_branch=previous.git("branch","--show-current"),
            source_profiles_sha256=pins.files[PROFILE_PATH], resource_pins=json.loads((previous.V3/"manifest.json").read_bytes())["resource_pins"],
            input_sha256={str(p): s for p,s in sorted(pins.files.items())}, tests=tests,
            code={p:previous.aligned._sha(ROOT/p) for p in ("scripts/c5a_repair_allocation_v2.py","src/data/c5a_allocation_repair.py","tests/test_c5a_allocation_repair.py")}, outputs=files)
        (stage / "c5a_allocation_v2_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        require(json.loads((stage / "c5a_allocation_v2_manifest.json").read_bytes())["ordered_allocation_recipe_ids"] == ids, "Allocation manifest readback failed")
        stage.rename(OUT)
        report_stage.rename(REPORTS)
    print(v2_sha, stats, flush=True)


if __name__ == "__main__":
    args = ("-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_c5a_allocation_repair.py",
            "tests/test_c5a_recheck_reviewed_sources.py", "tests/test_c5a_source_expansion.py", "tests/test_c5_c3_aligned.py", "tests/test_c5_balanced_capacity.py")
    result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding="utf8")
    if result.returncode:
        sys.exit(result.stdout + result.stderr)
    print(result.stdout.splitlines()[-1], flush=True)
    run({"command": "python " + " ".join(args), "summary": result.stdout.splitlines()[-1]})
