"""M10B external evidence. Never canonical gold or a replacement mapping."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

from src.eligibility.vilexnorm_relevance import verify_sources


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_inputs(root):
    """Revalidate M8B's full-order lineage BEFORE assigning raw rows to IDs.

    canonical_draft is read only by the existing lineage verifier for its QA
    count; neither it nor Pilot canonical_text can enter returned input records.
    """
    paths = {
        "raw": root / "data/raw/test.csv",
        "lineage": root / "data/interim/canonical_draft_with_source_id.csv",
        "pilot": root / "data/interim/pilot/pilot_200_sources.csv",
        "manifest": root / "data/interim/pilot/pilot_manifest.json",
    }
    hashes = {name: sha256(path) for name, path in paths.items()}
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    for name, expected in (
        ("raw", manifest["reference_sha256"]),
        ("lineage", manifest["source_sha256"]),
        ("pilot", manifest["output_sha256"]["pilot_200_sources.csv"]),
    ):
        if hashes[name] != expected:
            raise ValueError(f"Frozen M8B {name} SHA-256 mismatch")
    raw = pd.read_csv(paths["raw"], dtype=str, keep_default_na=False)
    lineage = pd.read_csv(paths["lineage"], dtype=str, keep_default_na=False)
    verified, stats = verify_sources(lineage, raw)
    with paths["pilot"].open(encoding="utf-8-sig", newline="") as stream:
        if next(csv.reader(stream)) != ["source_id", "canonical_text", "label"]:
            raise ValueError("Unexpected fixed Pilot schema")
    # Deliberately exclude canonical_text from the loaded Pilot frame.
    pilot = pd.read_csv(paths["pilot"], usecols=["source_id", "label"],
                        dtype=str, keep_default_na=False)
    if len(pilot) != 200 or pilot.source_id.nunique() != 200:
        raise ValueError("Fixed Pilot must have exactly 200 unique IDs")
    if pilot.source_id.tolist() != manifest["selected_source_ids"]:
        raise ValueError("Fixed Pilot ordering differs from frozen manifest")
    sources = pd.DataFrame({"source_id": verified.source_id,
                            "raw_text": raw.free_text, "label": raw.label_id})
    selected = select_pilot(sources.to_dict("records"), pilot.to_dict("records"))
    return sources.to_dict("records"), selected, {
        "paths": {k: str(v.resolve()) for k, v in paths.items()},
        "sha256": hashes, "full_test_verification": stats,
        "pilot_rows": len(selected), "pilot_labels_match": True,
        "pilot_order_preserved": True, "pilot_source_ids": pilot.source_id.tolist(),
        "input_text_column": "data/raw/test.csv::free_text",
        "label_encoding": {"0": "CLEAN", "1": "OFFENSIVE", "2": "HATE"},
        "method": "M8B verify_sources full text/label/order verification, then ID join; no suffix indexing",
    }


def select_pilot(sources, pilot):
    by_id = {row["source_id"]: row for row in sources}
    if len(by_id) != len(sources) or len({r["source_id"] for r in pilot}) != len(pilot):
        raise ValueError("Duplicate source IDs")
    selected = []
    for row in pilot:
        source = by_id.get(row["source_id"])
        if source is None:
            raise ValueError(f"Pilot source absent from verified Raw Test: {row['source_id']}")
        if row["label"] != source["label"]:
            raise ValueError(f"Pilot/Raw label mismatch: {row['source_id']}")
        selected.append({k: source[k] for k in ("source_id", "raw_text", "label")})
    return selected


def word_char(char):
    return char == "_" or char.isalnum() or unicodedata.category(char).startswith("M")


class DictionaryLookup:
    """Literal case-insensitive whole keys; all overlapping/repeated hits kept.

    Matching never changes Raw text; whitespace inside phrases is literal.
    Marks count as word characters so decomposed letters are not split.
    All published payload fields are retained, including HTML/string responses.
    """
    def __init__(self, dictionary):
        if not isinstance(dictionary, dict) or not dictionary:
            raise ValueError("Expected nonempty published dictionary object")
        self.entries = []
        for key, value in dictionary.items():
            if not isinstance(key, str) or not key.strip() or not isinstance(value, dict):
                raise ValueError("Malformed dictionary entry")
            if not isinstance(value.get("normalized"), list):
                raise ValueError(f"Missing normalized candidate list: {key}")
            self.entries.append((key, value, re.compile(r"(?=(" + re.escape(key) + r"))", re.IGNORECASE)))

    def lookup(self, text):
        hits = []
        for key, payload, pattern in self.entries:
            for match in pattern.finditer(text):
                start, end = match.span(1)
                if (start and word_char(text[start - 1])) or (end < len(text) and word_char(text[end])):
                    continue
                hits.append({"matched_surface": text[start:end], "start_char": start,
                             "end_char": end, "dictionary_key": key,
                             "normalized_candidates": payload["normalized"],
                             "published_entry": payload,
                             "evidence_type": "PUBLISHED_DICTIONARY_LOOKUP"})
        return sorted(hits, key=lambda h: (h["start_char"], h["end_char"], h["dictionary_key"]))


def dictionary_rows(sources, lookup):
    for source in sources:
        hits = lookup.lookup(source["raw_text"])
        yield {**source, "dictionary_matches_json": json.dumps(hits, ensure_ascii=False),
               "dictionary_hit_count": len(hits), "lookup_status": "MATCH" if hits else "NO_MATCH"}


def infer_one(source, predict):
    try:
        prediction, spans = predict(source["raw_text"])
        if not isinstance(prediction, str) or not isinstance(spans, list):
            raise ValueError("Invalid model output structure")
        return {**source, "normalized_prediction": prediction,
                "text_changed": prediction != source["raw_text"],
                "predicted_spans_json": json.dumps(spans, ensure_ascii=False, allow_nan=False),
                "inference_status": "SUCCESS", "error_message": ""}
    except Exception as exc:
        return {**source, "normalized_prediction": "", "text_changed": "",
                "predicted_spans_json": "[]", "inference_status": "ERROR",
                "error_message": f"{type(exc).__name__}: {exc}"}


def combine(pilot, dictionary, predictions):
    dictionaries = {r["source_id"]: r for r in dictionary}
    models = {r["source_id"]: r for r in predictions}
    if len(dictionaries) != len(dictionary) or len(models) != len(predictions):
        raise ValueError("Duplicate evidence IDs")
    if set(models) != {r["source_id"] for r in pilot}:
        raise ValueError("Predictions must cover exactly the fixed Pilot")
    output = []
    for source in pilot:
        a, b = dictionaries[source["source_id"]], models[source["source_id"]]
        if any(a[k] != source[k] or b[k] != source[k] for k in ("raw_text", "label")):
            raise ValueError("Evidence Raw text/label mismatch")
        output.append({**a, "visolex_normalized_prediction": b["normalized_prediction"],
                       **{k: b[k] for k in ("text_changed", "predicted_spans_json", "inference_status")},
                       "review_status": "MODEL_SUGGESTION_UNREVIEWED"})
    return output


def write_csv(path, rows):
    """Exclusive creation: never overwrite an earlier evidence dataset."""
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
