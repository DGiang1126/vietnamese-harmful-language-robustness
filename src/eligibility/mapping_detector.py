from __future__ import annotations

import re
import hashlib
import json
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd
import yaml

from .candidate_utils import (
    CANDIDATE_COLUMNS, is_grapheme_boundary, make_candidate_record,
    normalize_nfc, validate_sources,
    excluded_special_token_spans, overlaps_excluded_span,
)


@dataclass(frozen=True)
class MappingRule:
    phenomenon: str
    canonical: str
    variants: tuple[str, ...]
    rule_id: str
    config_version: str = ""
    config_status: str = ""
    config_sha256: str = ""
    candidate_config_json: str = ""
    authority_manifest_path: str = ""
    authority_manifest_sha256: str = ""


REPO_ROOT = Path(__file__).resolve().parents[2]
# Closed candidate contracts: no wildcard versions or external authority lookup.
# Historical source hashes inside manifests remain lineage pins.
CANDIDATE_PROFILES = {
    ("v3", "candidate"): {
        "path": "data/manifests/g2/tc_abb_candidate_authority_v3.json",
        "schema": "g2-tc-abb-candidate-authority-v3",
        "scope_digests": {
            "teencode": "11f9e3b15f2ea1b76bf3f1a9246ea4465efe4c7047d6f387f396e27170559111",
            "abbreviation": "8e4d40816e77c8875f0f97987d8cd0a8180c0f5b8797864a7e5bdc1cb268541f"},
        "metadata_digests": {
            "teencode": "0d72e5f41dbd18dba5f03a969b7408cd964425ac2df9e25f9baf5e3a75602234",
            "abbreviation": "02ebae5bce0172c253ec5e76021ae7b2629d26de4f2f7228c0125a4277c83b3a"}},
    ("v4", "candidate"): {
        "path": "data/manifests/g2/tc_abb_candidate_authority_v4.json",
        "schema": "g2-tc-abb-candidate-authority-v4",
        "scope_digests": {
            "teencode": "2a3f5144ec8d06bfbb2d4e29cc4cec73de0395c888853bab32bc348353143b0f",
            "abbreviation": "2781f8a73fe683ff1cee33d7294e7344957e4d538f8fc6f576a697c93bf3439f"},
        "metadata_digests": {
            "teencode": "0d72e5f41dbd18dba5f03a969b7408cd964425ac2df9e25f9baf5e3a75602234",
            "abbreviation": "519ad43f901c50089077b04e994702f98f3b8275ecb39a1804554aa547e887e2"}},
    ("v5", "candidate"): {
        "path": "data/manifests/g2/tc_abb_candidate_authority_v5.json",
        "schema": "g2-tc-abb-candidate-authority-v5",
        "scope_digests": {
            "teencode": "3577dc1093cae02af0cadfebc7b4d014dd283b843c97698869071aba571de9c1",
            "abbreviation": "1b5296c47e31557b761437bd612739418a8aae89514f4ba3f3b5e4771c5cf325"},
        "metadata_digests": {
            "teencode": "0d72e5f41dbd18dba5f03a969b7408cd964425ac2df9e25f9baf5e3a75602234",
            "abbreviation": "fbe9a01e09fdf529bd6fd02d5dda08c69eb02414d55c342986f3329ffcee317a"}},
    ("v6", "candidate"): {
        "path": "data/manifests/g2/tc_abb_candidate_authority_v6.json",
        "schema": "g2-tc-abb-candidate-authority-v6",
        "scope_digests": {
            "teencode": "fbe4bace99a43f5c8923fe158ef69972dfac18f40b908bea2c218d778c9b491f",
            "abbreviation": "4d11b5d4b5ebb03bc7c29d3b2bda94b189b64b89aa8e52b73bb72f45b1f88634"},
        "metadata_digests": {
            "teencode": "0d72e5f41dbd18dba5f03a969b7408cd964425ac2df9e25f9baf5e3a75602234",
            "abbreviation": "ed853244755e271481a682ad9f8bc4010a3a1cf120ebb1ba012e391fa2e1c6d0"}},
    ("v7", "candidate"): {
        "path": "data/manifests/g2/tc_abb_candidate_authority_v7.json",
        "schema": "g2-tc-abb-candidate-authority-v7",
        "scope_digests": {
            "teencode": "a9bc05ea8a8918761fd66cb80ef289429672d405129bb06cd3abdf62a29696f0",
            "abbreviation": "dbab6e22304a1b9e9dae81a4568699997b290e0fa6ea7e974a3df76028c6d46d"},
        "metadata_digests": {
            "teencode": "f9a928d5d4258457548f7e6fa19aa24a29dc0fdd14972c7cd1ad5f8fa23cafb6",
            "abbreviation": "9484757446b48ea8215bc4a9f1ed5704bb8987d8d4ab69e3ef3d99a6bf19120d"}},
    ("v8", "candidate"): {
        "path": "data/manifests/g2/tc_abb_candidate_authority_v8.json",
        "schema": "g2-tc-abb-candidate-authority-v8",
        "extension_sha256": "1ad0639105fb664dc88a23629c0377c39dec312c9964dc7a306323592c9c1607",
        "scope_digests": {
            "teencode": "f8e70ee8053a862d821d31559b6e3e8a13bcb639f2f38f07f6db3f71d6dd0d76",
            "abbreviation": "9b5008fd34c07730da2836fa76139fd55a5f678d852a0c1b478f36039b576145"},
        "metadata_digests": {
            "teencode": "7bf672d1b30af9d39f453df87d4c213b7b3fef0c4a758936f02c3101eddc8352",
            "abbreviation": "dfc1516de2e4e289579cdc9afc281c480a563c1f21aa0a9ae45408a2e27e0fca"}},
}
AUTHORITY_MANIFEST_PATH = CANDIDATE_PROFILES[("v4", "candidate")]["path"]
AUTHORITY_SCHEMA = CANDIDATE_PROFILES[("v4", "candidate")]["schema"]
CANDIDATE_SCOPE_DIGESTS = CANDIDATE_PROFILES[("v4", "candidate")]["scope_digests"]
AUTHORITY_METADATA_DIGESTS = CANDIDATE_PROFILES[("v4", "candidate")]["metadata_digests"]
_SCOPE_FIELDS = ("identities", "case_decisions", "holds", "historical_excluded_mapping_ids",
                 "blocked_wave2_ids", "contextual_eligibility", "release_authorized")


def _authority_require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate authority JSON key: " + key)
        result[key] = value
    return result


def _reject_json_constant(value):
    raise ValueError("Invalid authority JSON constant: " + value)


def _load_candidate_authority(config):
    """Resolve the sole repository authority, hash its bytes, then parse safely.

    Historical workbook/archive paths within records remain lineage references,
    never recursively loaded dependencies. Metadata seals bind the existing scope
    independently of coordinated YAML/JSON checksum edits, not reviewer identity.
    """
    _authority_require(set(config) == {"version", "status", "phenomenon", "provenance",
                                      "authority_manifest", "mappings"}, "Expected compact candidate YAML")
    profile = CANDIDATE_PROFILES.get((config.get("version"), config.get("status")))
    _authority_require(profile is not None, "Unsupported candidate profile")
    ref = config["authority_manifest"]
    _authority_require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "Invalid authority reference")
    name, digest = ref["path"], ref["sha256"]
    # A single canonical POSIX relative locator also rejects drives, UNC paths,
    # backslashes, traversal, aliases and references to other production files.
    _authority_require(name == profile["path"], "Unsafe or unexpected authority path")
    _authority_require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "Invalid authority SHA-256")
    root = REPO_ROOT.resolve()
    path = (root / name).resolve()
    _authority_require(path.is_relative_to(root / "data/manifests/g2") and path.is_file(),
                       "Missing or outside-scope authority manifest")
    raw = path.read_bytes()
    _authority_require(hashlib.sha256(raw).hexdigest() == digest, "Authority manifest SHA-256 mismatch")
    authority = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json,
                           parse_constant=_reject_json_constant)
    expected_keys = {"schema_version", "resource_version", "resource_status", "release_authorized",
                     "contextual_eligibility", "historical_release_id", "resources"}
    if config["version"] == "v8":
        expected_keys.add("v8_scope")
    _authority_require(isinstance(authority, dict) and set(authority) == expected_keys, "Invalid authority schema fields")
    _authority_require(authority["schema_version"] == profile["schema"] and authority["resource_version"] == config["version"]
                       and authority["resource_status"] == "candidate" and authority["release_authorized"] is False
                       and authority["contextual_eligibility"] == "NOT_ESTABLISHED"
                       and authority["historical_release_id"] == "G2_RESOURCES_V2_20261018_R1", "Invalid authority schema/lifecycle")
    resources = authority["resources"]
    _authority_require(isinstance(resources, dict) and set(resources) == set(profile["metadata_digests"]),
                       "Authority phenomenon scope mismatch")
    all_ids = set()
    fields = set(_SCOPE_FIELDS) | {"provenance", "source_yaml_sha256", "source_configuration_digest_sha256",
                                  "blocked_wave2_dispositions"}
    for ph, resource in resources.items():
        _authority_require(isinstance(resource, dict) and set(resource) == fields, "Authority record fields mismatch")
        identities = resource["identities"]
        _authority_require(isinstance(identities, list) and all(isinstance(p, dict) for p in identities), "Invalid authority identities")
        ids = [p.get("mapping_id") for p in identities]
        triples = [(p.get("phenomenon"), p.get("canonical"), p.get("variant")) for p in identities]
        _authority_require(all(isinstance(i, str) and i for i in ids) and len(set(ids)) == len(ids)
                           and all_ids.isdisjoint(ids), "Duplicate or invalid authority mapping ID")
        _authority_require(all(p.get("phenomenon") == ph for p in identities)
                           and len(set(triples)) == len(triples), "Duplicate identity or wrong phenomenon binding")
        all_ids.update(ids)
        semantic = json.dumps(resource, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        _authority_require(hashlib.sha256(semantic.encode("utf-8")).hexdigest() == profile["metadata_digests"][ph],
                           "Candidate authority metadata/constraint mismatch: " + ph)
    ph = config["phenomenon"]
    _authority_require(ph in resources and config["provenance"] == {
        "historical_release_id": authority["historical_release_id"]}, "Candidate YAML provenance/phenomenon mismatch")
    resource = resources[ph]
    # Reconstruct the old in-memory shape; projection/case/HOLD code is unchanged.
    expanded = {"version": config["version"], "status": config["status"], "phenomenon": ph,
                "provenance": resource["provenance"], "mappings": config["mappings"],
                "candidate_scope": {key: resource[key] for key in _SCOPE_FIELDS}}
    if config["version"] == "v8":
        extension = authority["v8_scope"]
        _authority_require(isinstance(extension, dict) and set(extension) == {
            "baseline_pins", "guard_policy_version", "proposal_and_owner_acceptance_refs",
            "lookup_aliases", "warning_index", "parent_rule_ids"}, "Invalid v8 extension fields")
        semantic = json.dumps(extension, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        _authority_require(hashlib.sha256(semantic.encode("utf-8")).hexdigest() == profile["extension_sha256"],
                           "Invalid v8 extension seal")
        groups = config["mappings"]
        _authority_require(isinstance(groups, dict) and all(isinstance(v, list) for v in groups.values()),
                           "Invalid v8 lookup groups")
        _authority_require(Counter((parent, v) for parent, values in groups.items() for v in values) ==
                           Counter((p["yaml_group"], p["variant"]) for p in resource["identities"]),
                           "Invalid v8 exact group projection")
        expanded["v8_scope"] = extension
    return expanded


def _candidate_config(payload):
    config = json.loads(payload)
    if not isinstance(config, dict):
        raise ValueError("Expected registered candidate lexical scope")
    profile = CANDIDATE_PROFILES.get((config.get("version"), config.get("status")))
    if profile is None:
        raise ValueError("Expected registered v3/v4/v5/v6/v7 candidate lexical scope")
    canonical = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(canonical.encode("utf-8")).hexdigest() != profile["scope_digests"].get(config.get("phenomenon")):
        raise ValueError("Candidate exact identity/provenance/constraint scope mismatch")
    return config


def _slug(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"\s+", "_", text)
    text = re.sub(r"[^\w]+", "_", text, flags=re.UNICODE)
    return text.strip("_")


def _apply_case(source: str, variant: str) -> str:
    """Preserve simple capitalization patterns for generated variants."""
    if source.isupper():
        return variant.upper()
    if source[:1].isupper() and source[1:].islower():
        return variant[:1].upper() + variant[1:]
    return variant


def _compile_unit_pattern(canonical: str) -> re.Pattern[str]:
    """
    Match a canonical token/span without matching inside a larger word.

    Spaces inside a multi-token mapping are allowed to match one or more
    whitespace characters in the sentence.
    """
    pieces = [re.escape(p) for p in canonical.split()]
    body = r"\s+".join(pieces)
    return re.compile(rf"(?=(?<!\w)({body})(?!\w))", flags=re.IGNORECASE | re.UNICODE)


class _UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys instead of silently losing reviewed mappings."""


def _unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping
)


def _lexical_form(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Lexical mappings require non-empty strings")
    return " ".join(normalize_nfc(value).split())


def _v8_left_boundary(text, start):
    """Residual combining marks belong to their preceding token."""
    previous = start - 1
    while previous >= 0 and unicodedata.category(text[previous]).startswith("M"):
        previous -= 1
    return previous < 0 or not (text[previous].isalnum() or text[previous] == "_")


def _validate_rules(rules):
    seen_units, seen_ids = set(), set()
    candidate_configs = {}
    manifest_refs = set()
    if any(r.config_status == "candidate" for r in rules) and len({
            (r.config_version, r.config_status) for r in rules}) != 1:
        raise ValueError("Mixed lexical resource versions/statuses are not permitted")
    for rule in rules:
        if rule.phenomenon not in {"teencode", "abbreviation"}:
            raise ValueError("Only Teencode/Abbreviation lexical rules are supported")
        if rule.config_status == "candidate":
            profile = CANDIDATE_PROFILES.get((rule.config_version, rule.config_status))
            if (profile is None or rule.authority_manifest_path != profile["path"] or
                    not re.fullmatch(r"[0-9a-f]{64}", rule.authority_manifest_sha256)):
                raise ValueError("Candidate rule requires verified authority reference")
            manifest_refs.add((rule.authority_manifest_path, rule.authority_manifest_sha256))
            if len(manifest_refs) != 1:
                raise ValueError("TC/ABB candidate authority manifest references differ")
            if rule.candidate_config_json not in candidate_configs:
                candidate_configs[rule.candidate_config_json] = _candidate_config(rule.candidate_config_json)
            cfg = candidate_configs[rule.candidate_config_json]
            if (rule.config_version != cfg["version"] or rule.phenomenon != cfg["phenomenon"]
                    or cfg["mappings"].get(rule.canonical) != list(rule.variants)
                    or not re.fullmatch(r"[0-9a-f]{64}", rule.config_sha256)):
                raise ValueError("Candidate rule does not match pinned YAML identity")
            if rule.config_version == "v8" and rule.rule_id != cfg["v8_scope"]["parent_rule_ids"][rule.phenomenon][rule.canonical]:
                raise ValueError("Candidate v8 parent ID differs from the sealed parent ID")
        elif rule.config_status and rule.config_status != "frozen":
            raise ValueError("Mapping config must be frozen")
        elif (rule.config_version in {v for v, _ in CANDIDATE_PROFILES} or rule.candidate_config_json
              or rule.authority_manifest_path or rule.authority_manifest_sha256):
            raise ValueError("Registered lexical resources are candidate only")
        key = (rule.phenomenon, _lexical_form(rule.canonical).casefold())
        if key in seen_units or not rule.rule_id or rule.rule_id in seen_ids:
            raise ValueError("Duplicate mapping/rule identity")
        seen_units.add(key)
        seen_ids.add(rule.rule_id)
        if not isinstance(rule.variants, (tuple, list)) or not rule.variants:
            raise ValueError("Variants must be a non-empty sequence")
        variants = [_lexical_form(v).casefold() for v in rule.variants]
        if len(set(variants)) != len(variants) or key[1] in variants:
            raise ValueError("Duplicate or identity variant")


def _v6_rule_ids(config):
    """Keep inherited IDs; disambiguate only new parents in slug collisions.

    The exact sealed YAML parent key is hashed without normalization. Full
    SHA-256 plus the final uniqueness check avoids order/platform-dependent
    counters and keeps punctuation/whitespace-distinct parents independent.
    """
    ph = config["phenomenon"]
    new_ids = set(config["provenance"].get("nsw128_integration", {}).get("new_mapping_ids", []))
    inherited = {p["yaml_group"] for p in config["candidate_scope"]["identities"]
                 if p["mapping_id"] not in new_ids}
    ids, buckets = {}, {}
    for parent in config["mappings"]:
        base = f"{ph.upper()}_{_slug(_lexical_form(parent)).upper()}"
        ids[parent] = base
        buckets.setdefault(base, []).append(parent)
    for base, parents in buckets.items():
        if len(parents) < 2:
            continue
        if sum(parent in inherited for parent in parents) > 1:
            raise ValueError("Inherited v6 parent rule IDs collide")
        for parent in parents:
            if parent not in inherited:
                exact = json.dumps(["v6-parent-rule-v1", ph, parent],
                                   ensure_ascii=False, separators=(",", ":"))
                digest = hashlib.sha256(exact.encode("utf-8")).hexdigest()
                ids[parent] = f"{base}__V6_PARENT_{digest}"
    if len(set(ids.values())) != len(ids):
        raise ValueError("V6 parent rule-ID disambiguation collision")
    return ids


def load_mapping_rules(config_path: str | Path) -> list[MappingRule]:
    raw = Path(config_path).read_bytes()
    cfg = yaml.load(raw.decode("utf-8"), Loader=_UniqueKeyLoader)
    if not isinstance(cfg, dict):
        raise ValueError("Expected a lexical mapping config")
    if cfg.get("phenomenon") not in {"teencode", "abbreviation"} or "symbol_mappings" in cfg:
        raise ValueError("Expected Teencode/Abbreviation lexical config, not character config")
    candidate = (cfg.get("version"), cfg.get("status")) in CANDIDATE_PROFILES
    if not candidate and ("candidate_scope" in cfg or "authority_manifest" in cfg):
        raise ValueError("Candidate scope cannot be relabeled as a legacy frozen config")
    if cfg.get("status") != "frozen" and not candidate:
        raise ValueError("Mapping config must have status=frozen or verified v3/v4/v5/v6/v7 candidate")
    version = cfg.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"v[1-9][0-9]*", version):
        raise ValueError("Mapping config requires version vN")
    ref = dict(cfg["authority_manifest"]) if candidate and isinstance(cfg.get("authority_manifest"), dict) else {}
    if candidate:
        cfg = _load_candidate_authority(cfg)
    payload = json.dumps(cfg, ensure_ascii=False, sort_keys=True, separators=(",", ":")) if candidate else ""
    if candidate:
        _candidate_config(payload)
    elif version in {v for v, _ in CANDIDATE_PROFILES}:
        raise ValueError("Registered lexical resources are candidate only")
    mappings = cfg.get("mappings")
    if not isinstance(mappings, dict) or not mappings:
        raise ValueError("Expected non-empty mappings dictionary")
    rules = []
    phenomenon = cfg["phenomenon"]
    v6_ids = _v6_rule_ids(cfg) if version == "v6" and candidate else None
    if version == "v7" and candidate:
        from .tc_abb_taxalign105 import parent_rule_ids
        v6_ids = parent_rule_ids(cfg, _slug, _lexical_form)
    if version == "v8" and candidate:
        v6_ids = cfg["v8_scope"]["parent_rule_ids"][phenomenon]
    for canonical, variants in mappings.items():
        exact_parent = canonical
        canonical = _lexical_form(canonical)
        if not isinstance(variants, list) or not variants:
            raise ValueError("Mapping variants must be a non-empty YAML list")
        rules.append(MappingRule(
            phenomenon, canonical, tuple(_lexical_form(v) for v in variants),
            v6_ids[exact_parent] if v6_ids is not None else f"{phenomenon.upper()}_{_slug(canonical).upper()}",
            version, cfg["status"],
            hashlib.sha256(raw).hexdigest(), payload,
            ref.get("path", ""), ref.get("sha256", ""),
        ))
    _validate_rules(rules)
    return sorted(rules, key=lambda r: (r.phenomenon, r.canonical.casefold()))


def _validate_held_sources(df, configs, *, text_col, source_id_col, label_col):
    """Present held source IDs must still identify the exact original evidence.

    Candidate batches may contain a subset of sources; missing HOLD sources are
    not fabricated or required. A changed known source fails even with no match.
    """
    from .tc_abb_release import nfc_boundaries
    labels = {0: "CLEAN", 1: "OFFENSIVE", 2: "HATE", "CLEAN": "CLEAN",
              "OFFENSIVE": "OFFENSIVE", "HATE": "HATE"}
    sources = df.set_index(source_id_col)
    for cfg in configs.values():
        for hold in cfg["candidate_scope"]["holds"]:
            if hold["source_id"] not in sources.index:
                continue
            row = sources.loc[hold["source_id"]]
            raw = row[text_col]
            if (not isinstance(raw, str) or hashlib.sha256(raw.encode("utf-8")).hexdigest() != hold["text_sha256"]
                    or labels[row[label_col]] != hold["label"]):
                raise ValueError("Known HOLD source text/label drift")
            text, bounds = nfc_boundaries(raw)
            start, end = hold["start_char"], hold["end_char"]
            if (hashlib.sha256(text.encode("utf-8")).hexdigest() != hold["nfc_text_sha256"]
                    or bounds.get(start) != hold["input_start_char"] or bounds.get(end) != hold["input_end_char"]
                    or text[start:end] != hold["canonical_unit"]):
                raise ValueError("Known HOLD source offset/reference drift")


def _project_candidate(record, rule, config, input_text, *, alias=None):
    """Apply original A2 case/HOLD mechanics, retaining lexical identity per pair.

    Pending/HOLD records remain candidate matches with zero usable alternatives;
    review_note contains structured status, exact IDs/restrictions and raw spans.
    No semantic predicate or new case approval is inferred for Wave2 identities.
    """
    from .tc_abb_release import adapt_reviewed_case, nfc_boundaries
    scope = config["candidate_scope"]
    pairs = [p for p in scope["identities"] if p["yaml_group"] == rule.canonical]
    cases = {c["mapping_id"] for c in scope["case_decisions"]}
    hold = next((h for h in scope["holds"] if h["source_id"] == record["source_id"]
                 and h["position_id"] == record["position_id"]), None)
    _, bounds = nfc_boundaries(input_text)
    os, oe = bounds[record["start_char"]], bounds[record["end_char"]]
    if alias is not None:
        pairs = [p for p in pairs if p["mapping_id"] == alias["v7_mapping_id"]]
        _authority_require(len(pairs) == 1 and pairs[0]["canonical"] == alias["v7_exact_canonical"]
                           and pairs[0]["variant"] == alias["variant"]
                           and normalize_nfc(input_text[os:oe]) == record["canonical_unit"] == alias["raw_alternate"],
                           "v8 alias authority or raw span mismatch")
    novel_boundary = config["version"] != "v8" or _v8_left_boundary(record["canonical_text"], record["start_char"])
    surfaces, pending, details = [], [], []
    technical_blocks = []
    for pair in pairs:
        value = None
        if not hold and (pair["origin"] != "R41_P2C_ACCEPTED_NOVEL" or novel_boundary):
            if alias is not None:
                value = pair["variant"]
            elif pair["mapping_id"] in cases:
                value = adapt_reviewed_case(record["canonical_unit"], pair["variant"])
            elif record["canonical_unit"] == pair["canonical"]:
                value = pair["variant"]
        technical = {}
        if config["version"] in {"v5", "v6", "v7", "v8"}:
            from .tc_abb_consolidated147 import project_identity
            value, technical = project_identity(pair, record, config, input_text, value, held=bool(hold))
            if technical.get("technical_guard_status") == "BLOCKED_NUMERIC_CONTEXT":
                technical_blocks.append(pair["mapping_id"])
        if config["version"] in {"v6", "v7", "v8"}:
            from .tc_abb_nsw128 import identity_metadata
            technical.update(identity_metadata(pair, config, value, held=bool(hold)))
        if config["version"] in {"v7", "v8"}:
            from .tc_abb_taxalign105 import identity_metadata
            technical.update(identity_metadata(pair, config, value, held=bool(hold)))
        if value is None:
            pending.append(pair["mapping_id"])
        elif value not in surfaces:
            surfaces.append(value)
        details.append({"mapping_id": pair["mapping_id"], "canonical": pair["canonical"],
                        "variant": pair["variant"], "yaml_group": pair["yaml_group"],
                        "origin": pair["origin"], "surface": value,
                        "contextual_restriction_exact": pair.get("contextual_restriction_exact", ""),
                        "context_review_required": True})
        details[-1].update(technical)
        if config["version"] == "v8" and pair["origin"] == "R41_P2C_ACCEPTED_NOVEL":
            details[-1].update(review_vote_id=pair["review_vote_id"],
                               approved_parent_scope=pair["approved_parent_scope"],
                               case_policy=pair["case_authority"],
                               warning_group_ids=pair["warning_group_ids"],
                               global_component_authorized=False,
                               evidence_reference=pair["evidence_reference"])
    status = "HOLD_CASE_ONLY" if hold else "CASE_PENDING" if pending else "CONTEXTUAL_VALIDATION_REQUIRED"
    if technical_blocks and not surfaces and not hold:
        status = "TECHNICAL_GUARD_BLOCKED"
    note = {"scope": "CANDIDATE_ONLY_NOT_RELEASED", "emission_status": status,
            "lexical_identities": details, "pending_mapping_ids": pending,
            "human_contextual_eligible": False, "release_authorized": False,
            "config_sha256": rule.config_sha256, "input_start_char": os, "input_end_char": oe,
            "derived_sentences": [input_text[:os] + v + input_text[oe:] for v in surfaces],
            "human_hold_reference": hold["review_record_id"] if hold else None}
    if config["version"] in {"v5", "v6", "v7", "v8"}:
        note.update(human_review_status="NOT_YET_CONTEXTUALLY_VALIDATED",
                    technical_guard_blocked_ids=technical_blocks)
    if config["version"] in {"v7", "v8"}:
        note.update(preview_scope="CANDIDATE_PREVIEW_ONLY", review_status="STAGE_J_PENDING",
                    context_restriction_status="CONTEXT_RESTRICTION_UNVERIFIED",
                    contextual_eligibility=False, official_release=False,
                    C5_train_only_eligibility="NOT_ESTABLISHED")
    if alias is not None:
        note.update(alias_id=alias["alias_id"], resolved_mapping_id=alias["v7_mapping_id"],
                    resolved_authority_canonical=alias["v7_exact_canonical"],
                    raw_matched_surface=input_text[os:oe], nfc_matched_surface=record["canonical_unit"],
                    nfc_start_char=record["start_char"], nfc_end_char=record["end_char"],
                    input_text_exact=input_text, input_text_sha256=hashlib.sha256(input_text.encode("utf-8")).hexdigest(),
                    authority_manifest_sha256=rule.authority_manifest_sha256,
                    derived_sentence_sha256=[hashlib.sha256(s.encode("utf-8")).hexdigest()
                                             for s in note["derived_sentences"]])
    record.update(candidate_variants=json.dumps(surfaces, ensure_ascii=False),
                  num_candidate_variants=len(surfaces),
                  reason_code="CANDIDATE_" + status,
                  review_note=json.dumps(note, ensure_ascii=False))
    return record


def detect_mapping_candidates(
    df: pd.DataFrame, rules: Iterable[MappingRule], *,
    text_col: str = "canonical_draft", source_id_col: str = "source_id",
    label_col: str = "label",
) -> pd.DataFrame:
    """Stage A only: retain all occurrences and overlapping spans as candidates.

    Variants of one rule share a record. Different phenomena at the same span
    remain separate positions. Overlap resolution belongs to subsequent review.
    Text is NFC only; spacing/case/punctuation and labels remain unchanged.
    All candidates obey the global special-token exclusion policy v1.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    rules = list(rules)
    _validate_rules(rules)
    configs = {}
    for rule in rules:
        if rule.config_status == "candidate" and rule.candidate_config_json not in configs:
            configs[rule.candidate_config_json] = _candidate_config(rule.candidate_config_json)
    if configs:
        _validate_held_sources(df, configs, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    compiled = [(r, _compile_unit_pattern(_lexical_form(r.canonical)), None)
                for r in sorted(rules, key=lambda r: (r.phenomenon, r.canonical.casefold()))]
    if any(r.config_version == "v8" for r in rules):
        v8_configs = {cfg["phenomenon"]: cfg for cfg in configs.values() if cfg["version"] == "v8"}
        _authority_require(set(v8_configs) == {"teencode", "abbreviation"} and len(configs) == 2,
                           "v8 discovery requires the paired TC/ABB candidate resources")
        for ph, cfg in v8_configs.items():
            _authority_require({r.canonical for r in rules if r.phenomenon == ph} == set(cfg["mappings"]),
                               "Incomplete v8 resource rules")
        abb = v8_configs["abbreviation"]
        by_parent = {r.canonical: r for r in rules if r.phenomenon == "abbreviation"}
        by_id = {p["mapping_id"]: p for p in abb["candidate_scope"]["identities"]}
        for alias in abb["v8_scope"]["lookup_aliases"]:
            rule = by_parent[by_id[alias["v7_mapping_id"]]["yaml_group"]]
            compiled.append((rule, _compile_unit_pattern(alias["raw_alternate"]), alias))
    rows = []
    for source_id, text, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(text) or not text.strip():
            continue
        input_text = text
        text = normalize_nfc(text)
        excluded = excluded_special_token_spans(text)
        for rule, pattern, alias in compiled:
            for match in pattern.finditer(text):
                start, end = match.span(1)
                if alias is not None and (match.group(1) != alias["raw_alternate"] or not _v8_left_boundary(text, start)):
                    continue
                if overlaps_excluded_span(start, end, excluded):
                    continue
                if not all(is_grapheme_boundary(text, i) for i in (start, end)):
                    continue
                variants = (list(rule.variants) if rule.config_status == "candidate" else
                            [_apply_case(match.group(1), _lexical_form(v)) for v in rule.variants])
                record = make_candidate_record(
                    source_id=source_id, canonical_text=text, label=label,
                    phenomenon=rule.phenomenon, start_char=start, end_char=end,
                    variants=variants, rule_id=rule.rule_id,
                    reason_code="AUTOMATIC_MAPPING_MATCH", config_version=rule.config_version,
                )
                if rule.config_status == "candidate":
                    record = _project_candidate(record, rule, configs[rule.candidate_config_json], input_text, alias=alias)
                rows.append(record)
    # Preserve input source order; within a source use text position, then phenomenon.
    source_order = {sid: i for i, sid in enumerate(df[source_id_col])}
    rows.sort(key=lambda r: (source_order[r["source_id"]], r["start_char"], r["end_char"], r["phenomenon"]))
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)


def build_candidate_counts(candidates: pd.DataFrame, *, by_subtype: bool = False) -> pd.DataFrame:
    """
    Summarize candidate audit without over-counting alternative variants.

    unique_sources = number of source sentences with >= 1 candidate position.
    unique_positions = number of detected source positions.
    by_subtype optionally reports separate subtype pools; their counts must
    not be summed to obtain phenomenon-level physical position counts.
    """
    groups = ["phenomenon"] + (["subtype"] if by_subtype else []) + ["label"]
    if candidates.empty:
        return pd.DataFrame(
            columns=[
                *groups,
                "unique_sources",
                "unique_positions",
            ]
        )

    return (
        candidates.groupby(groups, dropna=False)
        .agg(
            unique_sources=("source_id", "nunique"),
            unique_positions=("position_id", "nunique"),
        )
        .reset_index()
        .sort_values(groups)
        .reset_index(drop=True)
    )
