from src.data import c5_c3_aligned as method, c5b_targeted_capacity as targeted
from src.data.c5a_source_expansion import capacity


def native(source, profile, alternatives):
    end = source.canonical.index(" ")
    literals = tuple(method.Literal(value, (method.Binding("rule", value),)) for value in alternatives)
    position = method.Position("first", 0, end, source.canonical[:end], literals)
    return tuple(method.iter_train_recipes(source, profile, (position,), 1))


def test_matched_global_preserves_source_counts_while_exchanging_phenomena():
    clean = method.Source("train_000001", 0, "một hai")
    hate = method.Source("train_000002", 2, "mày đấy")
    backup = method.Source("train_000003", 2, "gì thế")
    teencode, abbreviation = method.PART1[:2]
    recipes = (*native(clean, teencode, ["x", "y"]), *native(clean, abbreviation, ["a"]),
               *native(hate, teencode, ["b"]), *native(backup, teencode, ["c"]))
    quotas = ({"teencode": 2, "abbreviation": 1}, {0: 2, 2: 1}, {1: 3})
    reference = {clean.source_id: 2, hate.source_id: 1}
    edges = capacity.index_recipe_edges(recipes)
    selected = targeted.solve_matched(edges, quotas, reference)
    assert targeted.usage(selected) == reference
    assert all(not any(row.values()) for row in targeted.deficits(selected, quotas))
    assert targeted.ordered_ids(selected) == targeted.ordered_ids(
        targeted.solve_matched(capacity.index_recipe_edges(reversed(recipes)), quotas, reference))


def test_matched_global_reports_deficits_under_a_shared_rendered_hash():
    first = method.Source("train_000001", 0, "một hai")
    second = method.Source("train_000002", 0, "gì hai")
    teencode, abbreviation = method.PART1[:2]
    edges = capacity.index_recipe_edges((*native(first, teencode, ["x"]), *native(second, abbreviation, ["x"])))
    quotas = ({"teencode": 1, "abbreviation": 1}, {0: 2}, {1: 2})
    selected = targeted.solve_matched(edges, quotas, {first.source_id: 1, second.source_id: 1})
    assert len(selected) == 1
    assert [sum(axis.values()) for axis in targeted.deficits(selected, quotas)] == [1, 1, 1]
