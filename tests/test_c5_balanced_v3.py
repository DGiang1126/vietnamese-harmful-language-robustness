from src.data import c5_balanced_v3 as audit
from src.eligibility.elongation_detector import load_elongation_targets
from src.eligibility.obfuscation_detector import load_obfuscation_leet_config
from src.perturbations.elongation import elongate_final_grapheme


def hit(text, surface, track, replacement):
    start = text.index(surface)
    return dict(start=start, end=start + len(surface), subtype=track, replacements=[replacement])


def test_elongation_stage_specific_scope_and_exact_three_copies():
    text = "quá vui rộn hát dịch"
    reserved = {s.casefold() for s in load_elongation_targets().targets} | {"dịch"}
    elong, _ = audit.broaden(text, reserved, set(), {"a": ["4"]}, [])
    assert elongate_final_grapheme("quá") == "quáaaa"
    forms = {replacement for pos in elong for replacement in pos["replacements"]}
    assert "vuiiii" in forms and "dịchhhh" not in forms and "quáááá" not in forms
    assert not audit.profiles(text, elong, "elongation")[audit.ELONG]["witnesses"][1]
    frozen = hit(text, "quá", "", "quáaaa")
    results = audit.profiles(text, [frozen, *elong], "elongation")[audit.ELONG]["witnesses"]
    assert results[1] == {"quáaaa vui rộn hát dịch"}
    assert results[2] and results[3]


def test_obf_uses_approved_forms_and_preserves_shields():
    text = "vàng bình học thú https://my.site/vàng đám-bạn"
    shield = [(text.index("bình"), text.index("bình") + len("bình"))]
    _, positions = audit.broaden(text, set(), {"thú"}, load_obfuscation_leet_config().symbol_mappings, shield)
    forms = {p["subtype"]: set(p["replacements"]) for p in positions if p["start"] == 0}
    assert forms["OBF_SEP"] == {"v.à.n.g", "v-à-n-g", "v_à_n_g"}
    assert forms["OBF_SUB_LEET"] == {"v4ng"}
    assert forms["OBF_MASK"] == {"v*ng", "và*g", "vàn*"}
    assert {text[p["start"]:p["end"]] for p in positions} == {"vàng", "học"}


def test_local_alternatives_do_not_increase_k_or_mix_subtypes():
    text = "vàng tốt học"
    first = hit(text, "vàng", "OBF_SEP", "v.à.n.g")
    first["replacements"].append("v-à-n-g")
    second = hit(text, "tốt", "OBF_SUB_LEET", "7ốt")
    third = hit(text, "học", "OBF_MASK", "h*c")
    result = audit.profiles(text, [first, second, third], "obfuscation")
    assert len(result["OBF_SEP"]["witnesses"][1]) == 2
    assert all(not profile["witnesses"][k] for profile in result.values() for k in (2, 3))


def test_cached_case_pending_position_does_not_contribute_a_slot():
    text = "Không biết"
    pending = dict(hit(text, "Không", "", "k"), holds=["CASE_PENDING"])
    result = audit.profiles(text, [pending], "teencode")["DEFAULT"]
    assert not result["positions"] and not result["witnesses"][1]


def test_spacing_overlaps_and_sentence_seam_are_checked():
    text = "vui quá thôi bạn"
    merge = [hit(text, "vui quá", "MERGE", "vuiquá"), hit(text, "quá thôi", "MERGE", "quáthôi")]
    split = hit(text, "bạn", "SPLIT", "bạ n")
    result = audit.profiles(text, [*merge, split], "spacing_manipulation")
    assert len(result["MERGE"]["positions"]) == 2 and not result["MERGE"]["witnesses"][2]
    assert not result["SPLIT"]["witnesses"][2]
    assert audit.composition("ab", [(1, 2, "\u0301")], {0, 1, 2}) is None


def test_strict_and_marginal_solvers_keep_global_cap_and_minimize_raw_activation(monkeypatch):
    a, b, c, d = ("teencode", 0, 1), ("teencode", 0, 2), ("abbreviation", 0, 1), ("abbreviation", 0, 2)
    monkeypatch.setattr(audit.v2, "PH_TOTALS", {"teencode": 2, "abbreviation": 2})
    monkeypatch.setattr(audit.v2, "LABEL_TOTALS", {0: 4})
    monkeypatch.setattr(audit.v2, "K_TOTALS", {1: 2, 2: 2})
    monkeypatch.setattr(audit.v2, "BUDGET", 4)
    current, proxy = {"existing": {a: 2, b: 2}}, {"new": {d: 2}, "reserve": {d: 1}}
    grid = {a: 1, b: 1, c: 1, d: 1}
    _, strict = audit.solve(current, proxy, grid, strict=True)
    assert strict == 3
    witness, rows = audit.solve(current, proxy, grid, strict=False, required_current=2, target_rows=4)
    assert rows == 4 and witness == {"existing": {a: 2}, "new": {d: 2}}
