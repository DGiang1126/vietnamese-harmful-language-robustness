"""Synthetic technical vectors and live sealed-inventory checks; no Part1 run."""
from copy import deepcopy
import hashlib
import json
import unicodedata

import pandas as pd
import pytest

from src.eligibility import obf_whole_span_candidate as v6
from src.eligibility import obf_whole_span_policy as p
from src.eligibility import obf_post_lexical_candidate as v5
from src.eligibility import obf_post_lexical_policy as old
from src.eligibility.obfuscation_detector import load_obfuscation_leet_config


@pytest.fixture(scope="module")
def sealed():
    return v6.load_resource()


def frame(*texts):
    return pd.DataFrame([dict(source_id="SYNTHETIC_"+str(i), canonical_draft=t, label=0)
                         for i, t in enumerate(texts)])


@pytest.fixture(scope="module")
def runtime():
    texts = ["ngu", "hiếp dâm", "hiếp dâm và ngu dốt", "(HIẾP DÂM) ngu",
             unicodedata.normalize("NFD", "🙂hiếp dâm và bắc kỳ!"),
             "bắc kì, bắc kỳ; nam kì / nam kỳ", "đầu buồi và buồi",
             "đá phò; vãi đái", "khựa đít phế chặt điên",
             "hiếp  dâm", "hiếp\tdâm", "hiếp\ndâm", "hiếp\u00a0dâm",
             "xhiếp dâm", "hiếp dâmx", "hiếp-dâm", "hiếp_dâm",
             "#ngu @ngu https://site/ngu", "dâm dục và mại dâm", "ngu dốt ngu dốt"]
    source = frame(*texts)
    return source, v6.detect_candidates(source)


def test_exact_inventory_and_lexical_exclusions(sealed):
    c, a, base, prov = sealed
    assert len(c["approved_targets"]) == 245
    assert sum(t["scope"] != "SINGLE_TOKEN" for t in a["targets"]) == 159
    assert c["approved_targets"] == [t["canonical"] for t in base["targets"]]
    assert "đồ bỏ" not in c["approved_targets"]
    assert prov["release_authorized"] is False


def test_all_477_controls_reconciled_without_double_counting(sealed):
    _, a, _, _ = sealed
    controls = a["predecessor_multi_controls"]
    assert len(controls) == 477
    links = {i for r in a["multi_mapping_inventory"]+a["multi_no_form_controls"] for i in r["predecessor_control_ids"]}
    assert links == {r["mapping_id"] for r in controls}
    assert all(r["variant"] is not None for r in a["multi_mapping_inventory"])
    assert all(r["variant"] is None for r in a["multi_no_form_controls"])


def test_historical_class_hypotheses_preserved(sealed):
    _, a, base, _ = sealed
    for t, u in zip(a["targets"], base["targets"]):
        assert t["class_metadata"] == p.class_metadata(u)
    hi = next(t for t in a["targets"] if t["canonical"] == "hiếp dâm")
    assert "MULTISYLLABIC_LEXICAL_WORD_HYPOTHESIS" in hi["class_metadata"]["class_hypotheses"]
    assert any("ATOMIC_EXPRESSION_HYPOTHESIS" in t["class_metadata"]["class_hypotheses"] for t in a["targets"])


def test_all_single_mapping_statuses_exactly_preserved(sealed):
    _, a, base, _ = sealed
    ids = {t["target_id"] for t in base["targets"] if t["scope"] == "SINGLE_TOKEN"}
    assert a["preserved_single_inventory"] == [r for r in base["technical_inventory"] if r["target_id"] in ids]
    assert sum(r["variant"] is not None for r in a["preserved_single_inventory"]) == 598


def test_buoi_nine_holds_and_no_component_laundering(sealed, runtime):
    _, a, _, _ = sealed
    assert len([r for r in a["preserved_single_inventory"] if r["target_id"] == "G2M_UNIT_008933" and r["status"] == p.HOLD]) == 9
    rows = runtime[1]
    assert not rows.loc[rows.canonical_target.eq("buồi"), "emitted"].any()
    for m in a["multi_mapping_inventory"]:
        for route in m["routes"]:
            if route["component"] == "buồi":
                assert route["status"] != p.ACTIVE


def test_seven_new_collision_holds_preserved(sealed):
    _, a, base, _ = sealed
    old_by_id = {r["mapping_id"]: r for r in a["preserved_single_inventory"]}
    assert len(base["new_collision_audit"]) == 7
    for collision in base["new_collision_audit"]:
        assert old_by_id[collision["mapping_id"]]["status"] == p.HOLD


def test_source_case_and_nfc_nfd_roundtrip(runtime):
    f, rows = runtime
    for r in rows.loc[rows.emitted].to_dict("records"):
        raw = f.set_index("source_id").loc[r["source_id"], "canonical_draft"]
        nfc = unicodedata.normalize("NFC", raw)
        s, e = r["parent_start_char"], r["parent_end_char"]
        rs, re = r["parent_raw_start_char"], r["parent_raw_end_char"]
        assert r["output_sentence"] == nfc[:s]+r["new_whole_span"]+nfc[e:]
        assert r["raw_output_sentence"] == raw[:rs]+r["new_whole_span"]+raw[re:]
        assert r["raw_output_sentence"][:rs]+raw[rs:re]+r["raw_output_sentence"][rs+len(r["new_whole_span"]):] == raw
    upper = rows.loc[rows.source_id.eq("SYNTHETIC_3") & rows.canonical_target.eq("hiếp dâm") & rows.emitted]
    assert len(upper) > 0
    assert any("DÂM" in s for s in upper.new_whole_span)


def test_every_component_and_operator_independently_screened(sealed):
    _, a, _, _ = sealed
    hi = [r for r in a["multi_mapping_inventory"] if r["canonical"] == "hiếp dâm"]
    routes = [q for r in hi for q in r["routes"]]
    assert {r["component_index"] for r in routes} == {0, 1}
    assert {r["subtype"] for r in routes} == set(p.SUBTYPES)


def test_one_component_no_cartesian_combinations(runtime):
    rows = runtime[1]
    mappings = load_obfuscation_leet_config().symbol_mappings
    for r in rows.loc[rows.emitted & rows.canonical_target.str.contains(" ")].to_dict("records"):
        for route in r["generation_routes"]:
            if route["status"] != p.ACTIVE:
                continue
            assert old.valid_shape(route["component"], route["subtype"], route["component_variant"], mappings)
            start = route["component_start_char"]-r["parent_start_char"]
            end = route["component_end_char"]-r["parent_start_char"]
            assert r["new_whole_span"] == r["original_whole_span"][:start]+route["component_variant"]+r["original_whole_span"][end:]
            assert route["component_start_char"] >= r["parent_start_char"]
            assert route["component_end_char"] <= r["parent_end_char"]


def test_sep_one_application_can_have_multiple_insertions(runtime):
    rows = runtime[1]
    routes = [q for r in rows.loc[rows.emitted].to_dict("records") for q in r["generation_routes"]
              if q["subtype"] == "OBF_SEP" and len(q["component"]) > 2]
    assert any(len(q["edit_operations"]) > 1 for q in routes)


def test_actual_edit_trace_rebuilds_selected_component(runtime):
    for row in runtime[1].loc[runtime[1].emitted].to_dict("records"):
        for route in row["generation_routes"]:
            text = row["canonical_text"]
            for op in reversed(route["edit_operations"]):
                assert text[op["start_char"]:op["end_char"]] == op["old"]
                text = text[:op["start_char"]]+op["new"]+text[op["end_char"]:]
            assert text == row["output_sentence"]


def test_nested_suppression_and_disjoint_positions(runtime):
    rows = runtime[1]
    pair = rows.loc[rows.source_id.eq("SYNTHETIC_2")]
    assert set(pair.loc[pair.emitted, "canonical_target"]) == {"hiếp dâm", "ngu dốt"}
    assert pair.loc[pair.emitted, "physical_position_id"].nunique() == 2
    assert all(not r["emitted"] for r in pair.to_dict("records") if r["canonical_target"] in {"dâm", "ngu", "dốt"})


def test_all_variants_at_parent_share_one_position(runtime):
    rows = runtime[1]
    for _, group in rows.loc[rows.emitted].groupby(["source_id", "parent_start_char", "parent_end_char", "target_id"]):
        assert group.physical_position_id.nunique() == 1
        assert (group.start_char == group.parent_start_char).all()
        assert (group.end_char == group.parent_end_char).all()


def test_aliases_have_one_identity_and_no_duplicate_emissions(runtime, sealed):
    _, a, _, _ = sealed
    ids = {t["target_id"] for t in a["targets"] if t["canonical"] in {"bắc kỳ", "nam kỳ"}}
    rows = runtime[1]
    alias = rows.loc[rows.source_id.eq("SYNTHETIC_5") & rows.emitted]
    assert set(alias.target_id) == ids
    assert alias.physical_position_id.nunique() == 4  # distinct actual occurrences
    assert not rows.loc[rows.emitted].duplicated(["source_id", "physical_position_id", "output_sentence"]).any()


def test_literal_internal_whitespace_punctuation_and_outer_boundaries(runtime):
    rows = runtime[1]
    for i in range(9, 17):
        assert not rows.loc[rows.source_id.eq("SYNTHETIC_"+str(i)) & rows.canonical_target.eq("hiếp dâm"), "emitted"].any()
    assert not rows.loc[rows.source_id.eq("SYNTHETIC_17"), "emitted"].any()


def hit(s, e, identity):
    return dict(start=s, end=e, target_id=identity, aliases=[identity])


def test_atomic_expression_example_is_synthetic_not_added_identity():
    targets = [dict(target_id="SYNTHETIC_ATOMIC", surface_aliases=["đồ ngu"]),
               dict(target_id="SYNTHETIC_SINGLE", surface_aliases=["ngu"])]
    resolved, audit = p.resolve_overlaps(p.exact_matches("đồ ngu", targets))
    assert resolved[0]["match_status"] == "SELECTED"
    assert resolved[1]["match_status"] == "SUPPRESSED_NESTED"
    assert audit[0]["winner_id"] == "SYNTHETIC_ATOMIC"


def test_partial_overlaps_hold_both_and_nested_has_no_fallback():
    resolved, _ = p.resolve_overlaps([hit(0, 8, "A"), hit(5, 12, "B"), hit(1, 3, "nested")])
    by_id = {h["target_id"]: h for h in resolved}
    assert by_id["A"]["match_status"] == p.HOLD
    assert by_id["B"]["match_status"] == p.HOLD
    assert by_id["nested"]["match_status"] == "SUPPRESSED_NESTED"


def test_same_span_alias_dedup_non_alias_conflict_and_tiebreak():
    resolved, _ = p.resolve_overlaps([hit(0, 4, "alias"), hit(0, 4, "alias")])
    assert len(resolved) == 1 and resolved[0]["match_status"] == "SELECTED"
    resolved, _ = p.resolve_overlaps([hit(0, 4, "a"), hit(0, 4, "b")])
    assert all(h["match_status"] == p.HOLD for h in resolved)
    forward, _ = p.resolve_overlaps([hit(0, 4, "a"), hit(5, 9, "b")])
    reverse, _ = p.resolve_overlaps([hit(5, 9, "b"), hit(0, 4, "a")])
    assert forward == reverse


def test_longer_all_hold_has_no_nested_emission(monkeypatch, sealed):
    modified = list(deepcopy(sealed))
    for m in modified[1]["multi_mapping_inventory"]:
        if m["canonical"] == "hiếp dâm":
            for r in m["routes"]:
                r["status"] = p.HOLD
                r["reasons"].append("SYNTHETIC_TEST_ALL_HELD")
    monkeypatch.setattr(v6, "load_resource", lambda *args: tuple(modified))
    result = v6.detect_candidates(frame("hiếp dâm"))
    assert not result.emitted.any()
    assert any(r["longer_hold_no_fallback"] for r in result.attrs["overlap_audit"])


def test_no_form_is_not_an_emitted_variant(sealed):
    controls = sealed[1]["multi_no_form_controls"]
    assert controls and all(r["status"] == p.NA and r["variant"] is None for r in controls)
    mappings = load_obfuscation_leet_config().symbol_mappings
    assert p.enumerate_routes("a b", "OBF_MASK", mappings) == []


def test_disabled_mode_exact_full_v5_parity():
    f = frame("ngu dốt; hiếp dâm; buồi; đít")
    actual = v6.detect_candidates(f, enabled=False)
    expected = v5.detect_candidates(f)
    pd.testing.assert_frame_equal(actual, expected)
    assert actual.attrs == expected.attrs
    assert hashlib.sha256(actual.to_csv(index=False).encode()).hexdigest() == hashlib.sha256(expected.to_csv(index=False).encode()).hexdigest()


def test_larger_negative_lexical_unit_stays_held(runtime):
    rows = runtime[1]
    negative = rows.loc[rows.source_id.eq("SYNTHETIC_18") & rows.canonical_target.eq("dâm")]
    assert len(negative) and not negative.emitted.any()


def test_physical_position_schema_and_frozen_hash_synthetic_only():
    sid, identity = "SYNTHETIC_PM001_INTERFACE", "CANONICAL_ALIAS_GROUP"
    pos = p.physical_position_id(sid, 0, 8, identity)
    assert pos == p.physical_position_id(sid, 0, 8, identity)
    assert pos != p.physical_position_id(sid, 9, 17, identity)
    assert pos != p.physical_position_id(sid, 0, 8, "OTHER_ID")
    # Fixed interface vector only: do not invoke the Part1 builder or select
    # actual sources/positions. All output routes at one parent share pos.
    h = hashlib.sha256(b"test_001234|obfuscation|part1-v1").hexdigest()
    assert h == "0e6ec7680999bad70ffc24d1813e450c829b6d50fc01d917054b3b3cb0492b6b"


def test_raw_coordinate_map_never_rounds_split_graphemes():
    raw = unicodedata.normalize("NFD", "hiếp dâm")
    text, mapping = p.coordinate_map(raw)
    assert text == "hiếp dâm"
    a, b = p.raw_span(mapping, 0, 4)
    assert unicodedata.normalize("NFC", raw[a:b]) == "hiếp"
    with pytest.raises(ValueError):
        p.raw_span(mapping, 0, len(text)+1)


def test_authority_byte_hash_failure(monkeypatch):
    monkeypatch.setattr(v6, "AUTHORITY_SHA256", "0"*64)
    with pytest.raises(ValueError, match="authority SHA"):
        v6.load_resource()


def test_authority_semantic_seal_failure(monkeypatch):
    monkeypatch.setattr(v6, "AUTHORITY_SEAL", "0"*64)
    with pytest.raises(ValueError, match="semantic seal"):
        v6.load_resource()


def test_yaml_inventory_hash_and_duplicate_key_fail_closed(tmp_path):
    path = tmp_path/"bad.yaml"
    raw = v6.DEFAULT_CONFIG.read_text("utf8")
    path.write_text(raw.replace("- hiếp dâm", "- UNKNOWN_TARGET"), encoding="utf8")
    with pytest.raises(ValueError, match="YAML hash"):
        v6.load_resource(path)
    path.write_text(raw+"\nversion: v6\n", encoding="utf8")
    with pytest.raises(ValueError):
        v6.load_resource(path)


def test_invalid_source_schema_fails_before_emission():
    with pytest.raises(ValueError, match="Duplicate source_id"):
        v6.detect_candidates(pd.concat([frame("ngu"), frame("dâm")], ignore_index=True))


def test_empty_match_retains_complete_candidate_schema():
    result = v6.detect_candidates(frame("xin chào"))
    assert result.empty
    assert list(result.columns) == v6.RESULT_COLUMNS
    assert result.attrs["provenance"]["version"] == "v6"


def test_frozen_part1_field_schema_without_approval_or_builder(runtime):
    from src.data.c3_part1_builder import REQUIRED, APPROVED
    rows = runtime[1]
    assert set(REQUIRED).issubset(rows.columns)
    assert not set(rows.validation_status) & APPROVED
    assert (rows.loc[rows.emitted, "position_id"] == rows.loc[rows.emitted, "physical_position_id"]).all()
    for r in rows.loc[rows.emitted].to_dict("records"):
        assert r["generated_variant_sentence"] == r["canonical_text"][:r["start_char"]]+r["variant"]+r["canonical_text"][r["end_char"]:]
