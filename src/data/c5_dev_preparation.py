"""Audit source overlap and prepare the C1 V2 validation split for C5 review."""

from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict

from src.data.c5_train_candidates import LABELS, compact, sha, technical_text


EXACT = "EXACT_TEXT"
TECHNICAL = "TECHNICAL_NORMALIZED"
NEAR_FORMAT = "CASE_OR_PUNCTUATION_OR_WHITESPACE"
NEAR_TOKEN = "ONE_TOKEN_INSERT_DELETE_OR_SUBSTITUTE"
NEAR_MIN_TOKENS = 8
NEAR_MAX_TOKENS = 64
POOL_STATUSES = {"READY_FOR_CANONICAL_REVIEW", "REVIEW_REQUIRED"}
SOURCE_FIELDS = (
    "source_id", "source_row_index", "original_split", "label_id", "gold_label",
    "original_text_sha256", "technical_text_sha256", "source_hash",
)
LEDGER_FIELDS = (
    *SOURCE_FIELDS, "disposition", "reason", "review_flags", "train_matches", "test_matches",
    "dev_duplicate_members", "dev_label_conflict", "duplicate_representative_id", "near_duplicate_targets",
)
POOL_FIELDS = (
    *SOURCE_FIELDS, "original_text", "disposition", "review_flags",
    "duplicate_representative_id", "represented_source_ids", "near_duplicate_targets",
)
TEMPLATE_FIELDS = (*POOL_FIELDS, "proposed_canonical", "review_status", "reviewer", "review_notes")


def source_id(split: str, index: int) -> str:
    return f"{split.lower()}_{index:06d}"


def tokens_for_near_review(text: str) -> tuple[str, ...]:
    # This is a similarity key only. Keep the original and technical equality
    # keys intact. Diacritics, digits and symbols are still significant.
    surface = "".join(" " if unicodedata.category(char).startswith("P") else char for char in text.casefold())
    return tuple(surface.split()) if any(char.isalnum() for char in surface) else ()


def bounded_one_token_window(tokens: tuple) -> bool:
    return NEAR_MIN_TOKENS <= len(tokens) <= NEAR_MAX_TOKENS


def deletion_keys(tokens: tuple):
    for i in range(len(tokens)):
        yield i, tokens[:i] + tokens[i + 1:]


def collect_matches(dev: dict, refs: dict) -> tuple[dict, dict]:
    """Only text and row index are accepted for external reference splits."""
    exact = defaultdict(list)
    technical = defaultdict(list)
    formatted = defaultdict(list)
    removed = defaultdict(set)
    substitution = defaultdict(list)
    for index, (_, original, scan) in dev.items():
        if scan:
            exact[original].append(index)
            technical[scan].append(index)
        tokens = tokens_for_near_review(scan)
        if tokens:
            formatted[tokens].append(index)
        if bounded_one_token_window(tokens):
            for position, shortened in deletion_keys(tokens):
                removed[shortened].add(index)
                substitution[position, shortened].append(index)

    cross = defaultdict(dict)
    near = defaultdict(dict)
    for split, records in refs.items():
        for ref_index, ref_text in records:
            scan = technical_text(ref_text)
            if not scan:
                continue
            target = source_id(split, ref_index)
            if split in {"TRAIN", "TEST"}:
                same_original = set(exact.get(ref_text, ()))
                for index in technical.get(scan, ()):
                    cross[index][split, target] = EXACT if index in same_original else TECHNICAL
            tokens = tokens_for_near_review(scan)
            if not tokens:
                continue

            def flag(indices, method):
                for index in indices:
                    if dev[index][2] != scan:
                        near[index].setdefault((split, target), method)

            flag(formatted.get(tokens, ()), NEAR_FORMAT)
            if bounded_one_token_window(tokens):
                flag(removed.get(tokens, ()), NEAR_TOKEN)
                for position, shortened in deletion_keys(tokens):
                    if bounded_one_token_window(shortened):
                        flag(formatted.get(shortened, ()), NEAR_TOKEN)
                    flag(substitution.get((position, shortened), ()), NEAR_TOKEN)
    return cross, near


def prepare_dev(dev_rows: list, train_texts: list, test_texts: list) -> tuple[list, list, dict]:
    """Retain all validation rows in the ledger and route overlap-free representatives."""
    dev = {index: (label, text, technical_text(text)) for index, text, label in dev_rows}
    if len(dev) != len(dev_rows) or set(dev) != set(range(len(dev))):
        raise ValueError("DEV must have unique contiguous zero-based C1 indices")
    exact_groups = defaultdict(list)
    groups = defaultdict(list)
    for index, (_, text, scan) in sorted(dev.items()):
        if scan:
            exact_groups[text].append(index)
            groups[scan].append(index)

    cross, near = collect_matches(dev, {
        "TRAIN": train_texts, "TEST": test_texts,
        "DEV": [(index, text) for index, (_, text, _) in sorted(dev.items())],
    })
    counts = Counter()
    before_labels = Counter()
    after_labels = Counter()
    review_labels = Counter()
    dispositions = Counter()
    ledger, pool = [], []
    for index, (label, text, scan) in sorted(dev.items()):
        before_labels[label] += 1
        ident = source_id("DEV", index)
        members = groups.get(scan, ())
        exact_members = exact_groups.get(text, ())
        conflict = len({dev[peer][0] for peer in members}) > 1
        same_label_duplicate = len(members) > 1 and not conflict
        representative = min(members, key=lambda peer: (dev[peer][1] != scan, peer)) if same_label_duplicate else None
        representative_id = source_id("DEV", representative) if representative is not None else ""
        matches = {"TRAIN": [], "TEST": []}
        for (split, target), method in sorted(cross.get(index, {}).items()):
            matches[split].append({"source_id": target, "match_method": method})
        nearby = [{"split": split, "source_id": target, "match_method": method}
                  for (split, target), method in sorted(near.get(index, {}).items())]
        flags = []
        for split, target_matches in matches.items():
            if target_matches:
                flags.append(f"{split}_OVERLAP")
                counts[f"overlap_{split.lower()}"] += 1
                method = "exact" if any(item["match_method"] == EXACT for item in target_matches) else "technical_only"
                counts[f"{split.lower()}_{method}"] += 1
        overlaps = bool(matches["TRAIN"] or matches["TEST"])
        counts.update(
            overlap_both=int(bool(matches["TRAIN"] and matches["TEST"])), overlap_union=int(overlaps),
            dev_exact_duplicate_rows=int(len(exact_members) > 1), dev_duplicate_rows=int(len(members) > 1),
            dev_same_label_duplicate_rows=int(same_label_duplicate), dev_conflict_rows=int(conflict),
            near_duplicate_flagged_rows=int(bool(nearby)),
        )

        if len(exact_members) > 1:
            flags.append("DEV_EXACT_DUPLICATE")
        if len(members) > max(1, len(exact_members)):
            flags.append("DEV_TECHNICAL_DUPLICATE")
        if conflict:
            flags.append("DEV_LABEL_CONFLICT")
        if text != scan:
            flags.append("TECHNICAL_VIEW_DIFFERS")
        if nearby:
            flags.append("NEAR_DUPLICATE_REVIEW_REQUIRED")
        if not scan:
            flags.append("EMPTY_TECHNICAL_TEXT")

        if overlaps:
            disposition, reason = "EXCLUDE", "MATCHES_TRAIN_OR_TEST"
        elif conflict:
            disposition, reason = "HOLD", "DEV_DUPLICATE_WITH_LABEL_CONFLICT"
        elif not scan:
            disposition, reason = "HOLD", "EMPTY_TECHNICAL_TEXT"
        elif representative is not None and representative != index:
            disposition, reason = "DUPLICATE_PEER", "SAME_LABEL_REPRESENTATIVE_RETAINED"
        elif nearby:
            disposition, reason = "REVIEW_REQUIRED", "UNCONFIRMED_NEAR_DUPLICATE"
        else:
            disposition, reason = "READY_FOR_CANONICAL_REVIEW", "PASSES_DETERMINISTIC_FILTER"
        dispositions[disposition] += 1

        common = dict(
            source_id=ident, source_row_index=index, original_split="validation", label_id=label,
            gold_label=LABELS[label], original_text_sha256=sha(text.encode("utf-8")),
            technical_text_sha256=sha(scan.encode("utf-8")),
            source_hash=sha(compact([index, text, label]).encode("utf-8")),
            disposition=disposition, review_flags=compact(flags),
            duplicate_representative_id=representative_id, near_duplicate_targets=compact(nearby),
        )
        ledger.append(dict(
            common, reason=reason, train_matches=compact(matches["TRAIN"]), test_matches=compact(matches["TEST"]),
            dev_duplicate_members=compact([
                {"source_id": source_id("DEV", peer), "label_id": dev[peer][0],
                 "match_method": EXACT if dev[peer][1] == text else TECHNICAL}
                for peer in members if len(members) > 1
            ]), dev_label_conflict=conflict,
        ))
        if disposition in POOL_STATUSES:
            pool.append(dict(common, original_text=text, represented_source_ids=compact(
                [source_id("DEV", peer) for peer in members]
            )))
            after_labels[label] += 1
            if nearby:
                review_labels[label] += 1

    duplicate_groups = [members for members in groups.values() if len(members) > 1]
    conflict_groups = sum(len({dev[peer][0] for peer in members}) > 1 for members in duplicate_groups)
    stats = dict(
        counts=dict(counts), input_rows=len(dev), pool_rows=len(pool), dispositions={
            key: dispositions[key] for key in ("EXCLUDE", "HOLD", "DUPLICATE_PEER",
                                               "REVIEW_REQUIRED", "READY_FOR_CANONICAL_REVIEW")
        },
        dev_exact_duplicate_groups=sum(len(members) > 1 for members in exact_groups.values()),
        dev_duplicate_groups=len(duplicate_groups), dev_conflict_groups=conflict_groups,
        dev_same_label_duplicate_groups=len(duplicate_groups) - conflict_groups,
        input_labels={LABELS[i]: before_labels[i] for i in LABELS},
        pool_labels={LABELS[i]: after_labels[i] for i in LABELS},
        near_review_pool_labels={LABELS[i]: review_labels[i] for i in LABELS},
    )
    return ledger, pool, stats
