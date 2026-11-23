"""Trusted opt-in PM001 v6. The disabled path is the unchanged v5 detector."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import pandas as pd
import yaml

from . import obf_post_lexical_candidate as v5
from . import obf_whole_span_policy as policy
from . import obf_post_lexical_policy as previous
from .obf35_candidate import _Yaml, _unique, _bad_constant
from .obfuscation_detector import load_obfuscation_leet_config
from .candidate_utils import validate_sources

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/perturbations/obfuscation_targets_v6_candidate.yaml"
AUTHORITY_PATH = "data/manifests/g2/obf_pm001_whole_span_authority_v6.json"
AUTHORITY_SHA256 = "c14c7b866ca22f9832106fa2b18c7db4ce549a37a019e7f1f3c826f294c04475"
AUTHORITY_SEAL = "5147f0323087a666579ed90f5bd37b27ef4863aab8cf60f61eb9e9ef93eb1f21"


# Flat candidate interface. Approval remains pending, so these rows cannot be
# mistaken for the human-approved input required by the frozen Part1 builder.
RESULT_COLUMNS = [
    "record_type", "source_id", "label", "phenomenon", "target_id", "canonical_target",
    "matched_surface", "matched_aliases", "canonical_text", "original_input_sha256",
    "parent_start_char", "parent_end_char", "start_char", "end_char",
    "parent_raw_start_char", "parent_raw_end_char", "position_id", "physical_position_id",
    "coordinate_domain", "raw_coordinate_domain", "mapping_id", "technical_disposition",
    "reasons", "original_whole_span", "new_whole_span", "output_sentence", "raw_output_sentence",
    "variant", "generated_variant_sentence", "validation_status", "emitted",
    "candidate_variants", "num_candidate_variants", "generation_routes", "subtype",
    "component_start_char", "component_end_char", "component_raw_start_char", "component_raw_end_char",
    "component_spans", "actual_edit_operations", "policy_version", "config_version",
    "whole_span_one_physical_position", "original_class_metadata", "contextual_validation",
    "human_contextual_approved", "official_benchmark_eligible", "release_authorized",
]


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_resource(config_path=DEFAULT_CONFIG):
    _, base, _ = v5.load_resource()  # includes every protected v4/v5 gate
    raw = Path(config_path).read_bytes()
    cfg = yaml.load(raw.decode("utf8"), Loader=_Yaml)
    _require(isinstance(cfg, dict) and set(cfg) == {"version", "status", "phenomenon", "target_matching", "approved_targets"}, "v6 compact schema")
    _require((cfg["version"], cfg["status"], cfg["phenomenon"]) == ("v6", "candidate", "Obfuscation"), "v6 candidate only")
    _require(cfg["target_matching"] == dict(unicode_normalization="NFC", case_sensitive=False, match_type="exact_whole_span"), "v6 exact whole-span policy")
    body = (ROOT / AUTHORITY_PATH).read_bytes()
    _require(hashlib.sha256(body).hexdigest() == AUTHORITY_SHA256, "v6 authority SHA mismatch")
    a = json.loads(body, object_pairs_hook=_unique, parse_constant=_bad_constant)
    _require(policy.digest(a) == AUTHORITY_SEAL, "v6 authority semantic seal mismatch")
    _require(a["schema"] == "g2-obf-pm001-whole-span-authority-v6" and a["status"] == "candidate", "v6 authority lifecycle")
    _require(all(a[k] is False for k in ("default_runtime_authorized", "release_authorized", "human_contextual_approved", "official_benchmark_eligible")), "Forbidden permission promotion")
    _require(a["predecessor"]["authority_sha256"] == v5.AUTHORITY_SHA256 and a["predecessor"]["authority_seal"] == v5.AUTHORITY_SEAL, "v5 binding changed")
    _require(hashlib.sha256(raw).hexdigest() == a["representation"]["yaml_sha256"], "v6 YAML hash mismatch")
    _require(cfg["approved_targets"] == [t["canonical"] for t in base["targets"]], "v6 exact 245 target order mismatch")
    _require(a["targets"] == [dict(target_id=t["target_id"], canonical=t["canonical"], surface_aliases=t["surface_aliases"],
        scope=t["scope"], origin=t["origin"], class_metadata=policy.class_metadata(t)) for t in base["targets"]], "v6 target/alias/class provenance mismatch")
    _require(len(a["targets"]) == 245 and sum(t["scope"] != "SINGLE_TOKEN" for t in a["targets"]) == 159, "v6 inventory mismatch")
    for relative, expected in a["dependencies_sha256"].items():
        path = (ROOT / relative).resolve()
        _require(path.is_relative_to(ROOT.resolve()) and path.is_file() and sha(path) == expected, "v6 dependency mismatch: " + relative)
    generated, controls = policy.screen_multi(base, load_obfuscation_leet_config().symbol_mappings)
    _require(generated == a["multi_mapping_inventory"] and controls == a["multi_no_form_controls"], "v6 technical inventory recomputation mismatch")
    _require(a["preserved_single_inventory"] == [r for r in base["technical_inventory"] if r["target_id"] in {t["target_id"] for t in base["targets"] if t["scope"] == "SINGLE_TOKEN"}], "Single dispositions modified")
    prior = [r for r in base["technical_inventory"] if r["record_type"] == "OPERATOR_POLICY_HOLD_NO_GENERATION"]
    _require(a["predecessor_multi_controls"] == prior and len(prior) == 477, "477 predecessor controls lost")
    _require({r["mapping_id"] for r in prior} == {x for r in generated+controls for x in r["predecessor_control_ids"]}, "Multi control reconciliation incomplete")
    provenance = dict(resource_id=a["resource_id"], version="v6", status="candidate",
        resource_path=str(Path(config_path).resolve()), resource_sha256=sha(config_path),
        authority_path=AUTHORITY_PATH, authority_sha256=AUTHORITY_SHA256, authority_seal=AUTHORITY_SEAL,
        policy_version=policy.POLICY_VERSION, default_runtime_authorized=False, release_authorized=False,
        human_contextual_approved=False, official_benchmark_eligible=False,
        contextual_validation="PENDING_STAGE_J", complete_historical_certification="PIN_BLOCKED",
        selection_provenance="TEST_INFORMED_LEXICAL_DISCOVERY; NOT_TRAIN_ONLY_OR_UNSEEN_GENERALIZATION")
    return cfg, a, base, provenance


def _reasons(row):
    return list(row.get("reasons", row.get("disposition_reasons", [])))


def _legacy_details(frame):
    result = defaultdict(list)
    for r in frame.to_dict("records"):
        note = json.loads(r["review_note"])
        if r.get("diagnostic_only"):
            continue
        for d in note["variant_dispositions"]:
            result[(r["source_id"], r["start_char"], r["end_char"], r["target_id"], r["subtype"])].append(d)
    return result


def _status(d):
    value = d.get("status", d.get("technical_status"))
    return previous.BASE_STATUS.get(value, value)


def _record(*, sid, raw, text, label, boundary, hit, target, variant=None,
            mapping_id="", status=policy.HOLD, reasons=(), routes=(), record_type="OCCURRENCE_MAPPING"):
    s, e = hit["start"], hit["end"]
    rs, re = policy.raw_span(boundary, s, e)
    parent = text[s:e]
    emitted = variant is not None and status == policy.ACTIVE
    output = text[:s]+variant+text[e:] if emitted else None
    raw_output = raw[:rs]+variant+raw[re:] if emitted else None
    if emitted:
        _require(output[:s] == text[:s] and output[s+len(variant):] == text[e:], "Outside-parent NFC text changed")
        _require(raw_output[:rs] == raw[:rs] and raw_output[rs+len(variant):] == raw[re:], "Outside-parent raw text changed")
        _require(output[:s]+parent+output[s+len(variant):] == text, "NFC reverse reconstruction failed")
        _require(raw_output[:rs]+raw[rs:re]+raw_output[rs+len(variant):] == raw, "Raw reverse reconstruction failed")
    pos = policy.physical_position_id(sid, s, e, target["target_id"])
    return dict(record_type=record_type, source_id=sid, label=label, phenomenon="obfuscation",
        target_id=target["target_id"], canonical_target=target["canonical"], matched_surface=parent,
        matched_aliases=hit.get("aliases", []), canonical_text=text,
        original_input_sha256=hashlib.sha256(raw.encode()).hexdigest(),
        parent_start_char=s, parent_end_char=e, start_char=s, end_char=e,
        parent_raw_start_char=rs, parent_raw_end_char=re,
        position_id=pos, physical_position_id=pos, coordinate_domain="NFC_PYTHON_CODEPOINTS_HALF_OPEN",
        raw_coordinate_domain="ORIGINAL_INPUT_PYTHON_CODEPOINTS_HALF_OPEN",
        mapping_id=mapping_id, technical_disposition=status, reasons=list(reasons),
        original_whole_span=parent, new_whole_span=variant, output_sentence=output,
        raw_output_sentence=raw_output, variant=variant, generated_variant_sentence=output,
        validation_status="PENDING_STAGE_J", emitted=emitted,
        candidate_variants=json.dumps([variant] if emitted else [], ensure_ascii=False),
        num_candidate_variants=int(emitted), generation_routes=list(routes),
        subtype="|".join(sorted({r["subtype"] for r in routes})),
        component_start_char=routes[0]["component_start_char"] if len(routes) == 1 else None,
        component_end_char=routes[0]["component_end_char"] if len(routes) == 1 else None,
        component_raw_start_char=routes[0]["component_raw_start_char"] if len(routes) == 1 else None,
        component_raw_end_char=routes[0]["component_raw_end_char"] if len(routes) == 1 else None,
        component_spans=[dict(start_char=r["component_start_char"], end_char=r["component_end_char"],
                              raw_start_char=r["component_raw_start_char"], raw_end_char=r["component_raw_end_char"])
                         for r in routes],
        actual_edit_operations=[r["edit_operations"] for r in routes],
        policy_version=policy.POLICY_VERSION, config_version="v6", whole_span_one_physical_position=True,
        original_class_metadata=policy.class_metadata(target),
        contextual_validation="PENDING_STAGE_J" if emitted else "NOT_QUEUED",
        human_contextual_approved=False, official_benchmark_eligible=False, release_authorized=False)


def _absolute_route(r, parent_start, boundary):
    route = dict(r)
    route["component_start_char"] = parent_start+r["component_start"]
    route["component_end_char"] = parent_start+r["component_end"]
    rs, re = policy.raw_span(boundary, route["component_start_char"], route["component_end_char"])
    route.update(component_raw_start_char=rs, component_raw_end_char=re)
    route["edit_operations"] = [dict(op, start_char=parent_start+op["start_char"], end_char=parent_start+op["end_char"])
                                for op in r["edit_operations"]]
    for op in route["edit_operations"]:
        op["raw_start_char"], op["raw_end_char"] = policy.raw_span(boundary, op["start_char"], op["end_char"])
    return route


def detect_candidates(df, *, enabled=True, config_path=DEFAULT_CONFIG,
                      text_col="canonical_draft", source_id_col="source_id", label_col="label"):
    if not enabled:
        return v5.detect_candidates(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    _, a, base, provenance = load_resource(config_path)
    legacy = v5.detect_candidates(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    legacy_details = _legacy_details(legacy)
    targets = {t["target_id"]: t for t in base["targets"]}
    multi_by_surface = defaultdict(list)
    for m in a["multi_mapping_inventory"]:
        for surface in m["source_surfaces"]:
            multi_by_surface[(m["target_id"], previous.key(surface))].append(m)
    mappings = load_obfuscation_leet_config().symbol_mappings
    negative_targets = [dict(target_id="negative:"+str(i), surface_aliases=[s])
                        for i, s in enumerate(base["negative_component_lexicon"])]
    rows, overlap_audit, match_audit = [], [], []
    for sid, raw, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(raw) or not raw.strip():
            continue
        text, boundary = policy.coordinate_map(raw)
        hits, audit = policy.resolve_overlaps(policy.exact_matches(text, base["targets"]))
        negative_hits = policy.exact_matches(text, negative_targets)
        for hit in hits:
            t = targets[hit["target_id"]]; s, e = hit["start"], hit["end"]
            local_rows = []
            if hit["match_status"] != "SELECTED":
                local_rows.append(_record(sid=sid, raw=raw, text=text, label=label, boundary=boundary,
                    hit=hit, target=t, reasons=[hit["overlap_reason"]], record_type="OVERLAP_HOLD_CONTROL"))
            else:
                wider_negative = [n for n in negative_hits if n["start"] <= s and e <= n["end"] and
                                  (n["start"], n["end"]) != (s, e)]
                # An approved exact parent may supersede its own component-only
                # guard, but not a known larger unapproved lexical unit.
                if wider_negative and t["scope"] != "SINGLE_TOKEN":
                    local_rows.append(_record(sid=sid, raw=raw, text=text, label=label, boundary=boundary,
                        hit=hit, target=t, reasons=["KNOWN_LARGER_LEXICAL_UNIT_BOUNDARY_HOLD"],
                        record_type="BOUNDARY_HOLD_CONTROL"))
                elif t["scope"] == "SINGLE_TOKEN":
                    for subtype in policy.SUBTYPES:
                        for d in legacy_details[(sid, s, e, t["target_id"], subtype)]:
                            form = d.get("generated_surface")
                            status = _status(d)
                            if form is None:
                                continue
                            route = dict(subtype=subtype, component_start=0, component_end=e-s,
                                component=text[s:e], component_variant=form,
                                edit_operations=policy.edit_trace(text[s:e], form, 0),
                                operator_profile=t["operator_profile"], status=status,
                                reasons=_reasons(d), predecessor_payload=d)
                            local_rows.append(_record(sid=sid, raw=raw, text=text, label=label, boundary=boundary,
                                hit=hit, target=t, variant=form, mapping_id=d.get("mapping_id", "V4_RUNTIME:"+policy.digest(d)),
                                status=status, reasons=_reasons(d), routes=[_absolute_route(route, s, boundary)]))
                else:
                    surface = text[s:e]
                    actual = {}
                    for subtype in policy.SUBTYPES:
                        for route in policy.enumerate_routes(surface, subtype, mappings):
                            actual[(subtype, route["component_index"], previous.key(route["variant"]))] = route
                    sealed_rows = multi_by_surface[(t["target_id"], previous.key(surface))]
                    for m in sealed_rows:
                        routes = []
                        for sealed in m["routes"]:
                            if previous.key(sealed["surface"]) != previous.key(surface):
                                continue
                            k = (sealed["subtype"], sealed["component_index"], previous.key(m["variant"]))
                            _require(k in actual, "Actual case/Unicode operator route missing")
                            route = dict(actual[k], status=sealed["status"], reasons=list(sealed["reasons"]),
                                predecessor_control_ids=sealed["predecessor_control_ids"],
                                component_predecessor_mapping_ids=sealed["component_predecessor_mapping_ids"],
                                operator_profile=policy.PROFILE)
                            # Historical source-specific negatives remain HOLD.
                            cs, ce = s+route["component_start"], s+route["component_end"]
                            component_target = next((x for x in base["targets"] if x["scope"] == "SINGLE_TOKEN"
                                and previous.key(route["component"]) in [previous.key(z) for z in x["surface_aliases"]]), None)
                            if component_target:
                                for d in legacy_details[(sid, cs, ce, component_target["target_id"], route["subtype"])]:
                                    if previous.key(d.get("generated_surface") or "") == previous.key(route["component_variant"]):
                                        why = _reasons(d)
                                        if "HISTORICAL_OCCURRENCE_NEGATIVE" in why:
                                            if route["status"] != policy.DISABLED:
                                                route["status"] = policy.HOLD
                                            route["reasons"].append("HISTORICAL_OCCURRENCE_NEGATIVE")
                            routes.append(_absolute_route(route, s, boundary))
                        active = [r for r in routes if r["status"] == policy.ACTIVE]
                        status = policy.ACTIVE if active else policy.DISABLED if all(r["status"] == policy.DISABLED for r in routes) else policy.HOLD
                        form = routes[0]["variant"]
                        _require(all(r["variant"] == form for r in routes), "Equivalent routes disagree under source casing")
                        local_rows.append(_record(sid=sid, raw=raw, text=text, label=label, boundary=boundary,
                            hit=hit, target=t, variant=form, mapping_id=m["mapping_id"], status=status,
                            reasons=sorted({w for r in routes for w in r["reasons"]}), routes=routes))
                    for c in a["multi_no_form_controls"]:
                        if c["target_id"] == t["target_id"] and previous.key(c["surface"]) == previous.key(surface):
                            local_rows.append(_record(sid=sid, raw=raw, text=text, label=label, boundary=boundary,
                                hit=hit, target=t, mapping_id=c["mapping_id"], status=policy.NA,
                                reasons=c["reasons"], record_type="NO_FORM_CONTROL"))
                if not local_rows:
                    local_rows.append(_record(sid=sid, raw=raw, text=text, label=label, boundary=boundary,
                        hit=hit, target=t, reasons=["NO_VALIDATED_SOURCE_CASE_OR_OPERATOR_FORM"], record_type="NO_FORM_HOLD_CONTROL"))
            # A normalized sentence is emitted once per whole physical position.
            groups = {}
            for row in local_rows:
                if row["emitted"]:
                    key = row["output_sentence"]
                    if key in groups:
                        groups[key]["generation_routes"].extend(row["generation_routes"])
                        continue
                    groups[key] = row
                rows.append(row)
            match_audit.append(dict(source_id=sid, **hit, emitted_distinct_variants=len(groups),
                                    candidate_status="HAS_TECHNICAL_VARIANTS" if groups else policy.HOLD))
        for r in audit:
            winner = next((h for h in match_audit if h["source_id"] == sid and
                           h["target_id"] == r.get("winner_id") and h["start"] == r.get("winner_start")), None)
            overlap_audit.append(dict(source_id=sid, **r,
                winner_emitted_variants=winner["emitted_distinct_variants"] if winner else 0,
                longer_hold_no_fallback=bool(winner and not winner["emitted_distinct_variants"])))
    result = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    result.attrs.update(provenance=provenance, overlap_audit=overlap_audit, match_audit=match_audit,
                        inherited_v5_records=len(legacy))
    return result
