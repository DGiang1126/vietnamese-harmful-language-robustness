"""Exploratory lexical relevance audit; never final eligibility or approval."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

import pandas as pd

from src.eligibility.vilexnorm_mapping_classifier import _shared_edge_punctuation_removed


def technical_text(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text))
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ").strip()


def verify_sources(draft, reference, expected_rows=6680, text_column="free_text", label_column="label_id"):
    required = {"preprocessing_text", "canonical_draft", "label"}
    if not required.issubset(draft.columns):
        raise ValueError(f"Missing draft columns: {sorted(required - set(draft.columns))}")
    if len(draft) != expected_rows or len(reference) != expected_rows:
        raise ValueError(f"Expected {expected_rows} rows; draft={len(draft)}, reference={len(reference)}")
    if text_column not in reference or label_column not in reference:
        raise ValueError("Reference text/label column missing")
    raw = reference[text_column].reset_index(drop=True).fillna("").astype(str)
    target = draft.preprocessing_text.reset_index(drop=True).fillna("").astype(str)
    matches = raw.map(technical_text).eq(target)
    labels = pd.to_numeric(draft.label, errors="raise").reset_index(drop=True)
    label_matches = labels.eq(pd.to_numeric(reference[label_column], errors="raise").reset_index(drop=True))
    if not labels.isin([0, 1, 2]).all():
        raise ValueError("Labels must be 0, 1, 2")
    if not matches.all() or not label_matches.all():
        raise ValueError(f"Source order verification failed: text match={int(matches.sum())}, mismatch={int((~matches).sum())}; label mismatch={int((~label_matches).sum())}. No source IDs assigned.")
    out = draft.copy().reset_index(drop=True)
    ids = [f"test_{i + 1:06d}" for i in range(len(out))]
    if "source_id" in out and out.source_id.tolist() != ids:
        raise ValueError("Existing source_id conflicts with verified order")
    out["source_id"] = ids
    return out, {"rows": len(out), "exact_text_matches": int(raw.eq(target).sum()),
                 "technical_text_matches": int(matches.sum()), "text_mismatches": 0,
                 "label_matches": int(label_matches.sum()),
                 "empty_canonical_draft": int(out.canonical_draft.fillna("").str.strip().eq("").sum())}


def lexical_text(text):
    return unicodedata.normalize("NFC", str(text)).casefold().strip()


def tokenize(text):
    # Keep punctuation as tokens: do not bridge punctuation inside a phrase.
    return tuple(re.findall(r"\w+|[^\w\s]", lexical_text(text), flags=re.UNICODE))


def deduplicate_mappings(mappings):
    counts = ["count_total", "count_train", "count_dev", "count_test"]
    required = {"canonical", "variant", "proposed_phenomenon", "classification_reason", "auto_confidence", *counts}
    if not required.issubset(mappings.columns):
        raise ValueError(f"Missing mapping columns: {sorted(required - set(mappings.columns))}")
    rows = mappings.copy()
    if rows[["canonical", "variant"]].isna().any().any():
        raise ValueError("Null canonical/variant mapping")
    cores = [_shared_edge_punctuation_removed(lexical_text(c), lexical_text(v))
             for c, v in zip(rows.canonical, rows.variant)]
    rows["canonical_core"] = [c.strip() for c, _ in cores]
    rows["variant_core"] = [v.strip() for _, v in cores]
    for col in counts:
        rows[col] = pd.to_numeric(rows[col], errors="raise")
        if rows[col].isna().any() or (rows[col] < 0).any() or (rows[col] % 1 != 0).any():
            raise ValueError(f"Invalid mapping counts: {col}")
    if "note" not in rows:
        rows["note"] = ""
    records = []
    for key, group in rows.groupby(["canonical_core", "variant_core", "proposed_phenomenon"], sort=False, dropna=False):
        record = dict(zip(["canonical_core", "variant_core", "proposed_phenomenon"], key))
        record.update({col: int(group[col].sum()) for col in counts})
        for col in ["classification_reason", "note"]:
            record[col] = " | ".join(dict.fromkeys(str(v) for v in group[col].fillna("") if str(v)))
        levels = {"low": 0, "medium": 1, "high": 2}
        record["auto_confidence"] = min(group.auto_confidence, key=lambda value: levels[value])
        record.update(review_status="unreviewed", num_raw_mapping_rows=len(group))
        records.append(record)
    return pd.DataFrame(records)


def occurrence_statistics(canonicals, sources):
    """Tokenize sources once; scan each distinct canonical once via first-token index."""
    index = defaultdict(list)
    sentences = {}
    labels = {}
    for row in sources.itertuples(index=False):
        if pd.isna(row.canonical_draft) or not str(row.canonical_draft).strip():
            continue
        tokens = tokenize(row.canonical_draft)
        sentences[row.source_id] = tokens
        labels[row.source_id] = int(row.label)
        for position, token in enumerate(tokens):
            index[token].append((row.source_id, position))
    stats, coverage = {}, {}
    for canonical in dict.fromkeys(canonicals):
        needle = tokenize(canonical)
        ids, positions = set(), 0
        for source_id, position in index.get(needle[0], []) if needle else []:
            if sentences[source_id][position:position + len(needle)] == needle:
                ids.add(source_id)
                positions += 1
        coverage[canonical] = ids
        stats[canonical] = {"vihsd_source_count": len(ids), "vihsd_position_count": positions}
        for label, name in enumerate(["clean", "offensive", "hate"]):
            stats[canonical][f"vihsd_{name}_source_count"] = sum(labels[s] == label for s in ids)
    return stats, coverage


def relevance_audit(mappings, sources):
    lexical = deduplicate_mappings(mappings)
    stats, coverage = occurrence_statistics(lexical.canonical_core.unique(), sources)
    enriched = pd.concat([lexical.reset_index(drop=True), pd.DataFrame([stats[c] for c in lexical.canonical_core])], axis=1)
    relevant = enriched[enriched.vihsd_source_count > 0].copy()
    summary = []
    for phenomenon, group in relevant.groupby("proposed_phenomenon", sort=True):
        ids = set().union(*(coverage[c] for c in group.canonical_core.unique()))
        summary.append({"proposed_phenomenon": phenomenon, "num_mappings": len(group),
                        "num_unique_canonical": group.canonical_core.nunique(),
                        "total_vihsd_sources_covered": len(ids)})
    return lexical, relevant, pd.DataFrame(summary, columns=["proposed_phenomenon", "num_mappings", "num_unique_canonical", "total_vihsd_sources_covered"])
