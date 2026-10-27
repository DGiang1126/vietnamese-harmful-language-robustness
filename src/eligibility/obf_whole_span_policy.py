"""PM001 bounded mechanics, v6 only. No lexical/contextual human decisions."""
from __future__ import annotations

from collections import defaultdict
import difflib
import hashlib
import json
import re
import unicodedata

import regex

from . import obf_post_lexical_policy as previous
from .candidate_utils import excluded_special_token_spans, overlaps_excluded_span

ACTIVE, HOLD, DISABLED, NA = previous.ACTIVE, previous.HOLD, previous.DISABLED, previous.NA
SUBTYPES = previous.SUBTYPES
POLICY_VERSION = "PM001_20261025_V6"
PROFILE = "PM001_COMPONENT_FULL_SEP_FROZEN_LEET_M9E_REFINED_MASK"


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()


def coordinate_map(raw):
    """Map exact extended-grapheme boundaries; never round an ambiguous offset."""
    chunks, boundary, n = [], {0: 0}, 0
    for m in regex.finditer(r"\X", raw):
        piece = unicodedata.normalize("NFC", m.group())
        chunks.append(piece)
        n += len(piece)
        boundary[n] = m.end()
    text = "".join(chunks)
    if text != unicodedata.normalize("NFC", raw):
        raise ValueError("NFC normalization crosses mapped grapheme boundaries")
    return text, boundary


def raw_span(boundary, start, end):
    if start not in boundary or end not in boundary:
        raise ValueError("Unmappable/split-grapheme NFC span")
    return boundary[start], boundary[end]


def physical_position_id(source_id, start, end, identity):
    # Includes canonical identity, never operator, component or spelling alias.
    return "pm001_pos_" + digest([source_id, "obfuscation", start, end, identity])


def _word(c):
    return bool(c) and (c.isalnum() or c == "_" or unicodedata.category(c).startswith("M"))


def exact_matches(text, targets):
    """Literal reviewed whitespace/punctuation only; NFC, casefold-equivalent case.

    A word/digit/underscore/mark cannot touch either outer boundary. URL/user/
    hashtag spans are excluded by the existing special-token policy. Internal
    ASCII spaces are literal; tabs/newlines/NBSP/double spaces never bridge.
    """
    exclusions = excluded_special_token_spans(text)
    hits = {}
    for t in targets:
        for surface in t["surface_aliases"]:
            for m in re.finditer(re.escape(surface), text, flags=re.IGNORECASE):
                s, e = m.span()
                if (previous.key(m.group()) != previous.key(surface)
                        or (s and _word(text[s-1])) or (e < len(text) and _word(text[e]))
                        or overlaps_excluded_span(s, e, exclusions)):
                    continue
                k = (s, e, t["target_id"])
                hit = hits.setdefault(k, dict(start=s, end=e, target_id=t["target_id"],
                                              matched_surface=text[s:e], aliases=[]))
                if surface not in hit["aliases"]:
                    hit["aliases"].append(surface)
    return sorted(hits.values(), key=lambda h: (h["start"], h["end"], h["target_id"]))


def resolve_overlaps(hits):
    """Longest first, then start/end/identity; no fallback even for HOLD winners."""
    merged = {}
    for h in hits:
        k = (h["start"], h["end"], h["target_id"])
        merged.setdefault(k, dict(h, aliases=[]))["aliases"].extend(h.get("aliases", []))
    ordered = sorted(merged.values(), key=lambda h: (-(h["end"]-h["start"]),
                       h["start"], h["end"], h["target_id"]))
    conflicts = defaultdict(list)
    for i, a in enumerate(ordered):
        for b in ordered[i+1:]:
            sa, ea, sb, eb = a["start"], a["end"], b["start"], b["end"]
            reason = ("SAME_SPAN_NON_ALIAS_IDENTITY_CONFLICT" if (sa, ea) == (sb, eb)
                      else "NON_NESTED_PARTIAL_OVERLAP" if sa < sb < ea < eb or sb < sa < eb < ea
                      else None)
            if reason:
                for x, y in ((a, b), (b, a)):
                    conflicts[(x["start"], x["end"], x["target_id"])].append(dict(
                        reason=reason, other_id=y["target_id"], other_start=y["start"], other_end=y["end"]))
    resolved, parents, audit = [], [], []
    for h in ordered:
        k = (h["start"], h["end"], h["target_id"])
        parent = next((p for p in parents if p["start"] <= h["start"] and h["end"] <= p["end"]
                       and (p["start"], p["end"]) != (h["start"], h["end"])), None)
        out = dict(h, aliases=sorted(set(h["aliases"])))
        if parent:
            out.update(match_status="SUPPRESSED_NESTED", winner_id=parent["target_id"],
                       winner_start=parent["start"], winner_end=parent["end"],
                       overlap_reason="LONGEST_APPROVED_WHOLE_SPAN_FIRST_NO_FALLBACK")
        elif conflicts[k]:
            out.update(match_status=HOLD, winner_id=None, overlap_reason=conflicts[k][0]["reason"],
                       overlap_conflicts=conflicts[k])
            parents.append(out)
        else:
            out.update(match_status="SELECTED", winner_id=h["target_id"], overlap_reason="DISJOINT_OR_LONGEST")
            parents.append(out)
        resolved.append(out)
        if out["match_status"] != "SELECTED":
            audit.append(out.copy())
    return sorted(resolved, key=lambda h: (h["start"], h["end"], h["target_id"])), audit


def component_spans(surface):
    """Whitespace syllables are edit units, not linguistic-word classifications."""
    return [(m.start(), m.end(), m.group()) for m in re.finditer(r"[^ ]+", surface)]


def edit_trace(old, new, start):
    return [dict(operation=tag, start_char=start+i, end_char=start+j,
                 old=old[i:j], new=new[x:y])
            for tag, i, j, x, y in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
            if tag != "equal"]


def enumerate_routes(surface, subtype, mappings):
    routes = []
    for i, (s, e, component) in enumerate(component_spans(surface)):
        for variant in previous.forms(component, subtype, mappings):
            valid = previous.valid_shape(component, subtype, variant, mappings)
            routes.append(dict(component_index=i, component_start=s, component_end=e,
                component=component, component_variant=variant, subtype=subtype,
                variant=surface[:s]+variant+surface[e:],
                shape_status="STRUCTURAL_PASS" if valid else "STRUCTURAL_FAIL",
                status=ACTIVE if valid else DISABLED,
                reasons=[] if valid else ["COMPONENT_OPERATOR_SHAPE_VIOLATION"],
                edit_operations=edit_trace(component, variant, s)))
    return routes


def _component_guards(route, base, single_by_key, inventory):
    """Never use a new parent to launder a held/disabled component mapping."""
    component, subtype, form = route["component"], route["subtype"], route["component_variant"]
    t = single_by_key.get(previous.key(component))
    refs = []
    if t:
        all_rows = inventory[(t["target_id"], subtype)]
        refs = [r for r in all_rows if r["variant"] is not None
                and previous.key(r["variant"]) == previous.key(form)]
        blockers = [r for r in refs if r["status"] != ACTIVE]
        if blockers or (not refs and all_rows and not any(r["status"] == ACTIVE for r in all_rows)):
            route["status"] = DISABLED if blockers and all(r["status"] == DISABLED for r in blockers) else HOLD
            route["reasons"].append("INHERITED_COMPONENT_MAPPING_RESTRICTION")
            refs = blockers or all_rows
    route["component_predecessor_mapping_ids"] = [r["mapping_id"] for r in refs]
    known = set(base["baseline_known_collision_surfaces"]) | {c["surface"] for c in base["new_collision_audit"]}
    if previous.key(form) in known:
        if route["status"] != DISABLED:
            route["status"] = HOLD
        route["reasons"].append("KNOWN_COMPONENT_COLLISION_SURFACE")
    cross = [r for r in base["cross_phenomenon_variant_index"].get(previous.key(form), [])
             if previous.key(r["canonical"]) != previous.key(component)]
    if cross:
        if route["status"] != DISABLED:
            route["status"] = HOLD
        route["reasons"].append("COMPONENT_CROSS_PHENOMENON_COLLISION")
        route["cross_phenomenon_trace"] = cross


def screen_multi(base, mappings):
    """Actual full-parent mappings, separate from 477 predecessor controls."""
    inventory = defaultdict(list)
    for r in base["technical_inventory"]:
        inventory[(r["target_id"], r["subtype"])].append(r)
    singles = {previous.key(s): t for t in base["targets"] if t["scope"] == "SINGLE_TOKEN"
               for s in t["surface_aliases"]}
    canonical = {previous.key(s): t["target_id"] for t in base["targets"] for s in t["surface_aliases"]}
    rows, controls = [], []
    for t in base["targets"]:
        if t["scope"] == "SINGLE_TOKEN":
            continue
        for surface in t["surface_aliases"]:
            for subtype in SUBTYPES:
                generated = enumerate_routes(surface, subtype, mappings)
                predecessor = inventory[(t["target_id"], subtype)]
                for route in generated:
                    _component_guards(route, base, singles, inventory)
                    hit = canonical.get(previous.key(route["variant"]))
                    cross = base["cross_phenomenon_variant_index"].get(previous.key(route["variant"]), [])
                    if (hit and hit != t["target_id"]) or any(previous.key(x["canonical"]) != previous.key(surface) for x in cross):
                        if route["status"] != DISABLED:
                            route["status"] = HOLD
                        route["reasons"].append("WHOLE_SURFACE_CANONICAL_OR_CROSS_COLLISION")
                    route.update(target_id=t["target_id"], canonical=t["canonical"], surface=surface,
                        operator_profile=PROFILE, predecessor_control_ids=[r["mapping_id"] for r in predecessor],
                        policy_version=POLICY_VERSION, record_type="MULTI_MAPPING_ROUTE",
                        human_contextual_approved=False, official_benchmark_eligible=False)
                    rows.append(route)
                if not generated:
                    controls.append(dict(target_id=t["target_id"], canonical=t["canonical"], surface=surface,
                        subtype=subtype, variant=None, status=NA, reasons=["NO_TECHNICALLY_APPLICABLE_COMPONENT_FORM"],
                        record_type="NO_FORM_CONTROL", predecessor_control_ids=[r["mapping_id"] for r in predecessor],
                        policy_version=POLICY_VERSION, operator_profile=PROFILE))
    by_form = defaultdict(set)
    for r in base["technical_inventory"] + rows:
        if r.get("variant"):
            by_form[previous.key(r["variant"])].add(r["target_id"])
    for r in rows:
        others = sorted(by_form[previous.key(r["variant"])] - {r["target_id"]})
        if others:
            if r["status"] != DISABLED:
                r["status"] = HOLD
            r["reasons"].append("BOUNDED_WHOLE_TARGET_TO_FORM_COLLISION")
        r["competing_target_ids"] = others
    # Merge equivalent routes without losing operator/control provenance.
    grouped = {}
    for r in rows:
        k = (r["target_id"], r["variant"])
        g = grouped.setdefault(k, dict(mapping_id="V6:"+digest(k), target_id=r["target_id"],
            canonical=r["canonical"], source_surfaces=[], variant=r["variant"],
            record_type="MULTI_MAPPING", policy_version=POLICY_VERSION, operator_profile=PROFILE, routes=[]))
        if r["surface"] not in g["source_surfaces"]:
            g["source_surfaces"].append(r["surface"])
        g["routes"].append(r)
    result = list(grouped.values())
    for g in result:
        g["status"] = (ACTIVE if any(r["status"] == ACTIVE for r in g["routes"])
                       else DISABLED if all(r["status"] == DISABLED for r in g["routes"]) else HOLD)
        g["reasons"] = sorted({s for r in g["routes"] for s in r["reasons"]})
        g["predecessor_control_ids"] = sorted({s for r in g["routes"] for s in r["predecessor_control_ids"]})
    for g in controls:
        g["mapping_id"] = "V6:NA:"+digest([g["target_id"], g["surface"], g["subtype"]])
    return result, controls


def class_metadata(t):
    """Report original hypotheses, not a new automated linguistic verdict."""
    values = [dict(sheet=r["sheet"], target_id=r["target_id"],
                   original_phrase_tokenization=r["original_record"].get("Phrase_Tokenization"),
                   original_linguistic_justification=r["original_record"].get("Linguistic_Justification"),
                   original_atomic_justification=r["original_record"].get("Atomic_Phrase_Justification"),
                   final_reason=r["final_reason"]) for r in t.get("review_records", [])]
    categories = []
    for v in values:
        label = v["original_phrase_tokenization"] or ""
        category = ("MULTISYLLABIC_LEXICAL_WORD_HYPOTHESIS" if label.startswith("A_") else
                    "ATOMIC_EXPRESSION_HYPOTHESIS" if label.startswith("B_") else
                    "AMBIGUOUS_COMPOSITIONAL_OR_SPELLING_HYPOTHESIS")
        if category not in categories:
            categories.append(category)
    return dict(class_hypotheses=categories, original_records=values,
                classification_status="HISTORICAL_HYPOTHESES_PRESERVED_NOT_REVIEWED_BY_CODE")
