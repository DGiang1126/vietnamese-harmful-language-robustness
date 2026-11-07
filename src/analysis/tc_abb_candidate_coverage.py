"""Audit serialization of admitted TC/ABB alternatives; no occurrence approval.

Every preview consumes one detector parent and its existing literal projection.
This module does not select Part1 positions or call the official release emitter.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

from src.eligibility.candidate_utils import (
    validate_sources, normalize_nfc, excluded_special_token_spans,
    overlaps_excluded_span, is_grapheme_boundary,
)
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules, _compile_unit_pattern

SCOPE = "CANDIDATE_TECHNICAL_AUDIT_ONLY"
LABELS = {0: "CLEAN", 1: "OFFENSIVE", 2: "HATE",
          "CLEAN": "CLEAN", "OFFENSIVE": "OFFENSIVE", "HATE": "HATE"}
PREVIEW_COLUMNS = [
    "scenario", "resource_version", "authority_manifest_sha256", "source_id", "label",
    "phenomenon", "parent_position_id", "start_char_nfc", "end_char_nfc",
    "input_start_char", "input_end_char", "matched_original_surface", "variant_surface",
    "mapping_ids_json", "generated_variant_sentence", "preview_id", "scope",
    "human_contextual_eligible", "official_benchmark_authorized",
]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def dump_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                          encoding="utf-8", newline="\n")


def serialize_previews(sources, candidates, rules, scenario, *, text_col="canonical_draft"):
    """Validate existing projections and retain all contributing identity IDs."""
    validate_sources(sources, text_col=text_col, source_id_col="source_id", label_col="label")
    by_source = sources.set_index("source_id").to_dict("index")
    refs = {(r.config_version, r.authority_manifest_sha256) for r in rules}
    if len(refs) != 1 or any(r.config_status != "candidate" for r in rules):
        raise ValueError("Audit requires one verified candidate profile")
    version, authority_sha = next(iter(refs))
    rows, operations = [], set()
    for row in candidates.to_dict("records"):
        source = by_source[row["source_id"]]
        raw = source[text_col] if isinstance(source[text_col], str) else ""
        note = json.loads(row["review_note"])
        surfaces = json.loads(row["candidate_variants"])
        if (note["human_contextual_eligible"] is not False or note["release_authorized"] is not False
                or len(surfaces) != row["num_candidate_variants"] or len(surfaces) != len(set(surfaces))):
            raise ValueError("Invalid candidate alternatives/authority flags")
        start, end = note["input_start_char"], note["input_end_char"]
        if not (0 <= start < end <= len(raw)):
            raise ValueError("Invalid original input offsets")
        sentences = [raw[:start] + surface + raw[end:] for surface in surfaces]
        if sentences != note["derived_sentences"] or any(s == raw for s in sentences):
            raise ValueError("Projection reconstruction/no-op failure")
        for surface, sentence in zip(surfaces, sentences):
            ids = [p["mapping_id"] for p in note["lexical_identities"] if p["surface"] == surface]
            if not ids or len(ids) != len(set(ids)):
                raise ValueError("Missing or duplicate mapping provenance")
            operation = [scenario, row["source_id"], row["phenomenon"], row["position_id"], surface]
            preview_id = hashlib.sha256(canonical_json(operation).encode("utf-8")).hexdigest()
            if preview_id in operations:
                raise ValueError("Duplicate preview operation")
            operations.add(preview_id)
            rows.append(dict(zip(PREVIEW_COLUMNS, [
                scenario, version, authority_sha, row["source_id"], LABELS[source["label"]],
                row["phenomenon"], row["position_id"], row["start_char"], row["end_char"], start, end,
                raw[start:end], surface, canonical_json(ids), sentence, preview_id, SCOPE, False, False,
            ])))
    return pd.DataFrame(rows, columns=PREVIEW_COLUMNS)


def validate_readback(path, expected, sources, *, text_col="canonical_draft"):
    actual = pd.read_csv(path, dtype=str, keep_default_na=False)
    # CSV round trip must preserve each field, including Unicode and embedded newlines.
    if list(actual) != PREVIEW_COLUMNS or actual.to_dict("records") != expected.astype(str).to_dict("records"):
        raise ValueError("Serialized preview read-back mismatch")
    by_source = sources.set_index("source_id")[text_col].to_dict()
    for r in actual.to_dict("records"):
        raw = by_source[r["source_id"]]; start, end = int(r["input_start_char"]), int(r["input_end_char"])
        if (raw[start:end] != r["matched_original_surface"] or
                raw[:start] + r["variant_surface"] + raw[end:] != r["generated_variant_sentence"]):
            raise ValueError("Serialized original-span reconstruction failure")
    return actual


def source_sets(frame, *, preview=False):
    return {ph: set(frame.loc[frame.phenomenon == ph, "source_id"]) for ph in ("teencode", "abbreviation")}


def guard_diagnostics(sources, rules, *, text_col="canonical_draft"):
    """Characterize rejected discoveries using the same unchanged detector guards."""
    rows = []
    for source in sources.to_dict("records"):
        raw = source[text_col]
        text = normalize_nfc(raw) if isinstance(raw, str) else ""
        excluded = excluded_special_token_spans(text)
        for rule in rules:
            for match in _compile_unit_pattern(rule.canonical).finditer(text):
                start, end = match.span(1)
                reasons = []
                if overlaps_excluded_span(start, end, excluded):
                    reasons.append("SPECIAL_TOKEN_EXCLUDED")
                if not all(is_grapheme_boundary(text, offset) for offset in (start,end)):
                    reasons.append("GRAPHEME_BOUNDARY_EXCLUDED")
                for reason in reasons:
                    rows.append(dict(source_id=source['source_id'],label=LABELS[source['label']],
                        phenomenon=rule.phenomenon,canonical=rule.canonical,start_char=start,end_char=end,reason=reason))
    return pd.DataFrame(rows,columns=['source_id','label','phenomenon','canonical','start_char','end_char','reason'])


def summarize(sources, candidates, previews):
    records = candidates.to_dict("records")
    usable = candidates[candidates.num_candidate_variants > 0]
    result = {"scope": SCOPE, "contextual_validation": "NOT_ASSESSED", "by_label": {}}
    for label in ["ALL", "CLEAN", "OFFENSIVE", "HATE"]:
        population = {r.source_id for r in sources.itertuples() if label == "ALL" or LABELS[r.label] == label}
        c = candidates[candidates.source_id.isin(population)]
        u = usable[usable.source_id.isin(population)]
        p = previews[previews.source_id.isin(population)]
        entry = {"population": len(population), "phenomena": {}, "overlap": {}}
        for ph in ("teencode", "abbreviation"):
            cr = c[c.phenomenon == ph]; ur = u[u.phenomenon == ph]; pr = p[p.phenomenon == ph]
            entry["phenomena"][ph] = dict(
                lexical_sources=cr.source_id.nunique(), lexical_positions=cr.position_id.nunique(),
                admissible_sources=ur.source_id.nunique(), admissible_positions=ur.position_id.nunique(),
                zero_usable_positions=len(cr) - len(ur), usable_surfaces=int(cr.num_candidate_variants.sum()),
                usable_per_identity=sum(x["surface"] is not None for note in cr.review_note
                                        for x in json.loads(note)["lexical_identities"]),
                serialized_previews=len(pr), serialized_sources=pr.source_id.nunique())
        for layer, frame in [("lexical", c), ("admissible", u), ("serialized", p)]:
            sets = source_sets(frame); t, a = sets["teencode"], sets["abbreviation"]
            entry["overlap"][layer] = dict(tc_only=len(t-a), abb_only=len(a-t), intersection=len(t&a), union=len(t|a),
                                          no_match=len(population-(t|a)))
        result["by_label"][label] = entry
    result["non_emission"] = dict(
        zero_usable_by_reason=candidates[candidates.num_candidate_variants == 0].reason_code.value_counts().to_dict(),
        partially_pending_with_usable=int(((candidates.num_candidate_variants > 0) &
                                          (candidates.reason_code == "CANDIDATE_CASE_PENDING")).sum()),
        pending_identity_alternatives=sum(x["surface"] is None for r in records
                                         for x in json.loads(r["review_note"])["lexical_identities"]),
        empty_sources=sum(not isinstance(x, str) or not x for x in sources.canonical_draft),
        contextual_validation="NOT_ASSESSED; all occurrences await Stage I/J",
        invalid_resource_or_source_drift="FAIL_CLOSED; no successful receipt on error",
        serialization_failures=0)
    return result


def audit_profile(sources, config_paths, scenario, output, *, text_col="canonical_draft"):
    output = Path(output); output.mkdir(parents=True, exist_ok=False)
    rules = [r for path in config_paths for r in load_mapping_rules(path)]
    if {r.phenomenon for r in rules} != {"teencode", "abbreviation"}:
        raise ValueError("Audit requires both TC and ABB")
    candidates = detect_mapping_candidates(sources, rules, text_col=text_col)
    previews = serialize_previews(sources, candidates, rules, scenario, text_col=text_col)
    candidates.to_csv(output/"candidates.csv", index=False, lineterminator="\n")
    previews.to_csv(output/"previews.csv", index=False, lineterminator="\n")
    reopened = validate_readback(output/"previews.csv", previews, sources, text_col=text_col)
    counts = summarize(sources, candidates, previews)
    guards = guard_diagnostics(sources, rules, text_col=text_col)
    guards.to_csv(output/"guard_exclusions.csv", index=False, lineterminator="\n")
    counts["non_emission"]["guard_excluded_discoveries"] = guards.reason.value_counts().to_dict()
    matched = source_sets(candidates)
    misses = sources[~sources.source_id.isin(matched['teencode'] | matched['abbreviation'])][['source_id','label']].copy()
    misses['reason'] = 'NO_RETAINED_LEXICAL_MATCH'
    misses.to_csv(output/"lexical_miss_sources.csv",index=False,lineterminator="\n")
    duplicates = previews[previews.duplicated("generated_variant_sentence", keep=False)]
    duplicates.to_csv(output/"duplicate_outputs.csv", index=False, lineterminator="\n")
    cross_label = duplicates.groupby("generated_variant_sentence").label.nunique()
    counts["duplicates"] = dict(rows_in_repeated_output_groups=len(duplicates),
        repeated_output_groups=duplicates.generated_variant_sentence.nunique(),
        repeated_rows_beyond_first=int(previews.duplicated("generated_variant_sentence").sum()),
        cross_label_output_groups=int((cross_label > 1).sum()),
        disposition="Retained with lineage; cross-label groups require future contextual review")
    failures = candidates[candidates.num_candidate_variants == 0]
    failures.to_csv(output/"zero_usable_positions.csv", index=False, lineterminator="\n")
    dump_json(output/"counts.json", counts)
    receipt = dict(scope=SCOPE, resource_pins=[dict(path=str(Path(p).resolve()),sha256=sha256(p)) for p in config_paths],
        authority_manifest=dict(path=rules[0].authority_manifest_path,sha256=rules[0].authority_manifest_sha256),
        resource_version=rules[0].config_version, written_reopened_preview_rows=len(reopened),
        outputs={p.name:sha256(p) for p in sorted(output.iterdir()) if p.is_file()},
        human_contextual_eligible=False, official_benchmark_authorized=False, release_authorized=False)
    dump_json(output/"receipt.json", receipt)  # Commit marker, only after validation.
    return counts, candidates, previews
