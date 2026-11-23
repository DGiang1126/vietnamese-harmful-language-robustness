"""Source-matched wrapper and reporting helpers for the C5-B GLOBAL graph."""
from collections import Counter

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix

from src.data.c5a_source_expansion import capacity, edge, require


def solve_matched(edges, marginals, reference_usage):
    """Maximize throughput with C5-A per-source ceilings; full means exact match."""
    reference_usage = Counter(reference_usage)
    require(all(0 < count <= 2 for count in reference_usage.values()), "Invalid reference usage")
    require(all(sum(quota.values()) == sum(reference_usage.values()) for quota in marginals),
            "Reference usage and marginal totals differ")
    keys = sorted(key for key in edges if key[1] in reference_usage)
    if not keys:
        return ()
    limits, row_ids = [], {}
    rows, columns = [], []
    for index, (sha, sid, cell) in enumerate(keys):
        restrictions = [("text", sha, 1), ("source", sid, reference_usage[sid])]
        restrictions.extend((axis, value, quota.get(value, 0))
                            for axis, (value, quota) in enumerate(zip(cell, marginals, strict=True)))
        for axis, value, limit in restrictions:
            key = axis, value
            if key not in row_ids:
                row_ids[key] = len(limits)
                limits.append(limit)
            rows.append(row_ids[key])
            columns.append(index)
    size = len(keys)
    matrix = csr_matrix((np.ones(len(rows)), (rows, columns)), shape=(len(limits), size))
    constraint = LinearConstraint(matrix, 0, limits)
    kwargs = dict(integrality=np.ones(size), bounds=Bounds(0, 1), options={"mip_rel_gap": 0.0})
    best = milp(-np.ones(size), constraints=constraint, **kwargs)
    require(best.success, f"Matched GLOBAL throughput solve failed: {best.message}")
    total = int(round(-best.fun))
    fixed_total = LinearConstraint(np.ones((1, size)), total, total)
    best = milp(np.arange(1, size + 1, dtype=float), constraints=(constraint, fixed_total), **kwargs)
    require(best.success, f"Matched GLOBAL stable-order solve failed: {best.message}")
    chosen = tuple(edges[key] for key, value in zip(keys, best.x, strict=True) if round(value))
    capacity.verify_recipe_allocation(chosen, edges, "GLOBAL_MARGINAL_QUOTAS", {}, marginals, total)
    actual = usage(chosen)
    require(not actual - reference_usage and (total != sum(reference_usage.values()) or actual == reference_usage),
            "Matched-source allocation violated the frozen reference usage")
    return chosen


def usage(recipes):
    return Counter(recipe.source.source_id for recipe in recipes)


def recipe_subtype(recipe):
    """Apply the frozen materializer's subtype contract to an admitted recipe."""
    profile = recipe.profile
    subtypes = {b.subtype for edit in recipe.edits for b in edit.literal.bindings if b.subtype}
    require(len(subtypes) <= 1 and (not profile.route or not subtypes or subtypes == {profile.route}),
            f"Mixed native subtype: {recipe.id}")
    fallback = profile.operator if profile.phenomenon == "spacing_manipulation" else ""
    return profile.route or next(iter(subtypes), fallback)


def axes(recipes):
    return tuple(Counter(recipe.cell[i] for recipe in recipes) for i in range(3))


def deficits(recipes, marginals):
    return tuple({value: quota - observed[value] for value, quota in limits.items()}
                 for observed, limits in zip(axes(recipes), marginals, strict=True))


def ordered_ids(recipes):
    return [recipe.id for recipe in sorted(recipes, key=edge)]
