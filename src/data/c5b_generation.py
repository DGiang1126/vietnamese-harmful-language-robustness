"""Replay frozen C5-B coverage witnesses into DEV-only perturbation rows."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from unicodedata import normalize

from src.data import c5b_coverage as audit, c5_train_candidates as c5

SEED = 20261120
BALANCED_PER_LABEL = 76
P1_POLICY = "FIRST_AUDITED_CONSTRUCTIBLE_PHYSICAL_POSITION_ASC"
P2_POLICY = "REPLAY_PINNED_AUDIT_NESTED_WITNESS"
COMMON = ("source_id", "split", "label_id", "gold_label", "phenomenon", "track", "subtype", "profile",
          "provenance", "canonical_text", "canonical_sha256", "source_hash", "perturbed_text", "perturbed_sha256")
P1_FIELDS = (*COMMON, "variant_id", "original_position_id", "original_start", "original_end", "rule_ids", "replacement_text",
             "replacement_sha256", "source_track_variant_count", "source_phenomenon_variant_count")
P2_FIELDS = (*COMMON, "condition", "example_id", "quartet_id", "k", "E", "k_over_E", "selected_original_positions",
             "applied_original_positions", "selected_replacement_text", "selected_replacement_sha256",
             "applied_replacement_sha256", "prefix_sha256")
BALANCED_FIELDS = ("phenomenon", "label_id", "gold_label", "source_id", "selection_rank", "selection_key_sha256")


def key_hash(*parts):
    return audit.digest(c5.compact(parts))


@dataclass(frozen=True)
class Edit:
    nfc_start: int
    nfc_end: int
    start: int
    end: int
    replacement: str
    rule_ids: tuple[str, ...]

    @property
    def position_id(self):
        return f"{self.start}:{self.end}"

    @property
    def replacement_hash(self):
        return audit.digest(self.replacement)

    def position(self):
        return dict(position_id=self.position_id, original_span=[self.start, self.end], rule_ids=self.rule_ids)


@dataclass(frozen=True)
class Case:
    source: dict
    view: tuple
    track: audit.Track
    E: int
    part1: tuple[Edit, ...]
    severity: tuple[Edit, ...]
    prefixes: tuple[str, ...]


def render(raw, view, edits):
    if not edits:
        return raw
    nfc, bounds = view
    if any(bounds.get(e.nfc_start) != e.start or bounds.get(e.nfc_end) != e.end
           or normalize("NFC", raw[e.start:e.end]) != nfc[e.nfc_start:e.nfc_end] for e in edits):
        return None
    nfc_form = audit.operators.composition(nfc, [(e.nfc_start, e.nfc_end, e.replacement) for e in edits], set(bounds))
    if nfc_form is None:
        return None
    if raw == nfc:
        return nfc_form
    exact_form = audit.exact_composition(raw, [(e.start, e.end, e.replacement) for e in edits], set(bounds.values()))
    return exact_form if exact_form is not None and normalize("NFC", exact_form) == nfc_form else None


def bind_case(source, view, track, row, findings, held, rejected):
    """Resolve literal bindings from fresh detector hits and pinned coverage evidence."""
    held.update(row["holds"])
    p1 = row["part1"]
    severity = row["nested"]
    target_ids = {p1["position_id"]} if p1 else set()
    if len(severity["position_ids"]) == 3:
        target_ids.update(severity["position_ids"])
    elif row["E"]:
        rejected["PART2_PROFILE_WITH_E_BUT_WITHOUT_FULL_QUARTET"] += 1
    if not target_ids:
        if track.part1 and row["part1_E"]:
            rejected["PART1_MECHANICAL_SOURCE_TRACK_WITHOUT_CONSTRUCTIBLE_POSITION"] += 1
        return None
    positions = {item["position_id"]: item for item in row["positions"] if item["position_id"] in target_ids}
    if positions.keys() != target_ids:
        raise ValueError("Coverage witness contains an unknown position")
    indexed = defaultdict(list)
    for a, b, alternatives, rule, _, hold in findings:
        if not hold:
            indexed[a, b].append((alternatives, rule))
    raw = source["label_normalized_text"]
    options = {}
    for pid, item in positions.items():
        a, b = item["nfc_span"]
        s, e = item["original_span"]
        by_form = defaultdict(set)
        p1_position = p1 is not None and p1["position_id"] == pid
        for alternatives, rule in indexed[a, b]:
            for form in alternatives:
                if form == view[0][a:b]:
                    if p1_position:
                        rejected["P1_CANONICAL_IDENTICAL_LOCAL_FORM"] += 1
                elif normalize("NFC", form) != form:
                    if p1_position:
                        rejected["P1_NON_NFC_LOCAL_FORM"] += 1
                else:
                    if p1_position and form in by_form:
                        rejected["P1_REPEATED_LITERAL_CANDIDATE_COLLAPSED"] += 1
                    by_form[form].add(rule)
        if len(by_form) != item["replacement_count"]:
            raise ValueError(f"Coverage replacement count drift at {source['source_id']}/{pid}")
        options[pid] = [Edit(a, b, s, e, form, tuple(sorted(rules))) for form, rules in sorted(by_form.items())]
    part1, seen = [], set()
    if p1:
        reproduced = False
        for edit in options[p1["position_id"]]:
            output = render(raw, view, (edit,))
            if output is None:
                rejected["P1_COMPOSITION_GUARD"] += 1
                continue
            if output in seen:
                rejected["P1_REPEATED_RENDERED_OUTPUT_COLLAPSED"] += 1
                continue
            seen.add(output)
            part1.append(edit)
            if edit.replacement_hash == p1["replacement_sha256"] and audit.digest(output) == p1["prefix_sha256"]:
                reproduced = True
        if not reproduced or not part1:
            raise ValueError(f"Part 1 witness could not be replayed for {source['source_id']}/{track.profile}")
    selected = []
    if len(severity["position_ids"]) == 3:
        for pid, digest in zip(severity["position_ids"], severity["replacement_sha256"], strict=True):
            matching = [edit for edit in options[pid] if edit.replacement_hash == digest]
            if len(matching) != 1:
                raise ValueError(f"Severity replacement does not resolve uniquely: {source['source_id']}/{pid}")
            selected.append(matching[0])
        texts = [render(raw, view, selected[:k]) for k in range(4)]
        if (None in texts or len(set(texts)) != 4 or [audit.digest(t) for t in texts] != severity["prefix_sha256"]
                or len({ed.position_id for ed in selected}) != 3):
            raise ValueError(f"Full severity witness could not be replayed: {source['source_id']}/{track.profile}")
    return Case(source, view, track, row["E"], tuple(part1), tuple(selected), tuple(severity["prefix_sha256"]))


def common(case, text):
    r, t = case.source, case.track
    raw = r["label_normalized_text"]
    i, label = int(r["source_id"].removeprefix("dev_")), int(r["label_id"])
    return dict(source_id=r["source_id"], split="DEV", label_id=r["label_id"], gold_label=c5.LABELS[label],
                phenomenon=t.phenomenon, track=t.profile, subtype=t.subtype, profile=t.profile,
                provenance="OPERATOR_ONLY" if t.operator_only else "SHARED_RESOURCE_DIAGNOSTIC",
                canonical_text=raw, canonical_sha256=audit.digest(raw),
                source_hash=key_hash(i, r["free_text"], label), perturbed_text=text, perturbed_sha256=audit.digest(text))


def part1_rows(cases, per_phenomenon):
    for case in cases:
        t, r = case.track, case.source
        sid = r["source_id"]
        for edit in case.part1:
            text = render(r["label_normalized_text"], case.view, (edit,))
            if text is None:
                raise ValueError("Admitted Part 1 edit failed to render")
            values = common(case, text)
            vid = "c5b_p1_" + key_hash(sid, t.profile, values["canonical_sha256"], edit.position_id, edit.replacement_hash)
            yield dict(values, variant_id=vid, original_position_id=edit.position_id, original_start=edit.start,
                       original_end=edit.end, rule_ids=c5.compact(edit.rule_ids), replacement_text=edit.replacement,
                       replacement_sha256=edit.replacement_hash, source_track_variant_count=len(case.part1),
                       source_phenomenon_variant_count=per_phenomenon[sid, t.phenomenon])


def severity_rows(cases):
    for case in cases:
        if not case.severity:
            continue
        t, r = case.track, case.source
        positions = [e.position() for e in case.severity]
        hashes = [e.replacement_hash for e in case.severity]
        qid = "c5b_q_" + key_hash(r["source_id"], t.profile, case.prefixes[0],
                                   [e.position_id for e in case.severity], hashes)
        for k in range(4):
            text = render(r["label_normalized_text"], case.view, case.severity[:k])
            if text is None or audit.digest(text) != case.prefixes[k]:
                raise ValueError(f"Severity prefix drift: {qid}, k={k}")
            yield dict(common(case, text), condition=t.profile, example_id=f"{qid}_k{k}", quartet_id=qid, k=k, E=case.E,
                       k_over_E=f"{k}/{case.E}", selected_original_positions=c5.compact(positions),
                       applied_original_positions=c5.compact(positions[:k]),
                       selected_replacement_text=c5.compact([e.replacement for e in case.severity]),
                       selected_replacement_sha256=c5.compact(hashes),
                       applied_replacement_sha256=c5.compact(hashes[:k]), prefix_sha256=case.prefixes[k])


def balanced_ids(cases):
    by_cell = defaultdict(set)
    for case in cases:
        if case.part1:
            by_cell[case.track.phenomenon, case.source["label_id"]].add(case.source["source_id"])
    selected, availability, blocked = [], {}, []
    for ph in c5.PHENOMENA:
        availability[ph] = {name: len(by_cell[ph, str(i)]) for i, name in c5.LABELS.items()}
        if min(availability[ph].values()) < BALANCED_PER_LABEL:
            blocked.append(ph)
            continue
        for label, name in c5.LABELS.items():
            pool = sorted((key_hash(SEED, ph, label, sid), sid) for sid in by_cell[ph, str(label)])
            for rank, (digest, sid) in enumerate(pool[:BALANCED_PER_LABEL], 1):
                selected.append(dict(phenomenon=ph, label_id=label, gold_label=name, source_id=sid,
                                     selection_rank=rank, selection_key_sha256=digest))
    return selected, availability, blocked
