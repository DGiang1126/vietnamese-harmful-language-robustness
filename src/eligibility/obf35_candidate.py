"""Explicit OBF35 v3 candidate scope and fail-closed variant gates.

Historical OBF18/default detectors and operators are deliberately separate.
Held records retain provenance but have no usable candidate alternatives.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import yaml

from .candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, make_position_id,
    normalize_nfc, overlaps_excluded_span, token_spans, validate_sources,
)
from .obfuscation_detector import load_obfuscation_leet_config
from src.perturbations.obfuscation import (
    leet_variants, mask_variants_refined, separator_variants,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "configs/perturbations/obfuscation_targets_v3_candidate.yaml"
AUTHORITY_PATH = "data/manifests/g2/obf35_candidate_authority_v3.json"
AUTHORITY_SEAL = "079fa51c3d961bc528e6fb8a921bbc3078dc5563234cdcf45b3ee253a60c58ff"
SUBTYPES = ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK")
STATUSES = {"SUITABLE_WITH_RESTRICTIONS", "UNCERTAIN", "NOT_SUITABLE", "NOT_APPLICABLE_IN_V3_SCOPE"}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "Duplicate OBF35 authority key: " + str(key))
        result[key] = value
    return result


class _Yaml(yaml.SafeLoader):
    pass


def _mapping(loader, node):
    return _unique((loader.construct_object(k), loader.construct_object(v, deep=True))
                   for k, v in node.value)


_Yaml.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _bad_constant(value):
    raise ValueError("Invalid OBF35 JSON constant: " + value)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_obf35_resource(config_path=DEFAULT_CONFIG, *, mask_policy):
    """Hash before JSON parse; historical evidence locators are never opened."""
    _require(mask_policy == "m9e_refined", "OBF35 requires explicit m9e_refined profile")
    path = Path(config_path)
    config_raw = path.read_bytes()
    cfg = yaml.load(config_raw.decode("utf-8"), Loader=_Yaml)
    fields = {"version", "status", "phenomenon", "resource_id", "operator_profile",
              "target_matching", "authority_manifest", "approved_targets"}
    _require(isinstance(cfg, dict) and set(cfg) == fields, "Invalid OBF35 candidate config fields")
    _require((cfg["version"], cfg["status"], cfg["phenomenon"]) == ("v3", "candidate", "Obfuscation"),
             "OBF35 is v3/candidate only, not an official frozen release")
    _require(cfg["operator_profile"] == "m9e_refined", "OBF35 profile mismatch")
    _require(cfg["target_matching"] == {"unicode_normalization": "NFC", "case_sensitive": False,
                                        "match_type": "exact_token"}, "OBF35 matching policy mismatch")
    ref = cfg["authority_manifest"]
    _require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}
             and ref["path"] == AUTHORITY_PATH, "Unsafe OBF35 authority reference")
    root = REPO_ROOT.resolve()
    authority_path = (root / AUTHORITY_PATH).resolve()
    _require(authority_path.is_relative_to(root / "data/manifests/g2") and authority_path.is_file(),
             "Missing or outside-scope OBF35 authority")
    raw = authority_path.read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == ref["sha256"], "OBF35 authority SHA mismatch")
    authority = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_bad_constant)
    seal = hashlib.sha256(json.dumps(authority, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()
    _require(seal == AUTHORITY_SEAL, "OBF35 authority/scope/restriction seal mismatch")
    _require(authority["schema_version"] == "g2-obf35-candidate-authority-v3"
             and authority["version"] == "v3" and authority["status"] == "candidate"
             and authority["release_authorized"] is False
             and authority["contextual_eligibility"] == "NOT_ESTABLISHED", "OBF35 lifecycle mismatch")
    _require(cfg["resource_id"] == authority["resource_id"], "OBF35 resource identity mismatch")
    lexical = authority["lexical_records"]
    _require(cfg["approved_targets"] == [r["canonical_target"] for r in lexical], "OBF35 target scope mismatch")
    _require(len(lexical) == 35 and len({r["proposal_id"] for r in lexical}) == 35
             and len({r["canonical_target"].casefold() for r in lexical}) == 35
             and all(r["final_lexical_decision"] == "APPROVE" for r in lexical), "Invalid OBF35 lexical authority")
    binding = authority["operator_binding"]
    _require(binding["MASK"] == mask_policy, "OBF35 operator binding mismatch")
    for relative, digest in binding["files_sha256"].items():
        target = (root / relative).resolve()
        _require(target.is_relative_to(root) and target.is_file() and _sha(target) == digest,
                 "OBF35 operator/dependency pin mismatch: " + relative)
    return cfg, authority, {"resource_path": str(path.resolve()), "resource_sha256": hashlib.sha256(config_raw).hexdigest(),
                            "authority_manifest": dict(ref), "version": "v3", "status": "candidate",
                            "resource_id": cfg["resource_id"], "mask_policy": mask_policy,
                            "release_authorized": False, "human_contextual_eligible": False,
                            "complete_certification": "PIN_BLOCKED"}


def collision_held(form, surfaces):
    return normalize_nfc(form).casefold() in {normalize_nfc(s).casefold() for s in surfaces}


def _forms(token, subtype, mappings):
    if subtype == "OBF_SEP":
        return separator_variants(token)
    if subtype == "OBF_SUB_LEET":
        return leet_variants(token, mappings)
    return mask_variants_refined(token)


def _inventory(authority):
    """Preserve subtype negatives and original conditions without interpreting prose."""
    assessments = {(r["proposal_id"], r["subtype"]): r for r in authority["subtype_assessments"]}
    rows = []
    for unit in authority["structural_inventory"]:
        pair = (unit["proposal_id"], unit["subtype"])
        assessment = assessments[pair]
        verdict = assessment["human_subtype_assessment"]
        _require(verdict in STATUSES, "Unsupported OBF35 first-pass decision")
        for form in unit["forms"] or [None]:
            reasons = []
            if form and collision_held(form, authority["guard_policy"]["collision_surfaces"]):
                reasons.append("HOLD_EXACT_COLLISION")
            if verdict == "NOT_APPLICABLE_IN_V3_SCOPE":
                _require(not unit["forms"], "OBF35 nonapplicable subtype has forms")
                reasons.append("NOT_APPLICABLE_NOT_GENERATED")
            elif verdict == "NOT_SUITABLE":
                reasons.append("DISABLED_TIN_NOT_SUITABLE")
            elif verdict == "UNCERTAIN":
                reasons.append("HOLD_TIN_UNCERTAIN")
            else:
                # Free-text sense/recoverability/label conditions have no safe
                # executable occurrence clearance in these approved inputs.
                # Never turn lexical approval or structural PASS into clearance.
                reasons.append("HOLD_UNENFORCEABLE_CONTEXT_RESTRICTIONS")
            disposition = "NOT_APPLICABLE" if form is None else "HOLD" if reasons else "ACTIVE_CANDIDATE"
            rows.append({"proposal_id": unit["proposal_id"], "canonical_target": unit["canonical_target"],
                         "subtype": unit["subtype"], "form": form, "before_filter_count": int(form is not None),
                         "disposition": disposition, "hold_reasons": reasons,
                         "mechanical_generation_enabled": verdict not in {"NOT_SUITABLE", "NOT_APPLICABLE_IN_V3_SCOPE"},
                         "candidate_active": disposition == "ACTIVE_CANDIDATE",
                         "subtype_activation_status": ("DISABLED_NOT_SUITABLE" if verdict == "NOT_SUITABLE"
                             else "NOT_GENERATED" if verdict == "NOT_APPLICABLE_IN_V3_SCOPE"
                             else "HOLD_UNCERTAIN" if verdict == "UNCERTAIN" else "HOLD_RESTRICTIONS"),
                         "structural_status": "TECH_PASS", "original_Tin_decision": verdict,
                         "original_Tin_reason_verbatim": assessment["human_subtype_reason"],
                         "original_Tin_identity": assessment["reviewer_identity"],
                         "original_Tin_date": assessment["review_date"],
                         "contextual_eligibility": "NOT_ESTABLISHED", "release_authorized": False})
    return rows


def screen_obf35_variants(config_path=DEFAULT_CONFIG, *, mask_policy):
    cfg, authority, provenance = load_obf35_resource(config_path, mask_policy=mask_policy)
    mappings = load_obfuscation_leet_config(REPO_ROOT / "configs/perturbations/obfuscation_substitution.yaml").symbol_mappings
    assessments = {(r["proposal_id"], r["subtype"]): r for r in authority["subtype_assessments"]}
    for unit in authority["structural_inventory"]:
        verdict = assessments[(unit["proposal_id"], unit["subtype"])]["human_subtype_assessment"]
        if verdict == "NOT_APPLICABLE_IN_V3_SCOPE":
            _require(not unit["forms"], "Nonapplicable subtype must not generate")
            continue
        actual = _forms(unit["canonical_target"], unit["subtype"], mappings)
        _require(actual == unit["forms"] and len(actual) == len(set(actual)), "OBF35 structural inventory drift")
    result = pd.DataFrame(_inventory(authority))
    result.attrs["obf35_provenance"] = provenance
    return result


def detect_obf35_candidates(df, *, mask_policy, config_path=DEFAULT_CONFIG,
                             text_col="canonical_draft", source_id_col="source_id", label_col="label"):
    """Match OBF35 positions, retaining held identity traces with zero alternatives.

    This is a new opt-in pipeline. It never changes the legacy detector and
    never consults observed forms to manufacture approved generated variants.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    cfg, authority, provenance = load_obf35_resource(config_path, mask_policy=mask_policy)
    mappings = load_obfuscation_leet_config(REPO_ROOT / "configs/perturbations/obfuscation_substitution.yaml").symbol_mappings
    targets = {r["canonical_target"].casefold(): r for r in authority["lexical_records"]}
    inventory = _inventory(authority)
    grouped = {}
    for row in inventory:
        grouped.setdefault((row["proposal_id"], row["subtype"]), []).append(row)
    result = []
    for sid, raw, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(raw) or not raw.strip():
            continue
        text = normalize_nfc(raw)
        excluded = excluded_special_token_spans(text)
        for start, end in token_spans(text):
            token = text[start:end]
            if token.casefold() not in targets or overlaps_excluded_span(start, end, excluded):
                continue
            target = targets[token.casefold()]
            for subtype in SUBTYPES:
                variants = grouped[(target["proposal_id"], subtype)]
                if variants[0]["disposition"] == "NOT_APPLICABLE":
                    continue
                details = [dict(v) for v in variants]
                if not variants[0]["mechanical_generation_enabled"]:
                    # Do not execute an operator for a disabled first-pass subtype.
                    actual = []
                    for detail in details:
                        detail["surface"] = None
                else:
                    actual = _forms(token, subtype, mappings)
                    _require([s.casefold() for s in actual] == [v["form"].casefold() for v in variants]
                             and len(actual) == len(set(actual)), "OBF35 generated-form scope drift")
                    for detail, surface in zip(details, actual):
                        detail["surface"] = surface
                        if collision_held(surface, authority["guard_policy"]["collision_surfaces"]):
                            _require("HOLD_EXACT_COLLISION" in detail["hold_reasons"], "OBF35 collision guard mismatch")
                usable = [d["surface"] for d in details if d["disposition"] == "ACTIVE_CANDIDATE"]
                _require(all(s in actual for s in usable), "OBF35 ungenerated usable alternative")
                note = {"scope": "OBF35_V3_CANDIDATE_ONLY", "proposal_id": target["proposal_id"],
                        "mask_policy": "m9e_refined", "variant_dispositions": details,
                        "offset_domain": "NFC_PYTHON_CODEPOINTS_HALF_OPEN",
                        "original_input_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                        "resource_sha256": provenance["resource_sha256"],
                        "authority_manifest": provenance["authority_manifest"],
                        "candidate_output_sentences": [text[:start] + s + text[end:] for s in usable],
                        "human_contextual_eligible": False, "release_authorized": False,
                        "complete_certification": "PIN_BLOCKED"}
                result.append(dict(source_id=sid, canonical_text=text, label=label, phenomenon="obfuscation",
                                   subtype=subtype, position_id=make_position_id(sid, "obfuscation", "", start, end),
                                   start_char=start, end_char=end, canonical_unit=token,
                                   candidate_variants=json.dumps(usable, ensure_ascii=False), num_candidate_variants=len(usable),
                                   rule_id="OBF35_V3_" + subtype, eligibility_status="candidate",
                                   reason_code="OBF35_ACTIVE_CANDIDATE" if usable else "OBF35_HOLD",
                                   review_note=json.dumps(note, ensure_ascii=False), config_version="v3"))
    frame = pd.DataFrame(result, columns=CANDIDATE_COLUMNS)
    frame.attrs["obf35_provenance"] = provenance
    return frame
