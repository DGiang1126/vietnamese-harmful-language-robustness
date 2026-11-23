"""Versioned B2 evidence, with no materialized training text in the outputs."""
from collections import Counter
import csv
from itertools import product
import json
from pathlib import Path
import platform
import shutil
import subprocess
from tempfile import TemporaryDirectory

import scipy

from scripts import c5b_plan_targeted_capacity as plan
from src.data.c5a_source_expansion import edge, method, require

SCENARIOS = {"S0": "EXACT_C5A_SOURCE_COUNTS", "S1": "SAME_ACCEPTED_CANONICAL_POOL"}
AXES = ("PHENOMENON", "LABEL", "K")
LABEL_STATUS = method.ASSUMPTION


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    with path.open(encoding="utf-8", newline="") as stream:
        actual = list(csv.DictReader(stream))
    require(actual == [{key: str(value) for key, value in row.items()} for row in rows], f"CSV readback mismatch {path.name}")


def write_json(path, data):
    expected = method.compact(data)
    path.write_bytes((expected + "\n").encode("utf-8"))
    require(method.compact(json.loads(path.read_bytes())) == expected, f"JSON readback mismatch {path.name}")


def write_md(path, lines):
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def metric_key(axis, key):
    return plan.LABELS[key] if axis == "LABEL" else f"k{key}" if axis == "K" else key


def scenario_record(name, recipes, reference, edges, counts):
    usage = plan.targeted.usage(recipes)
    selected_ids = set(plan.targeted.ordered_ids(recipes))
    base_ids = set(plan.targeted.ordered_ids(reference))
    base = plan.targeted.usage(reference)
    active = [e for e in edges if name == "S1" or e[1] in base]
    actual = plan.targeted.axes(recipes)
    deficits = plan.targeted.deficits(recipes, plan.MARGINALS)
    full = len(recipes) == plan.capacity.BUDGET
    return dict(scenario=name, policy=SCENARIOS[name], status="FEASIBLE" if full else "SCOPED_GRAPH_SHORT",
                selected=len(recipes), deficit=plan.capacity.BUDGET - len(recipes), unique_sources=len(usage),
                eligible_graph_sources=len({key[1] for key in active}), graph_edges=len(active),
                corpus_excluded_frozen_index_exact=counts["index_exact_excluded"],
                corpus_excluded_native_guard=counts["native_guard_excluded"], maximum_source_usage=max(usage.values(), default=0),
                sources_used_once=sum(n == 1 for n in usage.values()), sources_used_twice=sum(n == 2 for n in usage.values()),
                shared_c5a_sources=len(usage.keys() & base.keys()), c5a_only_sources=len(base.keys() - usage.keys()),
                c5b_only_sources=len(usage.keys() - base.keys()), changed_source_counts=sum(usage[sid] != base[sid] for sid in usage.keys() | base.keys()),
                shared_recipe_ids=len(selected_ids & base_ids), new_accepted_sources_required=0 if full else "UNDETERMINED",
                unresolved_source_review_dependency="NONE" if full else "UNDETERMINED",
                binding_shortage="NONE" if full else "BOUNDED_GRAPH_SHORT_EXHAUSTIVE_DIAGNOSIS_NEEDED",
                phenomenon=method.compact(actual[0]), label=method.compact(actual[1]), severity=method.compact(actual[2]),
                phenomenon_deficits=method.compact(deficits[0]), label_deficits=method.compact(deficits[1]),
                severity_deficits=method.compact(deficits[2]), deterministic_solver_replay="PASS")


def quota_rows(baseline, scenarios, edges):
    c5a = plan.targeted.axes(baseline)
    observed = {name: plan.targeted.axes(recipes) for name, recipes in scenarios.items()}
    graph = list(edges.values())
    graph_counts = plan.targeted.axes(graph)
    by_cell = {name: Counter(r.cell for r in recipes) for name, recipes in {"C5A": baseline, **scenarios}.items()}
    edge_cells = Counter(key[2] for key in edges)
    edge_sources = Counter(cell for _, cell in {(key[1], key[2]) for key in edges})
    rows = []
    for idx, (axis, quotas) in enumerate(zip(AXES, plan.MARGINALS, strict=True)):
        for key, quota in quotas.items():
            s0, s1 = (observed[name][idx][key] for name in SCENARIOS)
            rows.append(dict(row_type="MARGINAL", axis=axis, quota_key=metric_key(axis, key), phenomenon="", label="", k="",
                             approved_quota=quota, c5a_frozen=c5a[idx][key], s0_selected=s0, s1_selected=s1,
                             s0_deficit=quota-s0, s1_deficit=quota-s1, graph_edges=graph_counts[idx][key],
                             graph_distinct_sources=len({sid for _, sid, cell in edges if cell[idx] == key})))
    for cell in product(*plan.MARGINALS):
        ph, label, k = cell
        rows.append(dict(row_type="JOINT_OBSERVED", axis="PHENOMENON_LABEL_K", quota_key="", phenomenon=ph,
                         label=plan.LABELS[label], k=k, approved_quota="", c5a_frozen=by_cell["C5A"][cell],
                         s0_selected=by_cell["S0"][cell], s1_selected=by_cell["S1"][cell], s0_deficit="",
                         s1_deficit="", graph_edges=edge_cells[cell], graph_distinct_sources=edge_sources[cell]))
    return rows


def candidate_rows(admitted, exclusions, edges, scenarios):
    chosen = {name: set(plan.targeted.ordered_ids(rows)) for name, rows in scenarios.items()}
    active = {r.id for r in edges.values()}
    for rid, recipe in admitted.items():
        require(rid == recipe.id, "Candidate ID drift")
    rows = [repair_row(recipe) for recipe in admitted.values()] + exclusions
    require(len({row["recipe_id"] for row in rows}) == len(rows), "Duplicate candidate audit recipe ID")
    return [{**row, "native_profile": admitted[rid].profile.id if rid in admitted else "",
             "native_operator": admitted[rid].profile.operator if rid in admitted else "",
             "native_subtype": plan.targeted.recipe_subtype(admitted[rid]) if rid in admitted else "",
             "guard_disposition": "EXCLUDED" if row["exclusion"] else "PASS",
             "technical_guard": ("NOT_NEEDED_EXACT_REJECT" if row["audit_scope"] == "FROZEN_INDEX_EXACT"
                                 else "FAIL" if row["exclusion"] else "PASS"),
             "solver_edge": int(rid in active), "s0_selected": int(rid in chosen["S0"]), "s1_selected": int(rid in chosen["S1"]),
             "label_preservation": LABEL_STATUS if rid in admitted else "", "variant_semantic_status": "UNVERIFIED" if rid in admitted else ""}
            for row in sorted(rows, key=lambda r: r["recipe_id"]) for rid in (row["recipe_id"],)]


def repair_row(recipe):
    sha, sid, cell = edge(recipe)
    return plan.repair.decision_row(recipe.id, sid, cell, sha, "NATIVE_GUARD_ADMITTED")


def allocation_rows(selected, originals, replay, c5a_ids):
    ordered = sorted(selected, key=edge)
    return [dict(allocation_ordinal=i, recipe_id=r.id, source_id=r.source.source_id,
                 original_train_row_index=originals[r.source.source_id]["source_row_index"], split="TRAIN",
                 original_source_hash=originals[r.source.source_id]["source_hash"],
                 canonical_sha256=r.source.canonical_sha256, gold_label_id=r.source.label_id,
                 gold_label=plan.LABELS[r.source.label_id], phenomenon=r.profile.phenomenon, k=r.k,
                 profile=r.profile.id, operator=r.profile.operator, route=r.profile.route, subtype=plan.targeted.recipe_subtype(r),
                 rendered_sha256=replay[r.id][0], witness=method.compact(replay[r.id][1]), footprints=method.compact(replay[r.id][2]),
                 same_recipe_as_c5a=int(r.id in c5a_ids), label_preservation=LABEL_STATUS, variant_semantic_status="UNVERIFIED")
            for i, r in enumerate(ordered, 1)]


def contract_report(folder):
    write_md(folder / "c5b_scientific_allocation_contract.md", [
        "# C5-B Gate B2 — Scientific allocation contract", "", "Owner scientific acceptance is **CONFIRMED** by the Gate B2 request.", "",
        "| Rank | DEV Part 1 PRIMARY phenomenon | Mean signed Macro-F1 drop | Targeted rows |", "|---:|---|---:|---:|",
        *(f"| {i} | {name} | +{drop} | {quota} |" for i, (name, (drop, quota)) in enumerate(plan.PRIMARY.items(), 1)), "",
        "The frozen balanced sensitivity Top 3 is Obfuscation, Teencode, Missing Diacritics. The PRIMARY Keyboard Error–Teencode gap is approximately 0.002345 Macro-F1. These numerical comparisons carry no significance claim. Part 2 is supplementary. Allocation used DEV Part 1 PRIMARY only.", "",
        "C5-A and C5-B share frozen Original TRAIN (24,048 rows), augmentation budget 6,012, CLEAN/OFFENSIVE/HATE quotas 4,972/401/639, k1/k2/k3 quotas 3,607/1,804/601, and cap 2 per source per strategy. They also share approved profiles, rule versions, inherited gold labels, collision policy, and the subsequent training and evaluation contract. The approved treatment is the change in phenomenon totals. The shared Step 3 V3 TRAIN profile authority includes C5-specific profiles. For example, MERGE_ANY_SPACE_v1 is an explicit C5 profile for k2/k3 and retains its own identity.", "",
        f"- [Actual DEV scoring report]({plan.RANKING_URL}) SHA-256 `{plan.RANKING_SHA}`.",
        f"- C5-A frozen manifest SHA-256 `{plan.RELEASE_SHA}`.",
        f"- C5-A frozen augmented CSV SHA-256 `{plan.freeze.CSV_SHA}`.",
        f"- Original C1 TRAIN CSV SHA-256 `{plan.freeze.RAW_SHA}`.",
    ])


def feasibility_reports(folder, records, counts, selected_name, digest, wide, tests, edges, selected, pins):
    chosen = records[selected_name]
    table = ["| Scenario | Feasible rows | Deficit | Unique sources | Shared with C5-A | Changed usage counts | Graph edges |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name, record in records.items():
        table.append(f"| {name} | {record['selected']} | {record['deficit']} | {record['unique_sources']} | "
                     f"{record['shared_c5a_sources']} | {record['changed_source_counts']} | {record['graph_edges']} |")
    if records["S1"]["deficit"] == 0:
        table.append("| S2 | Not required | — | — | — | — | — |")
    scope = ("all indexed phenomenon/k families of approved baseline sources" if wide else
             "indexed Top 3 families at each C5-A source's observed k values and indexed families of uncapped unused accepted baseline sources")
    write_md(folder / "c5b_capacity_feasibility_report.md", [
        "# C5-B Targeted capacity feasibility", "", *table, "",
        f"{selected_name} provides the allocation witness. It shares {chosen['shared_c5a_sources']:,} C5-A sources and has "
        f"{chosen['changed_source_counts']:,} usage-count differences. Its per-source usage histogram is "
        f"{chosen['sources_used_once']:,} sources used once and {chosen['sources_used_twice']:,} used twice. "
        f"The same recipe IDs recur in {chosen['shared_recipe_ids']:,}/{plan.capacity.BUDGET:,} rows.", "",
        "The authority has 3,011 accepted TRAIN sources, including nine accepted Step 4 expansion sources. Six historical HOLD sources and 24 review-pending backups remain outside it.", "",
        f"The deterministic witness graph combines the 6,012 frozen C5-A recipes, the reviewed Step 4 index, and {scope}. "
        "Each inspected indexed profile/source/k contributed up to two distinct guarded alternatives within the first 128 native recipe yields. "
        "Full feasibility follows from the 6,012-row witness and the 6,012-row quota ceiling. Exhaustive counts of alternatives for unselected families were outside this witness search.", "",
        f"Exact SHA screening checked {counts['index_rows_screened_exact']:,} frozen edges and rejected {counts['index_exact_excluded']:,}. "
        f"Native exact and technical-normalized screening rejected {counts['native_guard_excluded']:,} additional candidates before solver admission. "
        f"The final graph has {len(edges):,} edges. Globally identical rendered hashes share a capacity of one.", "",
        "The quota CSV reports each hard marginal and all 63 observed intersections. Joint-cell counts can differ between C5-A and C5-B, even with matched sources. Per-source counts, total severity and label distributions are controlled independently of those intersections. "
        "Meaning and gold-label preservation of individual recipes remain unverified. Both strategies use the same inherited-label assumption.", "",
        f"Ordered allocation recipe ID digest `{digest}`.",
    ])
    write_md(folder / "c5b_materialization_dry_run_qa.md", [
        "# C5-B native materialization dry-run", "",
        f"**PASS** for {len(selected):,} recipes of scenario {selected_name}. Each recipe was materialized in memory in both input orders. "
        "Recipe IDs, exact text hashes, witness bindings, physical offsets, footprints and routes were identical. "
        "All recipes replayed on accepted canonical TRAIN identities and inherited the frozen C1 TRAIN label.", "",
        "The native renderer checked exact original slices, distinct non-overlapping physical positions, profile and route constraints, sentence-level render validity, and the correct family for k. "
        "The pinned resource and method files were rehashed after dry-run. The guard found zero exact or technical-normalized collisions with Original TRAIN, canonical TRAIN or the frozen held-out references. "
        "Rendered hashes were unique and all target marginals, cap 2 and the selected scenario's source constraints passed.", "",
        f"Ordered allocation recipe ID digest `{digest}`. The persisted candidate CSV contains replay evidence and hashes.",
    ])
    write_md(folder / "c5b_qa_report.md", [
        "# C5-B Gate B2 QA", "", "| Check | Result |", "|---|---|",
        "| DEV Part 1 identity, SHA-256, PRIMARY ranking and sensitivity caveat | PASS |",
        "| C5-A frozen inventory, exact byte equality and dataset lineage | PASS |",
        f"| Read-only source, authority, resource and method pins rehashed | PASS ({len(pins.files)}) |",
        "| Corpus collision screening before graph admission | PASS |",
        "| S0 and S1 reverse-order deterministic solver replay | PASS |",
        "| Full native dry-run and reverse materialization | PASS |",
        "| Source cap, selected-source authority and exact marginals | PASS |",
        "| CSV and JSON round-trip plus output checksums | PASS |",
        "| Variant-level semantic validity | UNVERIFIED |", "", "```text", tests.strip(), "```",
    ])
    write_md(folder / "next_gate_decision.md", [
        "# Next gate decision", "", f"- `{plan.PASS}`", f"- `{plan.FULL}`", f"- `{plan.PENDING}`", "",
        f"Scenario {selected_name} is the accepted-source technical witness for the next Owner decision. Its 6,012 recipe IDs are pinned by `{digest}`.", "",
        "No further canonical review is required for this allocation. Official TRAIN generation requires a separate Owner GO against this allocation digest and manifest.",
    ])


def publish(ranking, pins, gen, sources, originals, baseline, edges, admitted, exclusions, counts, scenarios,
            selected_name, replay, wide, tests):
    baseline_usage = plan.targeted.usage(baseline)
    use = {name: plan.targeted.usage(rows) for name, rows in scenarios.items()}
    selected = scenarios[selected_name]
    records = {name: scenario_record(name, rows, baseline, edges, counts) for name, rows in scenarios.items()}
    ids = plan.targeted.ordered_ids(selected)
    digest = method.digest(method.compact(ids))
    allocation = allocation_rows(selected, originals, replay, set(plan.targeted.ordered_ids(baseline)))
    require([r["recipe_id"] for r in allocation] == ids and len(set(ids)) == len(replay) == len(allocation) == plan.capacity.BUDGET,
            "Allocation output cardinality or order drift")
    require({r["rendered_sha256"] for r in allocation} == {row[0] for row in replay.values()}, "Allocation output hash drift")
    with TemporaryDirectory(dir=plan.DATA.parent, prefix=".c5b-b2-") as dtmp, TemporaryDirectory(dir=plan.REPORTS.parent, prefix=".c5b-b2-") as rtmp:
        data, reports = Path(dtmp) / plan.RUN, Path(rtmp) / plan.RUN
        data.mkdir()
        reports.mkdir()
        ranking_copy = data / "c5b_dev_part1_primary_and_sensitivity.json"
        shutil.copyfile(ranking, ranking_copy)
        require(plan.freeze.sha(ranking_copy) == plan.RANKING_SHA, "Ranking evidence copy SHA mismatch")
        write_csv(data / "c5b_candidate_eligibility_audit.csv", candidate_rows(admitted, exclusions, edges, scenarios))
        write_csv(data / "c5b_phenomenon_label_severity_quotas.csv", quota_rows(baseline, scenarios, edges))
        write_csv(data / "c5b_c5a_source_overlap_report.csv", [
            dict(source_id=sid, split="TRAIN", gold_label_id=sources[sid].label_id, canonical_sha256=sources[sid].canonical_sha256,
                 c5a_count=baseline_usage[sid], s0_count=use["S0"][sid], s1_count=use["S1"][sid],
                 s0_delta=use["S0"][sid]-baseline_usage[sid], s1_delta=use["S1"][sid]-baseline_usage[sid]) for sid in sorted(sources)])
        write_csv(reports / "c5b_scenario_comparison.csv", list(records.values()))
        path = data / "c5b_targeted_allocation_candidate.csv"
        write_csv(path, allocation)
        resources = plan.generation.profile_resources({"resource_pins": gen["resource_pins"], "method_pins": gen["method_pins"]}, pins, allocation)
        require({r["profile"] for r in allocation} == set(resources), "Selected resource profile coverage drift")
        write_json(data / "c5b_targeted_allocation_manifest.json", dict(
            schema="c5b-targeted-capacity-allocation-v1", status="DRY_RUN_ONLY", scenario=selected_name, count=len(ids),
            policy=plan.POLICY, source_cap=plan.CAP, marginals=plan.MARGINALS, ordered_recipe_ids=ids,
            ordered_recipe_ids_sha256=digest, ordered_witness_rows_sha256=method.digest(method.compact(allocation)),
            csv_sha256=plan.freeze.sha(path), c5a_reference_allocation_sha256=plan.generation.ALLOCATION_SHA,
            selected_source_usage=use[selected_name], profile_resources=resources,
            label_preservation=LABEL_STATUS, variant_semantic_status="UNVERIFIED"))
        contract_report(reports)
        feasibility_reports(reports, records, counts, selected_name, digest, wide, tests, edges, selected, pins)
        checkout = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=plan.ROOT, text=True).strip()
        code = [Path(plan.__file__), Path(__file__), Path(plan.targeted.__file__), *(plan.ROOT / "tests" / name for name in plan.QA_TESTS)]
        inventory = {str((target / item.name).relative_to(plan.ROOT)).replace("\\", "/"):
                     {"sha256": plan.freeze.sha(item), "bytes": item.stat().st_size}
                     for folder, target in ((data, plan.DATA), (reports, plan.REPORTS)) for item in sorted(folder.iterdir())}
        manifest = dict(schema="c5b-targeted-capacity-b2-v1", status=plan.PASS, capacity=plan.FULL, next_gate=plan.PENDING,
                        ranking={"url": plan.RANKING_URL, "sha256": plan.RANKING_SHA, "primary_top3": plan.TOP3,
                                 "sensitivity_top3": plan.SENSITIVITY, "owner_scientific_acceptance": "CONFIRMED"},
                        original_train_rows=len(originals), accepted_sources=len(sources), hold_sources=6, review_pending_backups=24,
                        reference_frozen_manifest_sha256=plan.RELEASE_SHA, reference_frozen_csv_sha256=plan.freeze.CSV_SHA,
                        graph_counts=counts, graph_scope="WIDE" if wide else "TARGETED_K_AND_C5A_BASE", native_search_yield_limit=128,
                        native_edges_per_profile_source_k=2, scenarios={**records, "S2": {"status": "NOT_REQUIRED"}},
                        selected_scenario=selected_name, selected_ordered_recipe_ids_sha256=digest, source_cap=plan.CAP,
                        marginals=plan.MARGINALS, variant_semantic_status="UNVERIFIED", input_sha256={str(p): s for p, s in pins.files.items()},
                        code_sha256={p.relative_to(plan.ROOT).as_posix(): plan.freeze.sha(p) for p in code},
                        outputs=inventory, git_head=checkout, python=platform.python_version(), scipy=scipy.__version__,
                        reproduction_command="python -B -X utf8 scripts/c5b_plan_targeted_capacity.py --ranking-report <verified-scoring-json>",
                        tests=tests.strip())
        manifest_path = reports / "c5b_capacity_manifest.json"
        write_json(manifest_path, manifest)
        manifest_sha = plan.freeze.sha(manifest_path)
        require(not plan.DATA.exists() and not plan.REPORTS.exists(), "Evidence destination appeared during computation")
        data.rename(plan.DATA)
        reports.rename(plan.REPORTS)
        for rel, info in inventory.items():
            path = plan.ROOT / rel
            require(path.stat().st_size == info["bytes"] and plan.freeze.sha(path) == info["sha256"], f"Published checksum mismatch {rel}")
        require(plan.freeze.sha(plan.REPORTS / manifest_path.name) == manifest_sha, "Published manifest changed")
    print(f"Allocation digest {digest}\nCapacity manifest SHA-256 {manifest_sha}", flush=True)
