"""Validate quota margins, shared source caps, and collision fallback."""

from collections import Counter

from src.data import c5_balanced_capacity as plan
from src.data import c5_train_candidates as c5


def test_integer_cells_preserve_every_quota_margin():
    quotas = plan.joint_quotas()
    assert len(quotas) == 63
    for axis, expected in enumerate((plan.PH_TOTALS, plan.LABEL_TOTALS, plan.K_TOTALS)):
        actual = Counter()
        for cell, quota in quotas.items():
            actual[cell[axis]] += quota
        assert actual == expected
    assert sum(quotas.values()) == plan.BUDGET


def test_maximum_allocation_shares_source_cap_between_phenomena_and_k():
    a = ("teencode", 0, 1)
    b = ("abbreviation", 0, 2)
    c = ("elongation", 0, 3)
    caps = {"s1": {a: 2, b: 2, c: 1}, "s2": {a: 1}, "s3": {c: 1}}
    assignments, total = plan.allocate(caps, {a: 2, b: 3, c: 2})
    assert total == 4
    assert sum(assignments["s1"].values()) == 2
    assert assignments["s2"] == {a: 1}
    assert assignments["s3"] == {c: 1}


def test_aligned_solver_keeps_duplicate_cell_evidence_and_allocates_one_rendered_row():
    from src.data import c5_c3_aligned as m

    source = m.Source("train_900001", 0, "một hai ba")
    other = m.Source("train_900002", 0, "gì hai ba")
    def recipes(owner, profile, choices):
        position = m.Position("native", 0, owner.canonical.index(" "), owner.canonical.split()[0], tuple(
            m.Literal(value, (m.Binding("rule", f"m_{value}"),)) for value in choices))
        return list(m.iter_train_recipes(owner, profile, [position], 1))

    stream = (recipes(source, m.PART1[0], ["x", "y", "z"])
              + recipes(source, m.PART1[1], ["x"])
              + recipes(other, m.PART1[1], ["x"]))
    edges = plan.index_recipe_edges(stream)
    bounded, omitted = plan.index_recipe_edges(stream, edge_limit=1)
    assert len(bounded) == 3 and sum(omitted.values()) == 2
    duplicated = m.digest("x hai ba")
    assert len([key for key in edges if key[0] == duplicated]) == 3
    strict = {(p.phenomenon, 0, 1): q for p, q in zip(m.PART1[:2], (2, 2), strict=True)}
    marginals = ({m.PART1[0].phenomenon: 2, m.PART1[1].phenomenon: 2}, {0: 4}, {1: 4})
    for policy in ("STRICT_63_CELLS", "GLOBAL_MARGINAL_QUOTAS"):
        got = plan.solve_recipe_edges(edges, policy, targets=strict, marginals=marginals)
        again = plan.solve_recipe_edges(plan.index_recipe_edges(reversed(stream)), policy,
                                        targets=strict, marginals=marginals)
        assert [recipe.id for recipe in got] == [recipe.id for recipe in again]
        assert len(got) == 3
        assert sum(r.source == source for r in got) == 2
        assert len({r.rendered for r in got}) == len(got)
        assert sum(r.rendered == "x hai ba" for r in got) == 1


def test_residual_can_move_a_current_slot_to_make_room_for_a_new_source():
    a = ("teencode", 0, 1)
    b = ("abbreviation", 0, 2)
    caps = {"current": {a: 2, b: 2}, "new": {a: 2}}
    current = {"current": {a: 2}}
    assignments, total = plan.allocate(caps, {a: 2, b: 2}, initial=current)
    assert total == 4
    assert assignments == {"current": {b: 2}, "new": {a: 2}}


def test_exact_collision_holds_until_group_has_scoped_evidence():
    rows = [
        dict(source_id="train_000016", source_row_index=16, source_hash="a",
             original_text="Nguồn hai", canonical="Nguồn chuẩn", canonical_sha256="digest",
             label_id=0, overlap_targets=[]),
        dict(source_id="train_000005", source_row_index=5, source_hash="b",
             original_text="Nguồn một", canonical="Nguồn chuẩn", canonical_sha256="digest",
             label_id=0, overlap_targets=[]),
    ]
    kept, decisions = plan.resolve_collisions([rows], {})
    assert kept == {}
    assert {row["disposition"] for row in decisions} == {"HOLD_SEMANTIC_EQUIVALENCE_UNCONFIRMED"}
    fingerprint = decisions[0]["group_fingerprint"]
    kept, decisions = plan.resolve_collisions([rows], {fingerprint: "Evidence"})
    assert kept == {"train_000005": ["train_000005", "train_000016"]}
    assert [row["disposition"] for row in decisions] == ["RETAIN_REPRESENTATIVE", "MERGED_ALIAS"]
    rows[0]["overlap_targets"] = [{"split": "TEST"}]
    assert plan.resolve_collisions([rows], {fingerprint: "Evidence"})[0] == {}


def test_raw_proxy_rejects_pending_and_requires_nonoverlap_in_one_subtype():
    payload = dict(
        spans=[[0, 4, [0]], [2, 4, [0]], [5, 8, [0]], [9, 14, [1]], [15, 18, [2]]],
        rules=[["rule", "A", "scope", "OK", True], ["rule", "A", "scope", "CANDIDATE_CASE_PENDING", True],
               ["other", "B", "scope", "OK", True]],
    )
    capacity, profiles = plan.raw_proxy({"candidate_positions": c5.compact(payload)})
    assert capacity == {1: 2, 2: 2, 3: 0}
    assert profiles["A"]["E"] == 3
    assert profiles["B"]["E"] == 1
