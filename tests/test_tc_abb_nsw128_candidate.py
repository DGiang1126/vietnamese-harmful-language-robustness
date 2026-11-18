"""NSW128 sealed candidate: controlled fixtures, no corpus/official stages."""
import copy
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

from src.eligibility import mapping_detector as impl
from src.eligibility.tc_abb_release import adapt_reviewed_case
from test_tc_abb_consolidated147_candidate import NUMERIC


ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests/fixtures/tc_abb_nsw128/oracles.json"
ORACLE_SHA = "1ccb885176fef6e2a869f025ca669c03c5865a87d56bb60272ad92eb2639d6e0"
ORACLES = json.loads(FIX.read_text(encoding="utf-8"))["mappings"]
AUTH = {v: json.loads((ROOT / f"data/manifests/g2/tc_abb_candidate_authority_{v}.json").read_text(encoding="utf-8"))
        for v in ["v5", "v6"]}
OLD = [p for r in AUTH["v5"]["resources"].values() for p in r["identities"]]
NEW = {p["mapping_id"]: p for r in AUTH["v6"]["resources"].values() for p in r["identities"]}
COMPONENTS = [o for o in ORACLES if o["component_bearing"]]
COLLISIONS = [o for o in ORACLES if o["runtime_collision_refs"]["output_v5_collisions"]]
GROUPS = sorted({o["yaml_group"] for o in ORACLES if
                 sum(p["yaml_group"] == o["yaml_group"] for p in NEW.values()) > 1})


def load(version):
    return [r for ph in ["teencode", "abbreviation"] for r in impl.load_mapping_rules(
        ROOT / (f"tests/fixtures/tc_abb_ready35/baseline_v3/{ph}.yaml" if version == "v3" else
                f"configs/perturbations/{ph}.yaml" if version == "v4" else
                f"configs/perturbations/{ph}_{version}_candidate.yaml"))]


@pytest.fixture(scope="module")
def profiles():
    return {v: load(v) for v in ["v3", "v4", "v5", "v6"]}


def detect(text, rules, sid="SYN_NSW128", label=0):
    return impl.detect_mapping_candidates(pd.DataFrame([
        dict(source_id=sid, canonical_draft=text, label=label)]), rules)


def pairs(frame, mid):
    return [(r, n, p) for r in frame.to_dict("records") for n in [json.loads(r["review_note"])]
            for p in n["lexical_identities"] if p["mapping_id"] == mid]


def check_raw(row, note, text):
    start, end = note["input_start_char"], note["input_end_char"]
    assert U.normalize("NFC", text[start:end]) == row["canonical_unit"]
    assert note["derived_sentences"] == [text[:start]+v+text[end:]
                                       for v in json.loads(row["candidate_variants"])]
    assert row["eligibility_status"] == "candidate"
    assert note["human_contextual_eligible"] is False
    assert note["release_authorized"] is False


def modes(c):
    return {"base": c, "punctuation": "("+c+"),", "NFD": U.normalize("NFD", "ễ "+c),
            "repeat": c+" ; "+c, "left_word": "x"+c, "right_word": c+"x",
            "mention": "@"+c, "hashtag": "#"+c, "URL": "https://example.invalid/"+c,
            "uppercase": c.upper(), "initial": c.capitalize(),
            "spaces": c.replace(" ", "  "), "tab": c.replace(" ", "\t"),
            "newline": c.replace(" ", "\n"), "residual": c+"\u0301",
            "placeholder": "<URL> "+c}


@pytest.fixture(scope="module")
def mechanical(profiles):
    result = {}
    for mode in modes("x"):
        frame = pd.DataFrame([dict(source_id="SYN_N128_"+o["mapping_id"],
                                  canonical_draft=modes(o["canonical"])[mode], label=i % 3)
                              for i, o in enumerate(ORACLES)])
        found = impl.detect_mapping_candidates(frame, profiles["v6"])
        result[mode] = ({r.source_id: (r.canonical_draft, r.label) for r in frame.itertuples()},
                        {sid: f for sid, f in found.groupby("source_id", sort=False)})
    return result


def test_v6_loads442_and_keeps_hyphen_space_parents_distinct():
    rules = [r for ph in ["teencode", "abbreviation"]
             for r in impl.load_mapping_rules(
                 ROOT / f"configs/perturbations/{ph}_v6_candidate.yaml")]
    assert sum(len(r.variants) for r in rules) == 442
    frame = impl.detect_mapping_candidates(pd.DataFrame([
        dict(source_id="SYN_V6_HYPHEN_SPACE", canonical_draft="ti-vi ; ti vi", label=0)
    ]), rules)
    parents = {r["canonical_unit"]: r for r in frame.to_dict("records")
               if r["canonical_unit"] in {"ti-vi", "ti vi"}}
    assert set(parents) == {"ti-vi", "ti vi"}
    assert parents["ti-vi"]["position_id"] != parents["ti vi"]["position_id"]
    assert "tv" in json.loads(parents["ti-vi"]["candidate_variants"])
    assert "tvi" in json.loads(parents["ti vi"]["candidate_variants"])
    assert "tvi" not in json.loads(parents["ti-vi"]["candidate_variants"])
    assert "tv" not in json.loads(parents["ti vi"]["candidate_variants"])
    assert (parents["ti-vi"]["start_char"], parents["ti-vi"]["end_char"]) == (0, 5)
    assert (parents["ti vi"]["start_char"], parents["ti vi"]["end_char"]) == (8, 13)


def test_scope_uniqueness_and_legacy_registry(profiles):
    assert hashlib.sha256(FIX.read_bytes()).hexdigest() == ORACLE_SHA
    assert len(ORACLES) == len({o["mapping_id"] for o in ORACLES}) == 128
    assert len(COMPONENTS) == 57 and len(COLLISIONS) == 5
    for v, count in [("v3", 132), ("v4", 167), ("v5", 314), ("v6", 442)]:
        assert sum(len(r.variants) for r in profiles[v]) == count
        assert len({r.rule_id for r in profiles[v]}) == len(profiles[v])
        if v != "v6":
            assert all(r.rule_id == f"{r.phenomenon.upper()}_{impl._slug(r.canonical).upper()}"
                       for r in profiles[v])
    inherited = {(r.phenomenon, r.canonical): r.rule_id for r in profiles["v5"]}
    current = {(r.phenomenon, r.canonical): r.rule_id for r in profiles["v6"]}
    assert all(current[k] == value for k, value in inherited.items())
    assert len(profiles["v6"]) == 349 and len(inherited) == 242
    changed = [r for r in profiles["v6"] if r.rule_id !=
               f"{r.phenomenon.upper()}_{impl._slug(r.canonical).upper()}"]
    assert [r.canonical for r in changed] == ["ti vi"]
    exact = json.dumps(["v6-parent-rule-v1", "abbreviation", "ti vi"],
                       ensure_ascii=False, separators=(",", ":"))
    assert changed[0].rule_id.endswith(hashlib.sha256(exact.encode("utf-8")).hexdigest())
    for ph in ["teencode", "abbreviation"]:
        old = AUTH["v5"]["resources"][ph]
        new = AUTH["v6"]["resources"][ph]
        assert new["identities"][:len(old["identities"])] == old["identities"]
        for field in ["holds", "case_decisions", "historical_excluded_mapping_ids"]:
            assert new[field] == old[field]
    assert impl.AUTHORITY_MANIFEST_PATH.endswith("authority_v4.json")


@pytest.mark.parametrize("o", ORACLES, ids=lambda o: o["mapping_id"])
def test_nsw128_authority(o):
    p = NEW[o["mapping_id"]]
    assert (p["canonical"], p["variant"], p["phenomenon"]) == (o["canonical"], o["variant"], "abbreviation")
    assert p["Joint_authority_row_exact"] == o["Joint_row_exact"]
    assert p["Final_decision"] == "APPROVE"
    assert p["Joint_confirmed_phenomenon_exact"] == "ABB — lexical exact pair"
    assert p["evidence_provenance"]["C5_view"] == o["C5_view"]
    assert p["evidence_provenance"]["original_evidence_links_exact"] == o["evidence_links_exact"]
    assert p["evidence_provenance"]["C5_train_only_independence_established"] is False
    assert p["global_component_authorized"] is False
    assert p["component_bearing_phrase"] == o["component_bearing"]
    assert p["human_review_status"] == "NOT_YET_CONTEXTUALLY_VALIDATED"
    restrictions = json.loads(p["contextual_restriction_exact"])
    assert restrictions["Joint_final_restrictions_exact"] == o["Joint_row_exact"]["Joint_final_restrictions_EDIT"]


@pytest.mark.parametrize("o", ORACLES, ids=lambda o: o["mapping_id"])
def test_nsw128_base(o, mechanical):
    sid = "SYN_N128_"+o["mapping_id"]
    source, frames = mechanical["base"]
    found = pairs(frames[sid], o["mapping_id"])
    assert len(found) == 1
    row, note, p = found[0]
    assert p["surface"] == o["variant"]
    assert (note["input_start_char"], note["input_end_char"]) == (0, len(o["canonical"]))
    assert row["label"] == source[sid][1]
    assert p["global_component_authorized"] is False
    assert p["case_policy"] == "EXACT_REVIEWED_BASE_ONLY"
    assert p["human_review_status"] == "NOT_YET_CONTEXTUALLY_VALIDATED"
    assert p["evidence_provenance"]["C5_view"] == o["C5_view"]
    assert o["variant"] in json.loads(row["candidate_variants"])
    check_raw(row, note, source[sid][0])


@pytest.mark.parametrize("mode", [m for m in modes("x") if m != "base"])
@pytest.mark.parametrize("o", ORACLES, ids=lambda o: o["mapping_id"])
def test_nsw128_mechanical(o, mode, mechanical):
    sid = "SYN_N128_"+o["mapping_id"]
    sources, frames = mechanical[mode]
    raw, label = sources[sid]
    found = pairs(frames[sid], o["mapping_id"]) if sid in frames else []
    positive = mode in ["punctuation", "NFD", "repeat", "placeholder"] or (
        mode in ["spaces", "tab", "newline"] and " " not in o["canonical"])
    if mode in ["left_word", "right_word", "mention", "hashtag", "URL", "residual"]:
        assert not found
    for row, note, p in found:
        assert p["surface"] == (o["variant"] if positive else None)
        assert row["label"] == label
        check_raw(row, note, raw)
    expected_count = (2 if mode == "repeat" else 1) if positive else 0
    assert sum(p["surface"] is not None for _, _, p in found) == expected_count
    if mode == "NFD":
        assert U.normalize("NFD", "ễ ")+o["variant"] in found[0][1]["derived_sentences"]
    if mode == "repeat":
        assert len({row["position_id"] for row, _, _ in found}) == 2


@pytest.fixture(scope="module")
def inherited_projection(profiles):
    sources = []
    for i, p in enumerate(OLD):
        c = p["canonical"]
        prefix = "10 " if p["mapping_id"] == "BL355_f12b39da6e6b" else "8100 tỷ " if p["mapping_id"] == "BL355_df01894849f5" else ""
        for mode, text in [("base", prefix+c), ("NFD", U.normalize("NFD", "ễ "+prefix+c)),
                           ("upper", prefix+c.upper()), ("initial", prefix+c.capitalize()),
                           ("spaces", prefix+c.replace(" ", "  ")), ("repeat", prefix+c+" ; "+prefix+c)]:
            sources.append(dict(source_id=f"SYN_V5_ACCEPTED_{i}_{mode}", canonical_draft=text, label=i % 3))
    ids = {p["mapping_id"] for p in OLD}
    result = {}
    for v in ["v5", "v6"]:
        frame = impl.detect_mapping_candidates(pd.DataFrame(sources), profiles[v])
        projection = {mid: [] for mid in ids}
        for row in frame.to_dict("records"):
            note = json.loads(row["review_note"])
            for p in note["lexical_identities"]:
                if p["mapping_id"] in ids:
                    projection[p["mapping_id"]].append((row["source_id"], row["position_id"],
                        row["canonical_unit"], row["start_char"], row["end_char"], row["rule_id"],
                        row["label"], note["input_start_char"], note["input_end_char"],
                        note["human_hold_reference"], p))
        result[v] = projection
    return result


@pytest.mark.parametrize("p", OLD, ids=lambda p: p["mapping_id"])
def test_inherited314_projection(p, inherited_projection):
    assert inherited_projection["v6"][p["mapping_id"]] == inherited_projection["v5"][p["mapping_id"]]
    assert inherited_projection["v5"][p["mapping_id"]]


@pytest.mark.parametrize("mid,text,allowed", NUMERIC)
def test_v6_numeric_policy(mid, text, allowed, profiles):
    row, note, p = pairs(detect(text, profiles["v6"]), mid)[0]
    assert p["surface"] == (("m" if mid == "BL355_f12b39da6e6b" else "vnd") if allowed else None)
    check_raw(row, note, text)


@pytest.mark.parametrize("text,expected", [("nước", "nc"), ("Nước", "Nc"), ("NƯỚC", "NC"), ("nƯớc", None)])
def test_water_scoped_policy(text, expected, profiles):
    _, _, p = pairs(detect(text, profiles["v6"]), "BL355_fb2b7d334095")[0]
    assert p["surface"] == expected


@pytest.mark.parametrize("text,expected", [("xã hội", "xh"), ("Xã hội", None), ("XÃ HỘI", None), ("Xã Hội", None)])
def test_social_case_exclusion(text, expected, profiles):
    _, _, p = pairs(detect(text, profiles["v6"]), "BL355_9d7459c9620f")[0]
    assert p["surface"] == expected


def test_case21_and_historical_exclusions(profiles):
    cases = [c for r in AUTH["v5"]["resources"].values() for c in r["case_decisions"]]
    assert len(cases) == 21
    excluded = set().union(*(set(r["historical_excluded_mapping_ids"]) for r in AUTH["v6"]["resources"].values()))
    assert len(excluded) == 83 and excluded.isdisjoint(NEW)
    for case in cases:
        p = NEW[case["mapping_id"]]
        for text in [p["canonical"].lower(), p["canonical"].capitalize(), p["canonical"].upper()]:
            found = pairs(detect(text, profiles["v6"]), p["mapping_id"])
            assert found[0][2]["surface"] == adapt_reviewed_case(text, p["variant"])


def test_five_holds_and_drift(profiles):
    import csv
    with (ROOT / "tests/fixtures/tc_abb_wave2/historical_five_holds.csv").open(encoding="utf-8-sig", newline="") as f:
        holds = list(csv.DictReader(f))
    assert len(holds) == 5
    protected = 0
    for h in holds:
        text, label = h["canonical_draft"], int(h["label"])
        for row in detect(text, profiles["v6"], h["source_id"], label).to_dict("records"):
            note = json.loads(row["review_note"])
            if note["human_hold_reference"]:
                protected += 1
                assert json.loads(row["candidate_variants"]) == []
        for newtext, newlabel in [(text+"!", label), (text, (label+1) % 3)]:
            with pytest.raises(ValueError, match="Known HOLD source"):
                detect(newtext, profiles["v6"], h["source_id"], newlabel)
    assert protected == 5


@pytest.mark.parametrize("o", COMPONENTS, ids=lambda o: o["mapping_id"])
def test_phrase_scope_not_global_component(o, profiles):
    c, v = o["canonical"].split(), o["variant"].split()
    assert len(c) == len(v) > 1
    changed = [i for i in range(len(c)) if c[i] != v[i]]
    assert len(changed) == 1
    assert not pairs(detect(c[changed[0]], profiles["v6"]), o["mapping_id"])
    assert NEW[o["mapping_id"]]["approved_parent_scope"] == "FULL_ORIGINAL_CANONICAL_PHRASE_ONLY"


@pytest.mark.parametrize("o", COLLISIONS, ids=lambda o: o["mapping_id"])
def test_shared_output_keeps_independent_parents(o, profiles):
    for old in o["runtime_collision_refs"]["output_v5_collisions"]:
        text = o["canonical"]+" ; "+old["canonical"]
        frame = detect(text, profiles["v6"])
        newrow, newnote, newpair = pairs(frame, o["mapping_id"])[0]
        oldrow, oldnote, oldpair = pairs(frame, old["mapping_id"])[0]
        assert newpair["surface"] == oldpair["surface"] == o["variant"]
        assert newrow["position_id"] != oldrow["position_id"]
        check_raw(newrow, newnote, text)
        check_raw(oldrow, oldnote, text)


@pytest.mark.parametrize("group", GROUPS)
def test_multiple_variants_one_parent(group, profiles):
    frame = detect(group, profiles["v6"])
    row = next(r for r in frame.to_dict("records") if r["canonical_unit"] == group and r["phenomenon"] == "abbreviation")
    note = json.loads(row["review_note"])
    expected = {p["mapping_id"] for p in NEW.values() if p["phenomenon"] == "abbreviation" and p["yaml_group"] == group}
    assert {p["mapping_id"] for p in note["lexical_identities"]} == expected
    assert len(json.loads(row["candidate_variants"])) == len(set(json.loads(row["candidate_variants"])))
    check_raw(row, note, group)


def test_overlapping_new_physical_parents_and_determinism(profiles):
    text = "như thế nào ; đéo hiểu sao ; ti-vi ; ti vi"
    first = detect(text, profiles["v6"])
    pd.testing.assert_frame_equal(first, detect(text, profiles["v6"]))
    for unit in ["như thế", "như thế nào", "hiểu", "đéo hiểu sao", "ti-vi", "ti vi"]:
        assert unit in set(first.canonical_unit)
    for row in first.to_dict("records"):
        check_raw(row, json.loads(row["review_note"]), text)


def synthetic_config(parents, inherited=()):
    return dict(phenomenon="abbreviation", mappings={p: ["x"] for p in parents},
                provenance=dict(nsw128_integration=dict(new_mapping_ids=["N"+str(i) for i,p in enumerate(parents) if p not in inherited])),
                candidate_scope=dict(identities=[dict(mapping_id="N"+str(i), yaml_group=p) for i,p in enumerate(parents)]))


def test_general_new_new_and_inherited_collision_strategy():
    parents = ["a-b", "a b", "a_b", "a/b"]
    cfg = synthetic_config(parents)
    result = impl._v6_rule_ids(cfg)
    assert len(set(result.values())) == 4
    assert all("__V6_PARENT_" in v for v in result.values())
    shuffled = copy.deepcopy(cfg)
    shuffled["mappings"] = dict(reversed(list(cfg["mappings"].items())))
    shuffled["candidate_scope"]["identities"].reverse()
    shuffled["provenance"]["nsw128_integration"]["new_mapping_ids"].reverse()
    assert impl._v6_rule_ids(shuffled) == result
    inherited = impl._v6_rule_ids(synthetic_config(parents, inherited=["a-b"]))
    assert inherited["a-b"] == "ABBREVIATION_A_B"
    assert len(set(inherited.values())) == 4
    with pytest.raises(ValueError, match="Inherited v6 parent rule IDs collide"):
        impl._v6_rule_ids(synthetic_config(parents, inherited=["a-b", "a b"]))


def test_hash_exact_unicode_punctuation_whitespace():
    parents = ["tí-vi", "tí vi", "tí  vi", "tí_vi"]
    result = impl._v6_rule_ids(synthetic_config(parents))
    assert len(set(result.values())) == 4
    for p in parents:
        raw = json.dumps(["v6-parent-rule-v1", "abbreviation", p], ensure_ascii=False, separators=(",", ":"))
        assert result[p].endswith(hashlib.sha256(raw.encode("utf-8")).hexdigest())


def test_process_hash_seed_determinism(profiles):
    code = "import json,sys;from pathlib import Path;from src.eligibility.mapping_detector import load_mapping_rules;root=Path(sys.argv[1]);print(json.dumps([(r.phenomenon,r.canonical,r.rule_id) for ph in ['teencode','abbreviation'] for r in load_mapping_rules(root/f'configs/perturbations/{ph}_v6_candidate.yaml')],ensure_ascii=False))"
    expected = [(r.phenomenon,r.canonical,r.rule_id) for r in profiles["v6"]]
    for seed in ["1", "937"]:
        run = subprocess.run([sys.executable,"-B","-X","utf8","-c",code,str(ROOT)],cwd=ROOT,
                             env=dict(os.environ,PYTHONHASHSEED=seed),capture_output=True,text=True,encoding="utf-8")
        assert run.returncode == 0, run.stderr
        assert json.loads(run.stdout) == [list(x) for x in expected]


@pytest.mark.parametrize("field", ["mapping_id", "variant", "context", "C5", "parent_scope", "numeric"])
def test_v6_coordinated_seal_tampering_rejected(field, tmp_path, monkeypatch):
    auth = copy.deepcopy(AUTH["v6"])
    pair = auth["resources"]["abbreviation"]["identities"][-1]
    if field == "mapping_id": pair["mapping_id"] = "UNAPPROVED"
    if field == "variant": pair["variant"] += "x"
    if field == "context": pair["contextual_restriction_exact"] = ""
    if field == "C5": pair["evidence_provenance"]["C5_view"] = "TRAIN_ONLY"
    if field == "parent_scope": pair["global_component_authorized"] = True
    if field == "numeric": auth["resources"]["abbreviation"]["provenance"]["consolidated147"]["technical_policies"]["numeric_guards"] = []
    rel = impl.CANDIDATE_PROFILES[("v6","candidate")]["path"]
    manifest = tmp_path / rel
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps(auth,ensure_ascii=False),encoding="utf-8")
    cfg = yaml.safe_load((ROOT / "configs/perturbations/abbreviation_v6_candidate.yaml").read_text(encoding="utf-8"))
    cfg["authority_manifest"]["sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding="utf-8")
    monkeypatch.setattr(impl,"REPO_ROOT",tmp_path)
    with pytest.raises(ValueError,match="metadata/constraint"):
        impl.load_mapping_rules(path)


def test_mixed_versions_and_uniqueness_assertion_preserved(profiles):
    for v in ["v3","v4","v5"]:
        with pytest.raises(ValueError,match="Mixed"):
            detect("ti vi",profiles["v6"]+profiles[v])
    from dataclasses import replace
    a,b=profiles["v6"][:2]
    with pytest.raises(ValueError,match="Duplicate"):
        impl._validate_rules([a,replace(b,rule_id=a.rule_id)])


@pytest.mark.parametrize("v,count", [("v5",282),("v6",410)])
def test_explicit_cli_version_and_authorization_boundary(v,count,tmp_path):
    source=tmp_path/"source.csv"
    pd.DataFrame([dict(source_id="SYN_NSW128_CLI",canonical_draft="ti-vi ; ti vi ; Nước NƯỚC 10 mét xã hội",label=2)]).to_csv(source,index=False)
    output=tmp_path/"out.csv"
    command=[sys.executable,"-B","-X","utf8",str(ROOT/"scripts/05_run_eligibility.py"),"--input",str(source),"--output",str(output),"--counts-output",str(tmp_path/"counts.csv"),"--detectors","teencode","abbreviation","--configs",*[str(ROOT/f"configs/perturbations/{ph}_{v}_candidate.yaml") for ph in ["teencode","abbreviation"]]]
    run=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding="utf-8")
    assert run.returncode==0,run.stderr
    receipt=json.loads(output.with_suffix(".csv.tc_abb_receipt.json").read_text(encoding="utf-8"))
    assert sorted(r["mapping_count"] for r in receipt["resource_pins"])==[32,count]
    assert receipt["human_contextual_eligible"] is False
    assert receipt["release_authorized"] is False and receipt["official_benchmark_authorized"] is False
    assert set(pd.read_csv(output).config_version)=={v}
    if v=="v6": assert "src/eligibility/tc_abb_nsw128.py" in receipt["code_sha256"]
