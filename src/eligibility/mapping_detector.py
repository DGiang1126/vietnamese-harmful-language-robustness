from __future__ import annotations

import re
import hashlib
import json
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


# Exact candidate scope, including reviewed canonical casing and unchanged A2
# constraints. ABB scope includes the explicitly accepted 31st Wave2 candidate;
# historical source_configuration_digest_sha256 remains the pre-compaction pin.
CANDIDATE_SCOPE_DIGESTS = {
    "teencode": "11f9e3b15f2ea1b76bf3f1a9246ea4465efe4c7047d6f387f396e27170559111",
    "abbreviation": "8e4d40816e77c8875f0f97987d8cd0a8180c0f5b8797864a7e5bdc1cb268541f",
}
REPO_ROOT = Path(__file__).resolve().parents[2]
AUTHORITY_MANIFEST_PATH = "data/manifests/g2/tc_abb_candidate_authority_v3.json"
AUTHORITY_SCHEMA = "g2-tc-abb-candidate-authority-v3"
AUTHORITY_METADATA_DIGESTS = {
    "teencode": "0d72e5f41dbd18dba5f03a969b7408cd964425ac2df9e25f9baf5e3a75602234",
    "abbreviation": "02ebae5bce0172c253ec5e76021ae7b2629d26de4f2f7228c0125a4277c83b3a",
}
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
    ref = config["authority_manifest"]
    _authority_require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "Invalid authority reference")
    name, digest = ref["path"], ref["sha256"]
    # A single canonical POSIX relative locator also rejects drives, UNC paths,
    # backslashes, traversal, aliases and references to other production files.
    _authority_require(name == AUTHORITY_MANIFEST_PATH, "Unsafe or unexpected authority path")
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
    _authority_require(isinstance(authority, dict) and set(authority) == expected_keys, "Invalid authority schema fields")
    _authority_require(authority["schema_version"] == AUTHORITY_SCHEMA and authority["resource_version"] == "v3"
                       and authority["resource_status"] == "candidate" and authority["release_authorized"] is False
                       and authority["contextual_eligibility"] == "NOT_ESTABLISHED"
                       and authority["historical_release_id"] == "G2_RESOURCES_V2_20261018_R1", "Invalid authority schema/lifecycle")
    resources = authority["resources"]
    _authority_require(isinstance(resources, dict) and set(resources) == set(AUTHORITY_METADATA_DIGESTS),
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
        _authority_require(hashlib.sha256(semantic.encode("utf-8")).hexdigest() == AUTHORITY_METADATA_DIGESTS[ph],
                           "Candidate authority metadata/constraint mismatch: " + ph)
    ph = config["phenomenon"]
    _authority_require(ph in resources and config["provenance"] == {
        "historical_release_id": authority["historical_release_id"]}, "Candidate YAML provenance/phenomenon mismatch")
    resource = resources[ph]
    # Reconstruct the old in-memory shape; projection/case/HOLD code is unchanged.
    return {"version": config["version"], "status": config["status"], "phenomenon": ph,
            "provenance": resource["provenance"], "mappings": config["mappings"],
            "candidate_scope": {key: resource[key] for key in _SCOPE_FIELDS}}


def _candidate_config(payload):
    config = json.loads(payload)
    if (not isinstance(config, dict) or config.get("version") != "v3"
            or config.get("status") != "candidate"):
        raise ValueError("Expected v3/candidate lexical scope")
    canonical = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(canonical.encode("utf-8")).hexdigest() != CANDIDATE_SCOPE_DIGESTS.get(config.get("phenomenon")):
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


def _validate_rules(rules):
    seen_units, seen_ids = set(), set()
    candidate_configs = {}
    manifest_refs = set()
    for rule in rules:
        if rule.phenomenon not in {"teencode", "abbreviation"}:
            raise ValueError("Only Teencode/Abbreviation lexical rules are supported")
        if rule.config_status == "candidate":
            if (rule.authority_manifest_path != AUTHORITY_MANIFEST_PATH or
                    not re.fullmatch(r"[0-9a-f]{64}", rule.authority_manifest_sha256)):
                raise ValueError("Candidate rule requires verified authority reference")
            manifest_refs.add((rule.authority_manifest_path, rule.authority_manifest_sha256))
            if len(manifest_refs) != 1:
                raise ValueError("TC/ABB candidate authority manifest references differ")
            if rule.candidate_config_json not in candidate_configs:
                candidate_configs[rule.candidate_config_json] = _candidate_config(rule.candidate_config_json)
            cfg = candidate_configs[rule.candidate_config_json]
            if (rule.config_version != "v3" or rule.phenomenon != cfg["phenomenon"]
                    or cfg["mappings"].get(rule.canonical) != list(rule.variants)
                    or not re.fullmatch(r"[0-9a-f]{64}", rule.config_sha256)):
                raise ValueError("Candidate rule does not match pinned YAML identity")
        elif rule.config_status and rule.config_status != "frozen":
            raise ValueError("Mapping config must be frozen")
        elif (rule.config_version == "v3" or rule.candidate_config_json
              or rule.authority_manifest_path or rule.authority_manifest_sha256):
            raise ValueError("v3 lexical resources are candidate only")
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


def load_mapping_rules(config_path: str | Path) -> list[MappingRule]:
    raw = Path(config_path).read_bytes()
    cfg = yaml.load(raw.decode("utf-8"), Loader=_UniqueKeyLoader)
    if not isinstance(cfg, dict):
        raise ValueError("Expected a lexical mapping config")
    if cfg.get("phenomenon") not in {"teencode", "abbreviation"} or "symbol_mappings" in cfg:
        raise ValueError("Expected Teencode/Abbreviation lexical config, not character config")
    candidate = cfg.get("version") == "v3" and cfg.get("status") == "candidate"
    if not candidate and ("candidate_scope" in cfg or "authority_manifest" in cfg):
        raise ValueError("Candidate scope cannot be relabeled as a legacy frozen config")
    if cfg.get("status") != "frozen" and not candidate:
        raise ValueError("Mapping config must have status=frozen or verified v3/candidate")
    version = cfg.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"v[1-9][0-9]*", version):
        raise ValueError("Mapping config requires version vN")
    ref = dict(cfg["authority_manifest"]) if candidate and isinstance(cfg.get("authority_manifest"), dict) else {}
    if candidate:
        cfg = _load_candidate_authority(cfg)
    payload = json.dumps(cfg, ensure_ascii=False, sort_keys=True, separators=(",", ":")) if candidate else ""
    if candidate:
        _candidate_config(payload)
    elif version == "v3":
        raise ValueError("v3 lexical resources are candidate only")
    mappings = cfg.get("mappings")
    if not isinstance(mappings, dict) or not mappings:
        raise ValueError("Expected non-empty mappings dictionary")
    rules = []
    phenomenon = cfg["phenomenon"]
    for canonical, variants in mappings.items():
        canonical = _lexical_form(canonical)
        if not isinstance(variants, list) or not variants:
            raise ValueError("Mapping variants must be a non-empty YAML list")
        rules.append(MappingRule(
            phenomenon, canonical, tuple(_lexical_form(v) for v in variants),
            f"{phenomenon.upper()}_{_slug(canonical).upper()}", version, cfg["status"],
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


def _project_candidate(record, rule, config, input_text):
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
    surfaces, pending, details = [], [], []
    for pair in pairs:
        value = None
        if not hold:
            if pair["mapping_id"] in cases:
                value = adapt_reviewed_case(record["canonical_unit"], pair["variant"])
            elif record["canonical_unit"] == pair["canonical"]:
                value = pair["variant"]
        if value is None:
            pending.append(pair["mapping_id"])
        elif value not in surfaces:
            surfaces.append(value)
        details.append({"mapping_id": pair["mapping_id"], "canonical": pair["canonical"],
                        "variant": pair["variant"], "yaml_group": pair["yaml_group"],
                        "origin": pair["origin"], "surface": value,
                        "contextual_restriction_exact": pair.get("contextual_restriction_exact", ""),
                        "context_review_required": True})
    status = "HOLD_CASE_ONLY" if hold else "CASE_PENDING" if pending else "CONTEXTUAL_VALIDATION_REQUIRED"
    note = {"scope": "CANDIDATE_ONLY_NOT_RELEASED", "emission_status": status,
            "lexical_identities": details, "pending_mapping_ids": pending,
            "human_contextual_eligible": False, "release_authorized": False,
            "config_sha256": rule.config_sha256, "input_start_char": os, "input_end_char": oe,
            "derived_sentences": [input_text[:os] + v + input_text[oe:] for v in surfaces],
            "human_hold_reference": hold["review_record_id"] if hold else None}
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
    configs = {r.candidate_config_json: _candidate_config(r.candidate_config_json)
               for r in rules if r.config_status == "candidate"}
    if configs:
        _validate_held_sources(df, configs, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    compiled = [(r, _compile_unit_pattern(_lexical_form(r.canonical)))
                for r in sorted(rules, key=lambda r: (r.phenomenon, r.canonical.casefold()))]
    rows = []
    for source_id, text, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(text) or not text.strip():
            continue
        input_text = text
        text = normalize_nfc(text)
        excluded = excluded_special_token_spans(text)
        for rule, pattern in compiled:
            for match in pattern.finditer(text):
                start, end = match.span(1)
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
                    record = _project_candidate(record, rule, configs[rule.candidate_config_json], input_text)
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
