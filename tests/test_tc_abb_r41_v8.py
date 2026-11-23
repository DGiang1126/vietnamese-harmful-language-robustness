"""Actual v8 candidate runtime and explicitly hypothetical G02 acceptance QA."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unicodedata as U

import pandas as pd
import pytest
import yaml

from src.data.c3_part1_builder import build_part1
from src.data.tc_abb_v8_part1 import HYPOTHETICAL_MODE, _arbitrate, build_v8_operational_part1
from src.eligibility import mapping_detector as detector
from src.eligibility.candidate_utils import make_position_id
from test_tc_abb_consolidated147_candidate import NUMERIC


ROOT = Path(__file__).resolve().parents[1]
PHENOMENA = ("teencode", "abbreviation")
AUTH_PATH = "data/manifests/g2/tc_abb_candidate_authority_v8.json"
QA_DIR = Path(os.environ["R41_V8_QA_DIR"]) if "R41_V8_QA_DIR" in os.environ else None
SOURCE = json.loads((QA_DIR / "repro/verified_inputs.json").read_text(encoding="utf-8")) if QA_DIR else None
ACCEPTED = SOURCE["accepted"] if SOURCE else []


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_evidence(name, data):
    if QA_DIR:
        (QA_DIR / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_rules(version):
    suffix = "" if version == "v4" else f"_{version}_candidate"
    return [rule for ph in PHENOMENA for rule in detector.load_mapping_rules(ROOT / f"configs/perturbations/{ph}{suffix}.yaml")]


@pytest.fixture(scope="module")
def v8():
    return load_rules("v8")


@pytest.fixture(scope="module")
def catalog(v8):
    configs = [json.loads(config) for config in {rule.candidate_config_json for rule in v8}]
    return {p["mapping_id"]: p for cfg in configs for p in cfg["candidate_scope"]["identities"]}


def detect(inputs, rules):
    frame = pd.DataFrame([dict(source_id=sid, canonical_draft=text, label=label) for sid, text, label in inputs])
    records = detector.detect_mapping_candidates(frame, rules).to_dict("records")
    for row in records:
        row["note"] = json.loads(row["review_note"])
    return records


def projections(records):
    return [(r, p) for r in records for p in r["note"]["lexical_identities"]]


def by_id(records, mapping_id, *, emitted=False):
    return [(r, p) for r, p in projections(records) if p["mapping_id"] == mapping_id and (not emitted or p["surface"] is not None)]


def identity(p):
    return {k: p[k] for k in ("mapping_id", "phenomenon", "canonical", "variant", "yaml_group")}


@pytest.mark.skipif(SOURCE is None, reason="Set R41_V8_QA_DIR to the hash-verified external acceptance data")
def test_q1_exact_loaded_authority_and_inheritance(v8, catalog):
    original = read_json(ROOT / AUTH_PATH.replace("v8", "v7"))
    actual = read_json(ROOT / AUTH_PATH)
    baseline = {p["mapping_id"]: p for group in original["resources"].values() for p in group["identities"]}
    accepted = {"R41_" + r["review_vote_id"]: r for r in ACCEPTED}
    assert set(catalog) == set(baseline) | set(accepted)
    assert len(catalog) == sum(len(r.variants) for r in v8) == 1455
    assert all(catalog[mid] == item for mid, item in baseline.items())
    ph_names = {"TC": "teencode", "ABB": "abbreviation"}
    assert all((p["review_vote_id"], p["phenomenon"], p["canonical"], p["variant"], p["approved_parent_scope"]) ==
               (a["review_vote_id"], ph_names[a["phenomenon"]], a["canonical"], a["variant"], a["mapping_scope"])
               for mid, a in accepted.items() for p in [catalog[mid]])
    for ph, old in original["resources"].items():
        new = actual["resources"][ph]
        assert all(new[k] == val for k, val in old.items() if k != "identities")
        assert new["identities"][:len(old["identities"])] == old["identities"]
    prior_parents = {(r.phenomenon, r.canonical): r.rule_id for r in load_rules("v7")}
    assert prior_parents.items() <= {(r.phenomenon, r.canonical): r.rule_id for r in v8}.items()
    triples = {(p["phenomenon"], p["canonical"], p["variant"]) for p in catalog.values()}
    assert len(triples) == 1455
    assert all((ph_names[r["phenomenon"]], r["canonical_original"], r["variant_original"]) not in triples for r in SOURCE["exclusions"])
    aliases = actual["v8_scope"]["lookup_aliases"]
    assert len(aliases) == 2 and all(("abbreviation", a["raw_alternate"], a["variant"]) not in triples for a in aliases)
    assert actual["v8_scope"]["warning_index"] == SOURCE["warnings"]
    assert sum(bool(p.get("warning_group_ids")) for p in catalog.values() if p["mapping_id"] in accepted) == 163
    for row in SOURCE["ledger"]:
        item = catalog["R41_" + row["review_vote_id"]]
        assert item["contextual_restriction_exact"] == row["original_restrictions"]
        assert item["evidence_reference"] == row["evidence_reference"]
        assert item["warning_group_ids"] == json.loads(row["collision_group_ids"])
        assert item["P0_disposition"] == row["P0_disposition"]
    assert actual["release_authorized"] is False and actual["contextual_eligibility"] == "NOT_ESTABLISHED"
    counts = {ph: sum(p["phenomenon"] == ph for p in catalog.values()) for ph in PHENOMENA}
    assert counts == {"teencode": 763, "abbreviation": 692}
    save_evidence("R4_1_V8_IDENTITY_DIFF_20261107.json", dict(mode="ACTUAL_V8_CANDIDATE_CONFIG_RUNTIME", counts=counts,
        baseline531=[identity(p) for p in baseline.values()], accepted924=ACCEPTED, loaded=[identity(p) for p in catalog.values()],
        novel_loaded=[identity(catalog[mid]) for mid in accepted], missing=[], unexpected=[], p0_exclusions=SOURCE["exclusions"], aliases=aliases))


@pytest.mark.parametrize("defect", ["sha", "path", "yaml_duplicate", "json_duplicate", "id_duplicate", "triple_duplicate",
                                     "top_field", "scope_field", "missing_receipt", "coordinated_extension", "coordinated_resource", "coordinated_scope", "version", "missing"])
def test_q1_closed_registry_rejects_malformed(defect, tmp_path, monkeypatch):
    authority = read_json(ROOT / AUTH_PATH)
    cfg = yaml.safe_load((ROOT / "configs/perturbations/teencode_v8_candidate.yaml").read_text(encoding="utf-8"))
    path = tmp_path / AUTH_PATH
    path.parent.mkdir(parents=True)
    monkeypatch.setattr(detector, "REPO_ROOT", tmp_path)
    resources = authority["resources"]["teencode"]
    if defect == "id_duplicate":
        resources["identities"][1]["mapping_id"] = resources["identities"][0]["mapping_id"]
    elif defect == "triple_duplicate":
        resources["identities"][1].update({k: resources["identities"][0][k] for k in ["canonical", "variant"]})
    elif defect == "top_field":
        authority["undeclared"] = True
    elif defect == "scope_field":
        authority["v8_scope"]["undeclared"] = True
    elif defect == "missing_receipt":
        del authority["v8_scope"]["proposal_and_owner_acceptance_refs"]
    elif defect == "coordinated_extension":
        authority["v8_scope"]["lookup_aliases"].pop()
    elif defect == "coordinated_resource":
        resources["identities"][0]["contextual_restriction_exact"] = "tampered"
    elif defect == "coordinated_scope":
        key = next(k for k, v in cfg["mappings"].items() if len(v) > 1)
        cfg["mappings"][key].reverse()
    if defect != "missing":
        text = json.dumps(authority, ensure_ascii=False)
        if defect == "json_duplicate":
            text = '{"resource_version":"v8",' + text[1:]
        path.write_text(text, encoding="utf-8")
        cfg["authority_manifest"]["sha256"] = sha(path)
    if defect == "sha":
        cfg["authority_manifest"]["sha256"] = "0" * 64
    if defect == "path":
        cfg["authority_manifest"]["path"] = "data/manifests/g2/../g2/tc_abb_candidate_authority_v8.json"
    if defect == "version":
        cfg["version"] = "v9"
    config = tmp_path / "probe.yaml"
    text = yaml.safe_dump(cfg, allow_unicode=True)
    config.write_text(text + ("version: v8\n" if defect == "yaml_duplicate" else ""), encoding="utf-8")
    with pytest.raises(ValueError):
        detector.load_mapping_rules(config)


def test_q1_profile_pair_and_integrity(v8):
    rows = [("SYN_Q1", "khóc lóc", 0)]
    with pytest.raises(ValueError, match="paired"):
        detect(rows, [r for r in v8 if r.phenomenon == "teencode"])
    with pytest.raises(ValueError, match="Incomplete"):
        detect(rows, v8[:-1])
    with pytest.raises(ValueError, match="Mixed"):
        detect(rows, [r for r in v8 if r.phenomenon == "teencode"] + [r for r in load_rules("v7") if r.phenomenon == "abbreviation"])


def fixture_modes(canonical):
    return {
        "EXACT": (canonical, "", canonical, ""),
        "PUNCT_EMOJI": ("😀 (" + canonical + "),", "😀 (", canonical, "),"),
        "NFD": tuple(U.normalize("NFD", part) for part in ("ễ 😀 (" + canonical + "),", "ễ 😀 (", canonical, "),")),
        "LEFT_WORD": ("x" + canonical, None, None, None),
        "RIGHT_WORD": (canonical + "x", None, None, None),
        "UNDERSCORE": ("_" + canonical + "_", None, None, None),
        "LEFT_ATTACHED_MARK": ("x\u034f" + canonical, None, None, None),
        "RIGHT_ATTACHED_MARK": (canonical + "\u034f", None, None, None),
        "MENTION": ("@" + canonical, None, None, None),
        "URL": ("https://example.invalid/" + canonical, None, None, None),
        "CASE": (canonical.swapcase(), None, None, None),
        **({"SPACING": (canonical.replace(" ", "  "), None, None, None),
            "PARTIAL_PHRASE": (canonical.split()[0], None, None, None)} if " " in canonical else {}),
    }


@pytest.fixture(scope="module")
def novel_probe(v8):
    inputs = [(f"{row['review_vote_id']}:{mode}", raw, i % 3)
              for i, row in enumerate(ACCEPTED) for mode, (raw, _, _, _) in fixture_modes(row["canonical"]).items()]
    output = {}
    for record, identity_row in projections(detect(inputs, v8)):
        mid = "R41_" + record["source_id"].split(":")[0]
        if identity_row["mapping_id"] == mid and identity_row["surface"] is not None:
            output.setdefault(record["source_id"], []).append((record, identity_row))
    evidence = []
    for row in ACCEPTED:
        rid = row["review_vote_id"]
        cases = []
        for mode, (raw, prefix, surface, suffix) in fixture_modes(row["canonical"]).items():
            observed = []
            for record, item in output.get(f"{rid}:{mode}", []):
                note = record["note"]
                observed.append(dict(mapping_id=item["mapping_id"], surface=item["surface"],
                                     raw_span=[note["input_start_char"], note["input_end_char"]],
                                     nfc_span=[record["start_char"], record["end_char"]],
                                     previews=note["derived_sentences"]))
            expected = [] if prefix is None else [dict(surface=row["variant"], raw_span=[len(prefix), len(prefix+surface)],
                                                       preview=prefix+row["variant"]+suffix)]
            cases.append(dict(mode=mode, raw=raw, expected=expected, observed=observed))
        evidence.append(dict(review_vote_id=rid, cases=cases))
    save_evidence("repro/novel_runtime_observations.json", evidence)
    return output


@pytest.mark.parametrize("row", ACCEPTED, ids=lambda p: p["review_vote_id"])
def test_q2_novel_actual_per_id(row, novel_probe):
    mid = row["review_vote_id"]
    for mode, (raw, prefix, surface, suffix) in fixture_modes(row["canonical"]).items():
        hit = novel_probe.get(f"{mid}:{mode}", [])
        if prefix is None:
            assert not hit, (mid, mode, raw)
            continue
        assert len(hit) == 1, (mid, mode, raw)
        record, identity_row = hit[0]
        note = record["note"]
        assert (identity_row["canonical"], identity_row["variant"], identity_row["surface"]) == (row["canonical"], row["variant"], row["variant"])
        assert identity_row["review_vote_id"] == mid and identity_row["approved_parent_scope"] == row["mapping_scope"]
        assert note["input_start_char"] == len(prefix) and note["input_end_char"] == len(prefix + surface)
        assert raw[note["input_start_char"]:note["input_end_char"]] == surface
        assert (record["start_char"], record["end_char"]) == (len(U.normalize("NFC", prefix)), len(U.normalize("NFC", prefix+surface)))
        assert prefix + row["variant"] + suffix in note["derived_sentences"]
        assert note["human_contextual_eligible"] is note["release_authorized"] is False


def test_q2_inherited_numeric_holds_case_and_restrictions(v8, catalog):
    numeric = detect([(f"NUM_{i}", raw, 0) for i, (_, raw, _) in enumerate(NUMERIC)], v8)
    for i, (mid, _, allowed) in enumerate(NUMERIC):
        rows = [r for r in numeric if r["source_id"] == f"NUM_{i}"]
        found = by_id(rows, mid)
        assert found and (found[0][1]["surface"] is not None) == allowed
    with (ROOT / "tests/fixtures/tc_abb_wave2/historical_five_holds.csv").open(encoding="utf-8-sig", newline="") as f:
        holds = [(r["source_id"], r["canonical_draft"], int(r["label"])) for r in csv.DictReader(f)]
    result = detect(holds, v8)
    protected = [r for r in result if r["note"]["human_hold_reference"]]
    assert len(protected) == 5 and all(r["note"]["derived_sentences"] == [] for r in protected)
    for source, text, label in holds:
        with pytest.raises(ValueError, match="HOLD source"):
            detect([(source, text + "x", label)], v8)
        with pytest.raises(ValueError, match="HOLD source"):
            detect([(source, text, (label+1) % 3)], v8)
    legacy = read_json(ROOT / AUTH_PATH.replace("v8", "v7"))
    case_ids = [p["mapping_id"] for g in legacy["resources"].values() for p in g["case_decisions"]] + ["BL355_fb2b7d334095"]
    inputs = [(f"CASE_{i}_{mode}", transform(catalog[mid]["canonical"]), 0) for i, mid in enumerate(case_ids)
              for mode, transform in enumerate((str.lower, str.capitalize, str.upper))]
    def comparable(rules):
        return {(r["source_id"], r["start_char"], p["mapping_id"]): p for r, p in projections(detect(inputs, rules)) if p["mapping_id"] in case_ids}
    assert comparable(v8) == comparable(load_rules("v7"))


@pytest.mark.parametrize("row", [r for r in ACCEPTED if r["mapping_scope"] == "ATOMIC_WHOLE_PHRASE_ONLY"], ids=lambda p: p["review_vote_id"])
def test_q3_atomic_actual_phrase(row, novel_probe):
    rid = row["review_vote_id"]
    result, authority = novel_probe[rid + ":PUNCT_EMOJI"][0]
    assert result["canonical_unit"] == row["canonical"] and authority["global_component_authorized"] is False
    assert result["end_char"] - result["start_char"] == len(row["canonical"])
    assert "😀 (" + row["variant"] + ")," in result["note"]["derived_sentences"]
    assert not novel_probe.get(rid + ":PARTIAL_PHRASE") and not novel_probe.get(rid + ":SPACING")


def test_q3_component_authority_and_p0_keep(v8, catalog):
    novel = [p for p in catalog.values() if p["origin"] == "R41_P2C_ACCEPTED_NOVEL"]
    kept = [p for p in novel if p["P0_disposition"] == "KEEP_WHOLE_PHRASE"]
    assert len(kept) == 22 and all(p["approved_parent_scope"] == "ATOMIC_WHOLE_PHRASE_ONLY" for p in kept)
    for canonical, variant in [("lóc", "lok"), ("yêu", "eo"), ("ơn", "ưn")]:
        assert all((p["canonical"], p["variant"]) != (canonical, variant) for p in novel)
        rows = detect([("SYN_Q3", canonical, 0)], v8)
        assert not any(p["surface"] == variant for _, p in projections(rows))
    rows = detect([("SYN_Q3", "cà phê", 0)], v8)
    match = by_id(rows, "R41_VOTE_dfc76de2d4b19bd86014", emitted=True)
    assert len(match) == 1 and (match[0][0]["start_char"], match[0][0]["end_char"]) == (3, 6)
    assert "cà phơ" in match[0][0]["note"]["derived_sentences"]
    assert not any(r["start_char"] == 0 and p["surface"] == "cà phơ" for r, p in projections(rows))


def occurrence(source, text, start, authority, review_id, decision="eligible", end=None):
    end = start + len(authority["canonical"]) if end is None else end
    variant = authority["variant"]
    return dict(source_id=source, phenomenon=authority["phenomenon"], canonical_text=text, label=0,
                start_char=start, end_char=end, matched_surface=text[start:end],
                position_id=make_position_id(source, authority["phenomenon"], "", start, end),
                mapping_id=authority["mapping_id"], stage_j_review_id=review_id, final_decision=decision,
                variant=variant, generated_variant_sentence=text[:start]+variant+text[end:])


def pick(catalog, ph, canonical):
    return next(p for p in catalog.values() if p["canonical"] == canonical and p["phenomenon"] == ph)


def arbitrate(rows, v8):
    return build_v8_operational_part1(rows, v8, evidence_mode=HYPOTHETICAL_MODE)


def test_q4_context_and_phenomenon_isolation(v8, catalog):
    text = "khóc lóc"
    component = occurrence("SYN_Q4", text, 0, catalog["G2M_UNIT_000113"], "review-1")
    phrase = occurrence("SYN_Q4", text, 0, catalog["R41_VOTE_160c21be4c4964fa0e05"], "review-2")
    groups = []
    for decision in ("eligible", "rejected", "uncertain"):
        inputs = [dict(component, final_decision=decision), phrase]
        result = arbitrate(inputs, v8)["group_audit"][0]
        assert result["E_after"] == 1
        assert bool(result["suppressed"]) == (decision == "eligible")
        assert result["post_pool"][0]["mapping_id"] == (component if decision == "eligible" else phrase)["mapping_id"]
        assert inputs[0]["final_decision"] == decision
        groups.append(result)
    text = "anh ba mẹ"
    cross = [occurrence("SYN_CROSS", text, 0, pick(catalog, "teencode", "anh"), "cross-1"),
             occurrence("SYN_CROSS", text, 0, pick(catalog, "abbreviation", "anh ba"), "cross-2")]
    result = arbitrate(cross, v8)
    assert len(result["group_audit"]) == 2 and all(r["E_after"] == 1 and not r["suppressed"] for r in result["group_audit"])
    save_evidence("repro/q4_context_and_cross.json", {"mode": HYPOTHETICAL_MODE, "context": groups, "cross": result["group_audit"]})


@pytest.mark.parametrize("text, spans, expected", [
    ("không bao giờ", [(6, "bao giờ"), (0, "không bao giờ")], (0, 13)),
    ("bà xã hội", [(0, "bà xã"), (3, "xã hội")], (3, 9)),
    ("anh chị gái", [(4, "chị gái"), (0, "anh chị")], (0, 7)),
])
def test_q4_longest_and_ties(text, spans, expected, v8, catalog):
    inputs = [occurrence("SYN_Q4_PHRASE", text, start, pick(catalog, "abbreviation", canonical), f"p{i}")
              for i, (start, canonical) in enumerate(spans)]
    result = arbitrate(inputs, v8)
    assert result == arbitrate(reversed(inputs), v8)
    record = result["group_audit"][0]
    assert record["E_before"] == 2 and record["E_after"] == 1
    assert record["suppressed"][0]["reason"] == "ELIGIBLE_LONGEST_PHRASE_PRIORITY"
    assert tuple(record["post_pool"][0][k] for k in ("start_char", "end_char")) == expected
    assert record["suppressed"][0]["suppressor_ids"] == [record["post_pool"][0]["position_id"]]


def test_q4_touching_and_crossing_component_guards(v8, catalog):
    a = catalog["R41_VOTE_18617cc221d832a6367b"]
    b = catalog["R41_VOTE_2a47d834a5f6ca7678ce"]
    touching = {(0, 2, "a"): [{"mapping_id": a["mapping_id"]}], (2, 4, "b"): [{"mapping_id": b["mapping_id"]}]}
    assert _arbitrate(touching, catalog) == (list(touching), [], None)
    # Deliberately corrupt hypothetical spans to test the invariant before occurrence binding.
    rows = [occurrence("SYN_CROSSING", "ba ba", 0, a, "c1", end=3),
            occurrence("SYN_CROSSING", "ba ba", 2, b, "c2", end=5)]
    result = arbitrate(rows, v8)
    audit = result["group_audit"][0]
    assert audit["failure"]["reason"] == "CROSSING_SINGLE_WORD_SPANS"
    assert audit["E_after"] == 0 and result["part1"] is None
    bad = occurrence("SYN_BINDING", "ba ba", 1, a, "bad")
    with pytest.raises(ValueError, match="does not bind"):
        arbitrate([bad], v8)


def test_q5_frozen_builder_pool_witness_and_repeated_variants(v8, catalog):
    text = "khóc lóc"
    rows = [occurrence("SYN_POLICY_0", text, 0, catalog[mid], f"review-{i}") for i, mid in enumerate(
        ["G2M_UNIT_000113", "R41_VOTE_160c21be4c4964fa0e05"])]
    before = build_part1(rows)
    result = arbitrate(rows, v8)
    group = result["group_audit"][0]
    after = result["part1"].manifest[0]
    assert before.manifest[0]["selection_hash_sha256"] == after["selection_hash_sha256"] == "6fa64c0e6c8626f9d5bb353ed4daa3ea62af5332533edaebc06d15e50f1ced6f"
    assert before.manifest[0]["selection_key"] == after["selection_key"] == "SYN_POLICY_0|teencode|part1-v1"
    assert (group["E_before"], group["E_after"]) == (2, 1)
    assert (before.manifest[0]["selected_end_char"], after["selected_end_char"]) == (8, 4)
    assert group["suppressed"][0]["suppressor_ids"] == [rows[0]["position_id"]]
    assert group["pre_pool_sha256"] != group["post_pool_sha256"] and result["pool_sha256"] == result["part1"].metadata["input_sha256"]
    text = "ba ba"
    ids = ["R41_VOTE_18617cc221d832a6367b", "R41_VOTE_2a47d834a5f6ca7678ce"]
    repeated = [occurrence("SYN_REPEAT", text, start, catalog[mid], f"repeat-{start}-{i}")
                for start in (0, 3) for i, mid in enumerate(ids)]
    repeated.append(dict(repeated[0], stage_j_review_id="duplicate-approval"))
    rep = arbitrate(repeated, v8)
    assert rep == arbitrate(reversed(repeated), v8)
    assert rep["group_audit"][0]["E_after"] == 2 and len(rep["operational_pool"]) == 4
    assert sorted(len(r["stage_j_lineage"]) for r in rep["operational_pool"]) == [1, 1, 1, 2]
    variants = rep["part1"].variants
    assert len(variants) == 2 and len({r["position_id"] for r in variants}) == 1
    assert {r["variant_weight"] for r in variants} == {0.5}
    zero = arbitrate([dict(rows[0], final_decision="rejected")], v8)
    assert zero["part1"] is None and zero["group_audit"][0]["excluded_before_selection"] is True
    save_evidence("R4_1_V8_G02_ARBITRATION_WITNESSES_20261107.json", dict(mode=HYPOTHETICAL_MODE,
        input=rows, before_selection=before.manifest[0], after_selection=after, arbitration=group,
        repeat_and_lineage=rep["group_audit"], E_zero=zero["group_audit"]))


def test_q6_alias_actual_offsets_and_isolation(v8, catalog):
    aliases = read_json(ROOT / AUTH_PATH)["v8_scope"]["lookup_aliases"]
    evidence = []
    for alias, wrong in zip(aliases, ("sức khoẽ", "học kỵ")):
        raw_base, mid = alias["raw_alternate"], alias["v7_mapping_id"]
        canonical = alias["v7_exact_canonical"]
        inputs = [
            ("alt", "😀 ("+raw_base+"), "+raw_base+"!", 0),
            ("nfd", U.normalize("NFD", "ễ 😀 ("+raw_base+"), "+raw_base+"!"), 1),
            ("base", "("+canonical+")", 2),
            ("case", raw_base.upper(), 0), ("left", "x"+raw_base, 0), ("right", raw_base+"x", 0),
            ("mark", "x\u034f"+raw_base, 0), ("mention", "@"+raw_base, 0), ("wrong", wrong, 0),
            ("space", raw_base.replace(" ", "  "), 0),
        ]
        result = detect(inputs, v8)
        for sid, raw, _ in inputs:
            matches = by_id([r for r in result if r["source_id"] == sid], mid, emitted=True)
            assert len(matches) == (2 if sid in {"alt", "nfd"} else 1 if sid == "base" else 0), (sid, raw)
            for row, p in matches:
                note = row["note"]
                a, b = note["input_start_char"], note["input_end_char"]
                assert U.normalize("NFC", raw[a:b]) == (canonical if sid == "base" else raw_base)
                assert raw[:a]+alias["variant"]+raw[b:] in note["derived_sentences"]
                assert p["contextual_restriction_exact"] == catalog[mid]["contextual_restriction_exact"]
                if sid != "base":
                    assert note["alias_id"] == alias["alias_id"] and note["resolved_mapping_id"] == mid
                    assert note["raw_matched_surface"] == raw[a:b] and note["input_text_exact"] == raw
                    assert row["start_char"] == len(U.normalize("NFC", raw[:a]))
                    assert row["end_char"] == len(U.normalize("NFC", raw[:b]))
                    evidence.append(dict(test_id=sid, raw=raw, raw_span=[a,b], nfc_span=[row["start_char"],row["end_char"]], mapping_id=mid, note=note))
        for version in ("v4", "v7"):
            legacy = detect(inputs[:2], load_rules(version))
            assert not by_id(legacy, mid, emitted=True) and all("alias_id" not in r["note"] for r in legacy)
    save_evidence("R4_1_V8_G03_OFFSET_WITNESSES_20261107.json", dict(mode="ACTUAL_V8_CANDIDATE_CONFIG_RUNTIME", witnesses=evidence))


@pytest.mark.skipif(SOURCE is None, reason="Requires legacy runtime snapshots captured before implementation")
def test_q7_legacy_actual_output_and_v8_inherited_projection(v8):
    probes = read_json(QA_DIR / "repro/legacy_probe_inputs.json")
    inputs = [(r["source_id"], r["canonical_draft"], r["label"]) for r in probes]
    v7_result = None
    for version in ("v4", "v7"):
        now = detect(inputs, load_rules(version))
        assert [{k: v for k, v in r.items() if k != "note"} for r in now] == read_json(QA_DIR / f"repro/{version}_before_probes.json")
        if version == "v7":
            v7_result = now
    new = {(r["source_id"], r["position_id"], p["mapping_id"]): (r, p) for r, p in projections(detect(inputs, v8))}
    for r, p in projections(v7_result):
        other, projection = new[r["source_id"], r["position_id"], p["mapping_id"]]
        assert p == projection and r["rule_id"] == other["rule_id"]
        assert all(r["note"][k] == other["note"][k] for k in ("input_start_char", "input_end_char", "human_hold_reference"))


def test_q7_actual_cli_default_and_opt_in(tmp_path):
    path = tmp_path / "input.csv"
    pd.DataFrame([dict(source_id="SYN_CLI", canonical_draft="khóc lóc sức khỏe", label=0)]).to_csv(path, index=False)
    for version in ("v4", "v7", "v8"):
        result = tmp_path / f"{version}.csv"
        cmd = [sys.executable, str(ROOT / "scripts/05_run_eligibility.py"), "--input", str(path),
               "--output", str(result), "--counts-output", str(tmp_path / f"{version}_counts.csv")]
        if version != "v4":
            cmd.extend(["--configs", *[str(ROOT / f"configs/perturbations/{p}_{version}_candidate.yaml") for p in PHENOMENA]])
        run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        assert run.returncode == 0, run.stderr
        receipt = read_json(result.with_suffix(".csv.tc_abb_receipt.json"))
        assert {r["version"] for r in receipt["resource_pins"]} == {version}
        assert receipt["release_authorized"] is False and receipt["official_benchmark_authorized"] is False
        if version == "v8":
            assert sorted(p["mapping_count"] for p in receipt["resource_pins"]) == [692, 763]
            assert receipt["review_status"] == "STAGE_J_PENDING"
            assert "G03-SK" in result.read_text(encoding="utf-8-sig")
            save_evidence("repro/actual_v8_cli_receipt.json", receipt)
        else:
            assert "G03-SK" not in result.read_text(encoding="utf-8-sig")


def test_q8_candidate_rejected_by_official_release_loader(tmp_path):
    from src.eligibility.tc_abb_release import ReleaseContractError
    from test_tc_abb_release_contract import SyntheticBundle

    bundle = SyntheticBundle(tmp_path)
    bundle.manifest = read_json(ROOT / AUTH_PATH)
    bundle.sync()
    with pytest.raises(ReleaseContractError, match="SCHEMA_MISMATCH"):
        bundle.package_load()
