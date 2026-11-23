"""Independent Human/R2 oracles; synthetic previews only, no official stages."""
import copy
import csv
from dataclasses import replace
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
from src.eligibility.tc_abb_taxalign105 import parent_rule_ids
from src.eligibility.tc_abb_release import adapt_reviewed_case
from test_tc_abb_consolidated147_candidate import NUMERIC

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests/fixtures/tc_abb_taxalign105/oracles.json"
ORACLE_SHA = "211061f0c9e165c2ea3268715eb16a1bef8a800edf6845e69d0f64d862f9d6a5"
ORACLE = json.loads(FIX.read_text(encoding="utf-8"))
ORACLES = ORACLE["mappings"]
AUTH = {v: json.loads((ROOT / f"data/manifests/g2/tc_abb_candidate_authority_{v}.json").read_text(encoding="utf-8")) for v in ["v6", "v7"]}
OLD = {p["mapping_id"]: p for r in AUTH["v6"]["resources"].values() for p in r["identities"]}
ALL = {p["mapping_id"]: p for r in AUTH["v7"]["resources"].values() for p in r["identities"]}
NEW = {o["mapping_id"]: ALL[o["mapping_id"]] for o in ORACLES}


def load(v):
    return [r for ph in ["teencode", "abbreviation"] for r in impl.load_mapping_rules(ROOT / (
        f"tests/fixtures/tc_abb_ready35/baseline_v3/{ph}.yaml" if v == "v3" else
        f"configs/perturbations/{ph}.yaml" if v == "v4" else f"configs/perturbations/{ph}_{v}_candidate.yaml"))]


@pytest.fixture(scope="module")
def profiles():
    return {v: load(v) for v in ["v3", "v4", "v5", "v6", "v7"]}


def detect(text, rules, sid="SYN_TAXALIGN105", label=0):
    return impl.detect_mapping_candidates(pd.DataFrame([dict(source_id=sid, canonical_draft=text, label=label)]), rules)


def identities(frame, mid):
    return [(r, n, p) for r in frame.to_dict("records") for n in [json.loads(r["review_note"])]
            for p in n["lexical_identities"] if p["mapping_id"] == mid]


def check_raw(r, n, text):
    start, end = n["input_start_char"], n["input_end_char"]
    assert U.normalize("NFC", text[start:end]) == r["canonical_unit"]
    assert n["derived_sentences"] == [text[:start] + v + text[end:] for v in json.loads(r["candidate_variants"])]
    assert r["eligibility_status"] == "candidate"
    assert n["human_contextual_eligible"] is False and n["release_authorized"] is False
    assert n["preview_scope"] == "CANDIDATE_PREVIEW_ONLY" and n["review_status"] == "STAGE_J_PENDING"
    assert n["contextual_eligibility"] is False and n["official_release"] is False


def modes(c):
    return dict(base=c, punctuation="("+c+"),", NFD=U.normalize("NFD", "ễ "+c),
                repeat=c+" ; "+c, upper=c.upper(), initial=c.capitalize(), mixed=c[:1].upper()+c[1:2]+c[2:].upper(),
                spaces=c.replace(" ", "  "), tab=c.replace(" ", "\t"), newline=c.replace(" ", "\n"),
                left_word="x"+c, right_word=c+"x", mention="@"+c, hashtag="#"+c,
                URL="https://example.invalid/"+c, residual=c+"\u0301",
                numeric="10 "+c, entity="Ông "+c, placeholder_before="<URL> "+c)


@pytest.fixture(scope="module")
def mechanical(profiles):
    result = {}
    for mode in modes("x"):
        sources = pd.DataFrame([dict(source_id="SYN_T7_"+o["mapping_id"]+"_"+mode,
                                    canonical_draft=modes(o["canonical"])[mode], label=i % 3)
                                for i, o in enumerate(ORACLES)])
        found = impl.detect_mapping_candidates(sources, profiles["v7"])
        result[mode] = (sources.set_index("source_id"), {sid: f for sid, f in found.groupby("source_id", sort=False)})
    return result


def test_closed_v7_loads531_and_preserves_inherited_rules(profiles):
    assert hashlib.sha256(FIX.read_bytes()).hexdigest() == ORACLE_SHA
    assert len(ORACLES) == len(NEW) == 89
    assert len(ALL) == 531 and len(OLD) == 442
    assert {ph: len(r["identities"]) for ph, r in AUTH["v7"]["resources"].items()} == {"teencode": 101, "abbreviation": 430}
    assert {k: ALL[k] for k in OLD} == OLD
    assert not ({r["candidate_id"] for r in ORACLE["excluded_Human_rows"]} & set(ALL))
    inherited = {(r.phenomenon, r.canonical): r.rule_id for r in profiles["v6"]}
    current = {(r.phenomenon, r.canonical): r.rule_id for r in profiles["v7"]}
    assert len(inherited) == 349 and all(current[k] == v for k, v in inherited.items())
    assert len(current) == len(set(current.values()))
    for v, total in [("v3", 132), ("v4", 167), ("v5", 314), ("v6", 442), ("v7", 531)]:
        assert sum(len(r.variants) for r in profiles[v]) == total
    assert impl.AUTHORITY_MANIFEST_PATH.endswith("authority_v4.json")
    for ph in ["teencode", "abbreviation"]:
        for key in ["case_decisions", "holds", "historical_excluded_mapping_ids", "blocked_wave2_ids"]:
            assert AUTH["v7"]["resources"][ph][key] == AUTH["v6"]["resources"][ph][key]


@pytest.mark.parametrize("o", ORACLES, ids=lambda o: o["mapping_id"])
def test_taxalign_authority_exact_typed_rows_and_restrictions(o):
    p = NEW[o["mapping_id"]]
    assert (p["canonical"], p["variant"], p["phenomenon"], p["review_group_id"]) == (o["canonical"], o["variant"], o["phenomenon"], o["review_group_id"])
    assert p["Joint_authority_row_exact"] == o["Human_row_exact"]
    assert p["R2_scope_row_exact"] == o["R2_scope_row_exact"]
    assert p["contextual_restriction_exact"] == o["Human_row_exact"]["Joint_final_restrictions"]
    assert p["Joint_final_reason_exact"] == o["Human_row_exact"]["Joint_final_reason"]
    assert p["Final_decision"] == "APPROVE" and p["global_component_authorized"] is False
    assert p["handling_profile"] == o["handling_profile"]
    assert p["evidence_provenance"]["C5_view"] == o["Human_row_exact"]["C5_view"]
    assert p["evidence_provenance"]["LOOKUP_ONLY"] == (o["Human_row_exact"]["evidence_quality"] == "LOOKUP_ONLY")
    assert p["evidence_provenance"]["C5_train_only_independence"] is False


@pytest.mark.parametrize("o", ORACLES, ids=lambda o: o["mapping_id"])
def test_positive89_forward_only(o, mechanical):
    sources, results = mechanical["base"]
    sid = "SYN_T7_"+o["mapping_id"]+"_base"
    found = identities(results[sid], o["mapping_id"])
    usable = [(r, n, p) for r, n, p in found if p["surface"] is not None]
    assert len(usable) == 1
    r, n, p = usable[0]
    assert p["surface"] == o["variant"] and r["label"] == sources.loc[sid, "label"]
    assert (n["input_start_char"], n["input_end_char"]) == (0, len(o["canonical"]))
    assert o["variant"] in n["derived_sentences"]
    assert p["preview_scope"] == "CANDIDATE_PREVIEW_ONLY" and p["review_status"] == "STAGE_J_PENDING"
    assert p["context_restriction_status"] == "CONTEXT_RESTRICTION_UNVERIFIED"
    assert p["Joint_final_restrictions_exact"] == o["Human_row_exact"]["Joint_final_restrictions"]
    assert p["human_contextual_eligible"] is False and p["C5_train_only_eligible"] is False
    assert p["official_release"] is False
    check_raw(r, n, o["canonical"])


@pytest.mark.parametrize("mode", list(modes("x")))
@pytest.mark.parametrize("o", ORACLES, ids=lambda o: o["mapping_id"])
def test_taxalign_mechanical_modes(o, mode, mechanical):
    sources, results = mechanical[mode];sid = "SYN_T7_"+o["mapping_id"]+"_"+mode
    frame = results.get(sid, pd.DataFrame())
    found = identities(frame, o["mapping_id"]) if not frame.empty else []
    usable = [(r, n, p) for r, n, p in found if p["surface"] is not None]
    allowed = mode not in {"upper", "initial", "mixed", "left_word", "right_word", "mention", "hashtag", "URL", "residual"}
    if mode in {"spaces", "tab", "newline"} and " " in o["canonical"]:
        allowed = False
    assert len(usable) == ((2 if mode == "repeat" else 1) if allowed else 0)
    for r, n, p in usable:
        assert p["surface"] == o["variant"]
        assert r["label"] == sources.loc[sid, "label"]
        check_raw(r, n, sources.loc[sid, "canonical_draft"])


@pytest.mark.parametrize("case", ORACLE["P4_synthetic_cases"], ids=lambda t: t["test_id"])
def test_P4_review_first_contexts_are_pending(case, profiles):
    frame = detect(case["input"], profiles["v7"])
    r, n, p = identities(frame, case["candidate_id"])[0]
    assert p["surface"] == NEW[case["candidate_id"]]["variant"]
    assert case["expected_preview"] in n["derived_sentences"]
    assert (n["input_start_char"], n["input_end_char"]) == (case["target_start"], case["target_end"])
    assert p["handling_profile"] == "P4_REVIEW_FIRST_TOKEN_FORWARD"
    assert p["context_restriction_status"] == "CONTEXT_RESTRICTION_UNVERIFIED"
    assert p["review_status"] == "STAGE_J_PENDING" and p["contextual_eligibility"] is False
    assert p["official_release"] is False
    assert p["Joint_authority_row_exact"] == NEW[case["candidate_id"]]["Joint_authority_row_exact"]
    check_raw(r, n, case["input"])


def test_whole_phrase_components_and_no_inverse_expansion(profiles):
    assert len([o for o in ORACLES if " " in o["canonical"]]) == 20
    for text, mid in [("phiêu", "DISC_b0913e7561e36b7a"), ("địt con mẹ", "DISC_d110f757fb1edd68"),
                      ("zụng", "DISC_1b49272b3269b0f1"), ("hh", "DISC_bc6380c787763922"),
                      ("vv", "DISC_d01f125677dbd5cd")]:
        assert not identities(detect(text, profiles["v7"]), mid)


def test_overlapping_physical_positions_and_grouped_alternatives(profiles):
    text = "không không ; địt con mẹ mày ; cái con cặc ; đụ mẹ mày ; vậy ; ti-vi ; ti vi"
    first = detect(text, profiles["v7"]);pd.testing.assert_frame_equal(first, detect(text, profiles["v7"]))
    rows = first.to_dict("records")
    assert len({(r["position_id"], r["phenomenon"]) for r in rows}) == len(rows)
    assert {"địt con mẹ mày", "con", "mày", "cái con cặc"}.issubset(set(first.canonical_unit))
    for r in rows:
        check_raw(r, json.loads(r["review_note"]), text)
    for canonical, expected in [("đĩ", {"đỹ", "đỷ"}), ("vậy", {"zạy", "zay"})]:
        frame = detect(canonical, profiles["v7"])
        row = next(r for r in frame.to_dict("records") if r["phenomenon"] == "teencode")
        assert expected.issubset(set(json.loads(row["candidate_variants"])))
        assert row["num_candidate_variants"] == len(set(json.loads(row["candidate_variants"])))


@pytest.mark.parametrize("label", [0, 1, 2, "CLEAN", "OFFENSIVE", "HATE"])
def test_source_label_preservation(label, profiles):
    frame = detect("cố vấn", profiles["v7"], "SYN_LABEL_"+str(label), label)
    assert set(frame.label) == {label} and set(frame.source_id) == {"SYN_LABEL_"+str(label)}


@pytest.mark.parametrize("kind", ["duplicate_id", "blank_id", "missing_id", "bad_label", "bool_label", "missing_label", "bad_text", "duplicate_column", "missing_column"])
def test_invalid_source_inputs_fail_closed(kind, profiles):
    row = dict(source_id="SYN_BAD", canonical_draft="vấn", label=0)
    if kind == "duplicate_id": frame = pd.DataFrame([row, row])
    else:
        if kind == "blank_id": row["source_id"] = " "
        if kind == "missing_id": row["source_id"] = None
        if kind == "bad_label": row["label"] = "UNKNOWN"
        if kind == "bool_label": row["label"] = True
        if kind == "missing_label": row["label"] = None
        if kind == "bad_text": row["canonical_draft"] = 5
        if kind == "missing_column": row.pop("label")
        frame = pd.DataFrame([row])
        if kind == "duplicate_column": frame = pd.concat([frame, frame[["label"]]], axis=1)
    with pytest.raises(ValueError): impl.detect_mapping_candidates(frame, profiles["v7"])


@pytest.mark.parametrize("text", [None, "", "  "])
def test_missing_empty_text_no_candidates(text, profiles):
    assert detect(text, profiles["v7"]).empty


@pytest.mark.parametrize("mid,text,allowed", NUMERIC)
def test_inherited_numeric_policies(mid, text, allowed, profiles):
    matches = identities(detect(text, profiles["v7"]), mid)
    assert matches
    assert (matches[0][2]["surface"] is not None) == allowed


def test_inherited_cases_exclusions_water_and_five_holds(profiles):
    cases = [c for r in AUTH["v6"]["resources"].values() for c in r["case_decisions"]]
    assert len(cases) == 21
    for case in cases:
        p = OLD[case["mapping_id"]]
        for text in [p["canonical"].lower(), p["canonical"].capitalize(), p["canonical"].upper()]:
            found = identities(detect(text, profiles["v7"]), p["mapping_id"])
            assert found[0][2]["surface"] == adapt_reviewed_case(text, p["variant"])
    for text in ["nước", "Nước", "NƯỚC"]:
        assert identities(detect(text, profiles["v7"]), "BL355_fb2b7d334095")[0][2]["surface"] == adapt_reviewed_case(text, "nc")
    excluded = set().union(*(set(r["historical_excluded_mapping_ids"]) for r in AUTH["v7"]["resources"].values()))
    assert len(excluded) == 83 and excluded.isdisjoint(ALL)
    with (ROOT / "tests/fixtures/tc_abb_wave2/historical_five_holds.csv").open(encoding="utf-8-sig", newline="") as f: holds = list(csv.DictReader(f))
    assert len(holds) == 5
    protected = 0
    for h in holds:
        text, label = h["canonical_draft"], int(h["label"])
        for r in detect(text, profiles["v7"], h["source_id"], label).to_dict("records"):
            n = json.loads(r["review_note"])
            if n["human_hold_reference"]:
                protected += 1;assert json.loads(r["candidate_variants"]) == [] and n["derived_sentences"] == []
        with pytest.raises(ValueError, match="HOLD source"):
            detect(text+"x", profiles["v7"], h["source_id"], label)
        with pytest.raises(ValueError, match="HOLD source"):
            detect(text, profiles["v7"], h["source_id"], (label+1) % 3)
    assert protected == 5


@pytest.mark.parametrize("field", ["Human_WX", "typed_row", "C5", "preview_scope", "P4_context", "new_ID", "variant", "parent_scope", "catalog_allowset", "inherited_rule_ID"])
def test_v7_coordinated_tampering_fails_seal(field, tmp_path, monkeypatch):
    auth = copy.deepcopy(AUTH["v7"]);res = auth["resources"]["teencode"];pair = next(p for p in res["identities"] if p["mapping_id"] == "DISC_b7f05d970583014a")
    if field == "Human_WX": pair["contextual_restriction_exact"] = ""
    if field == "typed_row": pair["Joint_authority_row_exact"]["Joint_final_vote"] = "REJECT"
    if field == "C5": pair["evidence_provenance"]["C5_view"] = "TRAIN_ONLY"
    if field == "preview_scope": pair["preview_scope"] = "OFFICIAL"
    if field == "P4_context": pair["contextual_eligibility"] = True
    if field == "new_ID": pair["mapping_id"] = "UNREVIEWED"
    if field == "variant": pair["variant"] += "x"
    if field == "parent_scope": pair["global_component_authorized"] = True
    if field == "catalog_allowset": res["provenance"]["taxalign105_r2"]["new_mapping_ids"].remove(pair["mapping_id"])
    if field == "inherited_rule_ID": res["provenance"]["taxalign105_r2"]["inherited_parent_rule_ids"]["không"] = "CHANGED"
    rel = impl.CANDIDATE_PROFILES[("v7", "candidate")]["path"];manifest = tmp_path / rel;manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps(auth, ensure_ascii=False), encoding="utf-8")
    cfg = yaml.safe_load((ROOT / "configs/perturbations/teencode_v7_candidate.yaml").read_text(encoding="utf-8"));cfg["authority_manifest"]["sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    path = tmp_path / "tampered.yaml";path.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(impl, "REPO_ROOT", tmp_path)
    with pytest.raises(ValueError, match="metadata/constraint"): impl.load_mapping_rules(path)


@pytest.mark.parametrize("kind", ["hash", "version", "traversal", "alias", "duplicate_yaml", "duplicate_json", "scope"])
def test_closed_loader_invalid_configs(kind, tmp_path, monkeypatch):
    cfg = yaml.safe_load((ROOT / "configs/perturbations/teencode_v7_candidate.yaml").read_text(encoding="utf-8"))
    path = tmp_path / "bad.yaml"
    if kind == "hash": cfg["authority_manifest"]["sha256"] = "0"*64
    if kind == "version": cfg["version"] = "v8"
    if kind == "traversal": cfg["authority_manifest"]["path"] = "../"+cfg["authority_manifest"]["path"]
    if kind == "alias": cfg["authority_manifest"]["path"] = "data/manifests/g2/./tc_abb_candidate_authority_v7.json"
    if kind == "scope": cfg["mappings"]["unapproved"] = ["nope"]
    if kind == "duplicate_json":
        rel = cfg["authority_manifest"]["path"];p = tmp_path / rel;p.parent.mkdir(parents=True)
        p.write_text('{"resource_version":"v7","resource_version":"v7"}', encoding="utf-8")
        cfg["authority_manifest"]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest();monkeypatch.setattr(impl, "REPO_ROOT", tmp_path)
    raw = yaml.safe_dump(cfg, allow_unicode=True)
    if kind == "duplicate_yaml": raw += "\nversion: v7\n"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError): impl.load_mapping_rules(path)


@pytest.mark.parametrize("v", ["v3", "v4", "v5", "v6"])
def test_mixed_version_rejected(v, profiles):
    with pytest.raises(ValueError, match="Mixed"): detect("cố vấn", profiles["v7"]+profiles[v])


def test_new_parent_ID_collision_strategy_deterministic():
    cfg = dict(phenomenon="teencode", provenance=dict(taxalign105_r2=dict(inherited_parent_rule_ids={"a-b": "TEENCODE_A_B"})), mappings={k: ["x"] for k in ["a-b", "a b", "a/b"]})
    ids = parent_rule_ids(cfg, impl._slug, impl._lexical_form)
    assert ids["a-b"] == "TEENCODE_A_B" and len(set(ids.values())) == 3
    assert all("__V7_PARENT_" in ids[p] for p in ["a b", "a/b"])
    cfg["mappings"] = dict(reversed(list(cfg["mappings"].items())))
    assert parent_rule_ids(cfg, impl._slug, impl._lexical_form) == ids
    cfg["provenance"]["taxalign105_r2"]["inherited_parent_rule_ids"]["a b"] = "TEENCODE_A_B"
    with pytest.raises(ValueError, match="Inherited"): parent_rule_ids(cfg, impl._slug, impl._lexical_form)


def test_authority_resolved_outside_root_is_rejected(tmp_path, monkeypatch):
    cfg = ROOT / "configs/perturbations/teencode_v7_candidate.yaml"
    escaped = tmp_path / "external.json"
    escaped.write_text("{}", encoding="utf-8")
    target = ROOT / impl.CANDIDATE_PROFILES[("v7", "candidate")]["path"]
    original_resolve = Path.resolve
    # Model the result of a junction/symlink escape without requiring Windows
    # link-creation privileges; exercise the real resolved-path confinement gate.
    def resolve(path, *args, **kwargs):
        return escaped if path == target else original_resolve(path, *args, **kwargs)
    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(ValueError, match="outside-scope"):
        impl.load_mapping_rules(cfg)


def test_candidate_never_becomes_released_package(tmp_path):
    from test_tc_abb_release_contract import SyntheticBundle
    from src.eligibility.tc_abb_release import ReleaseContractError
    bundle = SyntheticBundle(tmp_path)
    bundle.manifest = copy.deepcopy(AUTH["v7"]);bundle.sync()
    with pytest.raises(ReleaseContractError, match="SCHEMA_MISMATCH"):
        bundle.package_load()


def test_explicit_v7_CLI_receipt_is_candidate_only(tmp_path):
    source = tmp_path / "synthetic.csv";out = tmp_path / "out.csv"
    pd.DataFrame([dict(source_id="SYN_T7_CLI", canonical_draft="cố vấn ; vấn đề ; viễn cảnh ; viễn thông ; địt con mẹ mày", label=2)]).to_csv(source, index=False)
    command = [sys.executable, "-B", "-X", "utf8", str(ROOT / "scripts/05_run_eligibility.py"), "--input", str(source), "--output", str(out), "--counts-output", str(tmp_path / "counts.csv"), "--detectors", "teencode", "abbreviation", "--configs", *[str(ROOT/f"configs/perturbations/{ph}_v7_candidate.yaml") for ph in ["teencode", "abbreviation"]]]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    receipt = json.loads(out.with_suffix(".csv.tc_abb_receipt.json").read_text(encoding="utf-8"))
    assert sorted(p["mapping_count"] for p in receipt["resource_pins"]) == [101, 430]
    assert receipt["preview_scope"] == "CANDIDATE_PREVIEW_ONLY" and receipt["review_status"] == "STAGE_J_PENDING"
    assert receipt["human_contextual_eligible"] is False and receipt["official_benchmark_authorized"] is False
    assert receipt["official_release"] is False and receipt["C5_train_only_eligibility"] == "NOT_ESTABLISHED"
    assert "src/eligibility/tc_abb_taxalign105.py" in receipt["code_sha256"]
    assert set(pd.read_csv(out).config_version) == {"v7"}
