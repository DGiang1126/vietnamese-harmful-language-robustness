"""Build review-only Small-LexNormViHSD evidence against the original ViHSD test.

This script never chooses a canonical form, edits Canonical Review, or marks a
corpus mapping approved. Source IDs are assigned by the project's verified
official test-row mapping (test_000001 through test_006680).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
SOURCE_URL = "https://github.com/AnhHoang0529/Small-LexNormViHSD"
LABELS = {"0": "CLEAN", "1": "OFFENSIVE", "2": "HATE"}
AMBIGUOUS_FORMS = {"t", "c", "m", "dm", "đm", "vl", "vc"}
TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
BASE_COLUMNS = [
    "canonical_core", "variant_core", "proposed_phenomenon", "count_total",
    "count_train", "count_dev", "count_test", "classification_reason", "note",
    "auto_confidence", "review_status", "num_raw_mapping_rows",
    "vihsd_source_count", "vihsd_position_count", "vihsd_clean_source_count",
    "vihsd_offensive_source_count", "vihsd_hate_source_count",
]
PROVENANCE_COLUMNS = [
    "source_name", "source_commit", "source_split_example",
    "source_record_id_example", "source_token_index_example",
    "example_input_context", "example_output_context",
    "source_record_ids_json", "alternative_candidates_json",
    "has_source_conflict", "evidence_type", "alignment_method", "source_url",
]
MAPPING_COLUMNS = BASE_COLUMNS + PROVENANCE_COLUMNS
SENTENCE_COLUMNS = [
    "source_split", "source_record_id", "input_tokens_json",
    "output_tokens_json", "input_text", "output_text", "input_token_count",
    "output_token_count", "alignment_status", "changed_position_count",
    "extractable_position_count", "exception_count", "exceptions_json",
]
QUEUE_COLUMNS = [
    "queue_type", "review_status", "review_reason", "variant_core",
    "canonical_core", "count_total", "source_split", "source_record_id",
    "token_index", "input_context", "output_context", "detail",
]
OCCURRENCE_COLUMNS = [
    "source_id", "source_row_number", "label", "variant_core",
    "canonical_core", "start_char", "end_char", "matched_surface",
    "offset_basis",
]


def nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def key(value: str) -> str:
    return nfc(value).casefold().strip()


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def technical_text(value: str) -> str:
    value = "".join(ch for ch in nfc(value) if unicodedata.category(ch) != "Cf")
    return value.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ").strip()


def write_csv(path: Path, fields: list[str], records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def source_commit(source_repo: Path) -> str:
    sha = subprocess.check_output(
        ["git", "-C", str(source_repo), "rev-parse", "HEAD"], text=True
    ).strip()
    changed = subprocess.check_output(
        ["git", "-C", str(source_repo), "status", "--porcelain", "--",
         "train_data.json", "test_data.json"], text=True
    ).strip()
    if changed:
        raise ValueError("Source JSON differs from the recorded Git commit")
    return sha


def make_exception(split: str, record_id: object, index: int | str,
                   before: str, after: str, reason: str,
                   input_context: str, output_context: str) -> dict:
    return {
        "queue_type": "SOURCE_EXCEPTION",
        "review_status": "needs_review",
        "review_reason": reason,
        "variant_core": key(before),
        "canonical_core": key(after),
        "count_total": "",
        "source_split": split,
        "source_record_id": record_id,
        "token_index": index,
        "input_context": input_context,
        "output_context": output_context,
        "detail": f"{before!r} -> {after!r}",
    }


def extract(source_repo: Path) -> tuple[list[dict], dict, list[dict], set, dict]:
    """Extract only aligned changed lexical pairs; preserve all exceptions."""
    sentences: list[dict] = []
    groups: dict[tuple[str, str], dict] = {}
    exceptions: list[dict] = []
    counts = Counter()
    seen_record_ids: set[tuple[str, object]] = set()
    for split, expected in (("train", 1962), ("test", 219)):
        path = source_repo / f"{split}_data.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, list) or len(records) != expected:
            raise ValueError(f"{path}: expected {expected} records")
        counts[f"{split}_records"] = len(records)
        for item in records:
            if not isinstance(item, dict) or not {"id", "input", "output"} <= item.keys():
                raise ValueError(f"{path}: malformed record")
            record_id, before, after = item["id"], item["input"], item["output"]
            if (split, record_id) in seen_record_ids:
                raise ValueError(f"Duplicate source record: {split}/{record_id}")
            seen_record_ids.add((split, record_id))
            if not isinstance(before, list) or not isinstance(after, list):
                raise ValueError(f"{split}/{record_id}: input/output must be arrays")
            if not all(isinstance(x, str) for x in before + after):
                raise ValueError(f"{split}/{record_id}: non-string token")
            input_context, output_context = dump(before), dump(after)
            row_issues: list[dict] = []
            changed = extractable = 0
            if len(before) != len(after):
                counts["unalignable_records"] += 1
                problem = make_exception(
                    split, record_id, "", "", "", "UNEQUAL_TOKEN_ARRAY_LENGTH",
                    input_context, output_context,
                )
                exceptions.append(problem)
                row_issues.append({"reason": problem["review_reason"]})
                alignment = "unalignable"
            else:
                alignment = "index_aligned_equal_length"
                for index, (original, normalized) in enumerate(zip(before, after)):
                    original, normalized = nfc(original), nfc(normalized)
                    if original == normalized:
                        continue
                    changed += 1
                    counts["changed_positions"] += 1
                    if not original.strip():
                        reason = "EMPTY_INPUT_TOKEN"
                    elif not normalized.strip():
                        reason = "EMPTY_OUTPUT_TOKEN"
                    elif not any(ch.isalpha() for ch in original):
                        reason = "NONLEXICAL_INPUT_TOKEN"
                    elif not any(ch.isalpha() for ch in normalized):
                        reason = "NONLEXICAL_OUTPUT_TOKEN"
                    elif key(original) == key(normalized):
                        reason = "CASE_OR_EDGE_WHITESPACE_ONLY"
                    elif lexical_tokens(original) == lexical_tokens(normalized):
                        reason = "PUNCTUATION_OR_SPACING_ONLY"
                    else:
                        reason = ""
                    if reason:
                        counts[f"exception_{reason.lower()}"] += 1
                        problem = make_exception(
                            split, record_id, index, original, normalized,
                            reason, input_context, output_context,
                        )
                        exceptions.append(problem)
                        row_issues.append({"token_index": index, "reason": reason,
                                           "input": original, "output": normalized})
                        continue
                    variant, canonical = key(original), key(normalized)
                    pair = (variant, canonical)
                    group = groups.setdefault(pair, {
                        "count_train": 0, "count_test": 0, "provenance": []
                    })
                    group[f"count_{split}"] += 1
                    group["provenance"].append({
                        "split": split, "record_id": record_id, "token_index": index,
                        "input_context": input_context,
                        "output_context": output_context,
                    })
                    extractable += 1
                    counts["extracted_positions"] += 1
            sentences.append({
                "source_split": split, "source_record_id": record_id,
                "input_tokens_json": input_context,
                "output_tokens_json": output_context,
                "input_text": " ".join(before), "output_text": " ".join(after),
                "input_token_count": len(before), "output_token_count": len(after),
                "alignment_status": alignment,
                "changed_position_count": changed,
                "extractable_position_count": extractable,
                "exception_count": len(row_issues),
                "exceptions_json": dump(row_issues),
            })
    return sentences, groups, exceptions, seen_record_ids, dict(counts)


def verify_test(raw_test: Path, lineage: Path) -> tuple[list[dict], dict]:
    raw, draft = read_csv(raw_test), read_csv(lineage)
    if len(raw) != 6680 or len(draft) != 6680:
        raise ValueError("ViHSD test and lineage must each have exactly 6,680 rows")
    if not raw or not {"free_text", "label_id"} <= raw[0].keys():
        raise ValueError("Original ViHSD Test must have free_text and label_id")
    required = {"source_id", "preprocessing_text", "label"}
    if not draft or not required <= draft[0].keys():
        raise ValueError("Established source-ID lineage file is missing required columns")
    sources = []
    exact_matches = 0
    for index, (original, linked) in enumerate(zip(raw, draft), 1):
        source_id = f"test_{index:06d}"
        label = original["label_id"]
        raw_text = original["free_text"]
        if linked["source_id"] != source_id or linked["label"] != label:
            raise ValueError(f"Source ID/label lineage mismatch at row {index}")
        if technical_text(raw_text) != linked["preprocessing_text"]:
            raise ValueError(f"Raw Test text lineage mismatch at row {index}")
        if raw_text == linked["preprocessing_text"]:
            exact_matches += 1
        if label not in LABELS:
            raise ValueError(f"Unsupported label {label!r} at row {index}")
        sources.append({
            "source_id": source_id, "source_row_number": index,
            "label": LABELS[label], "text": nfc(raw_text),
        })
    if len({s["source_id"] for s in sources}) != 6680:
        raise ValueError("ViHSD source IDs are not unique")
    return sources, {
        "rows": 6680, "unique_source_ids": 6680,
        "raw_vs_lineage_exact_matches": exact_matches,
        "raw_vs_lineage_technical_matches": 6680,
        "label_matches": 6680,
        "label_distribution": dict(Counter(s["label"] for s in sources)),
    }


def lexical_tokens(value: str) -> tuple[str, ...]:
    return tuple(match.group().casefold() for match in TOKEN_RE.finditer(nfc(value)))


def build_trie(variants: set[str]) -> dict:
    root: dict = {}
    for variant in sorted(variants):
        tokens = lexical_tokens(variant)
        if not tokens:
            raise ValueError(f"Empty token sequence for {variant!r}")
        node = root
        for token in tokens:
            node = node.setdefault(token, {})
        node.setdefault(None, []).append(variant)
    return root


def match_variants(sources: list[dict], variants: set[str]) -> list[dict]:
    """Match NFC/casefold token sequences; retain NFC Raw offsets."""
    trie = build_trie(variants)
    found: list[dict] = []
    for source in sources:
        tokens = list(TOKEN_RE.finditer(source["text"]))
        folded = [m.group().casefold() for m in tokens]
        for start in range(len(tokens)):
            node = trie
            for end in range(start, len(tokens)):
                node = node.get(folded[end])
                if node is None:
                    break
                for variant in node.get(None, []):
                    left, right = tokens[start].start(), tokens[end].end()
                    found.append({
                        "source_id": source["source_id"],
                        "source_row_number": source["source_row_number"],
                        "label": source["label"], "variant_core": variant,
                        "start_char": left, "end_char": right,
                        "matched_surface": source["text"][left:right],
                        "offset_basis": "NFC(raw free_text)",
                    })
    found.sort(key=lambda r: (
        int(r["source_row_number"]), int(r["start_char"]), int(r["end_char"]),
        r["variant_core"],
    ))
    if len({(r["source_id"], r["start_char"], r["end_char"], r["variant_core"])
            for r in found}) != len(found):
        raise AssertionError("Duplicate physical variant occurrence")
    return found


def enrich(groups: dict, physical: list[dict], source_commit_sha: str) -> tuple[list[dict], list[dict], list[dict]]:
    by_variant = defaultdict(list)
    candidates_by_variant = defaultdict(set)
    for pair in groups:
        candidates_by_variant[pair[0]].add(pair[1])
    for occurrence in physical:
        by_variant[occurrence["variant_core"]].append(occurrence)
    mappings, queue, candidate_occurrences = [], [], []
    for variant, canonical in sorted(groups):
        group = groups[(variant, canonical)]
        example = group["provenance"][0]
        hits = by_variant[variant]
        ids = {hit["source_id"] for hit in hits}
        status = ("needs_review" if variant in AMBIGUOUS_FORMS
                  or len(candidates_by_variant[variant]) > 1 else "unreviewed")
        alternatives = sorted(candidates_by_variant[variant] - {canonical})
        reason = ("AMBIGUOUS_RAW_FORM" if variant in AMBIGUOUS_FORMS else
                  "MULTIPLE_NORMALIZED_CANDIDATES" if alternatives else "")
        count = group["count_train"] + group["count_test"]
        record = {
            "canonical_core": canonical, "variant_core": variant,
            "proposed_phenomenon": "", "count_total": count,
            "count_train": group["count_train"], "count_dev": 0,
            "count_test": group["count_test"],
            "classification_reason": "ANNOTATED_INDEX_ALIGNED_TOKEN_PAIR",
            "note": "Reference evidence only; contextual validity and phenomenon unreviewed.",
            "auto_confidence": "", "review_status": status,
            "num_raw_mapping_rows": count,
            "vihsd_source_count": len(ids),
            "vihsd_position_count": len(hits),
            "vihsd_clean_source_count": len({h["source_id"] for h in hits if h["label"] == "CLEAN"}),
            "vihsd_offensive_source_count": len({h["source_id"] for h in hits if h["label"] == "OFFENSIVE"}),
            "vihsd_hate_source_count": len({h["source_id"] for h in hits if h["label"] == "HATE"}),
            "source_name": "Small-LexNormViHSD", "source_commit": source_commit_sha,
            "source_split_example": example["split"],
            "source_record_id_example": example["record_id"],
            "source_token_index_example": example["token_index"],
            "example_input_context": example["input_context"],
            "example_output_context": example["output_context"],
            "source_record_ids_json": dump([
                {"split": p["split"], "record_id": p["record_id"],
                 "token_index": p["token_index"]} for p in group["provenance"]
            ]),
            "alternative_candidates_json": dump(alternatives),
            "has_source_conflict": int(bool(alternatives)),
            "evidence_type": "ANNOTATED_CORPUS_TOKEN_PAIR",
            "alignment_method": "index_aligned_equal_length",
            "source_url": SOURCE_URL,
        }
        mappings.append(record)
        if status == "needs_review":
            queue.append({
                "queue_type": "MAPPING_REVIEW", "review_status": status,
                "review_reason": reason, "variant_core": variant,
                "canonical_core": canonical, "count_total": count,
                "source_split": example["split"],
                "source_record_id": example["record_id"],
                "token_index": example["token_index"],
                "input_context": example["input_context"],
                "output_context": example["output_context"],
                "detail": dump(alternatives),
            })
        for hit in hits:
            candidate_occurrences.append({
                **hit, "canonical_core": canonical,
            })
    candidate_occurrences.sort(key=lambda r: (
        int(r["source_row_number"]), int(r["start_char"]), int(r["end_char"]),
        r["variant_core"], r["canonical_core"],
    ))
    return mappings, queue, candidate_occurrences


def validate(mappings: list[dict], physical: list[dict], occurrences: list[dict],
             sources: list[dict]) -> dict:
    keys = [(r["variant_core"], r["canonical_core"]) for r in mappings]
    if len(keys) != len(set(keys)):
        raise AssertionError("Duplicate (variant_core, canonical_core) mapping")
    source_lookup = {s["source_id"]: s for s in sources}
    physical_by_variant = Counter(r["variant_core"] for r in physical)
    candidate_by_key = Counter((r["variant_core"], r["canonical_core"]) for r in occurrences)
    for row in mappings:
        variant, canonical = row["variant_core"], row["canonical_core"]
        if not variant or not canonical or row["review_status"] == "approved":
            raise AssertionError("Empty/automatically approved mapping")
        if int(row["vihsd_source_count"]) > 6680:
            raise AssertionError("Coverage exceeds official Test")
        if int(row["vihsd_position_count"]) != physical_by_variant[variant]:
            raise AssertionError("Physical position count mismatch")
        if int(row["vihsd_position_count"]) != candidate_by_key[(variant, canonical)]:
            raise AssertionError("Candidate occurrence count mismatch")
        label_sources = sum(int(row[f"vihsd_{label}_source_count"])
                            for label in ("clean", "offensive", "hate"))
        if label_sources != int(row["vihsd_source_count"]):
            raise AssertionError("Per-label source counts do not reconcile")
        if int(row["count_total"]) != int(row["count_train"]) + int(row["count_test"]):
            raise AssertionError("Corpus split counts do not reconcile")
    for hit in occurrences:
        source = source_lookup[hit["source_id"]]
        left, right = int(hit["start_char"]), int(hit["end_char"])
        if (source["text"][left:right] != hit["matched_surface"]
                or hit["label"] != source["label"]):
            raise AssertionError("Occurrence offset/source lineage mismatch")
    return {
        "unique_physical_variant_positions": len(physical),
        "candidate_occurrence_rows": len(occurrences),
        "matched_vihsd_sources": len({r["source_id"] for r in physical}),
        "unique_matched_variants": len({r["variant_core"] for r in physical}),
        "mapping_key_uniqueness": True,
        "occurrence_offset_and_label_consistency": True,
        "mapping_coverage_reconciliation": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-repo", type=Path,
                        default=REPO.parent / "Small-LexNormViHSD")
    parser.add_argument("--raw-test", type=Path, default=REPO / "data/raw/test.csv")
    parser.add_argument("--source-lineage", type=Path,
                        default=REPO / "data/interim/canonical_draft_with_source_id.csv")
    parser.add_argument("--main-output", type=Path,
                        default=REPO / "data/interim/small_lexnorm_mapping_vihsd_relevant.csv")
    parser.add_argument("--support-dir", type=Path,
                        default=REPO / "data/interim/canonical_evidence/small_lexnorm")
    args = parser.parse_args()
    source = args.source_repo.resolve()
    inputs = [source / "train_data.json", source / "test_data.json",
              args.raw_test.resolve(), args.source_lineage.resolve()]
    for path in inputs:
        if not path.is_file():
            parser.error(f"Missing required input: {path}")
    outputs = [args.main_output.resolve()] + [
        (args.support_dir / name).resolve() for name in (
            "small_lexnorm_sentence_pairs.csv", "small_lexnorm_mapping_all.csv",
            "small_lexnorm_mapping_review_queue.csv",
            "small_lexnorm_vihsd_candidate_occurrences.csv",
            "small_lexnorm_extraction_summary.json",
        )
    ]
    if len(set(outputs)) != len(outputs) or set(outputs) & set(inputs):
        parser.error("Outputs must be distinct and must not overwrite inputs")
    commit = source_commit(source)
    source_hashes = {p.name: sha256(p) for p in inputs[:2]}
    raw_hash, lineage_hash = sha256(inputs[2]), sha256(inputs[3])
    sentences, groups, exceptions, ids, extraction_counts = extract(source)
    for name in (
        "unalignable_records", "changed_positions", "extracted_positions",
        "exception_empty_input_token", "exception_empty_output_token",
        "exception_nonlexical_input_token", "exception_nonlexical_output_token",
        "exception_case_or_edge_whitespace_only",
        "exception_punctuation_or_spacing_only",
    ):
        extraction_counts.setdefault(name, 0)
    sources, lineage_report = verify_test(inputs[2], inputs[3])
    physical = match_variants(sources, {variant for variant, _ in groups})
    mappings, mapping_queue, occurrences = enrich(groups, physical, commit)
    checks = validate(mappings, physical, occurrences, sources)
    relevant = [r for r in mappings if r["vihsd_position_count"] > 0]
    queue = mapping_queue + exceptions
    review_count = sum(r["review_status"] == "needs_review" for r in mappings)
    summary = {
        "source": {
            "name": "Small-LexNormViHSD", "url": SOURCE_URL,
            "repository_path": str(source), "commit": commit,
            "file_sha256": source_hashes,
            "train_records": extraction_counts["train_records"],
            "test_records": extraction_counts["test_records"],
            "unique_split_record_ids": len(ids),
        },
        "vihsd_test": {
            "raw_path": str(inputs[2]), "raw_sha256": raw_hash,
            "source_id_lineage_path": str(inputs[3]),
            "source_id_lineage_sha256": lineage_hash,
            "matching_input": "NFC(original free_text)",
            "matching_method": "NFC casefold whole-token/whole-phrase sequence",
            "offset_basis": "NFC(raw free_text)",
            **lineage_report,
        },
        "extraction": {
            **extraction_counts,
            "sentence_pairs": len(sentences),
            "distinct_mapping_pairs": len(mappings),
            "mapping_pairs_matching_vihsd": len(relevant),
            "mapping_pairs_needing_review": review_count,
            "source_exception_rows": len(exceptions),
            "review_queue_rows": len(queue),
            "variants_with_multiple_candidates": sum(
                len({c for v, c in groups if v == variant}) > 1
                for variant in {v for v, _ in groups}
            ),
        },
        "coverage": checks,
        "policy": {
            "mapping_statuses": ["unreviewed", "needs_review"],
            "no_automatic_approval": True,
            "multiple_normalized_candidates_preserved": True,
            "count_train_test_are_small_lexnorm_frequencies": True,
            "vihsd_counts_are_raw_test_coverage": True,
            "candidate_occurrence_rows_repeat_a_physical_position_for_each_normalized_candidate": True,
            "count_dev": "0 because the source provides train and test only",
            "source_exception_policy": "Skipped from lexical mappings; retained in review queue and sentence-pair audit.",
            "provenance_join": "Join source_record_ids_json split/record_id to sentence_pairs.csv for the exact source input/output arrays.",
            "phenomenon_classification": "Not assigned from corpus evidence alone.",
        },
    }
    write_csv(outputs[0], MAPPING_COLUMNS, relevant)
    write_csv(outputs[1], SENTENCE_COLUMNS, sentences)
    write_csv(outputs[2], MAPPING_COLUMNS, mappings)
    write_csv(outputs[3], QUEUE_COLUMNS, queue)
    write_csv(outputs[4], OCCURRENCE_COLUMNS, occurrences)
    outputs[5].parent.mkdir(parents=True, exist_ok=True)
    outputs[5].write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
    if any(sha256(path) != initial for path, initial in
           zip(inputs, [*source_hashes.values(), raw_hash, lineage_hash])):
        raise AssertionError("An input changed during extraction")
    print(json.dumps({
        "source_commit": commit,
        "source_sha256": source_hashes,
        "train_records": extraction_counts["train_records"],
        "test_records": extraction_counts["test_records"],
        "mapping_pairs": len(mappings),
        "vihsd_relevant_pairs": len(relevant),
        "needs_review_pairs": review_count,
        "source_exceptions": len(exceptions),
        **checks,
    }, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
