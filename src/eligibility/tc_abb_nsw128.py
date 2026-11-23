"""Metadata for the sealed NSW128 whole-parent candidate identities.

No new surface transformation, case adaptation or semantic predicate is applied.
The common projector admits only the exact reviewed NFC parent and spacing.
Inherited Consolidated147 policies are dispatched separately for v5 and v6.
"""
from __future__ import annotations


def identity_metadata(pair, config, value, *, held):
    integration = config["provenance"].get("nsw128_integration")
    if not integration or pair["mapping_id"] not in integration["new_mapping_ids"]:
        return {}
    return {
        "case_policy": "EXACT_REVIEWED_BASE_ONLY",
        "case_authority": pair["Joint_authority_ref"],
        "technical_guard": "EXISTING_LITERAL_SPAN_GUARDS",
        "technical_guard_status": "HOLD_CASE_ONLY" if held else "ADMITTED" if value is not None else "CASE_PENDING",
        "approved_parent_scope": pair["approved_parent_scope"],
        "component_bearing_phrase": pair["component_bearing_phrase"],
        "global_component_authorized": False,
        "human_review_status": "NOT_YET_CONTEXTUALLY_VALIDATED",
        "Joint_confirmed_phenomenon_exact": pair["Joint_confirmed_phenomenon_exact"],
        "Joint_authority_ref": pair["Joint_authority_ref"],
        "contextual_risk_flags": pair["contextual_risk_flags"],
        "evidence_provenance": pair["evidence_provenance"],
    }
