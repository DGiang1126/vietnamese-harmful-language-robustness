"""Opt-in TC/ABB v8 operational pool arbitration after contextual decisions.

The caller supplies immutable Stage J decisions (or labelled hypothetical
fixtures). This adapter validates resource and occurrence binding before
passing the frozen operational pool to the existing Part1 builder.
"""
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json

import pandas as pd

from .c3_part1_builder import build_part1, validate_input
from ..eligibility.candidate_utils import make_position_id, normalize_nfc
from ..eligibility.mapping_detector import _candidate_config, detect_mapping_candidates


POLICY_VERSION = "r41-v8-exact-span-g02-g03-v1"
HYPOTHETICAL_MODE = "SYNTHETIC_HYPOTHETICAL_ELIGIBILITY"


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(rows):
    return sha256(_json(rows).encode("utf-8")).hexdigest()


def _overlap(left, right):
    return left[0] < right[1] and right[0] < left[1]


def _arbitrate(parents, catalog):
    components = []
    phrases = []
    for parent, records in parents.items():
        is_component = any(len(catalog[row["mapping_id"]]["canonical"].split()) == 1 for row in records)
        (components if is_component else phrases).append(parent)
    components.sort()
    for left, right in zip(components, components[1:]):
        if _overlap(left, right):
            return [], [], {"reason": "CROSSING_SINGLE_WORD_SPANS", "spans": [left, right]}

    kept = components.copy()
    suppressed = []
    for phrase in sorted(phrases, key=lambda p: (-(p[1] - p[0]), *p)):
        suppressors = [p for p in kept if _overlap(phrase, p)]
        if suppressors:
            reason = ("ELIGIBLE_COMPONENT_PRIORITY" if any(p in components for p in suppressors)
                      else "ELIGIBLE_LONGEST_PHRASE_PRIORITY")
            suppressed.append({"position_id": phrase[2], "span": phrase[:2], "reason": reason,
                               "suppressor_ids": [p[2] for p in suppressors]})
        else:
            kept.append(phrase)
    return sorted(kept), suppressed, None


def build_v8_operational_part1(rows, rules, *, evidence_mode):
    """Return the operational pool, audit, and frozen Part1 build for explicit v8.

    Each row carries the existing Part1 fields plus ``mapping_id``,
    ``stage_j_review_id`` and ``final_decision``. Spans are half-open Python
    code-point offsets in the NFC Final Canonical Reference. Actual discovery
    must emit the approved surface with that same mapping/parent/span binding.
    Stage J review provenance is supplied upstream and retained in the audit.
    """
    if evidence_mode not in {HYPOTHETICAL_MODE, "STAGE_J_CONTEXTUAL_DECISIONS"}:
        raise ValueError("An explicit v8 occurrence evidence mode is required")
    rules = tuple(rules)
    if {r.config_version for r in rules} != {"v8"} or {r.phenomenon for r in rules} != {"teencode", "abbreviation"}:
        raise ValueError("v8 arbitration requires the explicit paired v8 resources")
    configs = [_candidate_config(payload) for payload in sorted({r.candidate_config_json for r in rules})]
    catalog = {p["mapping_id"]: p for cfg in configs for p in cfg["candidate_scope"]["identities"]}
    original = sorted(deepcopy([dict(row) for row in rows]), key=_json)
    groups = defaultdict(list)
    sources = {}
    review_ids = set()
    for row in original:
        source, phenomenon = row["source_id"], row["phenomenon"]
        if phenomenon not in {"teencode", "abbreviation"}:
            raise ValueError("v8 arbitration is limited to TC/ABB occurrences")
        reference, label = row["canonical_text"], row["label"]
        review_id = row["stage_j_review_id"]
        if not isinstance(review_id, str) or not review_id.strip() or review_id in review_ids:
            raise ValueError("Each Stage J occurrence must have a unique review ID")
        review_ids.add(review_id)
        if reference != normalize_nfc(reference) or sources.setdefault(source, (reference, label)) != (reference, label):
            raise ValueError("Inconsistent NFC canonical reference or label")
        if row["final_decision"] not in {"eligible", "rejected", "uncertain"}:
            raise ValueError("Invalid Stage J occurrence decision")
        groups[source, phenomenon].append(row)

    # Verify the actual detector's sealed profile even for an empty input pool.
    frame = pd.DataFrame([(sid, text, label) for sid, (text, label) in sources.items()],
                         columns=["source_id", "canonical_draft", "label"])
    discovered = detect_mapping_candidates(frame, rules).to_dict("records")
    emitted = set()
    for row in discovered:
        note = json.loads(row["review_note"])
        for identity in note["lexical_identities"]:
            if identity["surface"] is not None:
                emitted.add((row["source_id"], row["phenomenon"], row["position_id"], row["start_char"],
                             row["end_char"], identity["mapping_id"], identity["surface"]))

    operational = []
    audit = []
    for (source, phenomenon), records in sorted(groups.items()):
        parents = defaultdict(list)
        eligible = [r for r in records if r["final_decision"] == "eligible"]
        for row in eligible:
            identity = catalog.get(row["mapping_id"])
            if identity is None or identity["phenomenon"] != phenomenon:
                raise ValueError("Eligible occurrence lacks independently authorized identity")
            row = validate_input([row])[0]
            start, end = row["start_char"], row["end_char"]
            if row["position_id"] != make_position_id(source, phenomenon, "", start, end):
                raise ValueError("Unbound v8 physical position ID")
            parents[start, end, row["position_id"]].append(row)

        kept, suppressed, failure = _arbitrate(parents, catalog)
        if failure is None:
            for (start, end, position), variants in parents.items():
                for row in variants:
                    if (source, phenomenon, position, start, end, row["mapping_id"], row["variant"]) not in emitted:
                        raise ValueError(f"Stage J approval does not bind to actual v8 emission: {row['stage_j_review_id']}")

        frozen = []
        for parent in kept:
            surfaces = defaultdict(list)
            for row in parents[parent]:
                surfaces[row["variant"]].append(row)
            for surface in sorted(surfaces):
                approvals = surfaces[surface]
                chosen = dict(approvals[0])
                chosen["stage_j_lineage"] = [{"mapping_id": r["mapping_id"], "stage_j_review_id": r["stage_j_review_id"]}
                                             for r in approvals]
                frozen.append(chosen)
        operational.extend(frozen)
        audit.append(dict(source_id=source, phenomenon=phenomenon, stage_j_decisions=records,
                          pre_pool=eligible, post_pool=frozen, pre_pool_sha256=_digest(eligible),
                          post_pool_sha256=_digest(frozen), E_before=len(parents), E_after=len(kept),
                          suppressed=suppressed, failure=failure, excluded_before_selection=not kept))

    pool_sha256 = _digest(operational)
    built = build_part1(operational, input_sha256=pool_sha256) if operational else None
    selections = {(r["source_id"], r["phenomenon"]): r for r in built.manifest} if built else {}
    for row in audit:
        row["selection"] = selections.get((row["source_id"], row["phenomenon"]))
    return dict(evidence_mode=evidence_mode, policy_version=POLICY_VERSION, resource_version="v8",
                authority_manifest_sha256=rules[0].authority_manifest_sha256, discovery=discovered,
                group_audit=audit, pool_sha256=pool_sha256, operational_pool=operational, part1=built)
