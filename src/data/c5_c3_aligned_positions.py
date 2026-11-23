"""Bind native C3 detectors and condition-specific geometry for C5."""

from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from hashlib import file_digest
import json
from pathlib import Path
import re
import shutil
import unicodedata as unicode

import pandas as pd

from src.data import c5_c3_aligned as method, c5_phase2
from src.data.c5b_coverage import coordinate_map
from src.eligibility import spacing_structural_v2 as spacing
from src.eligibility.candidate_utils import (
    excluded_special_token_spans, overlaps_excluded_span, token_spans,
)
from src.eligibility.elongation_detector import detect_elongation_candidates, load_elongation_targets
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import detect_mapping_candidates
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates

ARCHIVE = Path("C:/Users/pc/Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT")
RUNTIME = Path("C:/Users/pc/Downloads/task_07_11/G2_SPACING_STRUCTURAL_V2_FOLLOWUP/runtime/vncorenlp")
JAVA = Path("C:/Program Files/Eclipse Adoptium/jdk-17.0.21.9-hotspot/bin/java.exe")
D4_PINS = {
    "VnCoreNLP-1.2.jar": "9e2811cdbc2ddfc71d04be5dc36e185c88dcd1ad4d5d69e4ff2e1369dccf7793",
    "models/wordsegmenter/wordsegmenter.rdr": "9e62f96bd93e37a24f364238e8d8ae986fa5dad6dbc9f4eae622ab3651b7fa06",
    "models/wordsegmenter/vi-vocab": "0a47c5b55bbce163029d37730a67b9479740388695c29c106c112b815613eaa5",
}
JAVA_SHA = "1db37e7021f8fecc0e0cd6de5ee6f0c4fe403f28a55c0691a3812139724d0330"
RULE_PINS = {
    "configs/perturbations/teencode_v8_candidate.yaml": "9e0a683eceb97912e03f2f3441b5153a7e3bd76390774211673f8203e0fa57ef",
    "configs/perturbations/abbreviation_v8_candidate.yaml": "d86070b62a803d330e6908dfa9f75fd7cc3bf87bee28c2062ddd1c8f83f838a0",
    "data/manifests/g2/tc_abb_candidate_authority_v8.json": "f511b7f2c1239e346a5a464eef61c9d912a849dab506ddd45d842949ee5f89c2",
    "configs/perturbations/obfuscation_targets_v7_candidate.yaml": "2455553b1fca8ad9d6761bb7ff8ac41c4f874bc7f6fd132e28bbde660f991c99",
    "configs/perturbations/elongation_targets.yaml": "e809eb3518ac3139aad727744bf83fb763fb4ee3ac1b962d517a3a810afb282f",
    "configs/perturbations/obfuscation_substitution.yaml": "8383c48a59965b6aaabc531d99f96c2e566a7952feafc62dbbd83b14e704f836",
}
MERGE_GUARDS = ("PUNCTUATION_ADJACENT", "PROTECTED_SPAN_TOUCH_OR_TOKEN_JOIN",
                "JOIN_CREATES_PROTECTED_TOKEN", "UNSAFE_UNICODE_CONTROL",
                "UNSAFE_TOKEN_JOIN_EDGE", "UNSAFE_GRAPHEME_SEAM")
TERMINAL = "EL_GENERAL_REPEAT_ORIGINAL_FINAL_GRAPHEME_PLUS3"
_NONSPACE = re.compile(r"\S+")
_OBF_TRACK = "OBF_v7"
_LEXICAL_TRACKS = {"teencode": "teencode_v8", "abbreviation": "abbreviation_v8"}
_TOKEN_TRACKS = {"keyboard_error": "keyboard_v1", "missing_diacritics": "missing_diacritics_v1",
                 "elongation": "EL51"}


def verify_pin(path, expected):
    with path.open("rb") as handle:
        actual = file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"Resource SHA-256 drift: {path}")
    return path.as_posix(), actual


def runtime_b(root=RUNTIME, java=JAVA):
    """Bind the approved Java on PATH and the exact LF runtime resources."""
    resolved = shutil.which("java")
    if not resolved or Path(resolved).resolve() != java.resolve():
        raise spacing.SegmentationUnavailable("MERGE_UNAVAILABLE: PATH does not select the pinned Java executable")
    try:
        pins = dict(verify_pin(root / name, checksum) for name, checksum in D4_PINS.items())
        pins.update([verify_pin(java, JAVA_SHA)])
    except (OSError, ValueError) as exc:
        raise spacing.SegmentationUnavailable(f"MERGE_UNAVAILABLE: {exc}") from exc
    model = (root / "models/wordsegmenter/wordsegmenter.rdr").read_bytes()
    if b"\r" in model:
        raise spacing.SegmentationUnavailable("MERGE_UNAVAILABLE: RDR is not Runtime B LF")
    return spacing.local_vncorenlp(root), pins


@dataclass(frozen=True)
class Resources:
    rules: list
    elongation_path: Path
    elongation_reserved: frozenset[str]
    segmenter: spacing.Segmenter
    pins: dict


def load_resources(root, *, runtime=RUNTIME, java=JAVA):
    pins = dict(verify_pin(root / name, checksum) for name, checksum in RULE_PINS.items())
    segmenter, runtime_pins = runtime_b(runtime, java)
    pins.update(runtime_pins)
    config = root / "configs/perturbations"
    el_path = config / "elongation_targets.yaml"
    reserved = frozenset(unicode.normalize("NFC", t.casefold())
                         for t in (*load_elongation_targets(el_path).targets, "dịch"))
    return Resources(c5_phase2.load_tc_abb(config, "v8"), el_path, reserved, segmenter, pins)


def _position(source, pid, start, end, forms, *, origin="F", holds=()):
    return method.Position(pid, start, end, source.canonical[start:end],
                           tuple(method.Literal(value, (binding,)) for value, binding in forms),
                           origin, tuple(holds))


def lexical_position(source, row, coordinates, *, whole_case_pending=False):
    """Keep detector scope and security gates. Attach semantic flags to literal bindings."""
    nfc, bounds = coordinates
    a, b = row.start_char, row.end_char
    if row.config_version != "v8" or row.canonical_text != nfc or nfc[a:b] != row.canonical_unit:
        raise ValueError(f"TC/ABB native span or version drift: {source.source_id}/{row.rule_id}")
    if a not in bounds or b not in bounds:
        raise ValueError(f"TC/ABB original coordinate drift: {source.source_id}/{row.rule_id}")
    note = json.loads(row.review_note)
    status = note["emission_status"]
    expected = {d["surface"] for d in note["lexical_identities"] if d["surface"] is not None}
    if expected != set(json.loads(row.candidate_variants)) or note.get("release_authorized") or note.get("human_contextual_eligible"):
        raise ValueError("TC/ABB upstream authority drift")
    hold_entire = (status in {"HOLD_CASE_ONLY", "TECHNICAL_GUARD_BLOCKED"}
                   or (whole_case_pending and status == "CASE_PENDING"))
    forms = []
    holds = {status} if hold_entire else set()
    for item in note["lexical_identities"]:
        value = item["surface"]
        technical = item.get("technical_guard_status", "")
        if hold_entire or value is None or any(x in technical for x in ("BLOCKED", "HOLD", "DISABLED", "REJECTED")):
            holds.add(technical or (status if hold_entire else "CASE_OR_EXACT_BOUNDARY_PENDING"))
            continue
        warnings = tuple(sorted({warning for warning in (
            item.get("contextual_restriction_exact"), *item.get("warning_group_ids", ()),
            "CONTEXTUAL_VALIDATION_REQUIRED" if item.get("context_review_required") else None,
        ) if warning}))
        forms.append((value, method.Binding(row.rule_id, item["mapping_id"],
                                            route=note.get("alias_id", "") or item["origin"], warnings=warnings)))
    return _position(source, row.position_id, bounds[a], bounds[b], forms, holds=sorted(holds))


def _token_position(source, row, coordinates):
    view, offsets = coordinates
    a, b = row.start_char, row.end_char
    if row.canonical_text != view or row.canonical_unit != view[a:b]:
        raise ValueError(f"Native detector span drift: {source.source_id}/{row.position_id}")
    if a not in offsets or b not in offsets:
        raise ValueError(f"Native detector original coordinate drift: {source.source_id}/{row.position_id}")
    warnings = (row.review_note,) if row.review_note else ()
    forms = [(value, method.Binding(row.rule_id, subtype=row.subtype, warnings=warnings))
             for value in json.loads(row.candidate_variants)]
    return _position(source, row.position_id, offsets[a], offsets[b], forms)


def _obf_positions(source, rows):
    for row in rows:
        if row["version"] != "v7" or row["input_sha256"] != source.canonical_sha256:
            raise ValueError(f"Sealed OBF input drift: {source.source_id}")
        if not row["emitted"]:
            if row["position_id"] and all(isinstance(value, int) for value in row["raw_span"]):
                a, b = row["raw_span"]
                if 0 <= a < b <= len(source.canonical):
                    yield _position(source, row["position_id"], a, b, [],
                                    holds=[row["status"], *row["reasons"]])
            continue
        if row["status"] != "ACTIVE_TECHNICAL_CANDIDATE":
            raise ValueError("Sealed OBF emitted an inactive occurrence")
        a, b = map(int, row["raw_span"])
        if unicode.normalize("NFC", source.canonical[a:b]) != row["original_span_text"]:
            raise ValueError(f"Sealed OBF parent slice drift: {source.source_id}")
        forms = []
        for route in row["routes"]:
            if route["status"] != "ACTIVE_TECHNICAL_CANDIDATE":
                continue
            subtype = route["subtype"]
            component = (route["component_raw_start_char"], route["component_raw_end_char"])
            value = route.get("variant", row["replacements"][0])
            forms.append((value, method.Binding(subtype, row["mapping_id"], subtype,
                                                f"{route['operator_profile']}:{component[0]}:{component[1]}",
                                                route_evidence=method.compact(route))))
        if {value for value, _ in forms} != set(row["replacements"]):
            raise ValueError(f"Sealed OBF literal-route attribution drift: {source.source_id}")
        yield _position(source, row["position_id"], a, b, forms)


def _shield_spans(text):
    return sorted({*excluded_special_token_spans(text), *(m.span() for m in spacing._WEB_TOKEN.finditer(text))})


def _lexical_geometry(text, shields, reserved):
    edges = {0, *(m.end() for m in spacing.GRAPHEME.finditer(text))}
    for a, b in token_spans(text):
        token = text[a:b]
        gs = tuple(spacing.GRAPHEME.findall(token))
        adjacent = text[a - 1:a] + text[b:b + 1] if a else text[b:b + 1]
        if (not {a, b} <= edges or not 3 <= len(gs) <= 20 or token != token.lower()
                or unicode.normalize("NFC", token.casefold()) in reserved
                or overlaps_excluded_span(a, b, shields)
                or any(c in spacing._JOINERS or unicode.category(c)[0] in "CM" for c in adjacent)):
            continue
        if all(_lexical_grapheme(g) for g in gs):
            yield a, b, gs


def _lexical_grapheme(grapheme):
    nfd = unicode.normalize("NFD", grapheme)
    return (nfd[0].lower() in "abcdefghijklmnopqrstuvwxyzđ"
            and all(c in "\u0300\u0301\u0303\u0309\u0323\u0302\u0306\u031b" for c in nfd[1:])
            and len(unicode.normalize("NFC", grapheme)) == 1)


def _general_elongation(source, frozen, reserved):
    text = source.canonical
    shields = [*_shield_spans(text), *((p.start, p.end) for p in frozen)]
    for a, b, gs in _lexical_geometry(text, shields, reserved):
        if unicode.normalize("NFC", gs[-1]) != unicode.normalize("NFC", gs[-2]):
            pid = source_unit_id("EL_GENERAL_PLUS3_v1", source, a, b)
            yield _position(source, pid, a, b, [(text[a:b] + gs[-1] * 3, method.Binding(TERMINAL))], origin="G")


def _frozen_elongation_for_part2(position):
    """The frozen +3 literal may not rewrite the exact original graphemes."""
    original = spacing.GRAPHEME.findall(position.original)
    literals = []
    for literal in position.literals:
        after = spacing.GRAPHEME.findall(literal.replacement)
        if len(after) == len(original) + 3 and after[:-3] == original and after[-3:] == [after[-1]] * 3:
            literals.append(literal)
    reason = ("FROZEN_NATIVE_NFC_CHANGES_ORIGINAL_SLICE"
              if unicode.normalize("NFC", position.original) != position.original
              else "FROZEN_EXACT_APPEND_OR_BOUNDARY_FAILED")
    return replace(position, literals=tuple(literals),
                   holds=position.holds + ((reason,) if len(literals) != len(position.literals) else ()))


def _general_obf(source, condition, shields, reserved, leet):
    for a, b, gs in _lexical_geometry(source.canonical, shields, reserved):
        sub = condition.route
        if sub == "OBF_SEP":
            literals = [c.join(gs) for c in (".", "-", "_")]
        elif sub == "OBF_SUB_LEET":
            literals = ["".join((*gs[:i], symbol, *gs[i + 1:])) for i, g in enumerate(gs)
                        for symbol in leet.get(unicode.normalize("NFD", g)[0].casefold(), ())]
        else:
            literals = ["".join((*gs[:i], "*", *gs[i + 1:])) for i in range(1, len(gs))]
        if literals:
            pid = "p2obfffg_" + method.digest(method.compact(
                [method.OBF_RANK_VERSION, condition.id, source.source_id, source.canonical_sha256, a, b]))
            forms = [(literal, method.Binding(sub, subtype=sub, route="GENERALIZED")) for literal in literals]
            yield _position(source, pid, a, b, forms, origin="G")


def source_unit_id(profile, source, start, end):
    return "p2u_" + method.digest(method.compact(
        [profile, source.source_id, source.canonical_sha256, start, end]))


def scenario_b_positions(source, supplied_guards=()):
    """Exact original U+0020 geometry and six C3 Scenario B controls."""
    text = source.canonical
    graphemes = list(spacing.GRAPHEME.finditer(text))
    left = {m.end(): m.group() for m in graphemes}
    right = {m.start(): m.group() for m in graphemes}
    runs = list(_NONSPACE.finditer(text))
    run_left = {m.end(): m.start() for m in runs}
    run_right = {m.start(): m.end() for m in runs}
    for a, b in supplied_guards:
        if not 0 <= a < b <= len(text):
            raise ValueError("Bad Scenario B caller-supplied protected span")
    known = [*_shield_spans(text), *supplied_guards]
    for i in sorted(run_left):
        if i == 0 or i + 1 not in run_right or text[i:i + 1] != " " or i not in left or i + 1 not in right:
            continue
        start, end = run_left[i], run_right[i + 1]
        before, after = text[start:i], text[i + 1:end]
        joined = before + after
        neighbors = text[i - 1] + text[i + 1]
        protected = any((a <= i + 1 and i <= b) or (a < i and start < b)
                        or (a < end and i + 1 < b) for a, b in known)
        emergent = any(a < len(before) < b for a, b in _shield_spans(joined))
        def letter_cluster(g):
            return unicode.category(g[0]).startswith("L") and all(unicode.category(c).startswith("M") for c in g[1:])
        checks = (
            any(unicode.category(c).startswith("P") for c in neighbors), protected, emergent,
            any(unicode.category(c).startswith("C") for c in joined),
            not (letter_cluster(left[i]) and letter_cluster(right[i + 1]))
            or any(c in spacing._JOINERS for c in neighbors),
            spacing.GRAPHEME.findall(before) + spacing.GRAPHEME.findall(after) != spacing.GRAPHEME.findall(joined),
        )
        holds = tuple(rule for rule, fail in zip(MERGE_GUARDS, checks, strict=True) if fail)
        forms = [] if holds else [("", method.Binding("MERGE_ANY_DELETE_ORIGINAL_U0020",
                                                       route="CONSERVATIVE_GUARDS"))]
        yield _position(source, source_unit_id("MERGE_ANY_SPACE_v1", source, i, i + 1),
                        i, i + 1, forms, origin="G", holds=holds)


def _check_lexical_components(source, track, positions, catalog):
    """Replay C3 load_positions' single-word check for one lexical track."""
    components = []
    for position in method.consolidate(positions):
        mapping_ids = {binding.mapping_id for literal in position.literals for binding in literal.bindings}
        witness = f"{source.source_id}/{track}/{position.id}"
        if position.literals and (not mapping_ids or not mapping_ids <= catalog.keys()):
            raise ValueError(f"Unbound lexical mapping at {witness}")
        if any(len(catalog[mid].split()) == 1 for mid in mapping_ids):
            # lexical_position already verified the NFC detector slice and mapped
            # its grapheme boundaries back to exact original offsets.
            if len(unicode.normalize("NFC", position.original).split()) != 1:
                raise ValueError(f"Component is not a single word at {witness}")
            components.append((position.start, position.end, position.id))
    components.sort()
    for left, right in zip(components, components[1:]):
        if left[1] > right[0]:
            raise ValueError(f"CROSSING_SINGLE_WORD_SPANS {source.source_id}/{track}: {left} and {right}")


def detect(sources, resources, obf_receipt):
    """Return eight Part1 tracks and ten Part2 conditions per source."""
    lookup = {src.source_id: src for src in sources}
    if len(lookup) != len(sources) or set(obf_receipt["shadows"]) != set(lookup):
        raise ValueError("Missing or duplicate source identity in aligned OBF receipt")
    frame = pd.DataFrame([(s.source_id, s.canonical, s.label_id) for s in sources],
                         columns=("source_id", "text", "label"))
    raw_bounds = {s.source_id: coordinate_map(s.canonical) for s in sources}
    lexical_catalogs = {}
    for phenomenon, track in _LEXICAL_TRACKS.items():
        config = json.loads(next(r.candidate_config_json for r in resources.rules if r.phenomenon == phenomenon))
        lexical_catalogs[track] = {r["mapping_id"]: r["canonical"] for r in config["candidate_scope"]["identities"]}
    first, second = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    for row in detect_mapping_candidates(frame, resources.rules, text_col="text").itertuples(index=False):
        source, coordinates = lookup[row.source_id], raw_bounds[row.source_id]
        part1 = lexical_position(source, row, coordinates)
        first[row.source_id][_LEXICAL_TRACKS[row.phenomenon]].append(part1)
        if row.phenomenon == "teencode":
            second[row.source_id]["TEENCODE_K123_v1"].append(part1)
        else:
            second[row.source_id]["ABBREVIATION_K123_v1"].append(
                lexical_position(source, row, coordinates, whole_case_pending=True))

    token_frames = (detect_keyboard_candidates(frame, text_col="text"),
                    detect_missing_diacritics_candidates(frame, text_col="text"),
                    detect_elongation_candidates(frame, text_col="text", config_path=resources.elongation_path))
    for token_frame in token_frames:
        for row in token_frame.itertuples(index=False):
            position = _token_position(lookup[row.source_id], row, raw_bounds[row.source_id])
            sid = row.source_id
            first[sid][_TOKEN_TRACKS[row.phenomenon]].append(position)
            if row.phenomenon == "missing_diacritics":
                second[sid]["MISSING_DIACRITICS_K123_v1"].append(position)
            elif row.phenomenon == "keyboard_error" and row.subtype == "KEY_IME":
                second[sid]["KEYBOARD_IME_K123_v1"].append(position)
            elif row.phenomenon == "elongation":
                second[sid]["EL_GENERAL_PLUS3_v1"].append(_frozen_elongation_for_part2(position))
    obf_rows = defaultdict(list)
    for event in obf_receipt["rows"]:
        if event["source_id"] not in lookup:
            raise ValueError("Unexpected source in aligned OBF receipt")
        obf_rows[event["source_id"]].append(event)
    results = {}
    for sid, source in lookup.items():
        for track, catalog in lexical_catalogs.items():
            _check_lexical_components(source, track, first[sid][track], catalog)
        obf = tuple(_obf_positions(source, obf_rows[sid]))
        if sid in obf_receipt["blocked"] and any(p.literals for p in obf):
            raise ValueError("Blocked OBF source emitted a frozen position")
        first[sid][_OBF_TRACK].extend(obf)
        el_frozen = second[sid]["EL_GENERAL_PLUS3_v1"]
        el_frozen.extend(list(_general_elongation(source, el_frozen, resources.elongation_reserved)))
        if sid not in obf_receipt["blocked"]:
            shield = [*_shield_spans(source.canonical), *obf_receipt["shadows"][sid],
                      *((p.start, p.end) for p in obf)]
            reserved = frozenset(obf_receipt["reserved"])
            for condition in method.PART2[5:8]:
                pool = second[sid][condition.id]
                for pos in obf:
                    forms = [(literal.replacement, binding) for literal in pos.literals for binding in literal.bindings
                             if binding.subtype == condition.route]
                    if forms:
                        pool.append(_position(source, pos.id, pos.start, pos.end, forms))
                pool.extend(_general_obf(source, condition, shield, reserved, obf_receipt["leet"]))
        candidate = spacing.CandidateSource(sid, source.canonical, source.label_id)
        for pos in spacing.detect_split_candidates(candidate).positions:
            forms = [(v.replacement, method.Binding("spacing-structural-v2 / SPLIT", route=v.variant_id))
                     for v in pos.variants]
            position = _position(source, pos.position_id, *pos.span, forms)
            first[sid]["Spacing_v2_SPLIT"].append(position)
            second[sid]["SPACING_SPLIT_K123_v1"].append(position)
        unavailable = {}
        if sid in obf_receipt["blocked"]:
            unavailable.update({profile.id: obf_receipt["blocked"][sid] for profile in
                                (method.PART1[5], *method.PART2[5:8])})
        try:
            merge = spacing.detect_merge_candidates(candidate, segmenter=resources.segmenter, cross_word_stress=False)
        except (spacing.SegmentationUnavailable, spacing.SegmentationAlignmentError) as exc:
            unavailable["Spacing_v2_MERGE"] = f"MERGE_UNAVAILABLE: {exc}"
        else:
            for group in merge.groups:
                binding = method.Binding("spacing-structural-v2 / MERGE_INTRA_WORD", route=group.variant_id)
                first[sid]["Spacing_v2_MERGE"].append(_position(source, group.group_id, *group.span,
                                                                [(group.replacement, binding)]))
        second[sid]["MERGE_ANY_SPACE_v1"].extend(scenario_b_positions(source))
        results[sid] = PositionPools(
            {p.id: method.consolidate(first[sid][p.id]) for p in method.PART1},
            {p.id: method.consolidate(second[sid][p.id]) for p in method.PART2}, unavailable)
    return results


@dataclass(frozen=True)
class PositionPools:
    part1: dict
    part2: dict
    unavailable: dict


def part1_positions(pools, track):
    return pools.part1[track.id]


def part2_positions(pools, condition):
    return pools.part2[condition.id]


def position_record(position):
    return {**asdict(position),
            "technical_status": "ADMITTED" if position.literals else "HELD",
            "label_preservation": method.ASSUMPTION if position.literals else ""}


def audit_record(source, profile, positions, unavailable=""):
    """Bind exact position evidence and replayable DEV witness for one profile."""
    witnesses = (method.select_part1 if profile in method.PART1 else method.find_quartet)(
        source, profile, positions) if not unavailable else ()
    return dict(source_id=source.source_id, label_id=source.label_id,
                canonical_sha256=source.canonical_sha256, profile=profile.id,
                E=len({(p.start, p.end) for p in positions if p.literals}),
                unavailable=unavailable, positions=[position_record(p) for p in positions],
                witnesses=[w.witness() for w in witnesses])
