"""OBF53 pre-Stage-H technical pool; never Human-approved benchmark variants.

This opt-in v4 scope preserves the immutable OBF18 and OBF35 execution paths.
Context restrictions are retained for Stage J, while negative decisions and
objective per-form guards are enforced before technical source eligibility.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path

import pandas as pd
import yaml

from .candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, make_position_id,
    normalize_nfc, overlaps_excluded_span, token_spans, validate_sources,
)
from .obf35_candidate import _Yaml, _unique, _bad_constant, load_obf35_resource
from .obfuscation_detector import load_obfuscation_leet_config
from src.perturbations.obfuscation import (
    leet_variants, mask_variants, mask_variants_refined, separator_variants,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "configs/perturbations/obfuscation_targets.yaml"
AUTHORITY_PATH = "data/manifests/g2/obf53_prerelease_authority_v4_r2.json"
AUTHORITY_SHA256 = "d5e6232e58cff688ae1d9119926d29413100838dda3689c03a3b4f788342a54c"
AUTHORITY_SEAL = "7cb431779b5d05a76d0468aeb07dfbd9a53cc13cf020967216d1c2accec8a996"
POLICY_PATH = "data/manifests/g2/obf53_prerelease_authority_v4.json"
POLICY_SHA256 = "134ac484a68acab6e4bc1f0fc70246f34043a6a91ac602f2312611ae37e15e37"
POLICY_SEAL = "9a90ecd7fb47d277e11685a15850d6cab8911911f8b32cbb3979e1340792b05a"
SUBTYPES = ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK")
ACTIVE = "PRE_STAGE_H_TECHNICAL_CANDIDATE"
EXTRA_COLUMNS = [
    "target_id", "canonical_target", "resource_origin", "origin_version",
    "operator_profile", "technical_disposition", "contextual_validation",
    "human_contextual_approved", "official_benchmark_eligible",
]


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _key(value):
    return normalize_nfc(normalize_nfc(value).casefold())


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _bound_file(relative):
    path = (REPO_ROOT / relative).resolve()
    _require(path.is_relative_to(REPO_ROOT.resolve()) and path.is_file(),
             "Missing/outside repository OBF53 dependency: " + relative)
    return path


def load_obf53_resource(config_path=DEFAULT_CONFIG):
    """Resolve compact YAML through a trusted revision, never YAML comments.

    R2 changes representation only. Its embedded policy must exactly equal the
    independently pinned historical authority, whose original seal is retained.
    """
    raw = Path(config_path).read_bytes()
    cfg = yaml.load(raw.decode("utf-8"), Loader=_Yaml)
    fields = {"version", "status", "phenomenon", "target_matching", "approved_targets"}
    _require(isinstance(cfg, dict) and set(cfg) == fields, "Invalid OBF53 config fields")
    _require((cfg["version"], cfg["status"], cfg["phenomenon"])
             == ("v4", "pre_release", "Obfuscation"), "OBF53 is pre-release only")
    _require(cfg["target_matching"] == dict(unicode_normalization="NFC", case_sensitive=False,
                                           match_type="exact_token"), "OBF53 matching policy mismatch")
    # No manifest locator, origin, profile or per-target metadata is accepted
    # from the compact YAML. Trusted code pins the single permitted revision.
    ref = {"path": AUTHORITY_PATH, "sha256": AUTHORITY_SHA256}
    authority_raw = _bound_file(AUTHORITY_PATH).read_bytes()
    _require(hashlib.sha256(authority_raw).hexdigest() == AUTHORITY_SHA256, "OBF53 authority SHA mismatch")
    revision = json.loads(authority_raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_bad_constant)
    seal = hashlib.sha256(json.dumps(revision, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()
    _require(seal == AUTHORITY_SEAL, "OBF53 authority/scope/decision seal mismatch")
    _require(set(revision) == {"schema", "authority_revision", "representation", "policy"}
             and revision["schema"] == "g2-obf53-compact-authority-v4-r2"
             and revision["authority_revision"] == "v4_r2", "OBF53 compact revision mismatch")
    representation = revision["representation"]
    _require(representation["config_path"] == "configs/perturbations/obfuscation_targets.yaml"
             and representation["change_scope"] == "REPRESENTATION_ONLY_NO_POLICY_SCOPE_DECISION_OR_LIFECYCLE_CHANGE",
             "OBF53 representation contract mismatch")
    a = revision["policy"]
    policy_seal = hashlib.sha256(json.dumps(a, ensure_ascii=False, sort_keys=True,
                                           separators=(",", ":")).encode("utf-8")).hexdigest()
    _require(policy_seal == POLICY_SEAL, "OBF53 historical policy seal mismatch")
    prior = representation["prior_authority"]
    _require(prior == {"path": POLICY_PATH, "sha256": POLICY_SHA256, "semantic_seal": POLICY_SEAL},
             "OBF53 historical authority binding mismatch")
    prior_raw = _bound_file(POLICY_PATH).read_bytes()
    _require(hashlib.sha256(prior_raw).hexdigest() == POLICY_SHA256, "OBF53 historical authority pin mismatch")
    _require(a == json.loads(prior_raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_bad_constant),
             "OBF53 historical decisions/policy changed")
    _require(a["schema"] == "g2-obf53-prerelease-authority-v1"
             and a["release_authorized"] is False
             and a["status"] == "pre_release" and a["version"] == "v4"
             and a["contextual_approval"] == "PENDING_STAGE_J", "OBF53 lifecycle mismatch")
    expected = [{k: r[k] for k in ("canonical", "target_id", "origin", "operator_profile")}
                for r in a["targets"]]
    approved = cfg["approved_targets"]
    ordered = [r["canonical"] for r in expected]
    _require(isinstance(approved, list) and approved == ordered
             and approved == representation["ordered_canonicals"], "OBF53 target identity/order/scope mismatch")
    t18 = [r for r in expected if r["origin"] == "OBF18"]
    t35 = [r for r in expected if r["origin"] == "OBF35"]
    _require(len(t18) == 18 and len(t35) == 35 and len({_key(r["canonical"]) for r in expected}) == 53
             and len({r["target_id"] for r in expected}) == 53, "OBF53 union is not 18+35 distinct targets")
    _require(hashlib.sha256(raw).hexdigest() == representation["yaml_sha256"], "OBF53 compact YAML SHA mismatch")
    for name in ("prior_verified_yaml", "task_start_yaml"):
        snapshot = representation[name]
        _require(_sha(_bound_file(snapshot["path"])) == snapshot["sha256"], "OBF53 compaction snapshot pin mismatch")
    for relative, digest in a["dependencies_sha256"].items():
        _require(_sha(_bound_file(relative)) == digest, "OBF53 dependency pin mismatch: " + relative)
    for r in a["legacy_snapshots"]:
        _require(_sha(_bound_file(r["snapshot_path"])) == r["sha256"], "OBF53 historical snapshot drift")
    # Loading the snapshot needs no old active-config filenames. The immutable
    # OBF35 authority remains the owner of original first-pass records/reasons.
    ob35_snapshot = next(r["snapshot_path"] for r in a["legacy_snapshots"] if r["lifecycle"] == "v3/candidate")
    _, a35, _ = load_obf35_resource(_bound_file(ob35_snapshot), mask_policy="m9e_refined")
    _require([r["canonical"] for r in t35] == [r["canonical_target"] for r in a35["lexical_records"]],
             "OBF53/OBF35 lexical mismatch")
    provenance = dict(resource_id=a["resource_id"], resource_path=str(Path(config_path).resolve()),
        resource_sha256=hashlib.sha256(raw).hexdigest(), authority_manifest=ref,
        version="v4", status="pre_release", operator_policies=a["operator_policies"],
        dependency_sha256=a["dependencies_sha256"], default_runtime_authorized=False,
        human_contextual_approved=False, official_benchmark_eligible=False,
        contextual_validation="PENDING_STAGE_J", complete_certification="PIN_BLOCKED",
        release_authorized=False, authority_revision="v4_r2",
        prior_yaml_sha256=representation["prior_verified_yaml"]["sha256"],
        prior_authority_manifest=prior)
    return cfg, a, a35, provenance


def _forms(token, subtype, profile, mappings):
    if subtype == "OBF_SEP":
        return separator_variants(token)
    if subtype == "OBF_SUB_LEET":
        return leet_variants(token, mappings)
    return (mask_variants_refined if profile == "OBF35_M9E_REFINED" else mask_variants)(token)


def _inventory(a, a35):
    """Separate mechanics, Human negatives and the new technical-pool policy."""
    targets = {r["canonical"]: r for r in a["targets"]}
    firstpass = {(r["proposal_id"], r["subtype"]): r for r in a35["subtype_assessments"]}
    historical = defaultdict(list)
    for r in a["OBF18_lexical_decisions"]:
        historical[(r["target"], r["subtype"], _key(r["variant"]))].append(r)
    units = [dict(canonical=r["canonical"], subtype=r["subtype"], forms=r["forms"], origin="OBF18")
             for r in a["OBF18_structural_inventory"]]
    units += [dict(canonical=r["canonical_target"], subtype=r["subtype"], forms=r["forms"], origin="OBF35")
              for r in a35["structural_inventory"]]
    mappings = load_obfuscation_leet_config().symbol_mappings
    rows = []
    for unit in units:
        t = targets[unit["canonical"]]
        forms = unit["forms"]
        _require(_forms(t["canonical"], unit["subtype"], t["operator_profile"], mappings) == forms,
                 "OBF53 operator inventory/oracle drift")
        for form in forms or [None]:
            reasons = []
            status = ACTIVE
            if unit["origin"] == "OBF35":
                r = firstpass[(t["target_id"], unit["subtype"])]
                decision = r["human_subtype_assessment"]
                restriction = r["human_subtype_reason"]
                ref = f'OBF35:{t["target_id"]}:{unit["subtype"]}'
                if decision == "UNCERTAIN":
                    status = "HOLD"; reasons.append("TIN_UNCERTAIN")
                elif decision == "NOT_SUITABLE":
                    status = "DISABLED"; reasons.append("TIN_NOT_SUITABLE")
                elif decision == "NOT_APPLICABLE_IN_V3_SCOPE":
                    _require(not forms, "Nonapplicable OBF35 has forms")
                    status = "NOT_APPLICABLE"; reasons.append("NOT_APPLICABLE_NO_GENERATION")
                else:
                    _require(decision == "SUITABLE_WITH_RESTRICTIONS", "Unknown OBF35 first-pass verdict")
                    reasons.append("RESTRICTIONS_DEFERRED_TO_STAGE_J")
            else:
                history = historical.get((t["canonical"], unit["subtype"], _key(form)), []) if form else []
                verdicts = {r["final_decision"] or r["scope_status"] for r in history}
                decision = (next(iter(verdicts)) if len(verdicts) == 1 else
                            "CONFLICTING_HISTORICAL_CASE_DECISIONS" if verdicts else "NOT_HISTORICALLY_REVIEWED")
                restriction = json.dumps([{k: r[k] for k in ("lexical_review_key", "variant", "giang_reason",
                    "tin_reason", "final_reason", "rule_exclusion_reason")} for r in history], ensure_ascii=False)
                ref = ";".join(r["lexical_review_key"] for r in history) or "NO_M9E_LEXICAL_RECORD"
                if decision == "uncertain":
                    status = "HOLD"; reasons.append("HISTORICAL_UNCERTAIN")
                elif decision == "rejected" or decision.startswith("OUT_OF_SCOPE"):
                    status = "DISABLED"; reasons.append("HISTORICAL_REJECTED_OR_RULE_EXCLUDED")
                elif decision != "eligible":
                    status = "HOLD"; reasons.append("HISTORICAL_VARIANT_AUTHORIZATION_NOT_ESTABLISHED")
                if form is None:
                    status = "NOT_APPLICABLE"; reasons.append("OPERATOR_HAS_NO_FORMS")
                elif unit["subtype"] == "OBF_MASK" and form not in mask_variants_refined(t["canonical"]):
                    # Preserve historical operator output, but do not carry
                    # initial/too-short masks into the next-generation pool.
                    status = "DISABLED"; reasons.append("CURRENT_RULE_21_MASK_EXCLUDED")
            rows.append(dict(canonical=t["canonical"], target_id=t["target_id"], origin=t["origin"],
                subtype=unit["subtype"], variant=form, operator_profile=t["operator_profile"],
                structural_status="STRUCTURAL_PASS" if form else "NOT_APPLICABLE",
                technical_status=status, original_decision=decision, restriction_reference=ref,
                restriction_verbatim=restriction, pending_contextual_validation="PENDING_STAGE_J" if status == ACTIVE else "NOT_QUEUED",
                disposition_reasons=reasons, collision_status="NONE", competing_targets=[],
                origin_version=t["target_lifecycle"], human_contextual_approved=False,
                official_benchmark_eligible=False))
    surfaces = defaultdict(list)
    for r in rows:
        if r["variant"] is not None:
            surfaces[_key(r["variant"])].append(r)
    known = {_key(s) for s in a["known_collision_surfaces"]}
    collisions = []
    for surface, mappings_at_surface in surfaces.items():
        canonical_set = sorted({r["canonical"] for r in mappings_at_surface})
        if len(canonical_set) < 2 and surface not in known:
            continue
        origins = {r["origin"] for r in mappings_at_surface}
        kind = "CROSS_RESOURCE" if len(origins) > 1 else "WITHIN_" + next(iter(origins))
        for r in mappings_at_surface:
            r["collision_status"] = kind
            r["competing_targets"] = canonical_set
            r["disposition_reasons"].append("EXACT_COLLISION_HOLD")
            if r["technical_status"] not in {"DISABLED", "NOT_APPLICABLE"}:
                r["technical_status"] = "HOLD"
            r["pending_contextual_validation"] = "NOT_QUEUED"
        collisions.append(dict(surface=surface, collision_kind=kind, canonical_targets=canonical_set,
            mappings=[{k: r[k] for k in ("canonical", "target_id", "origin", "subtype", "operator_profile",
                                       "variant", "original_decision", "technical_status")}
                      for r in mappings_at_surface],
            final_guard="HOLD_AFFECTED_MAPPINGS; DISABLED_REMAINS_DISABLED",
            domain=a["collision_domain"]))
    return rows, collisions


def screen_obf53_variants(config_path=DEFAULT_CONFIG):
    _, a, a35, provenance = load_obf53_resource(config_path)
    rows, collisions = _inventory(a, a35)
    result = pd.DataFrame(rows)
    result.attrs.update(obf53_provenance=provenance, collision_audit=collisions)
    return result


def _context_negative(a, sid, text, start, end, canonical, subtype, form):
    """Preserve known negative occurrences without borrowing positive clearance.

    Source identity blocks that mapping in the same source even if text changed;
    exact text+offset also catches renamed copies of historical evidence.
    """
    return [r["occurrence_id"] for r in a["OBF18_contextual_decisions"]
            if r["target"] == canonical and r["subtype"] == subtype
            and _key(r["variant"]) == _key(form) and r["final_decision"] != "eligible"
            and (sid == r["source_id"] or
                 (normalize_nfc(r["final_canonical"]) == text
                  and (int(r["start_char"]), int(r["end_char"])) == (start, end)))]


def detect_obf53_candidates(df, *, config_path=DEFAULT_CONFIG, text_col="canonical_draft",
                            source_id_col="source_id", label_col="label"):
    """Common positional records plus explicit technical-only lifecycle columns.

    No sampling, position selection, Human approval or benchmark execution.
    Zero-variant HOLD/disabled records never contribute technical eligibility.
    """
    validate_sources(df, text_col=text_col, source_id_col=source_id_col, label_col=label_col)
    _, a, a35, provenance = load_obf53_resource(config_path)
    inventory, collisions = _inventory(a, a35)
    by_pair = defaultdict(list)
    for r in inventory:
        by_pair[(_key(r["canonical"]), r["subtype"])].append(r)
    targets = {_key(r["canonical"]): r for r in a["targets"]}
    mappings = load_obfuscation_leet_config().symbol_mappings
    records = []
    for sid, raw, label in df[[source_id_col, text_col, label_col]].itertuples(index=False, name=None):
        if pd.isna(raw) or not raw.strip():
            continue
        text = normalize_nfc(raw)
        excluded = excluded_special_token_spans(text)
        for start, end in token_spans(text):
            token = text[start:end]
            t = targets.get(_key(token))
            if t is None or overlaps_excluded_span(start, end, excluded):
                continue
            for subtype in SUBTYPES:
                sealed = by_pair[(_key(token), subtype)]
                if sealed[0]["technical_status"] == "NOT_APPLICABLE":
                    continue
                # No execution of an explicitly disabled OBF35 subtype. The
                # historical trace remains in the inventory for audit only.
                disabled35 = t["origin"] == "OBF35" and sealed[0]["original_decision"] == "NOT_SUITABLE"
                actual = [] if disabled35 else _forms(token, subtype, t["operator_profile"], mappings)
                if not disabled35:
                    _require(list(map(_key, actual)) == [_key(r["variant"]) for r in sealed]
                             and len(actual) == len(set(actual)), "OBF53 actual surface/oracle drift")
                details = []
                for index, sealed_row in enumerate(sealed):
                    row = dict(sealed_row, disposition_reasons=list(sealed_row["disposition_reasons"]))
                    row["generated_surface"] = None if disabled35 else actual[index]
                    if t["origin"] == "OBF18" and row["technical_status"] == ACTIVE:
                        negatives = _context_negative(a, sid, text, start, end, t["canonical"], subtype, actual[index])
                        if negatives:
                            row.update(technical_status="HOLD", pending_contextual_validation="NOT_QUEUED",
                                       historical_negative_occurrence_ids=negatives)
                            row["disposition_reasons"].append("HISTORICAL_OCCURRENCE_NEGATIVE")
                    details.append(row)
                usable = [r["generated_surface"] for r in details if r["technical_status"] == ACTIVE]
                _require(all(s in actual for s in usable), "OBF53 ungenerated active form")
                status = ACTIVE if usable else "DISABLED" if all(r["technical_status"] == "DISABLED" for r in details) else "HOLD"
                context = "PENDING_STAGE_J" if usable else "NOT_QUEUED"
                note = dict(scope="OBF53_PRERELEASE_TECHNICAL_ONLY", variant_dispositions=details,
                    target_id=t["target_id"], resource_origin=t["origin"], operator_profile=t["operator_profile"],
                    original_input_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                    offset_domain="NFC_PYTHON_CODEPOINTS_HALF_OPEN", resource_sha256=provenance["resource_sha256"],
                    candidate_output_sentences=[text[:start] + s + text[end:] for s in usable],
                    contextual_validation=context, human_contextual_approved=False,
                    official_benchmark_eligible=False, release_authorized=False, complete_certification="PIN_BLOCKED")
                records.append(dict(source_id=sid, canonical_text=text, label=label, phenomenon="obfuscation",
                    subtype=subtype, position_id=make_position_id(sid, "obfuscation", "", start, end),
                    start_char=start, end_char=end, canonical_unit=token,
                    candidate_variants=json.dumps(usable, ensure_ascii=False), num_candidate_variants=len(usable),
                    rule_id="OBF53_PRERELEASE_" + subtype, eligibility_status="candidate",
                    reason_code=status, review_note=json.dumps(note, ensure_ascii=False), config_version="v4",
                    target_id=t["target_id"], canonical_target=t["canonical"], resource_origin=t["origin"],
                    origin_version=t["target_lifecycle"], operator_profile=t["operator_profile"],
                    technical_disposition=status, contextual_validation=context,
                    human_contextual_approved=False, official_benchmark_eligible=False))
    frame = pd.DataFrame(records, columns=CANDIDATE_COLUMNS + EXTRA_COLUMNS)
    frame.attrs.update(obf53_provenance=provenance, collision_audit=collisions)
    return frame
