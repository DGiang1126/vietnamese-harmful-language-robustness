"""Step 4 Abbreviation discovery and replay on the existing GLOBAL solver."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json

import pandas as pd

from src.data import c5_balanced_capacity as capacity, c5_c3_aligned as method
from src.data import c5_c3_aligned_positions as geometry, c5_train_candidates as c1
from src.data.c5b_coverage import coordinate_map
from src.eligibility.mapping_detector import detect_mapping_candidates

POLICY = "GLOBAL_MARGINAL_QUOTAS"
ABB = method.PROFILES["abbreviation_v8"]
MARGINALS = (capacity.PH_TOTALS, capacity.LABEL_TOTALS, capacity.K_TOTALS)
BASELINE = 5994
LIMITS = {0: 25, 1: 8}
BATCH = 768
CAP = capacity.coverage.CAP


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def edge(recipe):
    return method.digest(recipe.rendered), recipe.source.source_id, recipe.cell


def decode_position(row):
    literals = tuple(method.Literal(v["replacement"], tuple(method.Binding(**{**b, "warnings": tuple(b["warnings"])})
                                                           for b in v["bindings"])) for v in row["literals"])
    return method.Position(row["id"], row["start"], row["end"], row["original"], literals, row["origin"],
                           tuple(row["holds"]), tuple(row["footprint"]) if row["footprint"] is not None else None)


def replay(source, positions, witness):
    profile = method.PROFILES[witness["profile"]]
    edits = []
    for item in witness["edits"]:
        position = positions[item["position_id"]]
        literal = next(lit for lit in position.literals if lit.replacement == item["replacement"])
        edits.append(method.Edit(position, literal))
    rendered = method._render(source, profile, tuple(edits))
    require(rendered is not None, f"Baseline recipe fails native replay: {witness['recipe_id']}")
    result = method.Recipe(source, profile, tuple(edits), rendered)
    frozen_fields = {k: v for k, v in witness.items() if k not in ("policy", "quota_cell")}
    require(method.compact(frozen_fields) == method.compact(result.witness())
            and tuple(witness["quota_cell"]) == result.cell, f"Baseline witness drift: {result.id}")
    return result


def deficits(before, after):
    rows = [{"quota_type": "TOTAL", "quota_key": "ALL", "target": capacity.BUDGET,
             "before": len(before), "after": len(after), "deficit_before": capacity.BUDGET - len(before),
             "deficit_after": capacity.BUDGET - len(after)}]
    for i, (axis, totals) in enumerate(zip(("PHENOMENON", "LABEL", "K"), MARGINALS, strict=True)):
        a, b = (Counter(recipe.cell[i] for recipe in recipes) for recipes in (before, after))
        rows.extend(dict(quota_type=axis, quota_key=key if axis != "LABEL" else c1.LABELS[key], target=target,
                         before=a[key], after=b[key], deficit_before=target - a[key], deficit_after=target - b[key])
                    for key, target in totals.items())
    return rows


def load_baseline(directory, sources):
    """Replay the pinned optimum witnesses against their exact position pools."""
    wanted = defaultdict(list)
    source_by_id = {s.source_id: s for s in sources}
    with (directory / "capacity_witnesses.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["policy"] == POLICY:
                wanted[row["source_id"], row["profile"]].append(row)
    require(sum(map(len, wanted.values())) == BASELINE, "Unexpected GLOBAL witness count")
    selected = {}
    with (directory / "source_profiles.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["source_id"], row["profile"]
            if key in wanted:
                source = source_by_id[key[0]]
                require((row["label_id"], row["canonical_sha256"]) == (source.label_id, source.canonical_sha256),
                        f"Mismatched position pool lineage: {key}")
                witnesses = wanted.pop(key)
                requested = {item["position_id"] for witness in witnesses for item in witness["edits"]}
                positions = {p["id"]: decode_position(p) for p in row["positions"] if p["id"] in requested}
                for witness in witnesses:
                    recipe = replay(source, positions, witness)
                    require(edge(recipe) not in selected, "Repeated baseline edge")
                    selected[edge(recipe)] = recipe
    require(not wanted and len(selected) == BASELINE, "Missing GLOBAL replay positions")
    solved = capacity.solve_recipe_edges(selected, POLICY)
    require({r.id for r in solved} == {r.id for r in selected.values()}, "GLOBAL witness-only baseline did not reproduce")
    return solved


def audit_existing(index_path, baseline, sources):
    """Compute available headroom from the full pinned index without rerunning coverage."""
    occupancy = Counter(r.source.source_id for r in baseline)
    index_keys = {edge(r): r.id for r in baseline}
    matched = set()
    distinct = defaultdict(set)
    used_hashes = {k[0] for k in index_keys}
    slack_abb = Counter()
    rows = 0
    with index_path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            sid, sha, cell = row["source_id"], row["rendered_sha256"], tuple(row["quota_cell"])
            key = (sha, sid, cell)
            if key in index_keys:
                require(index_keys[key] == row["recipe_id"], "Baseline witness does not bind indexed recipe")
                matched.add(key)
            if len(distinct[sid]) < CAP:
                distinct[sid].add(sha)
            if occupancy[sid] < CAP and cell[0] == ABB.phenomenon and cell[2] == 1 and sha not in used_hashes:
                slack_abb[sid] += 1
            rows += 1
    require(rows == 2094674 and matched == index_keys.keys(), "Incomplete V3 edge index readback")
    slots = Counter()
    for s in sources:
        slots[s.label_id] += len(distinct[s.source_id])
    upper = sum(min(slots[label], limit) for label, limit in capacity.LABEL_TOTALS.items())
    require(upper == BASELINE, "Distinct-per-source upper bound changed")
    slack = {s.source_id: (occupancy[s.source_id], len(distinct[s.source_id]), slack_abb[s.source_id])
             for s in sources if occupancy[s.source_id] != CAP}
    return occupancy, slack, slots, rows


@dataclass
class Finding:
    positions: tuple = ()
    recipes: tuple = ()
    holds: tuple = ()
    rejected: tuple = ()
    valid_positions: tuple = ()


def detect_abb(sources, rules, catalog, reject_rendered):
    """Use the complete v8 pair for detector authority and only ABB for admission."""
    by_id = {s.source_id: s for s in sources}
    frame = pd.DataFrame([(s.source_id, s.canonical, s.label_id) for s in sources], columns=("source_id", "text", "label"))
    rows = detect_mapping_candidates(frame, rules, text_col="text")
    found = defaultdict(list)
    bounds = {}
    for row in rows[rows.phenomenon == ABB.phenomenon].itertuples(index=False):
        source = by_id[row.source_id]
        if row.source_id not in bounds:
            bounds[row.source_id] = coordinate_map(source.canonical)
        found[row.source_id].append(geometry.lexical_position(source, row, bounds[row.source_id]))
    result = {}
    for sid, positions in found.items():
        source = by_id[sid]
        positions = method.consolidate(positions)
        holds = {h for position in positions for h in position.holds}
        try:
            geometry._check_lexical_components(source, ABB.id, positions, catalog)
        except ValueError as exc:
            if not str(exc).startswith("CROSSING_SINGLE_WORD_SPANS "):
                raise
            result[sid] = Finding(positions, holds=tuple(sorted(holds | {str(exc)})))
            continue
        distinct = {}
        rejected = []
        valid = set()
        for recipe in method.iter_train_recipes(source, ABB, positions, 1):
            if reasons := reject_rendered(recipe.rendered):
                rejected.append(dict(recipe_id=recipe.id, rendered_sha256=method.digest(recipe.rendered), reasons=reasons))
            else:
                pos = recipe.edits[0].position
                valid.add((pos.start, pos.end))
                if recipe.rendered not in distinct or preference(recipe) < preference(distinct[recipe.rendered]):
                    distinct[recipe.rendered] = recipe
        result[sid] = Finding(positions, tuple(sorted(distinct.values(), key=preference)), tuple(sorted(holds)),
                              tuple(rejected), tuple(sorted(valid)))
    return result


def preference(recipe):
    edit, = recipe.edits
    specific = {w for b in edit.literal.bindings for w in b.warnings if w != "CONTEXTUAL_VALIDATION_REQUIRED"}
    return (len(specific), edit.position.start, edit.position.end, edit.literal.replacement, recipe.id)


def previews(finding):
    if len(finding.recipes) <= CAP:
        return finding.recipes
    first, *rest = finding.recipes
    second = min(rest, key=lambda r: (preference(r)[0], r.edits[0].position.original == first.edits[0].position.original,
                                      r.edits[0].literal.replacement == first.edits[0].literal.replacement, preference(r)))
    return first, second


def shortlist(eligible, near, original):
    """Prioritize two reviewable variants, no near matches and diverse ABB targets."""
    used_targets = Counter()
    result = []
    for label in LIMITS:
        remaining = {sid: finding for sid, finding in eligible.items() if finding.recipes[0].source.label_id == label}
        for _ in range(min(LIMITS[label], len(remaining))):
            def priority(sid):
                sample = previews(remaining[sid])
                targets = {r.edits[0].position.original.casefold() for r in sample}
                text = sample[0].source.canonical
                return (-len(sample), bool(near.get(sid)), sum(preference(r)[0] for r in sample),
                        text != original[sid]["original_text"], sum(used_targets[t] for t in targets),
                        abs(len(text.split()) - 11), sid)
            sid = min(remaining, key=priority)
            sample = previews(remaining.pop(sid))
            used_targets.update({r.edits[0].position.original.casefold() for r in sample})
            result.append((sid, sample))
    return result


def simulate(baseline, review):
    by_id = dict(review)
    overlay = {edge(r): r for rows in by_id.values() for r in rows}
    existing = {edge(r): r for r in baseline}
    require(not (existing.keys() & overlay.keys()), "Overlay reused baseline keys")
    solved = capacity.solve_recipe_edges({**existing, **overlay}, POLICY)
    chosen = {r.source.source_id for r in solved if r.source.source_id in by_id}
    if len(solved) == capacity.BUDGET:
        target = direct_repair_subset(baseline, review)
        if target is not None:
            chosen = target
    compact = capacity.solve_recipe_edges({**existing, **{k: r for k, r in overlay.items() if r.source.source_id in chosen}}, POLICY)
    require(len(compact) == len(solved), "Selected candidate subset did not reproduce provisional capacity")
    used = {r.source.source_id for r in compact if r.source.source_id in by_id}
    return compact, solved, used


def direct_repair_subset(baseline, review):
    """Find a cap-tight direct repair to try with the same native solver."""
    missing = [r for r in deficits(baseline, baseline) if r["deficit_before"]]
    needed = {r["quota_key"]: r["deficit_before"] for r in missing if r["quota_type"] == "LABEL"}
    total = sum(needed.values())
    if (total == 0 or any(n % CAP for n in needed.values()) or
            {(r["quota_type"], r["quota_key"], r["deficit_before"]) for r in missing if r["quota_type"] != "LABEL"} !=
            {("TOTAL", "ALL", total), ("PHENOMENON", ABB.phenomenon, total), ("K", 1, total)}):
        return None
    used_hashes = {edge(r)[0] for r in baseline}
    subset = set()
    for sid, recipes in review:
        label = c1.LABELS[recipes[0].source.label_id]
        hashes = {edge(r)[0] for r in recipes}
        if needed.get(label, 0) >= CAP and len(hashes) == len(recipes) == CAP and not hashes & used_hashes:
            require(all(r.profile == ABB and r.k == 1 and r.source.source_id == sid for r in recipes),
                    "Direct repair included an unrelated recipe")
            subset.add(sid)
            used_hashes.update(hashes)
            needed[label] -= CAP
    return None if any(needed.values()) else subset
