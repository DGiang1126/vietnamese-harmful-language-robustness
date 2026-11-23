"""Step 4 regression checks for provisional recipe and Excel review evidence."""
from scripts import c5a_step4_review_workbook as excel
from src.data import c5a_source_expansion as step
from src.data.c5_c3_aligned import Binding, Edit, Literal, Position, Recipe, Source


def test_distinct_native_edits_and_preview_cap():
    source = Source("train_000000", 0, "trung tam tinh")
    binding = Binding("r", "m")
    p1 = Position("a", 0, 9, "trung tam", (Literal("tt", (binding,)), Literal("trt", (binding,))))
    p2 = Position("b", 10, 14, "tinh", (Literal("t", (binding,)),))
    recipes = tuple(step.method.iter_train_recipes(source, step.ABB, [p1, p2], 1))
    assert len({recipe.rendered for recipe in recipes}) == 3
    assert all(len(recipe.edits) == 1 for recipe in recipes)
    first, second = step.previews(step.Finding((p1, p2), recipes))
    assert first.edits[0].position != second.edits[0].position


def test_global_overlay_deduplicates_across_sources_and_caps():
    def recipe(i, replace):
        source = Source(f"train_{i:06d}", 0, "trung tam")
        lit = Literal(replace, (Binding("rule", "mapping"),))
        pos = Position(f"pos{i}", 0, 9, "trung tam", (lit,))
        return Recipe(source, step.ABB, (Edit(pos, lit),), replace)

    base = (recipe(0, "tt"),)
    review = [("train_000001", (recipe(1, "tt"), recipe(1, "trt"))), ("train_000002", (recipe(2, "tt"),))]
    solved, subset, ids = step.simulate(base, review)
    assert len(solved) == len(subset) == 2
    assert len({r.rendered for r in solved}) == 2 and "train_000001" in ids


def test_global_proves_cap_tight_repair_subset(monkeypatch):
    quotas = ({"abbreviation": 4}, {0: 2, 1: 2}, {1: 4})
    monkeypatch.setattr(step, "MARGINALS", quotas)
    monkeypatch.setattr(step.capacity, "PH_TOTALS", quotas[0])
    monkeypatch.setattr(step.capacity, "LABEL_TOTALS", quotas[1])
    monkeypatch.setattr(step.capacity, "K_TOTALS", quotas[2])
    monkeypatch.setattr(step.capacity, "BUDGET", 4)
    candidates = []
    for i, label in enumerate((0, 0, 1, 1)):
        source = Source(f"train_{i:06d}", label, "trung tam")
        literals = tuple(Literal(f"tt{i}{v}", (Binding("rule", "map"),)) for v in range(2))
        p = Position(f"pos{i}", 0, 9, "trung tam", literals)
        candidates.append((source.source_id, tuple(step.method.iter_train_recipes(source, step.ABB, (p,), 1))))
    solved, unrestricted, ids = step.simulate((), candidates)
    assert len(solved) == len(unrestricted) == 4
    assert ids == {"train_000000", "train_000002"}


def test_excel_excel_formula_like_text_readback(tmp_path):
    path = tmp_path / "review.xlsx"
    source = dict(review_id="C5A4-000001", source_id="train_000001", raw_text="=Tiếng Việt", proposed_canonical_text="=Tiếng Việt")
    candidate = dict(review_id="C5A4-000001", source_id="train_000001", variant_text="=TV", preview_order=1)
    report = excel.create(path, [source], [candidate], [dict(metric="TOTAL", target=6012)], [], "PENDING")
    assert report["formula_cells"] == 0 and report["deterministic_serialization"] == "PASS"
    assert report["dropdowns"] == 8 and report["preview_rows"] == 1 and report["human_cells"] == "BLANK"
