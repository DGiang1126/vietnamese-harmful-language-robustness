"""Published NSW lookup evidence; no sentence normalization or candidate choice."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from urllib.request import urlopen

from src.canonical.visolex_evidence import sha256, word_char

COMMIT = "118724860f1f4aedc80b38b7ada5d88533e1a8ab"
URL = f"https://raw.githubusercontent.com/AnhHoang0529/vn-nsw-dictionary/{COMMIT}/vi-nsw-dict.json"
EXPECTED_SHA256 = "8b7b19a6af39f88b5ed07c307c7b3b6a64664dbf69e06e13a930ed5da9d90524"
EVIDENCE = "PUBLISHED_DICTIONARY_LOOKUP_DERIVED_FROM_VILEXNORM"
LOOKUP_COLUMNS = ["source_id", "raw_text", "label", "dictionary_matches_json", "dictionary_hit_count", "lookup_status"]
MAPPING_COLUMNS = [
    "variant_core", "canonical_core", "dictionary_key", "all_candidates_json",
    "candidate_count_for_key", "vihsd_source_count", "vihsd_position_count",
    "vihsd_clean_source_count", "vihsd_offensive_source_count", "vihsd_hate_source_count",
    "example_source_id", "example_raw_text", "review_status", "evidence_type",
]
RULES = {
    "input": "Original free_text, unchanged; labels remain original numeric IDs",
    "unicode": "NFC search projection, with all offsets mapped back to original Raw characters",
    "case": "Python re.IGNORECASE Unicode matching; no lowercasing of Raw",
    "lexical_boundaries": "No adjacent Unicode letters/digits/underscore/combining marks",
    "phrase_whitespace": "Key boundary whitespace ignored for search only; internal whitespace matches one or more Unicode whitespace characters; punctuation literal",
    "symbol_only_keys": "Standalone whitespace-delimited symbols only; do not match inside hashtags, arithmetic expressions or longer symbol runs",
    "positions": "All repeated/overlapping key occurrences; zero-based half-open offsets in original Raw",
    "core_fields": "variant_core and canonical_core are VERBATIM published key/candidate strings, including original whitespace and Unicode encoding; no semantic deduplication",
    "counts": "Key occurrence/source counts, repeated for each candidate; NOT candidate correctness counts; do not sum candidate-row counts to get corpus coverage",
    "provenance": "DERIVED FROM VILEXNORM; not an independent annotation source; all rows need review",
}


def parse_dictionary(content, expected=True):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key!r}")
            result[key] = value
        return result
    data = json.loads(content, object_pairs_hook=unique_object)
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected nonempty dictionary object")
    for key, values in data.items():
        if (not isinstance(key, str) or not key.strip() or not isinstance(values, list)
                or not values or not all(isinstance(v, str) and v.strip() for v in values)):
            raise ValueError(f"Invalid dictionary entry: {key!r}")
    if expected and (len(data) != 3506 or sum(map(len, data.values())) != 3748):
        raise ValueError("Published dictionary must contain 3506 keys and 3748 candidates")
    return data


def download_dictionary(path):
    """Retain exact downloaded bytes. Existing copies must match pinned hash."""
    existed = path.exists()
    if existed:
        content = path.read_bytes()
    else:
        with urlopen(URL, timeout=60) as response:
            content = response.read()
    data = parse_dictionary(content)
    digest = hashlib.sha256(content).hexdigest()
    if digest != EXPECTED_SHA256:
        raise ValueError(f"Pinned dictionary SHA-256 mismatch: {digest}; file not overwritten")
    if not existed:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)
    return data, {"source_url": URL, "pinned_commit": COMMIT, "sha256": digest,
                  "download_status": "VERIFIED_EXISTING" if existed else "DOWNLOADED",
                  "key_count": len(data), "candidate_mapping_count": sum(map(len, data.values())),
                  "source_provenance": "DERIVED_FROM_VILEXNORM", "independent_annotation_source": False}


def nfc_projection(raw):
    """NFC without losing original offsets (Vietnamese base + combining marks)."""
    text, spans = [], []
    start = 0
    for index in range(1, len(raw) + 1):
        if index == len(raw) or not unicodedata.combining(raw[index]):
            piece = unicodedata.normalize("NFC", raw[start:index])
            text.append(piece)
            spans.extend([(start, index)] * len(piece))
            start = index
    return "".join(text), spans


class NSWMatcher:
    def __init__(self, dictionary):
        self.dictionary = dictionary
        self.patterns = []
        for key in dictionary:
            search_key = unicodedata.normalize("NFC", key).strip()
            body = r"\s+".join(re.escape(part) for part in re.split(r"\s+", search_key))
            symbol_only = not any(word_char(c) for c in search_key)
            self.patterns.append((key, re.compile(r"(?=(" + body + r"))", re.IGNORECASE), symbol_only))

    def matches(self, raw):
        search, offsets = nfc_projection(raw)
        hits = []
        for key, pattern, symbol_only in self.patterns:
            for match in pattern.finditer(search):
                a, b = match.span(1)
                if symbol_only:
                    if (a and not search[a - 1].isspace()) or (b < len(search) and not search[b].isspace()):
                        continue
                elif (a and word_char(search[a - 1])) or (b < len(search) and word_char(search[b])):
                    continue
                start, end = offsets[a][0], offsets[b - 1][1]
                hits.append({"dictionary_key": key, "matched_surface": raw[start:end],
                             "start_char": start, "end_char": end,
                             "normalized_candidates": self.dictionary[key],
                             "match_kind": "standalone_symbol" if symbol_only else "lexical_key",
                             "evidence_type": EVIDENCE})
        return sorted(hits, key=lambda h: (h["start_char"], h["end_char"], h["dictionary_key"]))


def build_evidence(sources, dictionary):
    matcher = NSWMatcher(dictionary)
    lookup, occurrence = [], defaultdict(list)
    by_id = {r["source_id"]: r for r in sources}
    if len(by_id) != len(sources):
        raise ValueError("Duplicate source IDs")
    for source in sources:
        hits = matcher.matches(source["raw_text"])
        for hit in hits:
            occurrence[hit["dictionary_key"]].append((source["source_id"], hit["start_char"], hit["end_char"]))
        lookup.append({**source, "dictionary_matches_json": json.dumps(hits, ensure_ascii=False),
                       "dictionary_hit_count": len(hits), "lookup_status": "MATCH" if hits else "NO_MATCH"})
    mapping = []
    for key, positions in occurrence.items():
        ids = set(p[0] for p in positions)
        labels = Counter(by_id[sid]["label"] for sid in ids)
        example = by_id[positions[0][0]]
        for candidate in dict.fromkeys(dictionary[key]):
            mapping.append(dict(zip(MAPPING_COLUMNS, [
                key, candidate, key, json.dumps(dictionary[key], ensure_ascii=False), len(dictionary[key]),
                len(ids), len(positions), labels["0"], labels["1"], labels["2"],
                example["source_id"], example["raw_text"], "needs_review", EVIDENCE,
            ])))
    mapping.sort(key=lambda r: (-r["vihsd_source_count"], -r["vihsd_position_count"], r["variant_core"], r["canonical_core"]))
    matched = sum(r["dictionary_hit_count"] > 0 for r in lookup)
    stats = {"test_rows": len(sources), "matched_sentences": matched,
             "unmatched_sentences": len(sources) - matched, "coverage_fraction": matched / len(sources),
             "match_occurrences": sum(r["dictionary_hit_count"] for r in lookup),
             "matched_dictionary_keys": len(occurrence), "distinct_relevant_mapping_pairs": len(mapping),
             "symbol_only_occurrences": {k: len(occurrence.get(k, [])) for k in dictionary if not any(word_char(c) for c in k)},
             "matched_multiword_keys": sum(any(c.isspace() for c in k.strip()) for k in occurrence)}
    return lookup, mapping, stats
