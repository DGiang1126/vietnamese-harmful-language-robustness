"""Render eligibility and a retention-first GLOBAL repair on the frozen pool."""
from collections import Counter, defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix

from src.data import c5_train_candidates as c1
from src.data.c5a_source_expansion import CAP, MARGINALS, POLICY, capacity, edge, method, require

RAW = "ORIGINAL_TRAIN"


class CollisionGuard:
    """Compare exact text and the established C5 technical view, never rewrite text."""

    def __init__(self, references):
        self.technical = defaultdict(list)
        self.exact_hashes = defaultdict(list)
        for corpus, entries in references.items():
            for sid, text in entries:
                key = c1.technical_text(text)
                if key:
                    self.technical[key].append((corpus, sid, text))
                    self.exact_hashes[method.digest(text)].append((corpus, sid))

    def check(self, text, source_id):
        return tuple((corpus, sid, "EXACT" if original == text else "TECHNICAL_ONLY", corpus == RAW and sid == source_id)
                     for corpus, sid, original in self.technical.get(c1.technical_text(text), ()))


def residuals(retained):
    occupied = Counter(r.source.source_id for r in retained)
    deficits = []
    for axis, quotas in enumerate(MARGINALS):
        used = Counter(r.cell[axis] for r in retained)
        remaining = {value: amount - used[value] for value, amount in quotas.items()}
        require(min(remaining.values()) >= 0, "Retained subset exceeds a marginal")
        deficits.append(remaining)
    return occupied, tuple(deficits)


def phased_fill(retained, alternatives, original):
    """Fix all eligible V1 rows. Optimize source changes, then stable edge rank."""
    occupancy, missing = residuals(retained)
    fixed_hashes = {edge(r)[0] for r in retained}
    available = {edge(r): r for r in alternatives if edge(r)[0] not in fixed_hashes and occupancy[r.source.source_id] < CAP
                 and all(quota[value] > 0 for quota, value in zip(missing, r.cell, strict=True))}
    order = sorted(available)
    if not order:
        return None
    desired = Counter(r.source.source_id for r in original.values())
    ids = sorted({k[1] for k in order} | {sid for sid in desired if desired[sid] != occupancy[sid]})
    size = len(order) + len(ids)
    change_var = {sid: len(order) + i for i, sid in enumerate(ids)}
    indexes = defaultdict(list)
    for i, (render_sha, source_id, cell) in enumerate(order):
        indexes["text", render_sha].append(i)
        indexes["source", source_id].append(i)
        for axis, value in enumerate(cell):
            indexes[axis, value].append(i)
    rows, columns, values, lower, upper = [], [], [], [], []

    def add(entries, lo, hi, tail=None):
        index = len(lower)
        rows.extend([index] * len(entries))
        columns.extend(entries)
        values.extend([1.0] * len(entries))
        if tail:
            rows.append(index)
            columns.append(tail[0])
            values.append(tail[1])
        lower.append(lo)
        upper.append(hi)

    for sha in sorted({k[0] for k in order}):
        add(indexes["text", sha], 0, 1)
    for sid in ids:
        fill = indexes["source", sid]
        add(fill, 0, CAP - occupancy[sid])
        expected = desired[sid] - occupancy[sid]
        add(fill, -np.inf, expected, (change_var[sid], -CAP))
        add(fill, expected, np.inf, (change_var[sid], CAP))
    for axis, limits in enumerate(missing):
        for value, exact in limits.items():
            add(indexes[axis, value], exact, exact)
    matrix = csr_matrix((values, (rows, columns)), shape=(len(lower), size))
    hard = LinearConstraint(matrix, lower, upper)
    changes = np.r_[np.zeros(len(order)), np.ones(len(ids))]
    settings = dict(integrality=np.ones(size), bounds=Bounds(0, 1), options={"mip_rel_gap": 0.0})
    first = milp(changes, constraints=hard, **settings)
    if first.status == 2:
        return None
    require(first.success, f"Source-usage objective failed: {first.message}")
    optimum = round(first.fun)
    stable = np.r_[np.arange(1, len(order) + 1, dtype=float), np.zeros(len(ids))]
    second = milp(stable, constraints=(hard, LinearConstraint(changes, optimum, optimum)), **settings)
    require(second.success, f"Stable edge tie-break failed: {second.message}")
    added = tuple(available[key] for key, bit in zip(order, second.x[:len(order)], strict=True) if round(bit))
    selected = tuple(retained) + added
    source_after = Counter(r.source.source_id for r in selected)
    require(sum(desired[sid] != source_after[sid] for sid in desired.keys() | source_after.keys()) == optimum,
            "Source-usage objective differs on readback")
    edges = {edge(r): r for r in selected}
    capacity.verify_recipe_allocation(selected, edges, POLICY, {}, MARGINALS, capacity.BUDGET)
    require(all(Counter(r.cell[i] for r in selected) == quotas for i, quotas in enumerate(MARGINALS)),
            "Exact GLOBAL marginal verification failed")
    return selected, optimum
