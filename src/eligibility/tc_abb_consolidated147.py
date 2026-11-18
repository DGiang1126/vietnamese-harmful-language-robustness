"""Only the sealed Consolidated147 case/prefix policies; no sense inference.

V3/v4 never dispatch here. Original 21 case decisions remain in their original
authority array. Giang's one new water policy lives separately in v5 provenance.
"""
from __future__ import annotations

import re

from .candidate_utils import normalize_nfc
from .tc_abb_release import adapt_reviewed_case


_PREFIX_GRAMMARS = {
    "P_METRE_INTEGER_PREFIX_V1": re.compile(r"(?<!\S)[0-9]+ \Z"),
    "P_VND_INTEGER_PREFIX_V1": re.compile(r"(?<!\S)[0-9]+(?: tỷ)? \Z"),
}


def project_identity(pair, record, config, input_text, value, *, held):
    """Project a new identity using its sealed policy and original raw span.

    A prefix token starts at source start or after whitespace. Separators within
    the grammar are exactly ASCII space; only ASCII digits are consumed. This
    checks literal grammar, never quantity truth, conversion or number repair.
    Exact historical canonical/surface pairs are excluded without casefolding.
    """
    policy = config["provenance"].get("consolidated147", {}).get("technical_policies")
    if not policy or pair["mapping_id"] not in policy["new_mapping_ids"]:
        return value, {}
    mid = pair["mapping_id"]
    case = next((p for p in policy["scoped_case_decisions"] if p["mapping_id"] == mid), None)
    guard = next((p for p in policy["numeric_guards"] if p["mapping_id"] == mid), None)
    detail = {
        "case_policy": case["policy_id"] if case else "EXACT_REVIEWED_BASE_ONLY",
        "case_authority": case["authority"] if case else pair["Final_authority_row_exact"]["final_authority_cell"],
        "technical_guard": guard["policy_id"] if guard else "EXISTING_LITERAL_SPAN_GUARDS",
        "technical_guard_status": "HOLD_CASE_ONLY" if held else "ADMITTED" if value is not None else "CASE_PENDING",
        "contextual_risk_flags": pair["contextual_risk_flags"],
        "evidence_provenance": pair["evidence_provenance"],
        "human_review_status": "NOT_YET_CONTEXTUALLY_VALIDATED",
    }
    if held:
        return None, detail
    occurrence = record["canonical_unit"]
    if case:
        if (case["policy_id"] != "GIANG_C147_WATER_DEFAULT_ADAPT_V1"
                or (mid, pair["canonical"], pair["variant"]) != ("BL355_fb2b7d334095", "nước", "nc")):
            raise ValueError("Unsupported scoped Consolidated147 case policy")
        if occurrence.casefold() == pair["canonical"].casefold():
            value = adapt_reviewed_case(occurrence, pair["variant"])
    if guard:
        grammar = _PREFIX_GRAMMARS.get(guard["policy_id"])
        if grammar is None:
            raise ValueError("Unsupported Consolidated147 numeric grammar")
        prefix = normalize_nfc(input_text)[:record["start_char"]]
        if grammar.search(prefix) is None:
            detail["technical_guard_status"] = "BLOCKED_NUMERIC_CONTEXT"
            return None, detail
    if value is not None and any(
        p["phenomenon"] == pair["phenomenon"]
        and p["canonical"] == occurrence and p["variant"] == value
        for p in policy["historical_exact_excluded_pairs"]
    ):
        detail["technical_guard_status"] = "BLOCKED_HISTORICAL_EXACT_PAIR"
        return None, detail
    detail["technical_guard_status"] = "ADMITTED" if value is not None else "CASE_PENDING"
    return value, detail
