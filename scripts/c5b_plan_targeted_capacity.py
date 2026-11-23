"""C5-B Gate B2 authority verification, allocation and evidence-only dry-run."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import islice
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5a_freeze_official_train_v1 as freeze
from scripts import c5a_generate_official_train_v2 as generation
from scripts import c5a_repair_allocation_v2 as repair
from src.data import c5b_targeted_capacity as targeted
from src.data.c5a_source_expansion import CAP, POLICY, capacity, decode_position, edge, method, require

RUN = "20261121_c5b_targeted_capacity_v1"
DATA = ROOT / "data/interim/c5_coverage" / RUN
REPORTS = ROOT / "results/c5" / RUN
OWNER = Path("C:/Users/pc/.codex/attachments/a3be52f5-a6ac-4f26-9c9d-ee6e181d9a24/Pasted text.txt")
RANKING_SHA = "c649ff01dddfe01fca8175fa6f6e568a2eaf067786271ec3456f7dca3960eb86"
RANKING_URL = "https://drive.google.com/file/d/1MaEMo6crBh7NvYYLE85wrqfPO7GNnCju/view"
RELEASE_SHA = "5d4320b7176aa0040ace6b6fe9946357631def20868021c53cf3e4d6eb30ee1c"
PRIMARY = {
    "obfuscation": ("0.056277", 1503), "keyboard_error": ("0.027480", 1143),
    "teencode": ("0.025135", 962), "spacing_manipulation": ("0.018800", 601),
    "missing_diacritics": ("0.017646", 601), "abbreviation": ("0.014198", 601),
    "elongation": ("0.003259", 601),
}
TOP3 = tuple(PRIMARY)[:3]
SENSITIVITY = ("obfuscation", "teencode", "missing_diacritics")
MARGINALS = ({p: n for p, (_, n) in PRIMARY.items()}, capacity.LABEL_TOTALS, capacity.K_TOTALS)
LABELS = {0: "CLEAN", 1: "OFFENSIVE", 2: "HATE"}
INDEX = repair.previous.V3 / "capacity_edges.jsonl"
QA_TESTS = ("test_c5b_targeted_capacity.py", "test_c5a_freeze_official_train.py",
            "test_c5a_allocation_repair.py", "test_c5a_official_train.py", "test_c5_c3_aligned.py",
            "test_c5_balanced_capacity.py")
PASS = "C5B_GATE_B2_QA_PASS"
FULL = "C5B_TARGETED_CAPACITY_6012_OF_6012"
PENDING = "C5B_OFFICIAL_GENERATION_APPROVAL_PENDING"


def verify_ranking(doc):
    require(doc["schema"] == "c5b-dev-part1-evaluation-readonly-v1"
            and doc["scope"] == "DEV_PART1_PRIMARY_AND_FROZEN_BALANCED_SENSITIVITY"
            and doc["source_balanced"] is True and doc["part1_matched_groups_per_model"] == 13254
            and doc["sensitivity_matched_groups_per_model"] == 1824, "DEV ranking scope drift")
    primary, sensitivity = (doc["results"][name] for name in ("primary", "sensitivity"))
    ranks = primary["ranking"]
    values = [(row["phenomenon_id"], f'{float(Fraction(row["mean_signed_drop_exact"])):.6f}') for row in ranks]
    require(values == [(p, d) for p, (d, _) in PRIMARY.items()]
            and [row["rank"] for row in ranks] == list(range(1, 8))
            and tuple(primary["top3"]) == TOP3 and tuple(sensitivity["top3"]) == SENSITIVITY,
            "Approved ranking or sensitivity caveat differs")
    gap = Fraction(ranks[1]["mean_signed_drop_exact"]) - Fraction(ranks[2]["mean_signed_drop_exact"])
    require(f"{float(gap):.6f}" == "0.002345", "PRIMARY rank 2–3 gap differs")
    require(CAP == 2 and all(sum(q.values()) == capacity.BUDGET for q in MARGINALS), "Quota total drift")


def inputs(ranking):
    require(freeze.sha(ranking) == RANKING_SHA, "DEV Part 1 ranking SHA-256 mismatch")
    verify_ranking(json.loads(ranking.read_bytes()))
    require(freeze.sha(freeze.RELEASE / freeze.MANIFEST) == RELEASE_SHA, "C5-A frozen manifest SHA-256 mismatch")
    verified = freeze.input_check()
    pins, gen, specs, sources, originals, _, _, guard = verified
    release = freeze.verify_release(freeze.RELEASE, verified)
    require(len(originals) == 24048 and len(sources) == 3011, "TRAIN identity count drift")
    for name, info in release["release_files"].items():
        pins.check(freeze.RELEASE / name, info["sha256"])
    pins.check(freeze.RELEASE / freeze.MANIFEST, RELEASE_SHA)
    pins.check(freeze.RELEASE / freeze.SUMS, "001f27b55873f2531f135c0821bd8aa04f966dee9ded3bdc62b11da4adcd3dbe")
    pins.check(ranking, RANKING_SHA)
    pins.check(OWNER, freeze.sha(OWNER))
    approved = {row["source_id"]: sources[row["source_id"]] for row in specs if row["source_pool"] == "STEP4_REVIEWED_EXPANSION"}
    require(len(approved) == 9, "Accepted expansion authority drift")
    require(INDEX in pins.files and repair.PROFILE_PATH in pins.files, "Missing frozen index/profile pins")
    return pins, gen, specs, sources, originals, guard, approved


def reference_recipes(specs, sources, approved, guard):
    bound = generation.bind_all(specs, sources, approved)
    baseline = []
    for row in specs:
        source, profile = sources[row["source_id"]], method.PROFILES[row["profile"]]
        edits = bound[row["recipe_id"]]
        recipe = method.Recipe(source, profile, edits, method._render(source, profile, edits))
        require(recipe.id == row["recipe_id"] and method.digest(recipe.rendered) == row["rendered_sha256"],
                f"Frozen C5-A recipe mismatch {row['recipe_id']}")
        baseline.append(recipe)
    repair.verify_materialization(baseline, sources, guard)
    usage = targeted.usage(baseline)
    require(len(usage) == 3010 and len(baseline) == 6012 and max(usage.values()) == 2, "C5-A frozen usage drift")
    return baseline


def screen_index(guard, scope):
    families, exclusions, counts = defaultdict(dict), [], Counter()
    with INDEX.open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            sha, sid, cell = row["rendered_sha256"], row["source_id"], tuple(row["quota_cell"])
            counts["index_rows_screened_exact"] += 1
            matches = guard.exact_hashes.get(sha, ())
            if matches:
                counts["index_exact_excluded"] += 1
                hits = [(corpus, target, "EXACT", corpus == "ORIGINAL_TRAIN" and target == sid)
                        for corpus, target in matches]
                exclusions.append(repair.decision_row(row["recipe_id"], sid, cell, sha, "FROZEN_INDEX_EXACT", hits))
            elif (sid, cell[0], cell[2]) in scope:
                families[sid, cell][sha] = row["recipe_id"]
                counts["scoped_index_rows_after_exact_screen"] += 1
    require(counts["index_rows_screened_exact"] == 2094674, "Frozen recipe index row count drift")
    return families, exclusions, counts


def recover_candidates(families, sources, guard, baseline):
    """Stream relevant native profiles and retain up to two guarded edges per profile/source/k."""
    wanted = defaultdict(list)
    for sid, cell in families:
        ph, label, k = cell
        require(sources[sid].label_id == label, f"Frozen index label drift {sid}")
        for profile in method.PART1 if k == 1 else method.PART2:
            if profile.phenomenon == ph:
                wanted[sid, profile.id].append(cell)
    accepted, rejected, counts = {}, {}, Counter()
    baseline_ids = {r.id for r in baseline}
    with repair.PROFILE_PATH.open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            sid, pid = row["source_id"], row["profile"]
            cells = wanted.pop((sid, pid), ())
            if not cells:
                continue
            source, profile = sources[sid], method.PROFILES[pid]
            repair.check_profile(row, source)
            positions = tuple(decode_position(p) for p in row["positions"])
            for cell in cells:
                indexed, kept = families[sid, cell], 0
                for recipe in islice(method.iter_train_recipes(source, profile, positions, cell[2]), 128):
                    sha = method.digest(recipe.rendered)
                    if sha not in indexed or indexed[sha] != recipe.id or recipe.id in baseline_ids or recipe.id in accepted:
                        continue
                    hits = guard.check(recipe.rendered, sid)
                    if hits:
                        rejected[recipe.id] = repair.decision_row(recipe.id, sid, cell, sha, "NATIVE_INDEX_REPLAY", hits)
                        continue
                    accepted[recipe.id] = recipe
                    kept += 1
                    if kept == 2:
                        break
                counts["profile_cells_searched"] += 1
                counts["profile_cells_with_admitted_alternative"] += bool(kept)
    require(not wanted, "Frozen source profiles missing indexed families")
    return accepted, list(rejected.values()), counts


def build_graph(baseline, sources, guard, approved, wide=False):
    reference_usage = targeted.usage(baseline)
    scope = {(r.source.source_id, ph, r.k) for r in baseline for ph in TOP3}
    scope.update((sid, ph, k) for sid in sources.keys() - reference_usage.keys() - approved.keys()
                 for ph in PRIMARY for k in capacity.K_TOTALS)
    if wide:
        scope.update((sid, ph, k) for sid in sources.keys() - approved.keys()
                     for ph in PRIMARY for k in capacity.K_TOTALS)
    families, exact_exclusions, counts = screen_index(guard, scope)
    print(f"Exact screening done. {len(families)} indexed families selected.", flush=True)
    admitted, native_exclusions, recovery = recover_candidates(families, sources, guard, baseline)
    counts.update(recovery)
    expansion = repair.expansion_replay(approved, {r.id for r in baseline if r.source.source_id in approved})
    for rid, recipe in expansion.items():
        hits = guard.check(recipe.rendered, recipe.source.source_id)
        if hits:
            native_exclusions.append(repair.decision_row(rid, recipe.source.source_id, recipe.cell,
                                                        method.digest(recipe.rendered), "STEP4_REVIEWED_INDEX", hits))
        else:
            admitted[rid] = recipe
    admitted.update({r.id: r for r in baseline})
    counts["guard_corpus_technical_keys"] = len(guard.technical)
    counts["native_guard_screened"] = len(admitted) + len(native_exclusions)
    counts["native_guard_excluded"] = len(native_exclusions)
    counts["guard_excluded_distinct_recipe_ids"] = len({row["recipe_id"] for row in exact_exclusions + native_exclusions})
    for recipe in admitted.values():
        targeted.recipe_subtype(recipe)
    edges = capacity.index_recipe_edges(admitted.values())
    counts["admitted_native_recipe_ids"] = len(admitted)
    counts["solver_edges"] = len(edges)
    counts["solver_sources"] = len({key[1] for key in edges})
    counts["scoped_index_families"] = len(families)
    return edges, admitted, exact_exclusions + native_exclusions, counts


def solve(edges, reference_usage):
    comparison = {}
    for name, solver in (("S0", lambda e: targeted.solve_matched(e, MARGINALS, reference_usage)),
                         ("S1", lambda e: capacity.solve_recipe_edges(e, POLICY, marginals=MARGINALS))):
        start = solver(edges)
        print(f"{name} optimum {len(start)}/{capacity.BUDGET}. Checking reversed graph.", flush=True)
        reverse = solver(dict(reversed(tuple(edges.items()))))
        require(targeted.ordered_ids(start) == targeted.ordered_ids(reverse), f"{name} solver replay drift")
        comparison[name] = start
    return comparison


def dry_run(selected, edges, sources, originals, guard, reference_usage=None):
    capacity.verify_recipe_allocation(selected, edges, POLICY, {}, MARGINALS, capacity.BUDGET)
    require(not any(any(axis.values()) for axis in targeted.deficits(selected, MARGINALS)), "Dry-run marginal mismatch")
    if reference_usage is not None:
        require(targeted.usage(selected) == reference_usage, "Dry-run matched-source count mismatch")
    replay = repair.verify_materialization(selected, sources, guard)
    require(replay == repair.verify_materialization(reversed(selected), sources, guard), "Native reverse replay differs")
    for recipe in selected:
        targeted.recipe_subtype(recipe)
        source = recipe.source
        original = originals[source.source_id]
        require(original["label_id"] == source.label_id and original["split"] == "TRAIN", "Dry-run Original TRAIN identity mismatch")
    return replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ranking-report", type=Path, required=True)
    args = parser.parse_args()
    ranking = args.ranking_report.resolve()
    require(not DATA.exists() and not REPORTS.exists(), "Refusing to overwrite earlier Gate B2 evidence")
    pins, gen, specs, sources, originals, guard, approved = inputs(ranking)
    print("Scientific contract and C5-A release verified.", flush=True)
    baseline = reference_recipes(specs, sources, approved, guard)
    reference_usage = targeted.usage(baseline)
    for wide in (False, True):
        edges, admitted, excluded, counts = build_graph(baseline, sources, guard, approved, wide)
        print(f"Graph admitted {len(edges)} edges. Starting S0 and S1.", flush=True)
        scenarios = solve(edges, reference_usage)
        if len(scenarios["S0"]) == capacity.BUDGET:
            break
    selected_name = next((name for name, rows in scenarios.items() if len(rows) == capacity.BUDGET), None)
    require(selected_name is not None, "Scoped accepted TRAIN graph is short. Full-index diagnosis and S2 required.")
    replay = dry_run(scenarios[selected_name], edges, sources, originals, guard,
                     reference_usage if selected_name == "S0" else None)
    print(f"Native full dry-run passed for {selected_name}. Running focused regression tests.", flush=True)
    test_cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", *(f"tests/{name}" for name in QA_TESTS)]
    tests = subprocess.run(test_cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    require(tests.returncode == 0, f"Tests failed:\n{tests.stdout}\n{tests.stderr}")
    pins.check_again()
    from scripts.c5b_targeted_capacity_evidence import publish
    publish(ranking, pins, gen, sources, originals, baseline, edges, admitted, excluded, counts, scenarios,
            selected_name, replay, wide, tests.stdout)
    print(f"{PASS}\n{FULL}\n{PENDING}", flush=True)


if __name__ == "__main__":
    main()
