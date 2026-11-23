"""Bounded v5 technical mechanics. No Human, semantic or label decisions.

Multi-token matching below is diagnostic/negative-only. It never supplies a
whole-span operator or a positive phrase eligibility/Part1 position policy.
"""
from __future__ import annotations

from collections import defaultdict
import re
import unicodedata

from .candidate_utils import normalize_nfc
from src.perturbations.keyboard import alphabetic_graphemes
from src.perturbations.obfuscation import (
    separator_variants, leet_variants, mask_variants_refined,
)

ACTIVE = "ACTIVE_TECHNICAL_CANDIDATE"
HOLD = "HOLD_TECHNICAL"
DISABLED = "DISABLED"
NA = "NOT_APPLICABLE"
SUBTYPES = ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK")
BASE_STATUS = {"PRE_STAGE_H_TECHNICAL_CANDIDATE": ACTIVE,
               "HOLD": HOLD, "DISABLED": DISABLED, "NOT_APPLICABLE": NA}


def key(s):
    return normalize_nfc(normalize_nfc(s).casefold())


def forms(token, subtype, mappings):
    if subtype == "OBF_SEP":
        return separator_variants(token)
    if subtype == "OBF_SUB_LEET":
        return leet_variants(token, mappings)
    if subtype == "OBF_MASK":
        return mask_variants_refined(token)
    raise ValueError("Unknown OBF subtype")


def valid_shape(token, subtype, form, mappings):
    """Independent shape checks, beyond equality to an operator's own output."""
    gs = alphabetic_graphemes(token)
    if not gs or token != normalize_nfc(token) or form != normalize_nfc(form):
        return False
    if subtype == "OBF_SEP":
        return len(gs) >= 2 and any(form == s.join(gs) for s in (".", "-", "_"))
    chars = list(form)  # all Vietnamese canonical inputs are NFC graphemes
    if len(chars) != len(gs):
        return False
    different = [i for i, (a, b) in enumerate(zip(gs, chars)) if a != b]
    if len(different) != 1:
        return False
    i = different[0]
    if subtype == "OBF_MASK":
        return len(gs) >= 3 and i > 0 and chars[i] == "*" and form.count("*") == 1
    if subtype == "OBF_SUB_LEET":
        base = unicodedata.normalize("NFD", gs[i])[0].casefold()
        return chars[i] in mappings.get(base, ()) and not chars[i].isalpha()
    return False


def phrase_spans(text, surfaces):
    """Whole-boundary diagnostic spans; whitespace is retained, never rewritten."""
    result = []
    for surface in surfaces:
        pattern = (r"(?<![\w\u0300-\u036f])" +
                   r"\s+".join(re.escape(s) for s in surface.split(" ")) +
                   r"(?![\w\u0300-\u036f])")
        for m in re.finditer(pattern, text, flags=re.IGNORECASE):
            result.append((m.start(), m.end(), surface))
    return sorted(set(result))


def component_overlaps(start, end, negative_spans):
    return [(a, b, s) for a, b, s in negative_spans
            if a <= start and end <= b and (a, b) != (start, end)]


def screen(authority, mappings):
    """Carry v4 byte-equivalent payloads; screen only new variants.

    Newly colliding forms HOLD. Protected v4 dispositions never change: the
    inherited pool retains priority, without promoting any new competitor.
    """
    rows = []
    for i, old in enumerate(authority["baseline_inventory"]):
        rows.append(dict(mapping_id=f"V4:{i:04d}", target_id=old["target_id"],
            canonical=old["canonical"], origin=old["origin"], subtype=old["subtype"],
            variant=old["variant"], operator_profile=old["operator_profile"],
            status=BASE_STATUS[old["technical_status"]],
            record_type="MAPPING" if old["variant"] is not None else "NO_FORM_CONTROL",
            shape_status=old["structural_status"], reasons=list(old["disposition_reasons"]),
            original_status=old["technical_status"], baseline_payload=old,
            original_restriction=old["restriction_verbatim"], competing_targets=[],
            source_review_keys=[], contextual_validation=old["pending_contextual_validation"],
            human_contextual_approved=False, official_benchmark_eligible=False))
    new_rows = []
    for t in authority["targets"]:
        if t["origin"] in {"OBF18", "OBF35"}:
            continue
        for subtype in SUBTYPES:
            if t["scope"] != "SINGLE_TOKEN":
                generated = []
                status = HOLD
                reasons = ["MULTITOKEN_METHOD_PENDING", "WHOLE_SPAN_OPERATOR_NOT_VALIDATED"]
                kind = "OPERATOR_POLICY_HOLD_NO_GENERATION"
            else:
                generated = forms(t["canonical"], subtype, mappings)
                status = ACTIVE if generated else NA
                reasons = [] if generated else ["OPERATOR_HAS_NO_FORMS"]
                kind = "MAPPING" if generated else "NO_FORM_CONTROL"
            for i, form in enumerate(generated or [None]):
                why = list(reasons)
                actual_status = status
                shape = "NOT_GENERATED" if form is None else "STRUCTURAL_PASS"
                if form is not None:
                    if not valid_shape(t["canonical"], subtype, form, mappings):
                        actual_status = DISABLED; shape = "STRUCTURAL_FAIL"
                        why.append("OPERATOR_SHAPE_VIOLATION")
                    if t.get("historical_technical_hold") and actual_status != DISABLED:
                        actual_status = HOLD; why.append("HISTORICAL_BUOI_TECHNICAL_HOLD_UNRESOLVED")
                    if not t.get("standalone_source_evidence") and actual_status != DISABLED:
                        actual_status = HOLD; why.append("NO_VERIFIED_NON_COMPONENT_SOURCE_SPAN")
                restrictions = [r["final_reason"] for r in t.get("review_records", [])]
                new_rows.append(dict(mapping_id=f'V5:{t["target_id"]}:{subtype}:{i}',
                    target_id=t["target_id"], canonical=t["canonical"], origin=t["origin"],
                    subtype=subtype, variant=form, operator_profile=t["operator_profile"],
                    status=actual_status, record_type=kind, shape_status=shape, reasons=why,
                    original_status="NO_PRIOR_VARIANT_APPROVAL", baseline_payload=None,
                    original_restriction=restrictions, competing_targets=[],
                    source_review_keys=[[r["sheet"], r["target_id"]] for r in t.get("review_records", [])],
                    contextual_validation="PENDING_STAGE_J" if actual_status == ACTIVE else "NOT_QUEUED",
                    human_contextual_approved=False, official_benchmark_eligible=False))
    # Do not silently deduplicate target-to-form traces or legacy records.
    seen = set()
    for row in new_rows:
        identity = (row["target_id"], row["subtype"], row["variant"])
        if identity in seen:
            raise ValueError("Duplicate new target/subtype/form")
        seen.add(identity)
    by_form = defaultdict(list)
    for r in rows + new_rows:
        if r["variant"] is not None:
            by_form[key(r["variant"])].append(r)
    canonical_surfaces = {key(s): t["canonical"] for t in authority["targets"] for s in t["surface_aliases"]}
    collisions = []
    cross = authority["cross_phenomenon_variant_index"]
    known = set(authority["baseline_known_collision_surfaces"])
    for r in new_rows:
        if r["variant"] is None:
            continue
        surface = key(r["variant"])
        competitors = sorted({q["canonical"] for q in by_form[surface]
                              if q["target_id"] != r["target_id"]})
        canonical_hit = canonical_surfaces.get(surface)
        cross_hits = [c for c in cross.get(surface, []) if key(c["canonical"]) != key(r["canonical"])]
        why = []
        if competitors or surface in known:why.append("BOUNDED_TARGET_TO_FORM_COLLISION")
        if canonical_hit and canonical_hit != r["canonical"]:why.append("COLLISION_WITH_CANONICAL_SURFACE")
        if cross_hits:why.append("CROSS_PHENOMENON_DIFFERENT_CANONICAL_COLLISION")
        if why:
            r["competing_targets"] = competitors
            r["reasons"].extend(why)
            if r["status"] != DISABLED:r["status"] = HOLD
            r["contextual_validation"] = "NOT_QUEUED"
            collisions.append(dict(mapping_id=r["mapping_id"], surface=surface,
                canonical=r["canonical"], competing_targets=competitors,
                canonical_hit=canonical_hit, cross_phenomenon=cross_hits,
                action="HOLD_NEW_MAPPING_ONLY; V4_DISPOSITION_UNCHANGED"))
    return rows + new_rows, collisions
