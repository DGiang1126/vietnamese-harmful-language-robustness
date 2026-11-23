"""Read-only pre-coverage QA and diagnostic eligibility for C5 canonical TRAIN."""

from __future__ import annotations

import json
import re
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from src.data import c5_train_candidates as c5
from src.eligibility import spacing_structural_v2 as spacing
from src.eligibility.candidate_utils import (
    excluded_special_token_spans, overlaps_excluded_span, token_spans,
)
from src.eligibility.elongation_detector import detect_elongation_candidates, load_elongation_targets
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.obfuscation_detector import detect_obfuscation_candidates, load_obfuscation_target_config
from src.eligibility.spacing_detector import detect_spacing_candidates, load_spacing_configs

KS = (1, 2, 3)
CAP = 2
TONE = frozenset("\u0300\u0301\u0303\u0309\u0323")
FULL_REQUIRED = {
    "id", "smalllex_id", "smalllex_file", "input", "output", "free_text", "label",
    "split", "vihsd_id", "match_status", "match_method", "match_count", "candidate_ids",
    "input_raw_json", "output_raw_json", "label_method", "label_source_id", "label_normalized_text",
}
SIMPLE_REQUIRED = {"id", "free_text", "label", "smallex_normalized_text", "label_normalized_text"}


def audit_sources(full, simple, train, dev, test, external):
    by_id = {row["id"]: row for row in simple}
    full_ids = {row["id"] for row in full}
    if len(by_id) != len(simple) or len(full_ids) != len(full) or set(by_id) != full_ids:
        raise ValueError("Full/simple source rows must match one-to-one by id")
    external_by_id = {str(row["id"]): row for row in external}
    if len(external_by_id) != len(external):
        raise ValueError("Duplicate Small-LexNorm upstream ID")
    refs = {
        name: (c5.text_index(rows, str), c5.text_index(rows, c5.technical_text))
        for name, rows in (("DEV", dev), ("TEST", test))
    }
    rows = []
    for item in full:
        paired = by_id[item["id"]]
        fields = ("free_text", "label", "label_normalized_text")
        if any(paired[k] != item[k] for k in fields) or paired["smallex_normalized_text"] != item["output"]:
            raise ValueError(f"Simple/full projection mismatch at id {item['id']}")
        match = re.fullmatch(r"Train:([1-9][0-9]*)", item["vihsd_id"])
        if not match or int(match[1]) > len(train):
            raise ValueError(f"Invalid C1 TRAIN ordinal at id {item['id']}")
        index = int(match[1]) - 1
        original, label = item["free_text"], int(item["label"])
        if (train[index] != [index, original, label] or item["split"] != "Train"
                or item["label_source_id"] != item["vihsd_id"]
                or item["match_status"] != "MATCH_UNIQUE" or item["match_count"] != "1"
                or json.loads(item["candidate_ids"]) != [item["vihsd_id"]]):
            raise ValueError(f"C1 source alignment mismatch at id {item['id']}")
        canonical = item["label_normalized_text"]
        external_row = external_by_id.get(item["smalllex_id"])
        if (not external_row or item["smalllex_file"] != "train_data.json"
                or any(json.loads(item[f"{key}_raw_json"]) != external_row[key] for key in ("input", "output"))
                or " ".join(external_row["output"]) != item["output"]):
            raise ValueError(f"Small-LexNorm source trace mismatch at id {item['id']}")
        upstream_text = " ".join(external_row["input"])
        restored = item["label_method"] == "TRAIN_ORIGINAL"
        expected_input = original if restored else upstream_text
        if item["input"] != expected_input or restored != (item["match_method"] == "RESTORED_SOURCE_TEXT"):
            raise ValueError(f"Unexplained Small-LexNorm input mismatch at id {item['id']}")
        flags = []
        if restored:
            flags.append("TRAIN_ORIGINAL_RESTORED_TEXT_REVIEW")
        if item["match_method"] == "CANONICAL_SELECTION":
            flags.append("CANONICAL_SELECTION_ALIGNMENT_REVIEW")
        if canonical == original:
            flags.append("CANONICAL_EQUALS_RAW_REVIEW")
        if re.findall(r"\d+", original) != re.findall(r"\d+", canonical):
            flags.append("NUMERIC_SEQUENCES_CHANGED")
        matches = []
        for basis, text in (("RAW", original), ("CANONICAL", canonical)):
            scan = c5.technical_text(text)
            for split, (exact, technical) in refs.items():
                exact_ids = {i for i, _ in exact.get(text, ())}
                for target, _ in technical.get(scan, ()):
                    matches.append({
                        "basis": basis, "split": split,
                        "source_id": f"{split.lower()}_{target:06d}",
                        "method": "EXACT" if target in exact_ids else "TECHNICAL_ONLY",
                    })
        rows.append(dict(
            source_id=f"train_{index:06d}", source_row_index=index, supplied_id=item["id"],
            vihsd_id=item["vihsd_id"], smalllex_id=item["smalllex_id"], label_id=label, split="TRAIN",
            original_text=original, canonical=canonical, canonical_sha256=c5.sha(canonical.encode("utf-8")),
            source_hash=c5.sha(c5.compact([index, original, label]).encode("utf-8")),
            match_method=item["match_method"], label_method=item["label_method"],
            input_differs_from_upstream=upstream_text != item["input"],
            canonical_differs_from_upstream_output=canonical != item["output"],
            source_identity_status="VERIFIED", canonical_review_status="PROVISIONAL",
            overlap_targets=matches, collision_members={}, flags=flags,
        ))

    for key, value in (
        ("SOURCE_ID_DUPLICATE", lambda row: row["source_id"]),
        ("SMALLLEX_ID_DUPLICATE", lambda row: row["smalllex_id"]),
        ("RAW_TEXT_DUPLICATE", lambda row: c5.technical_text(row["original_text"])),
        ("CANONICAL_COLLISION", lambda row: c5.technical_text(row["canonical"])),
    ):
        groups = defaultdict(list)
        for row in rows:
            groups[value(row)].append(row)
        for group in groups.values():
            if len(group) < 2:
                continue
            members = [{"source_id": row["source_id"], "supplied_id": row["supplied_id"],
                        "label_id": row["label_id"]} for row in group]
            conflict = len({row["label_id"] for row in group}) > 1
            for row in group:
                row["collision_members"][key] = members
                row["flags"].append(key)
                if conflict and "LABEL_CONFLICT" not in row["flags"]:
                    row["flags"].append("LABEL_CONFLICT")
    for row in rows:
        if not c5.technical_text(row["canonical"]):
            row["flags"].append("EMPTY_CANONICAL")
        if row["overlap_targets"]:
            row["disposition"] = "EXCLUDE"
            row["flags"].append("FROZEN_DEV_TEST_OVERLAP")
        elif row["collision_members"] or "EMPTY_CANONICAL" in row["flags"]:
            row["disposition"] = "HOLD_SOURCE"
        else:
            row["disposition"] = "DIAGNOSTIC_ONLY"
    return rows


RESOURCE_RULES = {
    "teencode": "TC_V4",
    "abbreviation": "ABB_V4",
    "keyboard_error": "KEYBOARD_RULEBOOK_V1",
    "elongation": "EL51_V2",
    "missing_diacritics": "MD_RULEBOOK_V1",
    "obfuscation": "OBF_V2_M9E_REFINED",
}
STRUCTURAL = {"KEYBOARD_RULEBOOK_V1", "MD_RULEBOOK_V1", "SPACING_SPLIT_V2"}


def tone_signature(text: str) -> tuple:
    chars = unicodedata.normalize("NFD", text.casefold())
    return ("".join(ch for ch in chars if ch not in TONE), tuple(sorted(ch for ch in chars if ch in TONE)))


def alias_hits(text, known):
    """Suggest exact tone-relocation equivalents. Do not project replacements."""
    excluded = excluded_special_token_spans(text)
    for start, end in token_spans(text):
        if overlaps_excluded_span(start, end, excluded):
            continue
        surface = text[start:end]
        candidates = known.get(tone_signature(surface), ())
        for phenomenon, target in candidates:
            if surface.casefold() != target.casefold():
                yield phenomenon, dict(start=start, end=end, surface=surface, target=target,
                                       reason="TONE_RELOCATION_REVIEW_ONLY")


def detection(rows, root: Path):
    config = root / "configs/perturbations"
    rules = [rule for ph in ("teencode", "abbreviation") for rule in load_mapping_rules(config / f"{ph}.yaml")]
    known = defaultdict(set)
    for ph, targets in (
        ("teencode", [r.canonical for r in rules if r.phenomenon == "teencode"]),
        ("abbreviation", [r.canonical for r in rules if r.phenomenon == "abbreviation"]),
        ("elongation", load_elongation_targets(config / "elongation_targets.yaml").targets),
        ("obfuscation", load_obfuscation_target_config(config / "obfuscation_targets_v2.yaml").approved_targets),
        ("spacing_manipulation", [" ".join(parts) for parts in load_spacing_configs().merge_spans]),
    ):
        for target in targets:
            if " " not in target:
                known[tone_signature(target)].add((ph, target))
    known = {key: sorted(values) for key, values in known.items()}

    sources = {row["source_id"]: c5.normalize_nfc(row["canonical"]) for row in rows
               if row["disposition"] == "DIAGNOSTIC_ONLY"}
    frame = pd.DataFrame(
        [(row["source_id"], sources[row["source_id"]], row["label_id"]) for row in rows
         if row["source_id"] in sources],
        columns=["source_id", "text", "label"],
    )
    options = {"text_col": "text"}
    detectors = (
        detect_mapping_candidates(frame, rules, **options),
        detect_keyboard_candidates(frame, **options),
        detect_elongation_candidates(frame, config_path=config / "elongation_targets.yaml", **options),
        detect_missing_diacritics_candidates(frame, **options),
        detect_obfuscation_candidates(
            frame, mode="v2", mask_policy="m9e_refined",
            config_path=config / "obfuscation_substitution.yaml",
            target_config_path=config / "obfuscation_targets_v2.yaml", **options,
        ),
        detect_spacing_candidates(frame, **options),
    )
    findings = defaultdict(list)
    aliases = defaultdict(list)
    for detector in detectors:
        for hit in detector.itertuples(index=False):
            sid, ph = hit.source_id, hit.phenomenon
            if ph == "spacing_manipulation" and hit.subtype != "MERGE":
                continue
            start, end = hit.start_char, hit.end_char
            if (hit.canonical_text != sources[sid] or not 0 <= start < end <= len(sources[sid])
                    or hit.canonical_unit != sources[sid][start:end]):
                raise ValueError(f"Detector offset/identity mismatch: {sid} {ph}")
            alternatives = json.loads(hit.candidate_variants)
            replacements = sorted(set(v for v in alternatives if v != hit.canonical_unit))
            resource = RESOURCE_RULES.get(ph, "SPACING_MERGE_V1")
            why = []
            mappings = []
            if ph in {"teencode", "abbreviation"}:
                note = json.loads(hit.review_note)
                mappings = [
                    {"mapping_id": m["mapping_id"], "origin": m["origin"], "replacement": m["surface"]}
                    for m in note["lexical_identities"]
                ]
                if note["emission_status"] in {"CASE_PENDING", "HOLD_CASE_ONLY"}:
                    why.append(note["emission_status"])
                    for target in sorted({m["canonical"] for m in note["lexical_identities"]}):
                        if target != hit.canonical_unit and target.casefold().split() == hit.canonical_unit.casefold().split():
                            aliases[sid, ph].append(dict(start=start, end=end, surface=hit.canonical_unit,
                                target=target, reason="CASE_OR_WHITESPACE_REVIEW_ONLY"))
            if hit.review_note.startswith("FINAL_BASE_REPEAT_AMBIGUOUS:"):
                why.append("FINAL_BASE_REPEAT_AMBIGUOUS")
                replacements = []
            if not replacements:
                why.append("NO_MECHANICALLY_ADMITTED_REPLACEMENT")
            findings[sid, ph].append(dict(
                start=start, end=end, rule_id=hit.rule_id, subtype=hit.subtype,
                resource=resource, version=hit.config_version, replacements=replacements,
                mappings=mappings, holds=why,
            ))
    for sid, text, label in frame.itertuples(index=False, name=None):
        for position in spacing.detect_split_candidates(spacing.CandidateSource(sid, text, label)).positions:
            findings[sid, "spacing_manipulation"].append(dict(
                start=position.span[0], end=position.span[1], rule_id="SPC_SPLIT_TOKEN", subtype="SPLIT",
                resource="SPACING_SPLIT_V2", version=spacing.POLICY_VERSION,
                replacements=sorted({variant.replacement for variant in position.variants}), mappings=[], holds=[],
            ))
        for ph, alias in alias_hits(text, known):
            aliases[sid, ph].append(alias)
    return findings, aliases


def count_recipes(positions: list) -> dict:
    """Count distinct non-overlapping edit recipes, saturated at two per k and profile."""
    by_track = defaultdict(lambda: defaultdict(set))
    for hit in positions:
        if hit["replacements"]:
            by_track[hit["subtype"]][hit["start"], hit["end"]].update(hit["replacements"])
    profiles = {}
    for track, spans in sorted(by_track.items()):
        ordered = sorted(spans, key=lambda span: (span[1], span[0]))
        ends = [end for _, end in ordered]
        dp = [[1, 0, 0, 0]]
        for i, (start, end) in enumerate(ordered):
            compatible = dp[bisect_right(ends, start, hi=i)]
            previous = dp[-1]
            dp.append([1, *(min(CAP, previous[k] + len(spans[start, end]) * compatible[k - 1]) for k in KS)])
        profiles[track or "DEFAULT"] = {"E": len(spans), "caps": {k: dp[-1][k] for k in KS}}
    return profiles


def apportion(total: int, weights: dict) -> dict:
    denominator = sum(weights.values())
    if not denominator:
        return dict.fromkeys(weights, 0)
    allocations = {key: total * weight // denominator for key, weight in weights.items()}
    order = sorted(weights, key=lambda key: (-(total * weights[key] % denominator), key))
    for key in order[:total - sum(allocations.values())]:
        allocations[key] += 1
    return allocations


def quota_capacity(source_caps: list[dict], quotas: dict) -> int:
    """Max-flow min-cut for three k cells with a shared two-per-source cap."""
    return min(
        sum(quotas[k] for k in KS if k not in subset)
        + sum(min(CAP, sum(source[k] for k in subset)) for source in source_caps)
        for mask in range(8) for subset in [{k for i, k in enumerate(KS) if mask & (1 << i)}]
    )


def budgets(n: int, train_labels: dict, groups: dict) -> list:
    results = []
    for pct in (25, 50):
        total = (n * pct + 99) // 100
        remaining = apportion(total, train_labels)
        k_totals = apportion(total, {1: 60, 2: 30, 3: 10})
        quotas = {label: {} for label in train_labels}
        for k in KS:
            per_label = apportion(k_totals[k], remaining)
            for label, count in per_label.items():
                quotas[label][k] = count
                remaining[label] -= count
        detailed = []
        for label, target in quotas.items():
            caps = groups.get(label, ())
            placeable = quota_capacity(caps, target)
            per_k = {k: sum(src[k] for src in caps) for k in KS}
            detailed.append(dict(
                label_id=label, target=sum(target.values()), k_quotas=target, k_caps_summed=per_k,
                quota_reachable_diagnostic_recipes=placeable,
                diagnostic_shortfall=sum(target.values()) - placeable,
                min_additional_sources_at_cap_2=(sum(target.values()) - placeable + 1) // 2,
            ))
        results.append(dict(
            percentage=pct, denominator=n, goal=total, global_k_quotas=k_totals,
            quota_reachable_diagnostic_recipes=sum(r["quota_reachable_diagnostic_recipes"] for r in detailed),
            verified_capacity=0, labels=detailed,
        ))
    return results
