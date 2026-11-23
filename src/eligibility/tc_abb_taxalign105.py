"""Sealed TAXALIGN105 R2 review-preview metadata and inherited parent IDs.

No sense inference, inverse expansion, case permission or context allowlist.
The common literal projector performs each edit; Human Stage J remains pending.
"""
from __future__ import annotations

import hashlib
import json


def parent_rule_ids(config, slug, lexical_form):
    """Retain all accepted-v6 IDs, including its punctuation collision suffix.

    Only genuinely new colliding parents receive a v7 exact-parent hash suffix.
    The sealed provenance supplies the inherited IDs; iteration order cannot
    decide which new/new collision receives an unsuffixed ID.
    """
    ph = config["phenomenon"]
    inherited = config["provenance"]["taxalign105_r2"]["inherited_parent_rule_ids"]
    if not set(inherited).issubset(config["mappings"]):
        raise ValueError("Missing inherited v6 parent")
    ids = {p: inherited.get(p, f"{ph.upper()}_{slug(lexical_form(p)).upper()}")
           for p in config["mappings"]}
    buckets = {}
    for parent, rid in ids.items():
        buckets.setdefault(rid, []).append(parent)
    for rid, parents in buckets.items():
        if len(parents) < 2:
            continue
        if sum(p in inherited for p in parents) > 1:
            raise ValueError("Inherited v6 parent rule IDs collide")
        for p in parents:
            if p not in inherited:
                raw = json.dumps(["v7-parent-rule-v1", ph, p],
                                 ensure_ascii=False, separators=(",", ":"))
                ids[p] = rid + "__V7_PARENT_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()
    if len(set(ids.values())) != len(ids):
        raise ValueError("V7 parent rule-ID collision")
    return ids


def identity_metadata(pair, config, value, *, held):
    integration = config["provenance"].get("taxalign105_r2")
    if not integration or pair["mapping_id"] not in integration["new_mapping_ids"]:
        return {}
    return {
        "case_policy": "EXACT_REVIEWED_BASE_ONLY",
        "technical_guard": "EXISTING_LITERAL_SPAN_GUARDS",
        "technical_guard_status": "HOLD_CASE_ONLY" if held else "ADMITTED" if value is not None else "CASE_PENDING",
        "preview_scope": "CANDIDATE_PREVIEW_ONLY",
        "context_restriction_status": "CONTEXT_RESTRICTION_UNVERIFIED",
        "review_status": "STAGE_J_PENDING",
        "contextual_eligibility": False,
        "human_contextual_eligible": False,
        "official_release": False,
        "C5_train_only_eligible": False,
        "handling_profile": pair["handling_profile"],
        "approved_parent_scope": pair["approved_parent_scope"],
        "global_component_authorized": False,
        "Joint_final_reason_exact": pair["Joint_final_reason_exact"],
        "Joint_final_restrictions_exact": pair["contextual_restriction_exact"],
        "Joint_authority_ref": pair["Joint_authority_ref"],
        "Joint_authority_row_exact": pair["Joint_authority_row_exact"],
        "evidence_provenance": pair["evidence_provenance"],
    }
