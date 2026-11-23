"""Integer capacity planning for C5-A. No sentence generation."""

from __future__ import annotations

import json
from collections import Counter, defaultdict, deque
from itertools import product

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_flow

from src.data import c5_c3_aligned as aligned
from src.data import c5_coverage as coverage
from src.data import c5_train_candidates as c5

LABEL_TOTALS = {0: 4972, 1: 401, 2: 639}
K_TOTALS = {1: 3607, 2: 1804, 3: 601}
PH_TOTALS = dict(zip(c5.PHENOMENA, (859, 859, 859, 859, 859, 859, 858)))
CELLS = tuple(product(c5.PHENOMENA, c5.LABELS, coverage.KS))
BUDGET = 6012
SEED = "20261119"


def joint_quotas() -> dict:
    """Round the product of the three marginal quotas with exact integer marginals."""
    numerators = [PH_TOTALS[ph] * LABEL_TOTALS[label] * K_TOTALS[k] for ph, label, k in CELLS]
    denominator = BUDGET ** 2
    floors = np.array([n // denominator for n in numerators])
    ceilings = np.array([(n + denominator - 1) // denominator for n in numerators])
    marginals = [(axis, value, amount) for axis, totals in enumerate((PH_TOTALS, LABEL_TOTALS, K_TOTALS))
                 for value, amount in totals.items()]
    incidence = np.array([[int(cell[axis] == value) for cell in CELLS] for axis, value, _ in marginals])
    target = np.array([amount for _, _, amount in marginals])
    # With floor/ceiling bounds, rounding up changes absolute deviation by 1-2*fraction.
    # A bounded fixed perturbation favors earlier cells when aggregate deviation ties.
    objective = np.array([denominator - 2 * (n % denominator) for n in numerators], dtype=float)
    objective += np.arange(len(CELLS)) / (len(CELLS) ** 2)
    result = milp(objective, integrality=np.ones(len(CELLS)), bounds=Bounds(floors, ceilings),
                  constraints=LinearConstraint(incidence, target, target), options={"mip_rel_gap": 0.0})
    if not result.success:
        raise ValueError(f"Joint quota rounding failed: {result.message}")
    rounded = np.rint(result.x).astype(int)
    if not np.array_equal(incidence @ rounded, target):
        raise ValueError("Rounded quotas do not match the prescribed marginals")
    return dict(zip(CELLS, map(int, rounded)))


def allocate(capacities: dict, targets: dict, initial: dict | None = None) -> tuple[dict, int]:
    """Maximum integer allocation across all cells, sharing cap 2 per source."""
    source_ids = list(capacities)
    cells = list(targets)
    offset = len(source_ids) + 1
    sink = offset + len(cells)
    cell_nodes = {cell: offset + i for i, cell in enumerate(cells)}
    edges = []
    node_for_source = {}
    for i, sid in enumerate(source_ids, 1):
        links = [(cell_nodes[cell], min(cap, coverage.CAP)) for cell, cap in capacities[sid].items()
                 if cap > 0 and targets.get(cell, 0) > 0]
        node_for_source[sid] = i
        if links:
            edges.append((0, i, coverage.CAP))
            edges.extend((i, j, cap) for j, cap in links)
    edges.extend((node, sink, targets[cell]) for cell, node in cell_nodes.items() if targets[cell] > 0)
    if not edges:
        return {}, 0
    i, j, amount = zip(*edges)
    graph = csr_matrix((amount, (i, j)), shape=(sink + 1, sink + 1), dtype=np.int64)
    existing_total = 0
    seed = None
    if initial:
        existing_total = sum(sum(assigned.values()) for assigned in initial.values())
        verify_allocation(initial, capacities, targets, existing_total)
        seed_edges = []
        for sid, assigned in initial.items():
            node = node_for_source[sid]
            for cell, number in assigned.items():
                j = cell_nodes[cell]
                for start, end in ((0, node), (node, j), (j, sink)):
                    seed_edges.extend(((start, end, number), (end, start, -number)))
        i, j, amount = zip(*seed_edges)
        seed = csr_matrix((amount, (i, j)), shape=graph.shape, dtype=np.int64)
    solved = maximum_flow(graph if seed is None else graph - seed, 0, sink)
    used = solved.flow.tocsr() if seed is None else (solved.flow + seed).tocsr()
    out = {}
    for sid, node in node_for_source.items():
        start, end = used.indptr[node:node + 2]
        assigned = {cells[int(j) - offset]: int(value)
                    for j, value in zip(used.indices[start:end], used.data[start:end])
                    if value > 0 and offset <= j < sink}
        if assigned:
            out[sid] = assigned
    total = existing_total + int(solved.flow_value)
    verify_allocation(out, capacities, targets, total)
    return out, total


def verify_allocation(assignments, capacities, targets, total):
    by_cell = Counter()
    for sid, assigned in assignments.items():
        if sum(assigned.values()) > coverage.CAP:
            raise ValueError(f"Global per-source cap violated: {sid}")
        if any(n < 1 or n > capacities[sid].get(cell, 0) for cell, n in assigned.items()):
            raise ValueError(f"Source-cell recipe cap violated: {sid}")
        by_cell.update(assigned)
    if sum(by_cell.values()) != total or any(n > targets.get(cell, 0) for cell, n in by_cell.items()):
        raise ValueError("Allocation does not match flow totals or quotas")


def index_recipe_edges(recipes, *, edge_limit=None):
    """Index distinct rendered rows by quota edge, keeping one stable replay witness per edge.

    The full recipe stream remains recoverable from the canonical and position pools.
    Several recipes can support the same rendered SHA and source/cell edge.
    """
    if edge_limit is not None and edge_limit < 1:
        raise ValueError("Aligned solver edge limit must be positive")
    edges = {}
    edge_counts = Counter()
    omitted = Counter()
    for recipe in recipes:
        if (not recipe.source.source_id.startswith("train_") or recipe.k not in (1, 2, 3)
                or recipe.profile not in (aligned.PART1 if recipe.k == 1 else aligned.PART2)):
            raise ValueError("Unbound TRAIN recipe in aligned capacity pool")
        replay = aligned._render(recipe.source, recipe.profile, recipe.edits)
        if replay is None or replay != recipe.rendered:
            raise ValueError("TRAIN capacity recipe failed replay")
        key = aligned.digest(recipe.rendered), recipe.source.source_id, recipe.cell
        family = key[1:]
        if key not in edges:
            if edge_limit is not None and edge_counts[family] == edge_limit:
                omitted[family] += 1
                continue
            edge_counts[family] += 1
            edges[key] = recipe
        elif recipe.id < edges[key].id:
            edges[key] = recipe
    return (edges, omitted) if edge_limit is not None else edges


def solve_recipe_edges(edges, policy, *, targets=None, marginals=None):
    """Allocate binary rendered-row edges with shared source and exact-text limits."""
    if policy not in ("STRICT_63_CELLS", "GLOBAL_MARGINAL_QUOTAS"):
        raise ValueError(f"Unknown C5-A quota policy: {policy}")
    strict = policy == "STRICT_63_CELLS"
    if targets is None:
        targets = joint_quotas() if strict else {}
    if marginals is None:
        marginals = (PH_TOTALS, LABEL_TOTALS, K_TOTALS)
    limits = {("cell", cell): limit for cell, limit in targets.items()} if strict else {
        (axis, value): limit for axis, quotas in enumerate(marginals) for value, limit in quotas.items()}
    ordered = sorted(edges)
    if not ordered:
        return ()
    row_index = {constraint: i for i, constraint in enumerate(limits)}
    ceilings = list(limits.values())
    rows, columns = [], []
    for i, (text_sha, sid, cell) in enumerate(ordered):
        for constraint, cap in ((("text", text_sha), 1), (("source", sid), coverage.CAP)):
            if constraint not in row_index:
                row_index[constraint] = len(ceilings)
                ceilings.append(cap)
            rows.append(row_index[constraint])
            columns.append(i)
        cells = (("cell", cell),) if strict else tuple(enumerate(cell))
        for constraint in cells:
            if constraint not in row_index:
                row_index[constraint] = len(ceilings)
                ceilings.append(0)
            rows.append(row_index[constraint])
            columns.append(i)
    size = len(ordered)
    matrix = csr_matrix((np.ones(len(rows)), (rows, columns)), shape=(len(ceilings), size))
    constraint = LinearConstraint(matrix, np.zeros(len(ceilings)), ceilings)
    kwargs = dict(integrality=np.ones(size), bounds=Bounds(0, 1), options={"mip_rel_gap": 0.0})
    result = milp(-np.ones(size), constraints=constraint, **kwargs)
    if not result.success:
        raise ValueError(f"C5-A capacity solve failed: {result.message}")
    maximum = int(round(-result.fun))
    # Fix throughput before preferring stable ordered render/source/cell edges.
    result = milp(np.arange(1, size + 1, dtype=float),
                  constraints=(constraint, LinearConstraint(np.ones((1, size)), maximum, maximum)), **kwargs)
    if not result.success:
        raise ValueError(f"C5-A tie-break solve failed: {result.message}")
    selected = tuple(edges[key] for key, bit in zip(ordered, result.x, strict=True) if round(bit))
    verify_recipe_allocation(selected, edges, policy, targets, marginals, maximum)
    return selected


def verify_recipe_allocation(selected, edges, policy, targets, marginals, maximum):
    """Readback identity, global cap, deduplication, and quota verification."""
    by_source, by_cell = Counter(), Counter()
    hashes = set()
    for recipe in selected:
        sha = aligned.digest(recipe.rendered)
        key = sha, recipe.source.source_id, recipe.cell
        if (sha in hashes or edges.get(key) != recipe
                or aligned._render(recipe.source, recipe.profile, recipe.edits) != recipe.rendered):
            raise ValueError("Duplicate or unreplayable selected rendered row")
        hashes.add(sha)
        by_source[recipe.source.source_id] += 1
        by_cell[recipe.cell] += 1
    if len(selected) != maximum or max(by_source.values(), default=0) > coverage.CAP:
        raise ValueError("Aligned total or source cap mismatch")
    if policy == "STRICT_63_CELLS":
        if any(count > targets.get(cell, 0) for cell, count in by_cell.items()):
            raise ValueError("Aligned strict quota exceeded")
    else:
        for axis, quota in enumerate(marginals):
            observed = Counter()
            for cell, count in by_cell.items():
                observed[cell[axis]] += count
            if any(count > quota.get(value, 0) for value, count in observed.items()):
                raise ValueError("Aligned marginal quota exceeded")


def resolve_collisions(groups: list, adjudications: dict) -> tuple[dict, list]:
    """Admit representatives only for exact, context-reviewed groups."""
    kept = {}
    decisions = []
    for group in groups:
        group = sorted(group, key=lambda r: r["source_row_index"])
        canonical_hashes = {r["canonical_sha256"] for r in group}
        labels = {r["label_id"] for r in group}
        signature = c5.sha(c5.compact([
            group[0]["canonical_sha256"],
            sorted((r["source_id"], r["source_hash"]) for r in group),
        ]).encode("utf-8"))
        note = adjudications.get(signature)
        if (len(canonical_hashes) != 1 or len(labels) != 1 or any(r["overlap_targets"] for r in group)):
            note = None
        ids = [r["source_id"] for r in group]
        representative = ids[0] if note else ""
        if representative:
            kept[representative] = ids
        for row in group:
            decisions.append(dict(
                source_id=row["source_id"], label_id=row["label_id"], source_hash=row["source_hash"],
                canonical_sha256=row["canonical_sha256"], original_text=row["original_text"],
                label_normalized_text=row["canonical"], group_fingerprint=signature,
                disposition=("HOLD_SEMANTIC_EQUIVALENCE_UNCONFIRMED" if not note else
                             "RETAIN_REPRESENTATIVE" if row["source_id"] == representative else "MERGED_ALIAS"),
                representative_id=representative, group_source_ids=c5.compact(ids),
                reason=note or "Thiếu đối chiếu ngữ nghĩa cho đúng nhóm và exact canonical/gold label.",
            ))
    return kept, decisions


def raw_proxy(row: dict) -> tuple[dict, dict]:
    """Estimate recipe geometry from prior raw hits, one alternative per span/subtype."""
    payload = json.loads(row["candidate_positions"])
    rules = payload["rules"]
    positions = []
    for start, end, indices in payload["spans"]:
        for i in indices:
            _, subtype, _, reason, has_alternative = rules[i]
            if has_alternative and reason not in {"FINAL_BASE_REPEAT_AMBIGUOUS", "CANDIDATE_CASE_PENDING"}:
                positions.append(dict(start=start, end=end, subtype=subtype, replacements=("RAW_PROXY",)))
    profiles = coverage.count_recipes(positions)
    caps = {k: max((p["caps"][k] for p in profiles.values()), default=0) for k in coverage.KS}
    return caps, profiles


def diverse_order(sources: dict, capacities: dict):
    """Round-robin text lengths within each label and hash-rank source IDs."""
    from src.data.c5_canonical_review import length_band

    bins = defaultdict(list)
    for sid in capacities:
        source = sources[sid]
        bins[source["label_id"], length_band(source["scan_text"])].append(sid)
    queues = [deque(sorted(bins[key], key=lambda sid: (c5.sha(f"{SEED}|{sid}".encode()), sid)))
              for key in sorted(bins)]
    while queues:
        for queue in queues:
            yield queue.popleft()
        queues = [queue for queue in queues if queue]
