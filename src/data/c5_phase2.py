"""Audit C5 occurrences with the explicitly paired v8 and sealed v7 contracts."""

from __future__ import annotations

from collections import Counter, defaultdict
import json

import pandas as pd

from src.data import c5_balanced_v3 as balanced, c5b_coverage as qa
from src.eligibility import spacing_structural_v2 as spacing
from src.eligibility.elongation_detector import detect_elongation_candidates, load_elongation_targets
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.spacing_detector import detect_spacing_candidates

Track = qa.Track
TRACKS = (
    Track("teencode", "DEFAULT", "TC_V8", True, False, "Paired candidate v8 with occurrence gates intact"),
    Track("abbreviation", "DEFAULT", "ABB_V8", True, False, "Paired candidate v8 with G03 lookup and occurrence gates"),
    Track("keyboard_error", "KEY_DUP", "KEY_DUP_V1", True, True, "Existing KEY_DUP code rules"),
    Track("keyboard_error", "KEY_IME", "KEY_IME_V1", True, True, "Existing KEY_IME code rules"),
    Track("elongation", "ELONG_FINAL_PLUS3", "EL51_V2", True, False, "Existing EL51 +3 rules"),
    Track("elongation", "ELONG_FINAL_PLUS3", "EL_GENERAL_PLUS3_V1", False, True, "C5-specific literal +3 and inherited token guard"),
    Track("missing_diacritics", "DEFAULT", "MD_V1", True, True, "Existing MD rules"),
    *(Track("obfuscation", sub, f"{sub}_V7", True, False, "Sealed v7 F only, including inherited negative and overlap guards")
      for sub in ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK")),
    Track("spacing_manipulation", "SPLIT", "SPLIT_V2", True, True, "Existing structural SPLIT v2"),
    Track("spacing_manipulation", "MERGE", "MERGE_COHESIVE_V1", True, False, "Approved cohesive span allowlist v1"),
)
TRACK_BY_PROFILE = {t.profile: t for t in TRACKS}
TRACK_BY_KEY = {(t.phenomenon, t.subtype): t for t in TRACKS if t.profile != "EL_GENERAL_PLUS3_V1"}
LEXICAL = ("teencode", "abbreviation")
VERSIONED_YAMLS = ("teencode_v8_candidate.yaml", "abbreviation_v8_candidate.yaml")


def load_tc_abb(config, version):
    names = VERSIONED_YAMLS if version == "v8" else ("teencode.yaml", "abbreviation.yaml")
    if version not in {"v4", "v8"}:
        raise ValueError(f"Unsupported explicit TC/ABB profile: {version}")
    result = [rule for name in names for rule in load_mapping_rules(config / name)]
    if ({rule.config_version for rule in result} != {version}
            or {rule.phenomenon for rule in result} != set(LEXICAL)):
        raise ValueError(f"TC/ABB profile assertion failed: {version}")
    return result


def lexical_hits(frame, rules, views, version):
    """Record each candidate. Keep context-restricted identities outside guarded capacity."""
    findings = defaultdict(list)
    trace = defaultdict(list)
    result = detect_mapping_candidates(frame, rules, text_col="text")
    for r in result.itertuples(index=False):
        if r.config_version != version:
            raise ValueError("TC/ABB detector version drift")
        raw, boundary = views[r.source_id]
        a, b = r.start_char, r.end_char
        if r.canonical_text != raw or raw[a:b] != r.canonical_unit or a not in boundary or b not in boundary:
            raise ValueError(f"TC/ABB range mismatch: {r.source_id}/{r.rule_id}")
        profile = ("TC" if r.phenomenon == "teencode" else "ABB") + "_" + version.upper()
        key = r.source_id, profile
        note = json.loads(r.review_note)
        observed = set(json.loads(r.candidate_variants))
        mapped = {d["surface"] for d in note["lexical_identities"] if d["surface"] is not None}
        if observed != mapped or note.get("release_authorized") or note.get("human_contextual_eligible"):
            raise ValueError("TC/ABB candidate detector lifecycle drift")
        admitted = set()
        mapping_ids = []
        holds = Counter()
        for d in note["lexical_identities"]:
            surface = d["surface"]
            guard = d.get("technical_guard_status", "")
            if note["emission_status"] == "HOLD_CASE_ONLY":
                why = "HOLD_CASE_ONLY"
            elif guard == "BLOCKED_NUMERIC_CONTEXT":
                why = guard
            elif surface is None:
                why = "CASE_OR_EXACT_BOUNDARY_PENDING"
            elif version == "v8" and (d.get("contextual_restriction_exact") or d.get("warning_group_ids")):
                why = "CONTEXT_RESTRICTION_OR_WARNING_UNRESOLVED"
            elif version == "v4" and note["emission_status"] == "CASE_PENDING":
                why = "CASE_PENDING_HISTORICAL_WHOLE_POSITION"
            else:
                why = ""
                admitted.add(surface)
                mapping_ids.append(d["mapping_id"])
            if why:
                holds[why] += 1
            trace[key].append(dict(position=[boundary[a], boundary[b]], target=d["canonical"],
                mapping_id=d["mapping_id"], origin=d["origin"], alias_id=note.get("alias_id", ""),
                reason=why or "TECHNICALLY_CANDIDATE", detector_emitted=surface is not None,
                status=note["emission_status"], rule_id=r.rule_id,
                contextual_restriction=d.get("contextual_restriction_exact", ""),
                warning_group_ids=d.get("warning_group_ids", []), technical_guard=guard))
        if admitted:
            findings[key].append((a, b, tuple(sorted(admitted)), r.rule_id, sorted(mapping_ids), ""))
        for reason in holds:
            findings[key].append((a, b, (), r.rule_id, [], reason))
    return findings, trace


def baseline_hits(frame, views, config):
    result = defaultdict(list)
    options = {"text_col": "text"}
    detectors = (detect_keyboard_candidates(frame, **options), detect_missing_diacritics_candidates(frame, **options),
                 detect_elongation_candidates(frame, config_path=config / "elongation_targets.yaml", **options),
                 detect_spacing_candidates(frame, **options))
    for det in detectors:
        for r in det.itertuples(index=False):
            ph, sub = r.phenomenon, balanced.subtype({"subtype": r.subtype}, r.phenomenon)
            if ph == "spacing_manipulation" and sub == "SPLIT":
                continue
            if ph == "elongation" and r.config_version not in {"v2", "rules/elongation/v2"}:
                raise ValueError(f"Unexpected EL51 version: {r.config_version}")
            text, bounds = views[r.source_id]
            a, b = r.start_char, r.end_char
            if text != r.canonical_text or text[a:b] != r.canonical_unit:
                raise ValueError("Baseline detector coordinate mismatch")
            hold = ""
            if a not in bounds or b not in bounds:
                hold = "UNMAPPABLE_GRAPHEME_BOUNDARY"
            if r.review_note.startswith("FINAL_BASE_REPEAT_AMBIGUOUS:"):
                hold = "FINAL_BASE_REPEAT_AMBIGUOUS"
            track = TRACK_BY_KEY[ph, sub]
            result[r.source_id, track.profile].append((a, b, json.loads(r.candidate_variants), r.rule_id, [], hold))
    reserved = {s.casefold() for s in load_elongation_targets(config / "elongation_targets.yaml").targets} | {"dịch"}
    for sid, _, label in frame.itertuples(index=False, name=None):
        text, _ = views[sid]
        for p in spacing.detect_split_candidates(spacing.CandidateSource(sid, text, label)).positions:
            result[sid, "SPLIT_V2"].append((*p.span, tuple(v.replacement for v in p.variants), "SPC_SPLIT_TOKEN", [], ""))
        for a, b, surface, graphemes in balanced.guarded_tokens(text, (), reserved):
            if graphemes[-1] != graphemes[-2]:
                result[sid, "EL_GENERAL_PLUS3_V1"].append((a, b, (surface + graphemes[-1]*3,),
                                                          balanced.ELONG_GENERAL, [], ""))
    return result


def frames(rows):
    views = {r["source_id"]: qa.coordinate_map(r["label_normalized_text"]) for r in rows}
    frame = pd.DataFrame([(r["source_id"], r["label_normalized_text"], int(r["label_id"])) for r in rows],
                         columns=("source_id", "text", "label"))
    return views, frame


def obfuscation_hits(rows, views, worker):
    hits = defaultdict(list)
    trace = defaultdict(list)
    source_ids = {r["source_id"] for r in rows}
    for event in worker["rows"]:
        sid, status, subs = event["source_id"], event["status"], event["subtypes"]
        if sid not in source_ids or event["version"] != "v7":
            raise ValueError("Sealed OBF source/version mismatch")
        text, bounds = views[sid]
        a, b = event["nfc_span"]
        if ((event["emitted"] and status != "ACTIVE_TECHNICAL_CANDIDATE") or
                ((a not in bounds or b not in bounds) and event["emitted"])):
            raise ValueError("Sealed OBF emitted a held or unmappable binding")
        if event["emitted"] and text[a:b] != event["original_span_text"]:
            raise ValueError("Sealed OBF canonical span changed")
        # One whole-parent literal may have multiple alternative routes. A
        # mixed-subtype binding stays outside all severity subtype cohorts.
        admissible = event["emitted"] and len(subs) == 1
        for sub in subs or ("UNATTRIBUTED",):
            profile = f"{sub}_V7"
            trace[sid, profile].append(dict(target=event["target"], mapping_id=event["mapping_id"],
                nfc_span=[a, b], status=status, reasons=event["reasons"], admitted=admissible))
            if sub != "UNATTRIBUTED":
                hits[sid, profile].append((a, b, event["replacements"] if admissible else (), f"OBF_V7_{sub}",
                    [event["mapping_id"]] if event["mapping_id"] else [],
                    "" if admissible else ("AMBIGUOUS_SUBTYPE_ROUTE" if event["emitted"] else status)))
    for sid, reason in worker["blocked"].items():
        if sid not in source_ids:
            raise ValueError("Unknown blocked OBF source")
        trace[sid, "UNATTRIBUTED_V7"].append(dict(status="BLOCKED_SOURCE", reasons=[reason], admitted=False))
    return hits, trace


def slot_counts(raw, view, items, track, k, cap=2):
    """Use V3 one-literal preference for multi-position recipes and exact C5-B coordinates."""
    text, boundary = view
    spans = defaultdict(set)
    for a, b, forms, _, _, hold in items:
        if hold or a not in boundary or b not in boundary:
            continue
        spans[a, b].update(f for f in forms if qa.normalize("NFC", f) == f and f != text[a:b])
    edges, raw_edges = set(boundary), set(boundary.values())
    variants = set()
    for recipe in balanced.recipe_choices(track.subtype, {s: fs for s, fs in spans.items() if fs}, text, k):
        nfc_result = balanced.composition(text, recipe, edges)
        if nfc_result is None:
            continue
        rendered = nfc_result if raw == text else qa.exact_composition(
            raw, [(boundary[a], boundary[b], f) for a, b, f in recipe], raw_edges)
        if rendered is not None and qa.normalize("NFC", rendered) == nfc_result:
            variants.add(qa.digest(rendered))
        if len(variants) == cap:
            break
    return variants
