"""Triage verified preliminary TRAIN hits for human canonical review."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from src.data import c5_train_candidates as discovery

SEED = "20261119"
REVIEW_SLOTS = 5
PENDING = "PENDING_REVIEW"
FORM_FLAGS = {"FORMAT_CONTROL_RETAINED", "NONSTANDARD_INTERNAL_WHITESPACE"}
SAFE_DISPOSITIONS = {"AVAILABLE", "DUPLICATE_REPRESENTATIVE"}
LAYOUT = (
    ("keyboard_error", discovery.STRUCTURAL, ""),
    ("missing_diacritics", discovery.STRUCTURAL, ""),
    ("spacing_manipulation", discovery.STRUCTURAL, "SPLIT"),
    ("teencode", discovery.DIAGNOSTIC, ""),
    ("abbreviation", discovery.DIAGNOSTIC, ""),
    ("elongation", discovery.DIAGNOSTIC, ""),
    ("obfuscation", discovery.DIAGNOSTIC, ""),
    ("spacing_manipulation", discovery.DIAGNOSTIC, "MERGE"),
)


def file_sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def csv_rows(path: Path, columns: tuple):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        if tuple(reader.fieldnames or ()) != columns:
            raise ValueError(f"Unexpected CSV schema: {path}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Wrong CSV field count: {path}")
            yield row


def verify_lineage(row: dict, source: dict) -> None:
    for key in discovery.SOURCE_FIELDS:
        value = source[key]
        expected = discovery.compact(value) if key == "split_overlap" else str(value)
        if row[key] != expected:
            raise ValueError(f"{key} differs from verified TRAIN for {source['source_id']}")
    if row["eligibility_status"] != discovery.REVIEW:
        raise ValueError("Unexpected preliminary review status")


@dataclass
class Hit:
    scopes: set[str] = field(default_factory=set)
    positions: dict = field(default_factory=lambda: defaultdict(set))
    detector_holds: bool = False
    has_mechanical_alternative: bool = False


def decode_hit(row: dict, source: dict) -> Hit:
    verify_lineage(row, source)
    phenomenon = row["phenomenon"]
    if phenomenon not in discovery.PHENOMENA:
        raise ValueError(f"Unsupported phenomenon: {phenomenon}")
    parsed = json.loads(row["candidate_positions"])
    rules = parsed["rules"]
    spans = parsed["spans"]
    scope = {rule[2] for rule in rules}
    if (not spans or len(spans) != int(row["candidate_position_count"])
            or sorted({rule[0] for rule in rules}) != json.loads(row["rule_ids"])
            or sorted(scope) != json.loads(row["screening_scope"])
            or not scope <= {discovery.STRUCTURAL, discovery.DIAGNOSTIC}):
        raise ValueError(f"Inconsistent preliminary pool row: {source['source_id']}")
    text = source["scan_text"]
    result = Hit(scope)
    seen = set()
    for start, end, indexes in spans:
        if not 0 <= start < end <= len(text) or (start, end) in seen or not indexes:
            raise ValueError(f"Invalid preliminary position: {source['source_id']}")
        seen.add((start, end))
        surface = text[start:end].casefold()
        for idx in indexes:
            if type(idx) is not int or not 0 <= idx < len(rules):
                raise ValueError(f"Invalid preliminary rule index: {source['source_id']}")
            _, subtype, rule_scope, reason, mechanical = rules[idx]
            if type(mechanical) is not bool:
                raise ValueError(f"Non-boolean detector signal: {source['source_id']}")
            ambiguous = reason == "FINAL_BASE_REPEAT_AMBIGUOUS" or reason.startswith("CANDIDATE_CASE_PENDING")
            result.has_mechanical_alternative |= mechanical
            result.detector_holds |= not mechanical or ambiguous
            if mechanical and not ambiguous:
                result.positions[rule_scope, subtype].add(surface)
                if subtype:
                    result.positions[rule_scope, ""].add(surface)
    return result


def indexed_hits(basis: Path, sources: dict, manifest: dict) -> tuple[dict, dict]:
    hits = defaultdict(dict)
    expected_audit = defaultdict(Counter)
    strata = Counter(r["label_id"] for r in sources.values())
    review_reasons = {}
    for row in csv_rows(basis / "c5_train_candidate_pool.csv", discovery.POOL_FIELDS):
        sid, ph = row["source_id"], row["phenomenon"]
        if sid not in sources or ph in hits[sid]:
            raise ValueError(f"Invalid or duplicate candidate key: {sid}, {ph}")
        source = sources[sid]
        hit = decode_hit(row, source)
        hits[sid][ph] = hit
        review_reasons.setdefault(sid, set()).update(json.loads(row["review_reasons"]))
        structural = discovery.STRUCTURAL in hit.scopes
        expected_audit[ph, source["label_id"]].update(
            candidate_sources=1, candidate_positions=int(row["candidate_position_count"]),
            structural_screen_sources=int(structural), diagnostic_only_sources=int(not structural),
            split_overlap_candidate_sources=int(bool(source["split_overlap"])),
            structural_without_split_overlap=int(structural and not source["split_overlap"]),
            held_only_sources=int(not hit.has_mechanical_alternative),
        )
    seen_cells = set()
    for row in csv_rows(basis / "c5_preliminary_eligibility_audit.csv", discovery.AUDIT_FIELDS):
        ph, label = row["phenomenon"], int(row["label_id"])
        cell = (ph, label)
        if cell in seen_cells or ph not in discovery.PHENOMENA or row["label"] != discovery.LABELS[label]:
            raise ValueError("Duplicate or invalid preliminary audit cell")
        seen_cells.add(cell)
        expected = expected_audit[cell]
        expected["train_sources"] = strata[label]
        expected["without_candidate"] = strata[label] - expected["candidate_sources"]
        if any(int(row[field]) != expected[field] for field in discovery.AUDIT_FIELDS[3:]):
            raise ValueError(f"Preliminary audit count mismatch: {cell}")
    if len(seen_cells) != 21:
        raise ValueError("Incomplete preliminary eligibility audit")

    seen_queue = set()
    queue_reason_counts = Counter()
    for row in csv_rows(basis / "c5_candidate_review_queue.csv", discovery.QUEUE_FIELDS):
        sid = row["source_id"]
        source = sources[sid]
        verify_lineage(row, source)
        reasons = set(json.loads(row["review_reasons"]))
        structural = {ph for ph, hit in hits.get(sid, {}).items() if discovery.STRUCTURAL in hit.scopes}
        if (sid in seen_queue or reasons != set(source["flags"]) | review_reasons.get(sid, set())
                or set(json.loads(row["phenomena"])) != hits.get(sid, {}).keys()
                or set(json.loads(row["structural_phenomena"])) != structural
                or any(int(row[key]) != source[key] for key in ("train_exact_peer_count", "train_technical_peer_count"))):
            raise ValueError(f"Preliminary queue mismatch: {sid}")
        seen_queue.add(sid)
        queue_reason_counts.update(reasons)
    counts = manifest["counts"]
    if (seen_queue != {sid for sid, r in sources.items() if sid in hits or r["flags"]}
            or counts["review_queue_sources"] != len(seen_queue)
            or counts["unique_candidate_sources"] != len(hits)
            or counts["source_phenomenon_rows"] != sum(map(len, hits.values()))
            or counts["review_reasons"] != dict(queue_reason_counts)):
        raise ValueError("Preliminary source or review totals mismatch")
    return hits, {sid: sorted(set(r["flags"]) | review_reasons.get(sid, set())) for sid, r in sources.items()}


def dispositions(sources: dict) -> dict:
    groups = defaultdict(list)
    for sid, row in sources.items():
        if row["scan_text"]:
            groups[row["scan_text"]].append(sid)

    def base(row):
        flags = set(row["flags"])
        if row["split_overlap"]:
            return "EXCLUDE_HELDOUT_OVERLAP"
        if not row["scan_text"]:
            return "EXCLUDE_EMPTY_SOURCE"
        if "TRAIN_TEXT_LABEL_CONFLICT" in flags:
            return "HOLD_TRAIN_LABEL_CONFLICT"
        if flags & FORM_FLAGS:
            return "HOLD_FORMAT_REVIEW"
        return "AVAILABLE"

    results = {sid: (base(row), "") for sid, row in sources.items()}
    for members in groups.values():
        if len(members) < 2:
            continue
        clean = [sid for sid in members if results[sid][0] == "AVAILABLE"]
        if clean:
            representative = min(clean, key=lambda sid: (
                sources[sid]["original_text"] != sources[sid]["scan_text"], sid))
            for sid in clean:
                results[sid] = ("DUPLICATE_REPRESENTATIVE" if sid == representative else "HOLD_DUPLICATE_PEER",
                                representative)
    return results


def length_band(scan_text: str) -> str:
    count = len(scan_text.split())
    if count <= 8:
        return "01_08"
    if count <= 24:
        return "09_24"
    return "25_PLUS"


def make_shortlist(sources: dict, hits: dict, decisions: dict, slots: int = REVIEW_SLOTS) -> tuple[list, list]:
    """Assign distinct sources to strata. Diagnostic ties cannot affect structural selection."""
    pools = defaultdict(list)
    for sid, by_ph in hits.items():
        if decisions[sid][0] not in SAFE_DISPOSITIONS:
            continue
        for ph, scope, subtype in LAYOUT:
            if ph in by_ph and by_ph[ph].positions.get((scope, subtype)):
                pools[ph, scope, subtype, sources[sid]["label_id"]].append(sid)
    strata = [(ph, scope, subtype, label) for ph, scope, subtype in LAYOUT for label in discovery.LABELS]
    counts = Counter()
    chosen = set()
    seen_surfaces = defaultdict(set)
    bands_used = defaultdict(Counter)
    shortlist = []
    for scope in (discovery.STRUCTURAL, discovery.DIAGNOSTIC):
        ordered = sorted((key for key in strata if key[1] == scope),
                         key=lambda key: (len(pools[key]), key))
        for wave in range(1, slots + 1):
            for ph, _, subtype, label in ordered:
                key = (ph, scope, subtype, label)
                # Reserve one of the five Spacing slots per label for MERGE diagnostics.
                target = 1 if subtype == "MERGE" else slots - 1 if subtype == "SPLIT" else slots
                if wave > target:
                    continue
                available = [sid for sid in pools[key] if sid not in chosen]
                if not available:
                    continue

                def rank(sid):
                    row = sources[sid]
                    surfaces = hits[sid][ph].positions[scope, subtype]
                    return (decisions[sid][0] == "DUPLICATE_REPRESENTATIVE",
                            bands_used[key][length_band(row["scan_text"])],
                            surfaces <= seen_surfaces[key],
                            discovery.sha(discovery.compact([SEED, *key, sid]).encode("utf-8")))

                sid = min(available, key=rank)
                band = length_band(sources[sid]["scan_text"])
                surfaces = hits[sid][ph].positions[scope, subtype]
                chosen.add(sid)
                seen_surfaces[key].update(surfaces)
                bands_used[key][band] += 1
                counts[key] += 1
                shortlist.append(dict(source_id=sid, focus_phenomenon=ph, focus_scope=scope,
                                      focus_subtype=subtype, length_band=band, review_pass=wave,
                                      distinct_focus_surfaces=len(surfaces)))
    metrics = []
    for ph, scope, subtype, label in strata:
        key = ph, scope, subtype, label
        target = 1 if subtype == "MERGE" else slots - 1 if subtype == "SPLIT" else slots
        metrics.append(dict(phenomenon=ph, scope=scope, subtype=subtype, label_id=label,
                            available=len(pools[key]), target=target, selected=counts[key],
                            length_bands=dict(sorted(bands_used[key].items())),
                            distinct_surface_count=len(seen_surfaces[key])))
    return shortlist, metrics
