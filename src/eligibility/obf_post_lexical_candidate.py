"""Explicit v5 candidate resource. Default/v1/v2/v3/v4 are never redirected."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import pandas as pd
import yaml

from .candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, is_grapheme_boundary,
    make_position_id, normalize_nfc, overlaps_excluded_span, token_spans, validate_sources,
)
from .obf35_candidate import _Yaml, _unique, _bad_constant
from .obf53_prerelease import (load_obf53_resource, screen_obf53_variants,
    detect_obf53_candidates, EXTRA_COLUMNS as V4_EXTRA)
from .obfuscation_detector import load_obfuscation_leet_config
from . import obf_post_lexical_policy as policy

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "configs/perturbations/obfuscation_targets_v5_candidate.yaml"
AUTHORITY_PATH = "data/manifests/g2/obf_post_lexical_authority_v5.json"
AUTHORITY_SHA256 = "a7fee826c0ed4bc87e35ace5aa2e3e4376df79cb5c29febcefee9f6887acd9b7"
AUTHORITY_SEAL = "2c1d9785ba4650ad49f3a1c27d8144fd514c50a39858d6cf3c8bca52bf1a4468"
EXTRA_COLUMNS = V4_EXTRA + ["diagnostic_only", "source_word_boundary_status"]


def _require(ok, msg):
    if not ok:raise ValueError(msg)


def _file(relative):
    p = (REPO_ROOT / relative).resolve()
    _require(p.is_relative_to(REPO_ROOT.resolve()) and p.is_file(), "Missing/outside repository dependency: " + relative)
    return p


def _sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_resource(config_path=DEFAULT_CONFIG):
    raw = Path(config_path).read_bytes()
    cfg = yaml.load(raw.decode("utf8"), Loader=_Yaml)
    _require(isinstance(cfg, dict) and set(cfg) == {"version", "status", "phenomenon", "target_matching", "approved_targets"}, "Invalid compact v5 fields")
    _require((cfg["version"], cfg["status"], cfg["phenomenon"]) == ("v5", "candidate", "Obfuscation"), "v5 candidate only")
    _require(cfg["target_matching"] == dict(unicode_normalization="NFC", case_sensitive=False, match_type="exact_token"), "Invalid v5 matching policy")
    body = _file(AUTHORITY_PATH).read_bytes()
    _require(hashlib.sha256(body).hexdigest() == AUTHORITY_SHA256, "v5 authority SHA mismatch")
    a = json.loads(body, object_pairs_hook=_unique, parse_constant=_bad_constant)
    seal = hashlib.sha256(json.dumps(a, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(seal == AUTHORITY_SEAL, "v5 semantic seal mismatch")
    _require(a["schema"] == "g2-obf-post-lexical-authority-v5" and a["status"] == "candidate", "v5 authority schema/lifecycle")
    _require(all(a[k] is False for k in ("release_authorized", "default_runtime_authorized", "human_contextual_approved", "official_benchmark_eligible")), "Forbidden v5 permission")
    _require(hashlib.sha256(raw).hexdigest() == a["representation"]["yaml_sha256"], "v5 compact YAML SHA mismatch")
    targets = a["targets"]
    _require(cfg["approved_targets"] == [t["canonical"] for t in targets], "v5 target identity/order mismatch")
    _require(len(targets) == 245 and len({t["target_id"] for t in targets}) == 245 and len({policy.key(t["canonical"]) for t in targets}) == 245, "v5 exact inventory mismatch")
    surface_owner = {}
    for t in targets:
        _require(t["canonical"] in t["surface_aliases"], "Missing canonical alias")
        for s in t["surface_aliases"]:
            _require(policy.key(s) not in surface_owner, "Ambiguous alias identity")
            surface_owner[policy.key(s)] = t["target_id"]
    final = a["final_review_records"]
    _require(len(final) == len({(r["sheet"], r["target_id"]) for r in final}) == 287 and all(r["final_reason"] for r in final), "Invalid final review ledger")
    _require(Counter(r["decision"] for r in final) == {"APPROVE":193, "UNCERTAIN":92, "REJECT":2}, "Final W counts changed")
    approved = {(r["sheet"], r["target_id"]) for r in final if r["decision"] == "APPROVE"}
    links = [(r["sheet"], r["target_id"]) for t in targets for r in t.get("review_records", [])]
    _require(len(links) == 193 and set(links) == approved, "Approved coverage/negative exclusion mismatch")
    _require(a["aliases"] == {"bắc kì":"bắc kỳ", "nam kì":"nam kỳ"}, "Alias authority changed")
    for relative, digest in a["dependencies_sha256"].items():
        _require(_sha(_file(relative)) == digest, "v5 dependency pin mismatch: " + relative)
    for snap in a["baseline_snapshots"]:
        _require(_sha(_file(snap["path"])) == snap["sha256"], "v4 snapshot changed")
    _, old, _, _ = load_obf53_resource()
    _require([t["source_trace"] for t in targets if t["origin"] in {"OBF18","OBF35"}] == old["targets"], "v4 target payload drift")
    actual = screen_obf53_variants().to_dict("records")
    _require(actual == a["baseline_inventory"], "v4 variant disposition drift")
    _require(Counter(r["technical_status"] for r in actual) == {"PRE_STAGE_H_TECHNICAL_CANDIDATE":257,"HOLD":100,"DISABLED":27,"NOT_APPLICABLE":7}, "v4 inventory counts changed")
    mappings = load_obfuscation_leet_config().symbol_mappings
    inventory, collisions = policy.screen(a, mappings)
    _require(inventory == a["technical_inventory"] and collisions == a["new_collision_audit"], "v5 generated inventory/policy drift")
    provenance = dict(resource_id=a["resource_id"], version="v5", status="candidate",
        resource_path=str(Path(config_path).resolve()), resource_sha256=hashlib.sha256(raw).hexdigest(),
        authority_path=AUTHORITY_PATH, authority_sha256=AUTHORITY_SHA256,
        complete_historical_certification="PIN_BLOCKED", release_authorized=False,
        default_runtime_authorized=False, human_contextual_approved=False,
        official_benchmark_eligible=False, contextual_validation="PENDING_STAGE_J",
        multi_token_method="MULTITOKEN_METHOD_PENDING")
    return cfg, a, provenance


def screen_variants(config_path=DEFAULT_CONFIG):
    _, a, provenance = load_resource(config_path)
    result = pd.DataFrame(a["technical_inventory"])
    result.attrs.update(provenance=provenance, collision_audit=a["new_collision_audit"])
    return result


def detect_candidates(df, *, config_path=DEFAULT_CONFIG, text_col="canonical_draft", source_id_col="source_id", label_col="label"):
    """Technical-only smoke/preview, with diagnostic HOLD traces; never sampling."""
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    _, a, provenance = load_resource(config_path)
    baseline = detect_obf53_candidates(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    baseline["diagnostic_only"] = False
    baseline["source_word_boundary_status"] = "LEGACY_V4_POLICY_UNCHANGED"
    targets = [t for t in a["targets"] if t["origin"] not in {"OBF18", "OBF35"}]
    single = {policy.key(s): t for t in targets if t["scope"] == "SINGLE_TOKEN" for s in t["surface_aliases"]}
    multi = {s: t for t in targets if t["scope"] != "SINGLE_TOKEN" for s in t["surface_aliases"]}
    inventory = defaultdict(list)
    for r in a["technical_inventory"]:
        if r["origin"] not in {"OBF18", "OBF35"}:inventory[(r["target_id"], r["subtype"])].append(r)
    mappings = load_obfuscation_leet_config().symbol_mappings
    rows = []
    for sid, raw, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(raw) or not raw.strip():continue
        text = normalize_nfc(raw);excluded = excluded_special_token_spans(text)
        negative = policy.phrase_spans(text, a["negative_component_lexicon"])
        hits = [(start,end,single[policy.key(text[start:end])],[]) for start,end in token_spans(text)
                if policy.key(text[start:end]) in single and not overlaps_excluded_span(start,end,excluded)]
        for start,end,surface in policy.phrase_spans(text, multi):
            if not overlaps_excluded_span(start,end,excluded):hits.append((start,end,multi[surface],[]))
        for start,end,t,_ in sorted(hits, key=lambda h:(h[0],h[1],h[2]["target_id"])):
            _require(is_grapheme_boundary(text,start) and is_grapheme_boundary(text,end), "Split grapheme")
            token = text[start:end];diagnostic = t["scope"] != "SINGLE_TOKEN"
            overlaps = [] if diagnostic else policy.component_overlaps(start,end,negative)
            for subtype in policy.SUBTYPES:
                sealed = inventory[(t["target_id"], subtype)]
                if sealed[0]["status"] == policy.NA:continue
                actual = [] if diagnostic else policy.forms(token,subtype,mappings)
                _require(diagnostic or [policy.key(f) for f in actual] == [policy.key(r["variant"]) for r in sealed], "Source case/Unicode operator drift")
                details = []
                for i,r in enumerate(sealed):
                    local = dict(r, reasons=list(r["reasons"]), generated_surface=None if diagnostic else actual[i])
                    if overlaps:
                        local["status"] = policy.HOLD;local["reasons"].append("KNOWN_MULTISYLLABLE_COMPONENT_OVERLAP")
                        local["component_overlap_trace"] = overlaps
                    details.append(local)
                usable = [r["generated_surface"] for r in details if r["status"] == policy.ACTIVE]
                status = policy.ACTIVE if usable else policy.DISABLED if all(r["status"]==policy.DISABLED for r in details) else policy.HOLD
                note = dict(scope="V5_CANDIDATE_TECHNICAL_ONLY", variant_dispositions=details,
                    candidate_output_sentences=[text[:start]+f+text[end:] for f in usable],
                    original_input_sha256=hashlib.sha256(raw.encode()).hexdigest(),
                    offset_domain="NFC_PYTHON_CODEPOINTS_HALF_OPEN", diagnostic_phrase_only=diagnostic,
                    resource_sha256=provenance["resource_sha256"], authority_sha256=provenance["authority_sha256"],
                    contextual_validation="PENDING_STAGE_J", human_contextual_approved=False,
                    official_benchmark_eligible=False, release_authorized=False,
                    restriction_trace=[r["final_reason"] for r in t.get("review_records",[])])
                rows.append(dict(source_id=sid, canonical_text=text, label=label, phenomenon="obfuscation", subtype=subtype,
                    position_id=make_position_id(sid,"obfuscation","",start,end),start_char=start,end_char=end,
                    canonical_unit=token,candidate_variants=json.dumps(usable,ensure_ascii=False),num_candidate_variants=len(usable),
                    rule_id="OBF_V5_"+subtype,eligibility_status="candidate",reason_code=status,
                    review_note=json.dumps(note,ensure_ascii=False),config_version="v5",target_id=t["target_id"],canonical_target=t["canonical"],
                    resource_origin=t["origin"],origin_version="v5/candidate",operator_profile=t["operator_profile"],
                    technical_disposition=status,contextual_validation="PENDING_STAGE_J" if usable else "NOT_QUEUED",
                    human_contextual_approved=False,official_benchmark_eligible=False,diagnostic_only=diagnostic,
                    source_word_boundary_status="MULTITOKEN_METHOD_PENDING" if diagnostic else "COMPONENT_HOLD" if overlaps else "EXACT_TOKEN_NO_KNOWN_COMPONENT_OVERLAP"))
    result = pd.concat([baseline,pd.DataFrame(rows,columns=CANDIDATE_COLUMNS+EXTRA_COLUMNS)],ignore_index=True)
    result.attrs.update(provenance=provenance)
    return result
