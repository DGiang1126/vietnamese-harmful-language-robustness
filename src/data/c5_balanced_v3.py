"""C5-A diagnostic operator recipes and quota planning on TRAIN only."""

from collections import Counter, defaultdict
from unicodedata import category, normalize

import numpy as np
import regex
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from src.data import c5_balanced_capacity as v2
from src.eligibility.candidate_utils import (
    excluded_special_token_spans, overlaps_excluded_span, token_spans,
)
from src.eligibility.spacing_structural_v2 import _JOINERS, _WEB_TOKEN
from src.perturbations.obfuscation import leet_variants, mask_variants_refined, separator_variants

GRAPHEME = regex.compile(r"\X")
MARKS = set("\u0300\u0301\u0303\u0309\u0323\u0302\u0306\u031b")
ELONG = "ELONG_FINAL_PLUS3"
ELONG_GENERAL = "EL_GENERAL_PLUS3_v1"
SUBTYPES = {
    "teencode": ("DEFAULT",), "abbreviation": ("DEFAULT",),
    "keyboard_error": ("KEY_DUP", "KEY_IME"), "elongation": (ELONG,),
    "missing_diacritics": ("DEFAULT",),
    "obfuscation": ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK"),
    "spacing_manipulation": ("SPLIT", "MERGE"),
}
KS = (1, 2, 3)


def guarded_tokens(text, shields, reserved):
    edges = {0, *(match.end() for match in GRAPHEME.finditer(text))}
    protected = [*shields, *excluded_special_token_spans(text),
                 *(match.span() for match in _WEB_TOKEN.finditer(text))]
    for start, end in token_spans(text):
        surface = text[start:end]
        clusters = GRAPHEME.findall(surface)
        neighbors = text[max(0, start-1):start] + text[end:end+1]
        if (start not in edges or end not in edges or not 3 <= len(clusters) <= 20
                or surface != surface.lower() or surface.casefold() in reserved
                or any(c in _JOINERS or category(c)[0] in "CM" for c in neighbors)
                or overlaps_excluded_span(start, end, protected)):
            continue
        letters = [normalize("NFD", cluster) for cluster in clusters]
        if all(len(g) == 1 and n[0] in "abcdefghijklmnopqrstuvwxyzđ" and set(n[1:]) <= MARKS
               for g, n in zip(clusters, letters)):
            yield start, end, surface, clusters


def broaden(text, elong_reserved, obf_reserved, leet_mappings, obf_shields):
    """Generate approved local alternatives, leaving candidate scope and guards explicit."""
    elong, obf = [], []
    for start, end, surface, clusters in guarded_tokens(text, (), elong_reserved):
        if clusters[-1] != clusters[-2]:
            elong.append(dict(start=start, end=end, subtype=ELONG, origin=ELONG_GENERAL,
                              replacements=(surface + clusters[-1] * 3,)))
    for start, end, surface, _ in guarded_tokens(text, obf_shields, obf_reserved):
        for subtype, replacements in zip(SUBTYPES["obfuscation"], (
            separator_variants(surface), leet_variants(surface, leet_mappings),
            mask_variants_refined(surface),
        )):
            if replacements:
                obf.append(dict(start=start, end=end, subtype=subtype, origin="OBF_FF_GF_G",
                                replacements=replacements))
    return elong, obf


def subtype(hit, phenomenon):
    return ELONG if phenomenon == "elongation" else hit["subtype"] or "DEFAULT"


def composition(text, edits, edges):
    """Check NFC and both resulting seams, with literal reverse reconstruction."""
    chunks, slices, cursor, output_end = [], [], 0, 0
    for start, end, replacement in edits:
        if not (cursor <= start < end <= len(text) and start in edges and end in edges
                and text[start:end] != replacement):
            return None
        untouched = text[cursor:start]
        chunks.extend((untouched, replacement))
        out_start = output_end + len(untouched)
        output_end = out_start + len(replacement)
        slices.append((out_start, output_end, text[start:end]))
        cursor = end
    result = "".join([*chunks, text[cursor:]])
    if result == text or normalize("NFC", result) != result:
        return None
    result_edges = {0, *(match.end() for match in GRAPHEME.finditer(result))}
    restored = result
    for start, end, original in reversed(slices):
        if start not in result_edges or end not in result_edges:
            return None
        restored = restored[:start] + original + restored[end:]
    return result if restored == text else None


def recipe_choices(track, spans, text, k):
    """Yield same-track recipes with exactly k compatible physical spans."""
    ordered = sorted(spans)

    def search(index, last_end, chosen):
        left = k - len(chosen)
        if not left:
            yield tuple(chosen)
            return
        for i in range(index, len(ordered) - left + 1):
            start, end = ordered[i]
            if start < last_end:
                continue
            forms = sorted(spans[start, end])
            if k > 1:
                if track == "SPLIT":
                    forms = [max(forms, key=lambda form: form.find(" "))]
                else:
                    forms = forms[:1]
            for form in forms:
                yield from search(i + 1, end, [*chosen, (start, end, form)])

    yield from search(0, 0, [])


def profiles(text, positions, phenomenon, *, proxy=False):
    """Count position geometry and cap distinct sentence-level witnesses at two per track/k."""
    edges = {0, *(match.end() for match in GRAPHEME.finditer(text))}
    tech = defaultdict(set)
    edits = defaultdict(lambda: defaultdict(set))
    for hit in positions:
        if hit.get("holds"):
            continue
        track = subtype(hit, phenomenon)
        if track not in SUBTYPES[phenomenon]:
            raise ValueError(f"Unknown {phenomenon} subtype: {track}")
        span = hit["start"], hit["end"]
        if not (0 <= span[0] < span[1] <= len(text) and set(span) <= edges):
            continue
        if hit["replacements"]:
            tech[track].add(span)
        for replacement in hit["replacements"]:
            for k in KS:
                if k == 1 and hit.get("origin") == ELONG_GENERAL:
                    continue
                edits[track, k][span].add(replacement)

    result = {}
    for track in SUBTYPES[phenomenon]:
        witnesses = {}
        for k in KS:
            found = set()
            for recipe in recipe_choices(track, edits[track, k], text, k):
                if any(edit[2] == "RAW_PROXY" for edit in recipe):
                    if not proxy:
                        raise ValueError("Raw proxy in canonical audit")
                    value = tuple((a, b) for a, b, _ in recipe)
                else:
                    value = composition(text, recipe, edges)
                if value is not None:
                    found.add(value)
                if len(found) >= v2.coverage.CAP:
                    break
            witnesses[k] = found
        result[track] = {"positions": tech[track], "witnesses": witnesses}
    return result


def cell_witnesses(by_ph, label):
    """Combine alternates across subtypes at the cell level, never inside a recipe."""
    cells = {}
    for ph, tracks in by_ph.items():
        for k in KS:
            options = {}
            for track, profile in tracks.items():
                for witness in sorted(profile["witnesses"][k], key=str):
                    options.setdefault(witness, track)
            if options:
                cells[ph, label, k] = options
    return cells


def totals(assignments):
    total = Counter()
    for assignment in assignments.values():
        total.update(assignment)
    return total


def solve(current, proxy, targets, *, strict, required_current=None, target_rows=None):
    """Group identical source edges and optimize integer slots or review activations."""
    grouped = defaultdict(list)
    for raw, capacities in ((False, current), (True, proxy)):
        for source_id, caps in capacities.items():
            signature = tuple(sorted((cell, cap) for cell, cap in caps.items()
                                     if cap and targets.get(cell, 0)))
            if signature:
                grouped[raw, signature].append(source_id)
    upper, objective, rows, lower_rhs, upper_rhs = [], [], [], [], []

    def variable(bound, cost):
        upper.append(bound)
        objective.append(cost)
        return len(upper) - 1

    def constraint(terms, up, low=-np.inf):
        rows.append(terms)
        upper_rhs.append(up)
        lower_rhs.append(low)

    groups, cell_variables, canonical_variables = [], defaultdict(list), []
    planning_reviews = target_rows is not None
    for (raw, signature), members in grouped.items():
        edges = {cell: variable(cap * len(members), 0 if planning_reviews else -1)
                 for cell, cap in signature}
        for cell, column in edges.items():
            cell_variables[cell].append((column, 1))
        slots = [(col, 1) for col in edges.values()]
        active = None
        if raw and planning_reviews:
            active = variable(len(members), 1)
            constraint([*slots, (active, -2)], 0)
            for cell, cap in signature:
                constraint([(edges[cell], 1), (active, -cap)], 0)
        else:
            constraint(slots, 2 * len(members))
        if not raw:
            canonical_variables.extend(slots)
        groups.append((members, signature, edges, active))

    if not upper:
        return {}, 0
    if strict:
        for cell, quota in targets.items():
            constraint(cell_variables[cell], quota)
    else:
        for axis, quotas in enumerate((v2.PH_TOTALS, v2.LABEL_TOTALS, v2.K_TOTALS)):
            for key, quota in quotas.items():
                constraint([v for cell in cell_variables if cell[axis] == key
                            for v in cell_variables[cell]], quota)
    if required_current is not None:
        constraint(canonical_variables, required_current, required_current)
    if planning_reviews:
        constraint([v for variables in cell_variables.values() for v in variables], target_rows, target_rows)
    row_indices, columns, values = zip(*[(i, col, coefficient) for i, row in enumerate(rows)
                                        for col, coefficient in row])
    matrix = coo_matrix((values, (row_indices, columns)), shape=(len(rows), len(upper))).tocsc()
    result = milp(np.asarray(objective, dtype=float), integrality=np.ones(len(upper)),
                  bounds=Bounds(0, upper), constraints=LinearConstraint(matrix, lower_rhs, upper_rhs),
                  options={"mip_rel_gap": 0.0, "time_limit": 45.0})
    if result.x is None or not result.success:
        raise ValueError(f"Integer capacity proof failed: {result.message}")
    witness = np.rint(result.x).astype(int)
    if (np.any(matrix @ witness > np.array(upper_rhs)) or np.any(matrix @ witness < np.array(lower_rhs))
            or np.any(witness < 0) or np.any(witness > np.array(upper))):
        raise ValueError("Integer capacity witness violates constraints")

    allocation = {}
    for members, signature, edges, active in groups:
        group_targets = {cell: int(witness[column]) for cell, column in edges.items() if witness[column]}
        if not group_targets:
            continue
        selected = members[:witness[active]] if active is not None else members
        group, fulfilled = v2.allocate(dict.fromkeys(selected, dict(signature)), group_targets)
        if fulfilled != sum(group_targets.values()):
            raise ValueError("Cannot disaggregate solver witness into individual sources")
        allocation.update(group)
    count = sum(totals(allocation).values())
    cell_limits = targets if strict else dict.fromkeys(targets, v2.BUDGET)
    v2.verify_allocation(allocation, current | proxy, cell_limits, count)
    return allocation, count
