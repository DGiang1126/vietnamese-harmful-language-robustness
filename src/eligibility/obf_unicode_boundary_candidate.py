"""V7 opt-in: locally guard Unicode faults; sealed v6 stays unchanged."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path

import pandas as pd
import yaml

from . import obf_whole_span_candidate as v6
from . import obf_whole_span_policy as policy
from . import obf_post_lexical_policy as previous
from . import obf_unicode_boundary_policy as safety
from .obf35_candidate import _Yaml, _unique, _bad_constant
from .obfuscation_detector import load_obfuscation_leet_config
from .obf53_prerelease import load_obf53_resource, _forms, _context_negative
from .candidate_utils import validate_sources

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/perturbations/obfuscation_targets_v7_candidate.yaml"
AUTHORITY_PATH = "data/manifests/g2/obf_pm004_unicode_boundary_authority_v7.json"
AUTHORITY_SHA256 = "ac1c4e195cc4dcce13e96a47b8833e4e5f699d8679e682efbee878309770ddea"
AUTHORITY_SEAL = "71a4e35f0218a00e2819d7e72aeed9320a5a697380c6339efc38dd8bd2dd5455"
_require, _record = v6._require, v6._record
_absolute_route, _status, _reasons = v6._absolute_route, v6._status, v6._reasons


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def payload(a):
    return {k:a[k] for k in ("targets", "preserved_single_inventory", "predecessor_multi_controls",
                             "multi_mapping_inventory", "multi_no_form_controls")}


def load_resource(config_path=DEFAULT_CONFIG):
    _, a, base, old_provenance = v6.load_resource()
    raw = Path(config_path).read_bytes()
    cfg = yaml.load(raw.decode("utf8"), Loader=_Yaml)
    _require(isinstance(cfg, dict) and set(cfg) == {"version", "status", "phenomenon", "target_matching", "approved_targets"}, "v7 compact schema")
    _require((cfg["version"], cfg["status"], cfg["phenomenon"]) == ("v7", "candidate", "Obfuscation"), "v7 candidate only")
    _require(cfg["target_matching"] == dict(unicode_normalization="NFC", case_sensitive=False, match_type="exact_whole_span"), "v7 matching policy changed")
    body = (ROOT/AUTHORITY_PATH).read_bytes()
    _require(hashlib.sha256(body).hexdigest() == AUTHORITY_SHA256, "v7 authority SHA mismatch")
    own = json.loads(body, object_pairs_hook=_unique, parse_constant=_bad_constant)
    _require(policy.digest(own) == AUTHORITY_SEAL, "v7 authority semantic seal mismatch")
    _require(own["schema"] == "g2-obf-pm004-unicode-boundary-authority-v7" and own["status"] == "candidate", "v7 authority lifecycle")
    _require(all(own[k] is False for k in ("default_runtime_authorized", "release_authorized", "human_contextual_approved", "official_benchmark_eligible", "Stage_C_bound")), "v7 forbidden scope promotion")
    _require(own["predecessor"] == dict(resource_sha256=old_provenance["resource_sha256"], authority_path=v6.AUTHORITY_PATH,
        authority_sha256=v6.AUTHORITY_SHA256, authority_seal=v6.AUTHORITY_SEAL), "v7 predecessor drift")
    _require(own["representation"]["yaml_sha256"] == hashlib.sha256(raw).hexdigest(), "v7 YAML SHA mismatch")
    _require(cfg["approved_targets"] == [t["canonical"] for t in a["targets"]], "v7 target order/inventory drift")
    _require(own["inherited_payload_sha256"] == policy.digest(payload(a)), "v7 inherited payload drift")
    for relative, expected in own["dependencies_sha256"].items():
        path = (ROOT/relative).resolve()
        _require(path.is_relative_to(ROOT.resolve()) and path.is_file() and sha(path) == expected, "v7 dependency mismatch: "+relative)
    provenance = dict(old_provenance, version="v7", resource_id=own["resource_id"],
        resource_path=str(Path(config_path).resolve()), resource_sha256=sha(config_path),
        authority_path=AUTHORITY_PATH, authority_sha256=AUTHORITY_SHA256, authority_seal=AUTHORITY_SEAL,
        inherited_inventory_version="v6", boundary_policy=safety.POLICY_VERSION,
        Stage_C_input_contract="PENDING_NOT_IMPLEMENTED_OR_BOUND", Unicode_codepoint_cleanup=False)
    return cfg, a, base, provenance


class _LegacyDetails:
    """Safe-position adapter; never invokes v5's full diagnostic detector.

    Reuses the exact frozen per-origin operators and historical negative gate.
    The source string and coordinates stay intact; no chopped/sanitized input.
    """
    def __init__(self, sid, text, bounds, base, v4, mappings):
        self.sid, self.text, self.bounds = sid, text, bounds
        self.base, self.v4, self.mappings = base, v4, mappings
        self.targets = {t["target_id"]:t for t in base["targets"]}
        self.rows = defaultdict(list)
        for r in base["technical_inventory"]:
            self.rows[(r["target_id"], r["subtype"])].append(r)
        self.negative = previous.phrase_spans(text, base["negative_component_lexicon"])
        self.cache = {}

    def __getitem__(self, key):
        if key in self.cache:
            return self.cache[key]
        sid, start, end, target_id, subtype = key
        _require(sid == self.sid and safety.span_safe(start, end, self.bounds), "Unproved legacy adapter span")
        t = self.targets[target_id]
        token = self.text[start:end]
        sealed = self.rows[(target_id, subtype)]
        if not sealed or sealed[0]["status"] == policy.NA:
            return []
        inherited = t["origin"] in {"OBF18", "OBF35"}
        disabled = inherited and t["origin"] == "OBF35" and sealed[0]["baseline_payload"]["original_decision"] == "NOT_SUITABLE"
        forms = [] if disabled else _forms(token, subtype, t["operator_profile"], self.mappings) if inherited else previous.forms(token, subtype, self.mappings)
        if not disabled:
            _require([previous.key(f) for f in forms] == [previous.key(r["variant"]) for r in sealed], "v7 adapter surface/oracle drift")
        details = []
        overlaps = previous.component_overlaps(start, end, self.negative)
        for i, r in enumerate(sealed):
            if inherited:
                d = dict(r["baseline_payload"], disposition_reasons=list(r["baseline_payload"]["disposition_reasons"]))
                d["generated_surface"] = None if disabled else forms[i]
                if t["origin"] == "OBF18" and r["status"] == policy.ACTIVE:
                    negatives = _context_negative(self.v4, sid, self.text, start, end, t["canonical"], subtype, forms[i])
                    if negatives:
                        d.update(technical_status="HOLD", pending_contextual_validation="NOT_QUEUED", historical_negative_occurrence_ids=negatives)
                        d["disposition_reasons"].append("HISTORICAL_OCCURRENCE_NEGATIVE")
            else:
                d = dict(r, reasons=list(r["reasons"]), generated_surface=forms[i])
                if overlaps:
                    d["status"] = policy.HOLD
                    d["reasons"].append("KNOWN_MULTISYLLABLE_COMPONENT_OVERLAP")
                    d["component_overlap_trace"] = overlaps
            details.append(d)
        self.cache[key] = details
        return details


def detect_candidates(df, *, enabled=True, config_path=DEFAULT_CONFIG,
                      text_col="canonical_draft", source_id_col="source_id", label_col="label"):
    if not enabled:
        return v6.detect_candidates(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    _, a, base, provenance = load_resource(config_path)
    plans, clean_ids, holds, blocked = {}, [], [], []
    for sid, raw, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(raw) or not raw.strip():
            clean_ids.append(sid)
            continue
        plan = safety.source_plan(raw, base["targets"])
        if plan["blocked_reason"]:
            blocked.append(dict(source_id=sid, status="BLOCKED_UNSAFE_COORDINATES", reason=plan["blocked_reason"],
                                input_unicode_escape=plan["input_unicode_escape"], emitted=False))
        elif plan["unsafe"]:
            plans[sid] = plan
        else:
            clean_ids.append(sid)
    frames, match_audit, overlap_audit = [], [], []
    if clean_ids:
        clean = v6.detect_candidates(df.loc[df[source_id_col].isin(clean_ids)], text_col=text_col,
                                    source_id_col=source_id_col, label_col=label_col)
        frames.append(clean)
        match_audit.extend(clean.attrs["match_audit"])
        overlap_audit.extend(clean.attrs["overlap_audit"])
    if plans:
        _, v4, _, _ = load_obf53_resource()
        mappings = load_obfuscation_leet_config().symbol_mappings
        targets = {t["target_id"]:t for t in base["targets"]}
        multi_by_surface = defaultdict(list)
        for m in a["multi_mapping_inventory"]:
            for surface in m["source_surfaces"]:
                multi_by_surface[(m["target_id"], previous.key(surface))].append(m)
        negative_targets = [dict(target_id="negative:"+str(i), surface_aliases=[s]) for i,s in enumerate(base["negative_component_lexicon"])]
        for sid, raw, label in df.loc[df[source_id_col].isin(plans)][[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
            plan = plans[sid]
            legacy_details = _LegacyDetails(sid, plan["text"], plan["bounds"], base, v4, mappings)
            local, matches, overlaps, diagnostics = _guarded_source(sid, raw, label, plan, targets, a, base,
                mappings, multi_by_surface, negative_targets, legacy_details)
            frames.append(local); match_audit.extend(matches); overlap_audit.extend(overlaps); holds.extend(diagnostics)
    result = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=v6.RESULT_COLUMNS)
    # Intentional version metadata change only; inherited mapping/policy IDs stay.
    result["config_version"] = "v7"
    result.attrs = dict(provenance=provenance, match_audit=match_audit, overlap_audit=overlap_audit,
        local_hold_audit=holds, blocked_sources=blocked, clean_v6_delegated_sources=len(clean_ids),
        guarded_source_count=len(plans), Stage_C_applied=False)
    return result


def _guarded_source(sid, raw, label, plan, targets, a, base, mappings, multi_by_surface, negative_targets, legacy_details):
    # V6 rendering control flow retained below, with only the early unsafe-span
    # branch and safe-position legacy adapter. Frozen helpers are reused intact.
    text, boundary = plan["text"], plan["bounds"]
    hits, audit = plan["hits"], plan["overlaps"]
    negative_hits = policy.exact_matches(text, negative_targets)
    rows, match_audit, overlap_audit, diagnostics = [], [], [], []
    for hit in hits:
        if hit["boundary_unsafe"]:
            diagnostics.append(safety.local_hold(sid, raw, plan, hit, hit.get("overlap_reason")))
            continue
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
            longer_hold_no_fallback=bool(winner and not winner["emitted_distinct_variants"]) or any(d["target_id"] == r.get("winner_id") and d["proposed_parent_start_char"] == r.get("winner_start") for d in diagnostics)))
    return pd.DataFrame(rows, columns=v6.RESULT_COLUMNS), match_audit, overlap_audit, diagnostics
