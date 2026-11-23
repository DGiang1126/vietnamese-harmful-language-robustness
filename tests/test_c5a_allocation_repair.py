from src.data import c5a_allocation_repair as repair, c5_c3_aligned as method


def test_collision_guard_detects_same_source_cross_source_and_technical_only():
    guard = repair.CollisionGuard({repair.RAW: [("train_000001", "tiếng Việt"), ("train_000002", "đc")],
                                   "ORIGINAL_DEV": [("dev_000001", "original dev")],
                                   "CANONICAL_TRAIN": [("train_000005", "canonical train")]})
    assert guard.check("tiếng Việt", "train_000001") == ((repair.RAW, "train_000001", "EXACT", True),)
    assert guard.check("đc", "train_000001") == ((repair.RAW, "train_000002", "EXACT", False),)
    assert guard.check(" tie\u0302\u0301ng Việt\t", "train_000001") == ((repair.RAW, "train_000001", "TECHNICAL_ONLY", True),)
    assert guard.check("original dev", "train_000001")[0][:2] == ("ORIGINAL_DEV", "dev_000001")
    assert guard.check("canonical train", "train_000001")[0][:2] == ("CANONICAL_TRAIN", "train_000005")
    assert guard.check("t Việt", "train_000001") == ()


def test_residual_global_preserves_source_usage_without_joint_cell_quota(monkeypatch):
    quotas = ({"abbreviation": 1, "missing_diacritics": 1}, {0: 1, 2: 1}, {1: 2})
    monkeypatch.setattr(repair, "MARGINALS", quotas)
    monkeypatch.setattr(repair.capacity, "BUDGET", 2)
    def recipe(idx, label, profile, raw, replacement):
        source = method.Source(f"train_{idx:06d}", label, raw)
        literal = method.Literal(replacement, (method.Binding("rule", "mapping"),))
        position = method.Position(f"p{idx}-{profile}", 0, len(raw), raw, (literal,))
        edit = method.Edit(position, literal)
        return method.Recipe(source, method.PROFILES[profile], (edit,), replacement)
    abb, md = "abbreviation_v8", "missing_diacritics_v1"
    old = [recipe(0, 0, abb, "được", "đc"), recipe(1, 2, md, "mày", "may")]
    reverse_joint = [recipe(0, 0, md, "được", "duoc"), recipe(1, 2, abb, "mày", "m")]
    new_source = recipe(2, 2, abb, "mày đấy", "m đấy")
    original = {r.id: r for r in old}
    selected, objective = repair.phased_fill((), [new_source, *reverse_joint], original)
    assert objective == 0 and {r.id for r in selected} == {r.id for r in reverse_joint}
    assert repair.phased_fill((), reversed([new_source, *reverse_joint]), original) == (selected, objective)
