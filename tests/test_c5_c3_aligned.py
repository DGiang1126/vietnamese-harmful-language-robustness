"""Synthetic fixtures for the opt-in C3-aligned C5 path."""

import ast
from bisect import bisect_right
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import itertools
import json
from pathlib import Path
from types import SimpleNamespace
import unicodedata

import pytest

from src.data import c5_c3_aligned as m, c5_c3_aligned_io as io, c5_c3_aligned_positions as pos
from src.eligibility import spacing_structural_v2 as spacing
from src.eligibility.candidate_utils import make_position_id
from src.perturbations.elongation import elongate_final_grapheme

ROOT = Path(__file__).resolve().parents[1]


def bind(source, name, a, b, *forms, origin="F", subtype="", mid=""):
    return m.Position(name, a, b, source.canonical[a:b],
                      tuple(m.Literal(literal, (m.Binding("rule", mid, subtype),)) for literal in forms), origin)


def reference(relative, names, **namespace):
    """Compile just the named pure functions. The frozen runners never execute."""
    file = pos.ARCHIVE / relative
    tree = ast.parse(file.read_text(encoding="utf-8-sig"))
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(file), "exec"), namespace)
    return SimpleNamespace(**namespace)


TC_TRACK, ABB_TRACK = m.PART1[:2]
FROZEN_VERIFIER = pos.ARCHIVE / ".work/part1_v2_benchmark_freeze_20261113_v1/build.py"
FROZEN_VERIFIER_SHA256 = "64cf86ea15961d48a5e778426f70606df069e85a947cf34b3c3cf7fe9a247972"


def frozen_component_check(source, positions, catalog, *, track=ABB_TRACK):
    """Execute only the frozen load_positions component statements on supplied positions."""
    pos.verify_pin(FROZEN_VERIFIER, FROZEN_VERIFIER_SHA256)
    module = ast.parse(FROZEN_VERIFIER.read_text(encoding="utf8"))
    function = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "load_positions")
    scopes = [n for n in ast.walk(function)
              if isinstance(n, ast.If) and ast.unparse(n.test) == "track in catalog"]
    add = next(n for n in scopes if "components.append" in ast.unparse(n))
    check = next(n for n in scopes if "CROSSING_SINGLE_WORD_SPANS" in ast.unparse(n))
    add_code = compile(ast.Module([add], []), str(FROZEN_VERIFIER), "exec")
    check_code = compile(ast.Module(check.body[:2], []), str(FROZEN_VERIFIER), "exec")

    def need(condition, message):
        if not condition:
            raise ValueError(message)

    context = dict(need=need, key=(source.source_id, track.id), track=track.id, components=[],
                   catalog={track.id: {mid: {"canonical": unit} for mid, unit in catalog.items()}})
    for position in m.consolidate(positions):
        if not position.literals:
            continue
        context.update(a=position.start, b=position.end, pid=position.id, witness=position.id,
                       p={"detector_target": unicodedata.normalize("NFC", position.original)},
                       active=[(binding.mapping_id, literal.replacement)
                               for literal in position.literals for binding in literal.bindings])
        exec(add_code, context)
    exec(check_code, context)
    return context["components"]


def lexical_fixture_position(source, track, start, end, mapping_id, *forms):
    native, bounds = pos.coordinate_map(source.canonical)
    native_offsets = {original: offset for offset, original in bounds.items()}
    a, b = native_offsets[start], native_offsets[end]
    assert native[a:b] == unicodedata.normalize("NFC", source.canonical[start:end])
    pid = make_position_id(source.source_id, track.phenomenon, "", a, b)
    return bind(source, pid, start, end, *forms, mid=mapping_id)


@pytest.mark.parametrize("track", [TC_TRACK, ABB_TRACK], ids=["tc", "abb"])
def test_lexical_overlap_keeps_admitted_phrases_and_frozen_part1_sha_alternatives(track):
    source = m.Source("dev_900043", 2, "ba\u0300 con nay 🙂")
    left = lexical_fixture_position(source, track, 0, 7, "left", "bc", "bn")
    right = lexical_fixture_position(source, track, 4, 11, "right", "cn", "cy")
    duplicate = lexical_fixture_position(source, track, 0, 7, "also-left", "bc")
    catalog = {"left": "bà con", "also-left": "bà con", "right": "con nay"}
    pool = m.consolidate((left, right, duplicate))
    assert frozen_component_check(source, pool, catalog, track=track) == []
    pos._check_lexical_components(source, track.id, pool, catalog)
    assert {p.id for p in pool} == {left.id, right.id}
    merged = next(p for p in pool if p.id == left.id)
    assert merged.literals[0].mapping_ids == ["also-left", "left"]
    assert merged.original == "ba\u0300 con"
    ranked = min(pool, key=lambda p: (sha256(
        f"{source.source_id}|{track.id}|{p.id}|part1-v2".encode()).hexdigest(), p.start, p.end, p.id))
    selected = m.select_part1(source, track, tuple(reversed(pool)))
    assert {r.edits[0].position.id for r in selected} == {ranked.id}
    assert {r.edits[0].literal for r in selected} == set(ranked.literals)
    assert all(r.source == source and r.rendered.endswith(" 🙂") for r in selected)


@pytest.mark.parametrize("track", [TC_TRACK, ABB_TRACK], ids=["tc", "abb"])
@pytest.mark.parametrize(("ranges", "left_unit", "error"), [
    (((0, 4), (2, 5)), "tinh", "CROSSING_SINGLE_WORD_SPANS"),
    (((0, 5), (2, 4)), "tinhh", "CROSSING_SINGLE_WORD_SPANS"),
    (((0, 7), (5, 7)), "tinh", "Component is not a single word"),
])
def test_lexical_overlap_retains_frozen_component_rejections(track, ranges, left_unit, error):
    source = m.Source("dev_900043", 2, "tinhh a")
    left = lexical_fixture_position(source, track, *ranges[0], "left", "x")
    right = lexical_fixture_position(source, track, *ranges[1], "right", "y")
    catalog = {"left": left_unit, "right": "a"}
    with pytest.raises(ValueError, match=error):
        frozen_component_check(source, (left, right), catalog, track=track)
    with pytest.raises(ValueError, match=error):
        pos._check_lexical_components(source, track.id, (left, right), catalog)


@pytest.mark.parametrize("track", [TC_TRACK, ABB_TRACK], ids=["tc", "abb"])
def test_lexical_overlap_scopes_mixed_mappings_to_active_single_words(track):
    source = m.Source("dev_900043", 0, "mot hai ba")
    phrase = lexical_fixture_position(source, track, 0, 7, "phrase", "x")
    component = lexical_fixture_position(source, track, 4, 7, "single", "y")
    held = replace(lexical_fixture_position(source, track, 5, 6, "held", "z"),
                   literals=(), holds=("HOLD",))
    catalog = {"phrase": "mot hai", "single": "hai", "held": "a"}
    positions = (component, phrase, held)
    assert frozen_component_check(source, positions, catalog, track=track) == [(4, 7, component.id)]
    pos._check_lexical_components(source, track.id, positions, catalog)

    # A single-word emitter sharing a phrase position joins the component
    # check even if the same literal also has a multi-word emitting ID.
    conflict = replace(phrase, literals=(m.Literal("x", (m.Binding("rule", "phrase"),
                                                        m.Binding("rule", "single"))),))
    with pytest.raises(ValueError, match="Component is not a single word"):
        frozen_component_check(source, (conflict,), catalog, track=track)
    with pytest.raises(ValueError, match="Component is not a single word"):
        pos._check_lexical_components(source, track.id, (conflict,), catalog)


@pytest.mark.parametrize("track", [TC_TRACK, ABB_TRACK], ids=["tc", "abb"])
def test_lexical_overlap_part2_rejects_pair_and_preserves_compatible_alternative(track):
    source = m.Source("train_900043", 0, "một hai ba bốn năm")
    left = lexical_fixture_position(source, track, 0, 7, "left", "x")
    right = lexical_fixture_position(source, track, 4, 10, "right", "y")
    third = lexical_fixture_position(source, track, 11, 14, "third", "z")
    fourth = lexical_fixture_position(source, track, 15, 18, "fourth", "q")
    pool = (left, right, third, fourth)
    condition = m.PART2[m.PART1.index(track)]
    for k in (2, 3):
        recipes = list(m.iter_train_recipes(source, condition, pool, k))
        assert len(recipes) == {2: 5, 3: 2}[k]
        assert all(not {left.id, right.id} <= {e.position.id for e in r.edits} for r in recipes)
    quartet = m.find_quartet(replace(source, source_id="dev_900043"), condition, pool)
    ids = {edit.position.id for edit in quartet[-1].edits}
    assert len(quartet) == 4 and {third.id, fourth.id} <= ids
    assert len(ids & {left.id, right.id}) == 1


def real_lexical_overlap_evidence(source, pool, pins, track, expected_mappings):
    """Compare the real C5 positions to the frozen guard and rank only."""
    stage = pos.ARCHIVE / "STAGE_H_PART1_OFFICIAL_SOURCE_SAMPLING_20261111_V1/STAGE_H_PART1_SAMPLING_MANIFEST.json"
    pos.verify_pin(stage, "9d04d443cbc6b15642b79df849276160461266ed7024d6721183a130e869ed9b")
    authority = json.loads(stage.read_bytes())["authoritative_inputs"]["v8_target_identity_authority"]
    path = Path(authority["path"])
    pos.verify_pin(path, authority["sha256"])
    resource = json.loads(path.read_bytes())["resources"][track.phenomenon]["identities"]
    catalog = {r["mapping_id"]: r["canonical"] for r in resource}
    condition = m.PART2[m.PART1.index(track)]
    part1 = pool.part1[track.id]
    part2 = pool.part2[condition.id]
    crossing = [p for p in part1 if (p.start, p.end) in expected_mappings]
    assert len(crossing) == 2 and all(p.literals for p in crossing)
    assert {(p.start, p.end): {mid for l in p.literals for mid in l.mapping_ids} for p in crossing} == expected_mappings
    components = frozen_component_check(source, part1, catalog, track=track)
    component_ids = {pid for _, _, pid in components}
    assert not any(p.id in component_ids for p in crossing)
    assert all(p.id == lexical_fixture_position(source, track, p.start, p.end, "identity-only").id for p in crossing)
    pos._check_lexical_components(source, track.id, part1, catalog)
    policy = reference("PART1_V2_RISK_PREFLIGHT_20261113_V1/.work/policy.py",
                       ("sha", "rank_positions"), sha256=sha256, V2="part1-v2")
    ranking = policy.rank_positions(source.source_id, track.id, [
        dict(position_id=p.id, start_char=p.start, end_char=p.end) for p in part1 if p.literals])
    selected = m.select_part1(source, track, part1)
    winner = next(p for p in part1 if p.id == ranking[0][3])
    assert {r.edits[0].position.id for r in selected} == {winner.id}
    assert {r.edits[0].literal for r in selected} == set(winner.literals)
    assert selected == m.select_part1(source, track, tuple(reversed(part1)))
    part2_by_id = {p.id:p for p in part2}
    pair = [part2_by_id[p.id] for p in crossing]
    assert all(p.literals for p in pair)
    assert m._render(source, condition, tuple(m.Edit(p, p.literals[0]) for p in pair)) is None
    quartet = m.find_quartet(source, condition, part2)
    if quartet:
        assert len(quartet) == 4
        ids = {e.position.id for e in quartet[-1].edits}
        assert len(ids & {p.id for p in pair}) <= 1
    return dict(source_id=source.source_id, label_id=source.label_id, canonical_sha256=source.canonical_sha256,
                resource_pins=pins, frozen_component_positions=components,
                detected_part1_positions=[pos.position_record(p) for p in part1],
                overlapping_position_ids=[p.id for p in crossing], frozen_ranked_position_ids=[r[3] for r in ranking],
                selected_part1_position_id=winner.id, selected_part1=[r.witness() for r in selected],
                part2_overlapping_pair_rejected=True, part2_quartet=[r.witness() for r in quartet])


def real_abb_overlap_evidence(source, pool, pins):
    result = real_lexical_overlap_evidence(source, pool, pins, ABB_TRACK, {
        (272, 282): {"BL355_8b91295cf016", "DISC_84a557f2d2f87889"},
        (276, 286): {"G2M_UNIT_005615"},
    })
    assert len(result["part2_quartet"]) == 4
    return result


def real_tc_overlap_evidence(source, pool, pins):
    return real_lexical_overlap_evidence(source, pool, pins, TC_TRACK, {
        (70, 76): {"R41_VOTE_bb4747395afa2acf4037"},
        (74, 80): {"R41_VOTE_00cc28287ec47a0afe47"},
    })


def test_real_dev_002630_abb_overlap_matches_frozen_verifier_and_rank(capsys):
    source = next(s for s in io.load_population(ROOT, "DEV")[0] if s.source_id == "dev_002630")
    assert source.label_id == 2
    assert source.canonical_sha256 == "ba780cf754fb4f5183f33254c9c3580fecf6dcf24352073daa41e7d67623c351"
    detect, pins = io.make_detector(ROOT)
    out = real_abb_overlap_evidence(source, detect([source])[source.source_id], pins)
    with capsys.disabled():
        print("REAL_ABB_REPLAY", m.digest(m.compact(out)), out["selected_part1_position_id"], len(out["selected_part1"]))


def test_real_dev_000066_tc_overlap_matches_frozen_verifier_and_rank(capsys):
    source = next(s for s in io.load_population(ROOT, "DEV")[0] if s.source_id == "dev_000066")
    assert source.label_id == 0
    assert source.canonical_sha256 == "4a603c2940afb4d7d07417ac773901f1c887f4f01c0a9fb1ad17d9cbd53ab2a6"
    detect, pins = io.make_detector(ROOT)
    out = real_tc_overlap_evidence(source, detect([source])[source.source_id], pins)
    with capsys.disabled():
        print("REAL_TC_REPLAY", m.digest(m.compact(out)), out["selected_part1_position_id"], len(out["selected_part1"]))


def test_part1_uses_frozen_sha_rank_with_all_distinct_literals():
    source = m.Source("dev_900001", 0, "không không")
    track = m.PART1[0]
    left, right = [make_position_id(source.source_id, "teencode", "", a, b) for a, b in ((0, 5), (6, 11))]
    a = bind(source, left, 0, 5, "ko", mid="l")
    b = bind(source, right, 6, 11, "k", "ko", mid="r1")
    duplicate = bind(source, right, 6, 11, "ko", mid="r2")
    for i in range(900001, 900030):
        candidate = replace(source, source_id=f"dev_{i}")
        native = [make_position_id(candidate.source_id, "teencode", "", p.start, p.end) for p in (a, b)]
        left_pos, right_pos = replace(a, id=native[0]), replace(b, id=native[1])
        assert m.part1_key(candidate, track.id, right_pos)[0] == sha256(
            f"{candidate.source_id}|{track.id}|{native[1]}|part1-v2".encode()).hexdigest()
        if m.part1_key(candidate, track.id, right_pos) < m.part1_key(candidate, track.id, left_pos):
            both = m.select_part1(candidate, track, (left_pos, right_pos, replace(duplicate, id=native[1])))
            assert [r.rendered for r in both] == ["không k", "không ko"]
            assert both[1].edits[0].literal.mapping_ids == ["r1", "r2"]
            return
    pytest.fail("Fixture did not create a right-hand SHA winner")


@pytest.mark.parametrize("p2_index", [0, 1])
def test_lexical_quartet_matches_frozen_position_and_alternative_reference(p2_index):
    source = m.Source("dev_900001", 0, "một hai ba bốn")
    profile = m.PART2[p2_index]
    candidates = [bind(source, p, a, b, "x", "y", mid="m")
                  for p, a, b in [("phrase", 0, 7), ("one", 0, 3), ("two", 4, 7),
                                  ("three", 8, 10), ("four", 11, 14)]]
    def need(condition, message):
        assert condition, message
    track = m.PART1[p2_index].id
    if p2_index == 0:
        r = reference(".work/part2_tc_k123_final_only_preflight_20261115_v1/build.py",
                      ("coord", "overlaps", "footprint", "compatible", "capacity", "projection", "choices"),
                      sha=m.digest, j=m.compact, need=need, TC=track,
                      POSB="unused", ALT1="part2-teencode-k123-alternative-surface-v1", ALT2="unused")
        pool = [dict(id=p.id, span=[p.start,p.end], footprint=[p.start,p.end],
                     alternatives={l.replacement:l.mapping_ids for l in p.literals}) for p in candidates]
        _, pick = r.projection(pool, source.source_id, "A")
        expected = [(p["id"], r.choices(source.source_id, p)[0]) for p in pick]
    else:
        r = reference(".work/part2_abb_k123_official_source_freeze_20261115_v1/freeze.py",
                      ("p_key", "a_key", "half_overlap", "compatible", "e_greedy", "position_select", "alternative_select"),
                      sha=m.digest, T=track, ANS="part2-abb-k123-alternative-surface-v1-proposed",
                      json=json, need=need, it=itertools)
        pool = [dict(id=p.id, span=[p.start,p.end], footprint=[p.start,p.end],
                     alts={l.replacement:l.mapping_ids for l in p.literals}) for p in candidates]
        _, pick = r.position_select(pool, source.source_id, True)
        expected = [(p["id"], r.alternative_select(source.source_id, p, True)[0]) for p in pick]
    quartet = m.find_quartet(source, profile, candidates)
    assert [(e.position.id, e.literal.replacement) for e in quartet[-1].edits] == expected
    assert [r.k for r in quartet] == [0, 1, 2, 3]
    assert quartet[1].edits == quartet[3].edits[:1]
    assert quartet[2].edits == quartet[3].edits[:2]


def test_train_k2_independent_of_quartet_and_lazily_keeps_all_literals():
    source = m.Source("train_900001", 2, "một hai ba")
    positions = (bind(source, "a", 0, 7, "x", "y"),
                 bind(source, "b", 4, 7, "u", "v"),
                 bind(source, "c", 8, 10, "z"))
    assert not m.find_quartet(replace(source, source_id="dev_900001"), m.PART2[0], positions)
    assert len(tuple(m.iter_train_recipes(source, m.PART1[0], positions, 1))) == 5
    assert {r.rendered for r in m.iter_train_recipes(source, m.PART2[0], positions, 2)} == {
        "x z", "y z", "một u z", "một v z"}
    with pytest.raises(ValueError, match="Invalid source"):
        list(m.iter_train_recipes(replace(source, source_id="dev_900001"), m.PART2[0], positions, 2))


def test_quartet_search_skips_prefix_that_cannot_replay():
    source = m.Source("dev_900001", 0, "ban beo lao vui")
    pool = (bind(source, "bad", 0, 3, "ban"),
            bind(source, "first", 4, 7, "beoooo"),
            bind(source, "second", 8, 11, "laoooo"),
            bind(source, "third", 12, 15, "vuiiii"))
    quartet = m.find_quartet(source, m.PART2[4], pool)
    assert [e.position.id for e in quartet[-1].edits] == ["first", "second", "third"]
    assert quartet[-1].rendered == "ban beoooo laoooo vuiiii"


@pytest.mark.parametrize("frozen_count", [0, 1, 2, 3])
def test_obf_frozen_first_and_single_subtype(frozen_count):
    source = m.Source("dev_900001", 0, "ban beo lao vui")
    condition = m.PART2[5]
    candidates = [bind(source, f"p{i}", a, a + 3, ".".join(source.canonical[a:a + 3]),
                       origin="F" if i < frozen_count else "G", subtype=condition.route)
                  for i, a in enumerate((0, 4, 8, 12))]
    quartet = m.find_quartet(source, condition, candidates)
    assert Counter(edit.position.origin for edit in quartet[-1].edits) == {
        key: n for key, n in (("F", frozen_count), ("G", 3 - frozen_count)) if n}
    wrong = bind(source, "wrong", 0, 3, "b*n", subtype="OBF_MASK")
    with pytest.raises(ValueError, match="Mixed"):
        m.find_quartet(source, condition, [wrong, *candidates])


@pytest.mark.parametrize("index", [5, 6, 7])
def test_obf_selector_and_literal_binding_match_frozen_helper(index):
    condition = m.PART2[index]
    sub = condition.id.removeprefix("OBF_FF_GF_")
    source = m.Source("dev_900001", 0, "ban beo lao vui")
    cases = {
        "SEP": [("b.a.n", "b-a-n"), ("b.e.o",), ("l.a.o",), ("v.u.i",)],
        "LEET": [("b4n", "bàn"), ("b3o",), ("l4o", "la0"), ("vu1", "vu!")],
        "MASK": [("b*n", "ba*"), ("b*o",), ("l*o",), ("v*i",)],
    }
    pool = [bind(source, f"p{i}", a, a + 3, *forms, origin="F" if i == 2 else "G",
                 subtype=condition.route) for i, (a, forms) in enumerate(zip((0, 4, 8, 12), cases[sub], strict=True))]
    r = reference(".work/part2_obf_ff_gf_20261113_v1/audit_ff.py",
                  ("profile_id", "position_key", "overlaps", "optimal", "pick", "alternative"),
                  VERSION=m.OBF_RANK_VERSION, F="F", a=SimpleNamespace(j=m.compact, sha=m.digest),
                  bisect_right=bisect_right)
    native = [SimpleNamespace(id=p.id, start=p.start, end=p.end, origin=p.origin,
                              forms=[(lit.replacement, ()) for lit in p.literals]) for p in pool]
    chosen, _, _ = r.pick(source.source_id, sub, native)
    expected = [(p.id, r.alternative(source.source_id, sub, p)[0]) for p in chosen]
    result = m.find_quartet(source, condition, pool)
    assert [(e.position.id, e.literal.replacement) for e in result[-1].edits] == expected


def test_el_native_and_generalized_terminal_remain_distinct():
    text = "quá bé rộn vui dịch"
    source = m.Source("dev_900001", 0, text)
    frozen = bind(source, "f", 0, 3, elongate_final_grapheme("quá"))
    general = tuple(pos._general_elongation(source, [frozen], {"quá", "dịch"}))
    assert [(p.original, p.literals[0].replacement) for p in general] == [("rộn", "rộnnnn"), ("vui", "vuiiii")]
    assert frozen.literals[0].replacement == "quáaaa"
    assert m.find_quartet(source, m.PART2[4], (frozen, *general))[-1].rendered == "quáaaa bé rộnnnn vuiiii dịch"


def test_el_part2_rejects_frozen_literal_that_rewrites_original_nfd():
    text = unicodedata.normalize("NFD", "quá") + " vui"
    source = m.Source("dev_900001", 0, text)
    nfd = bind(source, "f", 0, 4, elongate_final_grapheme("quá"))
    assert m.select_part1(source, m.PART1[4], [nfd])
    held = pos._frozen_elongation_for_part2(nfd)
    assert not held.literals and held.holds == ("FROZEN_NATIVE_NFC_CHANGES_ORIGINAL_SLICE",)
    assert [p.original for p in pos._general_elongation(source, [held], set())] == ["vui"]


@pytest.mark.parametrize("text,guards", [
    ("sinh viên học rồi", ()), ("đẹp, trai  quá", ()), ("🙂 sinh viên", ()),
    ("đẹp\u200d trai", ()), ("nhóm này bạn", ((0, 4),)), ("đẹp\xa0trai", ()),
    ("mạng vi.example com", ()), ("sinh\tviên\nđẹp trai", ()), ("công nghệ thông tin", ()),
    (unicodedata.normalize("NFD", "đẹp trai quá"), ()),
])
def test_scenario_b_matches_frozen_seam_guard(text, guards):
    r = reference(".work/part2_merge_any_space_preflight_20261114_v1/run.py",
                  ("cp", "registry", "geometry", "b_guard"),
                  RULES=pos.MERGE_GUARDS, U=unicodedata, NONSPACE=pos._NONSPACE,
                  need=lambda condition, message: None)
    source = m.Source("dev_900001", 0, text)
    edges, left, right, rl, rr = r.geometry(spacing, text)
    known = r.registry(spacing, text, [(a, b, "synthetic") for a, b in guards])
    expected = {i: tuple(r.b_guard(spacing, text, i, left, right, rl, rr, known)) for i, ch in enumerate(text)
                if ch == " " and i in rl and i + 1 in rr and i in edges and i + 1 in edges}
    actual = tuple(pos.scenario_b_positions(source, guards))
    assert {p.start: p.holds for p in actual} == expected
    assert all(p.original == " " and p.end == p.start + 1 for p in actual)


def test_runtime_b_lf_exact_alignment(monkeypatch):
    segmenter, pins = pos.runtime_b()
    assert len(pins) == 4
    cases = [
        ("Hôm nay đẹp trai quá", ["Hôm_nay đẹp_trai quá"], [(0, 7), (8, 16)]),
        ("Hôm nay\nđẹp trai quá", ["Hôm_nay", "đẹp_trai quá"], [(0, 7), (8, 16)]),
        ("Hôm nay\r\nđẹp trai quá", ["Hôm_nay", "đẹp_trai quá"], [(0, 7), (9, 17)]),
        (unicodedata.normalize("NFD", "Hôm nay đẹp trai quá"),
         [unicodedata.normalize("NFD", "Hôm nay đẹp trai quá")], []),
    ]
    for text, expected, bounds in cases:
        actual = segmenter(text)
        assert actual == expected
        source = spacing.CandidateSource("dev_900001", text, 0)
        detected = spacing.detect_merge_candidates(source, segmenter=lambda _: actual)
        assert [g.span for g in detected.groups] == bounds
        assert all(g.group_id == spacing._id(source, "intra_group", *g.span) for g in detected.groups)
    monkeypatch.setattr(pos.shutil, "which", lambda _: None)
    with pytest.raises(spacing.SegmentationUnavailable, match="MERGE_UNAVAILABLE"):
        pos.runtime_b()


@pytest.fixture(scope="module")
def live_batch():
    detector, pins = io.make_detector(ROOT)
    sources = [
        m.Source("dev_900011", 0, "Hôm nay đẹp trai quá"),
        m.Source("dev_900012", 1, "không tôi được quá vãi nhắn tin thấy nhà nhau"),
        m.Source("dev_900013", 2, "🙂 ĐỎ Đẹp sức khỏe thôi"),
    ]
    result = detector(sources)
    return sources, result, pins


def test_all_18_live_profile_dispatches(live_batch):
    sources, pools, pins = live_batch
    rows = list(io.dev_audit_rows(sources, pools))
    assert len(rows) == 3 * 18
    assert {row["profile"] for row in rows if row["witnesses"]} == set(m.PROFILES)
    assert len(m.PART1) == 8 and len(m.PART2) == 10
    assert {row["profile"] for row in rows[:18]} == set(m.PROFILES)
    assert len(pins) >= len(pos.RULE_PINS) + 4
    assert any(binding.subtype == "KEY_DUP" for pool in pools.values()
               for p in pool.part1["keyboard_v1"] for lit in p.literals for binding in lit.bindings)
    assert all(binding.subtype == "KEY_IME" for pool in pools.values()
               for p in pool.part2["KEYBOARD_IME_K123_v1"] for lit in p.literals for binding in lit.bindings)
    assert any(e["replacement"] == "DO" for row in rows if row["profile"] == "missing_diacritics_v1"
               for w in row["witnesses"] for e in w["edits"]) or any(
        l.replacement == "DO" for p in pools["dev_900013"].part1["missing_diacritics_v1"] for l in p.literals)
    frozen_parent = pools["dev_900012"].part1["OBF_v7"][0]
    assert all(p.id.startswith("pm001_pos_") for p in pools["dev_900012"].part1["OBF_v7"])
    assert {b.subtype for l in frozen_parent.literals for b in l.bindings} == {"OBF_SEP", "OBF_MASK", "OBF_SUB_LEET"}
    assert all(p.original != frozen_parent.original for cond in m.PART2[5:8]
               for p in pools["dev_900012"].part2[cond.id] if p.origin == "G")


def test_multi_space_group_is_one_position_and_keeps_exact_nfd(live_batch):
    source = m.Source("dev_900014", 0, unicodedata.normalize("NFD", "🙂 học công nghệ thông tin"))
    segmenter = lambda text: (unicodedata.normalize("NFD", "🙂 học công_nghệ_thông_tin"),)
    res = replace(pos.load_resources(ROOT), segmenter=segmenter)
    receipt = dict(shadows={source.source_id: []}, blocked={}, rows=[], reserved=[], leet={})
    positions = pos.detect([source], res, receipt)[source.source_id].part1["Spacing_v2_MERGE"]
    group, = positions
    recipe, = m.select_part1(source, m.PART1[-1], positions)
    assert group.original.count(" ") == 3 and recipe.k == 1
    assert recipe.rendered == unicodedata.normalize("NFD", "🙂 học côngnghệthôngtin")


def test_deterministic_coverage_manifest_and_witness_replay(live_batch, tmp_path):
    sources, pools, pins = live_batch
    a, b = tmp_path / "a", tmp_path / "b"
    io.write_split(a, sources, pools, "DEV", {}, pins)
    io.write_split(b, sources, pools, "DEV", {}, pins)
    for name in (io.MANIFEST, io.PROFILE_ROWS):
        assert (a / name).read_bytes() == (b / name).read_bytes()
    manifest = a / io.MANIFEST
    sha = sha256(manifest.read_bytes()).hexdigest()
    io.verify_dev_manifest(manifest, sha, sources, {}, pins)
    assert len(tuple(io.replay_dev_rows(manifest, sources, pools))) == 54
    assert len(sha) == 64
    artifact = a / io.PROFILE_ROWS
    rows = artifact.read_text(encoding="utf8").splitlines()
    altered = json.loads(rows[0])
    altered["E"] += 1
    rows[0] = m.compact(altered)
    artifact.write_text("\n".join(rows) + "\n", encoding="utf8", newline="\n")
    with pytest.raises(ValueError, match="SHA-256 drift"):
        io.verify_dev_manifest(manifest, sha, sources, {}, pins)
    with pytest.raises(ValueError, match="witness replay drift"):
        list(io.replay_dev_rows(manifest, sources, pools))
    print("FIXTURE_REPLAY", sha)


def test_train_audit_preserves_exact_pool_with_lower_bound_solver_index(tmp_path):
    source = m.Source("train_900001", 0, "không không")
    track = m.PART1[0]
    pool = (bind(source, "p1", 0, 5, "k", "ko"),
            bind(source, "p2", 6, 11, "k", "ko"))
    evidence = pos.PositionPools({profile.id: pool if profile == track else () for profile in m.PART1},
                                 {profile.id: () for profile in m.PART2}, {})
    out = tmp_path / "train"
    info = io.write_split(out, (source,), {source.source_id: evidence}, "TRAIN", {}, {}, solver_edge_limit=2)
    row = json.loads((out / io.PROFILE_ROWS).read_text(encoding="utf8").splitlines()[0])
    assert row["E"] == 2 and sum(len(p["literals"]) for p in row["positions"]) == 4
    assert info["solver_index"]["kept_rendered_edges"] == 2
    assert info["solver_index"]["omitted_recipe_occurrences"] == 2
    assert {result["result_bound"] for result in info["capacity"].values()} == {"LOWER_BOUND"}
    assert {result["selected"] for result in info["capacity"].values()} == {2}
