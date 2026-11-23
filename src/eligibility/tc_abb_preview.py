"""Explicit, manifest-bound TC/ABB QA preview; no resource release mechanism.

Ordinary callers keep the existing frozen-only loader and detector. This module
never imports code from an evidence directory. Its v2 projection uses the
existing detector only to locate positions; case adaptation and occurrence
HOLDs are applied before any preview surface is returned. Derived surfaces are
not contextual Human Validation or additional lexical approvals.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata as U
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml

from .candidate_utils import (
    excluded_special_token_spans, overlaps_excluded_span,
    make_position_id, normalize_nfc,
)
from .mapping_detector import (
    MappingRule, _slug, _UniqueKeyLoader, _compile_unit_pattern, detect_mapping_candidates,
    load_mapping_rules,
)

QA_SCOPE = "UNRELEASED_QA_ONLY"
QA_CONTEXT = "G2_TC_ABB_CONTROLLED_QA"
DEFAULT_CONFIGS = (
    "configs/perturbations/teencode.yaml",
    "configs/perturbations/abbreviation.yaml",
)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _path(root, relative):
    _require(isinstance(relative, str) and bool(relative), "Missing evidence path")
    _require(not Path(relative).is_absolute(), "Evidence paths must be repo-relative")
    path = (root / relative).resolve()
    _require(path.is_relative_to(root) and path.is_file(), "Missing/outside-root evidence")
    return path


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json)


def _graphemes(text):
    """Vietnamese base-plus-mark clusters, matching the reviewed prototype."""
    parts = []
    for char in text:
        if U.category(char).startswith("M") and parts:
            parts[-1] += char
        else:
            parts.append(char)
    return parts


def case_pattern(text):
    letters = [g for g in _graphemes(normalize_nfc(text)) if g[0].isalpha()]
    if not letters:
        return "NO_CASE"
    if any(U.normalize("NFD", g)[0].lower() not in "abcdefghijklmnopqrstuvwxyzđ"
           for g in letters):
        return "UNSUPPORTED_UNICODE_CASE"
    if all(g.islower() for g in letters):
        return "LOWERCASE"
    if all(g.isupper() for g in letters):
        return "UPPERCASE"
    if letters[0].isupper() and all(g.islower() for g in letters[1:]):
        return "TITLECASE"
    return "MIXED_CASE"


def _adapt(occurrence, variant):
    pattern = case_pattern(occurrence)
    if pattern not in {"LOWERCASE", "TITLECASE", "UPPERCASE"}:
        return None
    result = []
    first = True
    for cluster in _graphemes(normalize_nfc(variant)):
        if not cluster[0].isalpha():
            result.append(cluster)
            continue
        if case_pattern(cluster) == "UNSUPPORTED_UNICODE_CASE":
            return None
        value = (cluster.upper() if pattern == "UPPERCASE" or
                 (pattern == "TITLECASE" and first) else cluster.lower())
        if len(_graphemes(normalize_nfc(value))) != 1:
            return None
        result.append(value)
        first = False
    return normalize_nfc("".join(result))


def _boundaries(original):
    parts, bounds, normal, offset = [], {0: 0}, 0, 0
    for cluster in _graphemes(original):
        value = normalize_nfc(cluster)
        parts.append(value)
        normal += len(value)
        offset += len(cluster)
        bounds[normal] = offset
    text = "".join(parts)
    _require(text == normalize_nfc(original), "Unsupported cross-cluster normalization")
    return text, bounds


@dataclass(frozen=True)
class LexicalIdentity:
    mapping_id: str
    phenomenon: str
    canonical: str
    variant: str
    yaml_group: str
    origin: str
    authority_reference: str
    authority_sha256: str


@dataclass(frozen=True)
class LegacyResources:
    rules: tuple[MappingRule, ...]
    mode: str = "legacy_v1"

    def detect(self, frame, *, text_col="canonical_draft"):
        return detect_mapping_candidates(frame, self.rules, text_col=text_col)


@dataclass(frozen=True)
class PreviewBatch:
    """Matched positions include pending/HOLD positions; surfaces are emissions."""
    matched_candidates: pd.DataFrame
    positions: tuple[dict, ...]
    scope: str = QA_SCOPE
    official_human_validation: bool = False


@dataclass(frozen=True)
class PreviewResources:
    root: Path
    rules: tuple[MappingRule, ...]
    identities: tuple[LexicalIdentity, ...]
    pins: tuple[tuple[str, str], ...]
    _holds_json: str
    _mapping_decisions_json: str
    manifest_sha256: str
    mode: str = "preview_v2"
    scope: str = QA_SCOPE
    resource_status: str = "proposed"

    @property
    def holds(self):
        # Return independent copies; callers cannot mutate the authoritative gate.
        return json.loads(self._holds_json)

    @property
    def mapping_decisions(self):
        return json.loads(self._mapping_decisions_json)

    def verify_inputs(self):
        for relative, expected in self.pins:
            _require(_sha(_path(self.root, relative)) == expected,
                     "Preview evidence pin drift: " + relative)

    def _check_source(self, source_id, label, input_text):
        for hold in self.holds:
            if source_id == hold["source_id"]:
                _require(input_text == hold["draft_context_exact"] and
                         str(label) == str(hold["label_exact"]),
                         "Held source text/label evidence drift")

    def _at_position(self, source_id, label, input_text, row):
        _require(isinstance(source_id, str) and source_id.strip() and
                 isinstance(input_text, str) and input_text.strip() and
                 not isinstance(label, bool) and
                 label in (0, 1, 2, "0", "1", "2", "CLEAN", "OFFENSIVE", "HATE"),
                 "Invalid source identity/text/label")
        self._check_source(source_id, label, input_text)
        text, bounds = _boundaries(input_text)
        start, end = row["start_char"], row["end_char"]
        _require(isinstance(start, int) and not isinstance(start, bool) and
                 isinstance(end, int) and not isinstance(end, bool) and
                 0 <= start < end <= len(text) and start in bounds and end in bounds,
                 "Invalid NFC/original offsets")
        phenomenon = row["phenomenon"]
        _require(phenomenon in {"teencode", "abbreviation"}, "Unsupported phenomenon")
        _require(row["source_id"] == source_id and row["canonical_text"] == text and
                 str(row["label"]) == str(label) and
                 row["canonical_unit"] == text[start:end] and
                 row["position_id"] == make_position_id(source_id, phenomenon, "", start, end),
                 "Candidate reference drift")
        unit = " ".join(text[start:end].split()).casefold()
        pairs = [p for p in self.identities if p.phenomenon == phenomenon and
                 normalize_nfc(p.yaml_group).casefold() == unit]
        _require(bool(pairs), "Candidate is not an approved lexical match")
        _require(not overlaps_excluded_span(start, end, excluded_special_token_spans(text)) and
                 any(m.span(1) == (start, end) for m in
                     _compile_unit_pattern(pairs[0].yaml_group).finditer(text)),
                 "Candidate override violates lexical/special-token boundaries")
        os, oe = bounds[start], bounds[end]
        occurrence = input_text[os:oe]
        key = (source_id, phenomenon, row["position_id"])
        hold = next((h for h in self.holds if
                     (h["source_id"], h["phenomenon"], h["occurrence_id"]) == key), None)
        if hold:
            actual = (start, end, os, oe, occurrence)
            expected = (int(hold["start_char_nfc"]), int(hold["end_char_nfc"]),
                        int(hold["input_start_char"]), int(hold["input_end_char"]),
                        hold["actual_mixed_case_span"])
            _require(actual == expected, "Held occurrence offsets/surface drift")
        surfaces, pending = {}, []
        for pair in pairs:
            # Never trust an override's candidate_variants as approval evidence.
            surface = None if hold else _adapt(occurrence, pair.variant)
            provenance = dict(vars(pair))
            if surface is None:
                pending.append({"mapping_provenance": provenance,
                                "preserved_original_alternative": pair.variant,
                                "status": "HUMAN_OCCURRENCE_HOLD_CASE_ONLY" if hold
                                else "NEEDS_HUMAN_CASE_REVIEW"})
            else:
                item = surfaces.setdefault(surface, {
                    "surface": surface, "mapping_provenance": [],
                    "derived_sentence": input_text[:os] + surface + input_text[oe:],
                    "contextual_status": "NOT_HUMAN_VALIDATED",
                    "status": "CASE_DERIVED_NOT_SEPARATELY_HUMAN_REVIEWED",
                })
                item["mapping_provenance"].append(provenance)
        return {
            "scope": QA_SCOPE, "resource_version": "v2", "resource_status": "proposed",
            "official_human_validation": False, "source_id": source_id, "label": label,
            "input_text": input_text, "phenomenon": phenomenon,
            "position_id": row["position_id"], "start_char": start, "end_char": end,
            "offset_basis": "NFC_DETECTOR_HALF_OPEN", "input_start_char": os,
            "input_end_char": oe, "input_offset_basis": "EXACT_ORIGINAL_HALF_OPEN",
            "input_start_byte_utf8": len(input_text[:os].encode("utf-8")),
            "input_end_byte_utf8": len(input_text[:oe].encode("utf-8")),
            "matched_original_surface": occurrence, "case_pattern": case_pattern(occurrence),
            "surfaces": list(surfaces.values()), "pending_alternatives": pending,
            "lexical_identity_count": len(pairs), "emitted_surface_count": len(surfaces),
            "candidate_status": "HUMAN_OCCURRENCE_HOLD_CASE_ONLY" if hold else
            "CASE_REVIEW_PENDING" if pending else "CONTEXTUAL_VALIDATION_REQUIRED",
            "human_hold_reference": hold["review_record_id"] if hold else None,
            "human_hold_reason_exact": hold["joint_final_reason"] if hold else None,
            "preview_manifest_sha256": self.manifest_sha256,
        }

    def generate_at_position(self, source_id, label, input_text, detector_record):
        """An explicit override still passes the same identity/evidence/HOLD gate."""
        self.verify_inputs()
        return self._at_position(source_id, label, input_text, detector_record)

    def preview(self, frame, *, text_col="canonical_draft"):
        self.verify_inputs()
        matching = frame.copy(deep=True)
        matching["label"] = matching["label"].map(
            lambda x: int(x) if isinstance(x, str) and x in {"0", "1", "2"} else x)
        detected = detect_mapping_candidates(matching, self.rules, text_col=text_col)
        sources = frame.set_index("source_id")
        # Validate known HOLD source evidence even if a changed text has no matches.
        for sid, source in sources.iterrows():
            self._check_source(sid, source["label"], source[text_col])
        positions = []
        for row in detected.to_dict("records"):
            source = sources.loc[row["source_id"]]
            positions.append(self._at_position(row["source_id"], source["label"],
                                               source[text_col], row))
        detected = detected.assign(qa_scope=QA_SCOPE, resource_status="proposed")
        return PreviewBatch(detected, tuple(positions))


def load_tc_abb_resources(root, *, mode="legacy_v1", config_paths=None,
                          qa_context=None, rc_manifest_path=None,
                          rc_manifest_sha256=None):
    """Default is frozen legacy v1. Preview requires explicit QA and a hash anchor.

    The caller supplies the independently approved RC manifest hash. This is a
    content integrity anchor, not a digital signature or resource release. A
    future released_v2 contract remains deferred and is deliberately refused.
    """
    root = Path(root).resolve()
    if mode == "legacy_v1":
        _require(qa_context is None and rc_manifest_path is None and
                 rc_manifest_sha256 is None, "Preview arguments require preview_v2")
        configs = DEFAULT_CONFIGS if config_paths is None else config_paths
        rules = tuple(r for path in configs for r in load_mapping_rules(root / path))
        return LegacyResources(rules)
    _require(mode == "preview_v2", "Unknown/deferred resource mode")
    _require(qa_context == QA_CONTEXT and config_paths is None,
             "Explicit controlled QA context required; configs cannot bypass manifest")
    _require(isinstance(rc_manifest_sha256, str) and
             re.fullmatch(r"[0-9a-f]{64}", rc_manifest_sha256), "Manifest SHA-256 required")
    manifest_path = _path(root, rc_manifest_path)
    _require(_sha(manifest_path) == rc_manifest_sha256, "RC manifest pin mismatch")
    rc = _json(manifest_path)
    _require(rc["schema_version"] == "g2-isolated-rc-integration-v1" and
             rc["scope"] == "ISOLATED_RC_PREPARATION_AND_CONTROLLED_QA_ONLY" and
             rc["candidate_status"] == "NOT_RELEASED" and
             rc["qa"]["status"] == "ISOLATED_RC_QA_PASS", "Unsupported RC contract")
    pins = {rc_manifest_path: rc_manifest_sha256}
    for item in rc["immutable_input_pins"]:
        relative, digest = item["path"], item["sha256_after"]
        _require(re.fullmatch(r"[0-9a-f]{64}", digest) and
                 (relative not in pins or pins[relative] == digest), "Malformed/conflicting pin")
        pins[relative] = digest
    packet_ref = rc["packet_manifest"]
    _require(pins.get(packet_ref["path"]) == packet_ref["sha256"], "Missing packet authority pin")
    for relative, expected in pins.items():
        _require(_sha(_path(root, relative)) == expected, "Preview evidence pin mismatch: " + relative)
    packet = _json(_path(root, packet_ref["path"]))
    for authority in packet["current_authorities"].values():
        _require(pins.get(authority["path"]) == authority["sha256"], "Missing decision authority pin")
    records = list(packet["case_decisions"]["human_decision_records"].values())
    mapping = [r for r in records if r["joint_final_decision"] == "DEFAULT_ADAPT"]
    holds = [r for r in records if r["joint_final_decision"] == "HOLD_CASE_ONLY"]
    _require(len(records) == 26 and len(mapping) == 21 and len(holds) == 5 and
             all(r["confirmation_status"] == "JOINT_CONFIRMED" and
                 isinstance(r["joint_final_reason"], str) and r["joint_final_reason"].strip()
                 for r in records), "Missing/unsupported case decision metadata")
    identities = tuple(LexicalIdentity(
        r["mapping_id"], r["phenomenon"], r["canonical_form_exact"],
        r["approved_variant_exact"], r["yaml_match_group_exact"], r["origin"],
        r["authority_reference"], r["authority_sha256"],
    ) for r in rc["mapping_identities"])
    ids = {p.mapping_id for p in identities}
    triples = {(p.phenomenon, p.yaml_group, p.variant) for p in identities}
    _require(len(identities) == len(ids) == len(triples) == 101 and
             ids == set(packet["included_mapping_ids"]) and
             ids.isdisjoint(r["mapping_id"] for r in packet["excluded_lexical_records"]),
             "Mapping identity/exclusion mismatch")
    for p in identities:
        _require(p.phenomenon in {"teencode", "abbreviation"} and
                 p.origin in {"FROZEN_V1", "HUMAN_APPROVED_WAVE1"} and
                 p.canonical.strip() and p.variant.strip() and p.authority_reference and
                 re.fullmatch(r"[0-9a-f]{64}", p.authority_sha256), "Malformed lexical provenance")
        authority_path = p.authority_reference.split("#", 1)[0]
        _require(pins.get(authority_path) == p.authority_sha256, "Unpinned lexical authority")
    by_id = {p.mapping_id: p for p in identities}
    for r in mapping:
        _require(r["mapping_identity"] in by_id, "Unknown case identity")
        p = by_id[r["mapping_identity"]]
        _require((p.canonical, p.variant) == (r["canonical_exact"], r["approved_variant_exact"]),
                 "Case decision lexical reference drift")
    hold_keys = {(h["source_id"], h["phenomenon"], h["occurrence_id"]) for h in holds}
    expected_holds = {(h["source_id"], "abbreviation", h["held_position_id"])
                      for h in rc["exclusions"]["five_occurrence_HOLDs"]}
    _require(len(hold_keys) == 5 and hold_keys == expected_holds, "HOLD identity drift")
    rules = []
    for candidate in rc["candidates"]:
        _require(candidate["version"] == "v2" and candidate["status"] == "proposed",
                 "Unknown candidate version/status")
        path = _path(root, candidate["path"])
        _require(_sha(path) == candidate["sha256"], "Candidate YAML pin mismatch")
        pins[candidate["path"]] = candidate["sha256"]
        cfg = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
        ph = cfg["phenomenon"]
        _require(cfg["version"] == "v2" and cfg["status"] == "proposed" and
                 ph in {"teencode", "abbreviation"}, "Unknown YAML version/status/phenomenon")
        flat = {(ph, c, v) for c, vs in cfg["mappings"].items() for v in vs}
        _require(flat == {t for t in triples if t[0] == ph}, "YAML/identity mismatch")
        for canonical, variants in cfg["mappings"].items():
            # Supported in-memory detector projection only; production loader and
            # its frozen guard remain untouched. Never relabel proposed as frozen.
            rules.append(MappingRule(ph, canonical, tuple(variants),
                                     f"{ph.upper()}_{_slug(canonical).upper()}", QA_SCOPE + "_v2"))
    _require({r.phenomenon for r in rules} == {"teencode", "abbreviation"}, "Missing resource family")
    return PreviewResources(root, tuple(rules), identities, tuple(sorted(pins.items())),
                            json.dumps(holds, ensure_ascii=False),
                            json.dumps(mapping, ensure_ascii=False), rc_manifest_sha256)
