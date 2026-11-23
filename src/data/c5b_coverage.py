"""Measure DEV edit geometry and nested recipe feasibility without exporting variants."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from unicodedata import normalize

import pandas as pd

from src.data import c5_balanced_v3 as operators, c5_train_candidates as c5
from src.eligibility import spacing_structural_v2 as spacing
from src.eligibility.elongation_detector import detect_elongation_candidates
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.obf_whole_span_policy import coordinate_map
from src.eligibility.obfuscation_detector import load_obfuscation_leet_config
from src.eligibility.spacing_detector import detect_spacing_candidates


@dataclass(frozen=True)
class Track:
    phenomenon: str
    subtype: str
    profile: str
    part1: bool
    operator_only: bool
    provenance: str


TRACKS = (
    Track("teencode", "DEFAULT", "TC_V4", True, False, "Shared dataset-vocabulary-informed v4 mapping resources"),
    Track("abbreviation", "DEFAULT", "ABB_V4", True, False, "Shared dataset-vocabulary-informed v4 mapping resources"),
    Track("keyboard_error", "KEY_DUP", "KEY_DUP_V1", True, True, "Keyboard rulebook v1, C5 severity profile"),
    Track("keyboard_error", "KEY_IME", "KEY_IME_V1", True, True, "Keyboard rulebook v1"),
    Track("elongation", "ELONG_FINAL_PLUS3", "EL51_V2", True, False, "Shared candidate EL51 v2, base-vowel +3 rule"),
    Track("elongation", "ELONG_FINAL_PLUS3", "EL_GENERAL_DEV", False, True,
          "C5-B structural probe using existing +3 literal operator and 3–20 grapheme guard"),
    Track("missing_diacritics", "DEFAULT", "MD_V1", True, True, "Missing Diacritics rulebook v1"),
    Track("obfuscation", "OBF_SEP", "OBF_SEP_DEV", True, True,
          "C5-B operator-only SEP, approved period/hyphen/underscore; V3 token guard"),
    Track("obfuscation", "OBF_SUB_LEET", "OBF_LEET_DEV", True, True,
          "C5-B operator-only LEET; frozen v1 char mapping and V3 token guard"),
    Track("obfuscation", "OBF_MASK", "OBF_MASK_DEV", True, True,
          "C5-B operator-only refined M9E MASK; V3 token guard"),
    Track("spacing_manipulation", "SPLIT", "SPLIT_V2", True, True, "Spacing structural SPLIT v2"),
    Track("spacing_manipulation", "MERGE", "MERGE_COHESIVE_V1", True, False,
          "Frozen Span Review allowlist v1; source-split independence unresolved"),
)
TRACK_BY_PROFILE = {track.profile: track for track in TRACKS}
PH_TRACKS = {ph: [t for t in TRACKS if t.phenomenon == ph] for ph in c5.PHENOMENA}
DETECTOR_TRACK = {(t.phenomenon, t.subtype): t for t in TRACKS if t.profile != "EL_GENERAL_DEV"}


def digest(text):
    return c5.sha(text.encode("utf-8"))


def detect(rows, root):
    config = root / "configs/perturbations"
    mapping_rules = [r for ph in ("teencode", "abbreviation")
                     for r in load_mapping_rules(config / f"{ph}.yaml")]
    views = {r["source_id"]: coordinate_map(r["label_normalized_text"]) for r in rows}
    frame = pd.DataFrame([(r["source_id"], views[r["source_id"]][0], int(r["label_id"])) for r in rows],
                         columns=("source_id", "text", "label"))
    options = {"text_col": "text"}
    detectors = (
        detect_mapping_candidates(frame, mapping_rules, **options), detect_keyboard_candidates(frame, **options),
        detect_elongation_candidates(frame, config_path=config / "elongation_targets.yaml", **options),
        detect_missing_diacritics_candidates(frame, **options), detect_spacing_candidates(frame, **options),
    )
    findings = defaultdict(list)
    for detector in detectors:
        for hit in detector.itertuples(index=False):
            ph = hit.phenomenon
            if ph == "spacing_manipulation" and hit.subtype == "SPLIT":
                continue
            track = DETECTOR_TRACK[ph, operators.subtype({"subtype": hit.subtype}, ph)]
            start, end = hit.start_char, hit.end_char
            text, edges = views[hit.source_id]
            if text != hit.canonical_text or text[start:end] != hit.canonical_unit:
                raise ValueError(f"Detector output drift at {hit.source_id}/{track.profile}")
            forms = tuple(json.loads(hit.candidate_variants))
            hold, mapping_ids = "", []
            if ph in {"teencode", "abbreviation"}:
                note = json.loads(hit.review_note)
                mapping_ids = sorted({m["mapping_id"] for m in note["lexical_identities"]})
                if note["emission_status"] in {"CASE_PENDING", "HOLD_CASE_ONLY"}:
                    hold = note["emission_status"]
            if hit.review_note.startswith("FINAL_BASE_REPEAT_AMBIGUOUS:"):
                hold = "FINAL_BASE_REPEAT_AMBIGUOUS"
            if start not in edges or end not in edges:
                hold = "UNMAPPABLE_GRAPHEME_BOUNDARY"
            findings[hit.source_id, track.profile].append((start, end, forms, hit.rule_id, mapping_ids,
                                                          hold or ("" if forms else "NO_REPLACEMENT")))
    leet = load_obfuscation_leet_config(config / "obfuscation_substitution.yaml").symbol_mappings
    for sid, text, label in frame.itertuples(index=False, name=None):
        for candidate in spacing.detect_split_candidates(spacing.CandidateSource(sid, text, label)).positions:
            start, end = candidate.span
            findings[sid, "SPLIT_V2"].append((start, end, tuple(v.replacement for v in candidate.variants),
                                              "SPC_SPLIT_TOKEN", [], ""))
        # This adapter reuses the existing structural guard and local operators.
        # A lexical positive inventory and TEST-derived exception shields are absent.
        elong, obfuscation = operators.broaden(text, set(), set(), leet, ())
        for hit in elong + obfuscation:
            subtype = hit["subtype"]
            profile = "EL_GENERAL_DEV" if hit["origin"] == operators.ELONG_GENERAL else DETECTOR_TRACK["obfuscation", subtype].profile
            rule = operators.ELONG_GENERAL if profile == "EL_GENERAL_DEV" else subtype
            findings[sid, profile].append((hit["start"], hit["end"], tuple(hit["replacements"]), rule, [], ""))
    return views, findings


def exact_composition(raw, edits, bounds):
    """Apply NFC forms at exact-original coordinates, checking seams and reversibility."""
    chunks, inverse, cursor, length = [], [], 0, 0
    for start, end, form in edits:
        if not (cursor <= start < end <= len(raw) and start in bounds and end in bounds
                and normalize("NFC", raw[start:end]) != form):
            return None
        chunks.extend((raw[cursor:start], form))
        out_start = length + start - cursor
        length = out_start + len(form)
        inverse.append((out_start, length, raw[start:end]))
        cursor = end
    output = "".join([*chunks, raw[cursor:]])
    ends = {0, *(match.end() for match in operators.GRAPHEME.finditer(output))}
    restored = output
    for start, end, original in reversed(inverse):
        if start not in ends or end not in ends:
            return None
        restored = restored[:start] + original + restored[end:]
    return output if restored == raw and output != raw else None


def longest_prefix(pairs, compose, canonical):
    """Search one bound alternative per span under deterministic left-to-right prefixes."""
    right_edge, disjoint = 0, 0
    for start, end, _ in sorted(pairs, key=lambda p: (p[1], p[0])):
        if start >= right_edge:
            disjoint += 1
            right_edge = end
    limit = min(3, disjoint)
    best = ([], [])

    def search(index, picks, values):
        nonlocal best
        if len(picks) > len(best[0]):
            best = picks, values
        if len(best[0]) == limit:
            return True
        for j in range(index, len(pairs)):
            if len(pairs) - j + len(picks) <= len(best[0]):
                break
            pick = pairs[j]
            if picks and pick[0] < picks[-1][1]:
                continue
            updated = [*picks, pick]
            value = compose(updated)
            if value is not None and value != canonical and value not in values:
                if search(j+1, updated, [*values, value]):
                    return True
        return False

    search(0, [], [])
    return best


def audit_track(raw, view, hits, track):
    text, exact = view
    raw_bounds, nfc_bounds = set(exact.values()), set(exact)
    positions, holds = {}, Counter()
    for start, end, forms, rule, mappings, hold in hits:
        if hold:
            holds[hold] += 1
            continue
        if not (0 <= start < end <= len(text) and start in exact and end in exact
                and normalize("NFC", raw[exact[start]:exact[end]]) == text[start:end]):
            raise ValueError("Candidate is outside the verified source coordinates")
        forms = {f for f in forms if normalize("NFC", f) == f and f != text[start:end]}
        if not forms:
            holds["NO_DISTINCT_NFC_REPLACEMENT"] += 1
            continue
        entry = positions.setdefault((start, end), {"forms": set(), "rules": set(), "mappings": set()})
        entry["forms"].update(forms)
        entry["rules"].add(rule)
        entry["mappings"].update(mappings)

    def compose(edits):
        nfc_result = operators.composition(text, edits, nfc_bounds)
        if nfc_result is None:
            return None
        exact_result = exact_composition(raw, [(exact[a], exact[b], f) for a, b, f in edits], raw_bounds)
        if exact_result is None or normalize("NFC", exact_result) != nfc_result:
            return None
        return exact_result

    selected, detail, p1 = [], [], None
    for (start, end), entry in sorted(positions.items()):
        span_id = f"{exact[start]}:{exact[end]}"
        forms = sorted(entry["forms"], key=lambda f: (-f.find(" "), f) if track.subtype == "SPLIT" else f)
        detail.append(dict(position_id=span_id, original_span=[exact[start], exact[end]], nfc_span=[start, end],
                           rule_ids=sorted(entry["rules"]), mapping_ids=sorted(entry["mappings"]),
                           replacement_count=len(forms)))
        for form in forms:
            edit = start, end, form
            value = compose([edit])
            if value is None:
                continue
            if p1 is None and track.part1:
                p1 = {"position_id": span_id, "replacement_sha256": digest(form), "prefix_sha256": digest(value)}
            selected.append(edit)
            break
    picks, values = longest_prefix(selected, compose, raw)
    return dict(positions=detail, holds=dict(holds), part1=p1,
                severity={"position_ids": [f"{exact[a]}:{exact[b]}" for a, b, _ in picks],
                          "replacement_sha256": [digest(f) for _, _, f in picks],
                          "prefix_sha256": [digest(raw), *(digest(value) for value in values)]})
