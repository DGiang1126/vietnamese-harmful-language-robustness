"""Candidate-only Stage F/G lineage and audit; no sampling or Builder bridge."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pandas as pd
import yaml

from .candidate_utils import CANDIDATE_COLUMNS, is_grapheme_boundary, make_position_id, normalize_nfc
from .tc_abb_release import (
    SYNTHETIC, authorize_run, canonical_bytes, checked_ref, emit_tc_abb,
    load_released_package, nfc_boundaries, require, sha256,
)
from .mapping_detector import _UniqueKeyLoader

PHENOMENA = ("teencode", "abbreviation", "missing_diacritics", "keyboard_error",
             "elongation", "obfuscation", "spacing_manipulation")
LABELS = ("CLEAN", "OFFENSIVE", "HATE")
CODE_FILES = (
    "src/eligibility/tc_abb_release.py", "src/eligibility/release_audit.py",
    "scripts/05_run_released_eligibility.py", "src/eligibility/candidate_utils.py",
    "src/eligibility/mapping_detector.py", "src/eligibility/missing_diacritics_detector.py",
    "src/eligibility/keyboard_detector.py", "src/eligibility/elongation_detector.py",
    "src/eligibility/obfuscation_detector.py", "src/eligibility/spacing_detector.py",
    "src/perturbations/keyboard.py", "src/perturbations/elongation.py",
    "src/perturbations/obfuscation.py", "src/perturbations/spacing.py",
)


def normalize_label(value):
    require(not isinstance(value, bool) and isinstance(value, (int, str)), "INVALID_LABEL")
    mapping = {0:"CLEAN", 1:"OFFENSIVE", 2:"HATE", "0":"CLEAN", "1":"OFFENSIVE", "2":"HATE",
               "CLEAN":"CLEAN", "OFFENSIVE":"OFFENSIVE", "HATE":"HATE"}
    require(value in mapping, "INVALID_LABEL", str(value))
    return mapping[value]


def population_ids_sha256(ids):
    return hashlib.sha256(canonical_bytes(sorted(ids))).hexdigest()


def validate_population(frame, a3):
    require(frame.columns.is_unique and {"source_id", "input_text", "label"} <= set(frame),
            "POPULATION_SCHEMA")
    require(all(isinstance(s, str) and s.strip() for s in frame.source_id) and
            not frame.source_id.duplicated().any(), "POPULATION_IDS")
    require(all(isinstance(s, str) for s in frame.input_text), "POPULATION_TEXT")
    require(isinstance(a3.get("source_count"), int) and not isinstance(a3["source_count"], bool) and
            len(frame) == a3["source_count"] and len(frame) > 0, "POPULATION_COUNT")
    require(population_ids_sha256(frame.source_id) == a3.get("population_ids_sha256"),
            "POPULATION_MEMBERSHIP")
    result = frame.copy(deep=True)
    result["original_label"] = result.label
    result["label"] = result.label.map(normalize_label)
    return result


def validate_profile(run):
    profile = run.profile
    require(profile.get("schema") == "g2-fg-profile-v1" and profile.get("version") == "v1",
            "PROFILE_SCHEMA")
    require(profile.get("execution_scope") == (SYNTHETIC if run.package.qa_only else "OFFICIAL_F_G"),
            "PROFILE_SCOPE")
    selection = profile.get("phenomena")
    require(isinstance(selection, list) and len(selection) == 7 and
            len(set(selection)) == 7 and set(selection) == set(PHENOMENA), "SEVEN_PHENOMENA_REQUIRED")
    operators = profile.get("operators")
    require(isinstance(operators, dict) and set(operators) == set(PHENOMENA), "PROFILE_OPERATORS")
    roles = {"teencode":{"mapping"}, "abbreviation":{"mapping"},
             "missing_diacritics":set(), "keyboard_error":set(), "elongation":{"target"},
             "obfuscation":{"leet","target"}, "spacing_manipulation":{"split","merge"}}
    resolved = {}
    for ph in PHENOMENA:
        operator = operators[ph]
        require(isinstance(operator, dict) and operator.get("mode") == ("v2" if ph in
                {"teencode","abbreviation","obfuscation"} else "v1"), "OPERATOR_MODE", ph)
        configs = operator.get("configs")
        require(isinstance(configs, dict) and set(configs) == roles[ph], "PROFILE_CONFIG_ROLES", ph)
        resolved[ph] = {}
        for role, ref in configs.items():
            path = checked_ref(run.package.manifest_path.parent, ref)
            config = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
            expected = "provisional" if (ph,role) == ("obfuscation","target") else "frozen"
            version = "v2" if ph in {"teencode","abbreviation"} or (ph,role)==("obfuscation","target") else "v1"
            require(isinstance(config, dict) and config.get("status") == expected and
                    config.get("version") == version, "CONFIG_LIFECYCLE", ph + ":" + role)
            resolved[ph][role] = path
        if ph in {"teencode","abbreviation"}:
            require(configs["mapping"] == run.package.manifest["lexical_configs"][ph],
                    "LEXICAL_PROFILE_MISMATCH")
        if ph in {"missing_diacritics","keyboard_error"}:
            require(operator.get("rule_version") == "rules/" + ph + "/v1", "DETERMINISTIC_RULE_VERSION")
    obf = operators["obfuscation"]
    require(obf.get("mask_policy") == "m9e_refined" and obf.get("lifecycle") == "provisional" and
            profile.get("provisional_scope") == {"obfuscation":"CANDIDATE_DETECTION_ONLY"},
            "OBF_PROVISIONAL_SCOPE_REQUIRED")
    files = run.package.manifest["code"]["files"]
    names = [f.get("path") for f in files]
    require(len(names) == len(set(names)) and set(CODE_FILES) <= set(names), "COMPLETE_CODE_PINS_REQUIRED")
    return resolved


def validate_candidates(rows, population):
    sources = population.set_index("source_id")
    identities, positions = set(), {}
    for row in rows:
        require(set(CANDIDATE_COLUMNS) <= set(row), "CANDIDATE_SCHEMA")
        require(row["phenomenon"] in PHENOMENA and row["source_id"] in sources.index,
                "CANDIDATE_MEMBERSHIP")
        source = sources.loc[row["source_id"]]
        text = normalize_nfc(source.input_text)
        start, end = row["start_char"], row["end_char"]
        require(isinstance(start,int) and not isinstance(start,bool) and isinstance(end,int) and
                not isinstance(end,bool) and 0 <= start < end <= len(text) and
                is_grapheme_boundary(text,start) and is_grapheme_boundary(text,end), "CANDIDATE_OFFSETS")
        require(row["canonical_text"] == text and row["canonical_unit"] == text[start:end] and
                normalize_label(row["label"]) == source.label, "CANDIDATE_REFERENCE")
        _, bounds = nfc_boundaries(source.input_text)
        require(start in bounds and end in bounds and row.get("input_text") == source.input_text and
                row.get("input_start_char") == bounds[start] and row.get("input_end_char") == bounds[end] and
                row.get("input_start_byte_utf8") == len(source.input_text[:bounds[start]].encode("utf-8")) and
                row.get("input_end_byte_utf8") == len(source.input_text[:bounds[end]].encode("utf-8")),
                "ORIGINAL_OFFSET_LINEAGE")
        require(row["position_id"] == make_position_id(row["source_id"],row["phenomenon"],"",start,end),
                "PHYSICAL_POSITION_ID")
        key = row["position_id"], row["subtype"], row["rule_id"]
        require(key not in identities, "DUPLICATE_CANDIDATE")
        identities.add(key)
        position = (row["source_id"],row["phenomenon"],start,end,source.label)
        require(row["position_id"] not in positions or positions[row["position_id"]] == position,
                "CONFLICTING_PHYSICAL_POSITION")
        positions[row["position_id"]] = position
        require(row["eligibility_status"] == "candidate", "CONTEXTUAL_ELIGIBILITY_NOT_ESTABLISHED")
        for field,count in (("candidate_variants","num_candidate_variants"),
                            ("emitted_variants","emitted_variant_count")):
            try:
                values = json.loads(row[field])
            except (ValueError,TypeError) as error:
                raise ValueError("VARIANT_JSON: " + field) from error
            require(isinstance(values,list) and all(isinstance(v,str) and v for v in values) and
                    isinstance(row[count],int) and not isinstance(row[count],bool) and
                    len(values)==len(set(values)) and len(values)==row[count], "VARIANT_COUNT")
        sentences = json.loads(row.get("emitted_sentences", "null"))
        require(sentences == [source.input_text[:bounds[start]]+v+source.input_text[bounds[end]:]
                              for v in json.loads(row["emitted_variants"])], "DERIVED_SENTENCE_LINEAGE")


def audit_stage_g(rows, population):
    validate_candidates(rows,population)
    cells = []
    for ph in PHENOMENA:
        for label in LABELS:
            selected = [r for r in rows if r["phenomenon"]==ph and normalize_label(r["label"])==label]
            emitted = [r for r in selected if r["emitted_variant_count"]>0]
            cells.append({"phenomenon":ph,"label":label,
                "source_population":int((population.label==label).sum()),
                "matched_sources":len({r["source_id"] for r in selected}),
                "matched_positions":len({r["position_id"] for r in selected}),
                "matched_variants":len({(r["position_id"],v) for r in selected
                                         for v in json.loads(r["candidate_variants"])}),
                "emitted_sources":len({r["source_id"] for r in emitted}),
                "emitted_positions":len({r["position_id"] for r in emitted}),
                "emitted_variants":len({(r["position_id"],v) for r in emitted
                                         for v in json.loads(r["emitted_variants"])}),
                "human_contextual_eligible":"NOT_ESTABLISHED"})
    return pd.DataFrame(cells)


def build_stage_f(run):
    require(sha256(run.package.manifest_path)==run.package.manifest_sha256 and
            sha256(run.package.a2_path)==run.package.a2_sha256 and
            sha256(run.a3_path)==run.a3_sha256 and sha256(run.manual_path)==run.manual_sha256,
            "APPROVAL_BYTES_DRIFT")
    from .tc_abb_release import read_json
    profile_path = checked_ref(run.package.manifest_path.parent, run.package.manifest["profile"])
    require(run.a3 == read_json(run.a3_path) and run.profile == read_json(profile_path), "RUN_RECORD_DRIFT")
    # Re-run integrity checks immediately before detection, without treating them as authentication.
    package = load_released_package(run.package.manifest_path,run.package.a2_path,qa_only=run.package.qa_only)
    run = authorize_run(package,run.a3_path,run.manual_path,operator_confirmed=True,
                        code_root=run.code_root,code_commit=run.code_commit)
    configs = validate_profile(run)
    raw = pd.read_csv(run.input_path,dtype=str,keep_default_na=False)
    text_column = run.a3.get("text_column")
    require(isinstance(text_column,str) and text_column in raw.columns, "TEXT_COLUMN_REQUIRED")
    if text_column != "input_text":
        require("input_text" not in raw.columns, "AMBIGUOUS_TEXT_COLUMNS")
        raw = raw.rename(columns={text_column:"input_text"})
    population = validate_population(raw,run.a3)
    rows = emit_tc_abb(population,run)
    from .missing_diacritics_detector import detect_missing_diacritics_candidates
    from .keyboard_detector import detect_keyboard_candidates
    from .elongation_detector import detect_elongation_candidates
    from .obfuscation_detector import detect_obfuscation_candidates
    from .spacing_detector import detect_spacing_candidates
    calls = [lambda:detect_missing_diacritics_candidates(population,text_col="input_text"),
             lambda:detect_keyboard_candidates(population,text_col="input_text"),
             lambda:detect_elongation_candidates(population,text_col="input_text",
                                                config_path=configs["elongation"]["target"]),
             lambda:detect_obfuscation_candidates(population,text_col="input_text",mode="v2",
                 mask_policy="m9e_refined",config_path=configs["obfuscation"]["leet"],
                 target_config_path=configs["obfuscation"]["target"]),
             lambda:detect_spacing_candidates(population,text_col="input_text",
                 split_config_path=configs["spacing_manipulation"]["split"],
                 merge_config_path=configs["spacing_manipulation"]["merge"])]
    for call in calls:
        for row in call().to_dict("records"):
            variants = json.loads(row["candidate_variants"])
            row.update(emitted_variants=json.dumps(variants,ensure_ascii=False),
                       emitted_variant_count=len(variants),lexical_mapping_ids="[]",
                       pending_mapping_ids="[]",emission_status="TECHNICAL_CANDIDATE_EMISSION")
            rows.append(row)
    sources = population.set_index("source_id")
    for row in rows:
        source = sources.loc[row["source_id"]]
        _,bounds = nfc_boundaries(source.input_text)
        start,end = bounds[row["start_char"]],bounds[row["end_char"]]
        row.update(input_text=source.input_text,original_label=source.original_label,
            input_start_char=start,input_end_char=end,
            input_start_byte_utf8=len(source.input_text[:start].encode("utf-8")),
            input_end_byte_utf8=len(source.input_text[:end].encode("utf-8")),
            source_version=run.a3["source_version"],split_id=run.a3["split_id"],
            profile_sha256=run.profile_sha256,resource_manifest_sha256=run.package.manifest_sha256,
            code_commit=run.code_commit,run_id=run.a3["run_id"],
            execution_scope=SYNTHETIC if run.package.qa_only else "OFFICIAL_F_G",
            contextual_human_eligibility="NOT_ESTABLISHED",
            emitted_sentences=json.dumps([source.input_text[:start]+v+source.input_text[end:]
                for v in json.loads(row["emitted_variants"])],ensure_ascii=False))
    rows.sort(key=lambda r:(r["source_id"],r["phenomenon"],r["start_char"],r["end_char"],r["subtype"],r["rule_id"]))
    return rows,population,audit_stage_g(rows,population)


def run_fg(manifest_path,a2_path,a3_path,manual_path,*,operator_confirmed,code_root,code_commit,
           input_path,output_dir,qa_only=False):
    package = load_released_package(manifest_path,a2_path,qa_only=qa_only)
    run = authorize_run(package,a3_path,manual_path,operator_confirmed=operator_confirmed,
                        code_root=code_root,code_commit=code_commit)
    output = Path(output_dir).resolve()
    require(Path(input_path).resolve()==run.input_path, "INPUT_PATH_MISMATCH")
    require(Path(run.a3["output_dir"]).is_absolute() and output==Path(run.a3["output_dir"]).resolve(),
            "OUTPUT_APPROVAL_MISMATCH")
    require(not output.exists(), "OUTPUT_EXISTS")
    require(output.parent.is_dir(), "OUTPUT_PARENT_MISSING")
    if qa_only:
        require(not output.is_relative_to(Path(code_root).resolve()) and
                not package.manifest_path.is_relative_to(Path(code_root).resolve()), "QA_OUTSIDE_REPOSITORY_REQUIRED")
    rows,population,audit = build_stage_f(run)
    columns = CANDIDATE_COLUMNS + ["emitted_variants","emitted_variant_count","lexical_mapping_ids",
        "pending_mapping_ids","emission_status","input_text","original_label","input_start_char",
        "input_end_char","input_start_byte_utf8","input_end_byte_utf8","source_version","split_id",
        "profile_sha256","resource_manifest_sha256","code_commit","run_id","execution_scope",
        "contextual_human_eligibility","emitted_sentences"]
    candidates = pd.DataFrame(rows,columns=columns).to_csv(index=False,lineterminator="\n").encode("utf-8")
    audit_bytes = audit.to_csv(index=False,lineterminator="\n").encode("utf-8")
    receipt = {"schema":"g2-fg-output-v1","execution_scope":SYNTHETIC if qa_only else "OFFICIAL_F_G",
        "approval_semantics":"HUMAN_MANUALLY_CHECKED_NOT_CRYPTO_AUTHENTICATED",
        "run_id":run.a3["run_id"],"source_count":len(population),"matched_global_source_union":len({r["source_id"] for r in rows}),
        "emitted_global_source_union":len({r["source_id"] for r in rows if r["emitted_variant_count"]}),
        "human_contextual_eligible":"NOT_ESTABLISHED","code_commit":code_commit,
        "resource_manifest_sha256":package.manifest_sha256,"a2_sha256":package.a2_sha256,
        "a3_sha256":run.a3_sha256,"manual_check_sha256":run.manual_sha256,
        "input_sha256":sha256(run.input_path),"profile_sha256":run.profile_sha256,
        "obfuscation_lifecycle":"provisional","downstream_stage_J_or_builder_authority":False,
        "outputs":{"candidates.csv":hashlib.sha256(candidates).hexdigest(),
                   "audit.csv":hashlib.sha256(audit_bytes).hexdigest()}}
    payloads = {"candidates.csv":candidates,"audit.csv":audit_bytes,"run_manifest.json":canonical_bytes(receipt)}
    # Atomic directory reservation; immutable files; manifest is the final commit
    # marker. Interrupted bundles without a valid manifest are explicitly incomplete.
    output.mkdir(exist_ok=False)
    for name,payload in payloads.items():
        with (output/name).open("xb") as dest:
            dest.write(payload)
            dest.flush()
            os.fsync(dest.fileno())
    return receipt
