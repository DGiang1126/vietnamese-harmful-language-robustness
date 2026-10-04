"""Export published Small-LexNormViHSD sentence pairs with verified ViHSD TRAIN labels.

The three-column output is a reference corpus, not a Canonical Reference or a
normalization mapping. Source JSON tokens are joined exactly as published.
Unverifiable labels remain empty.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_LABELS = {"0": "CLEAN", "1": "OFFENSIVE", "2": "HATE"}
COLUMNS = ("original_text", "normalized_text", "label")
SOURCE_URL = "https://github.com/AnhHoang0529/Small-LexNormViHSD"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_text(text: str) -> str:
    """Ignore only case, whitespace, invisible format and emoji variation marks."""
    text = unicodedata.normalize("NFC", text).casefold()
    return "".join(
        char for char in text
        if not char.isspace()
        and unicodedata.category(char) != "Cf"
        and char not in "\ufe0e\ufe0f"
    )


def lexical_signature(text: str) -> str:
    """Punctuation/emoji-independent corroboration, never a label by itself."""
    text = unicodedata.normalize("NFC", text).casefold()
    return "".join(char for char in text if char.isalnum())


def load_label_map(path: Path) -> dict[str, str]:
    mapping = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = re.fullmatch(r"\s*([0-2]):\s*(CLEAN|OFFENSIVE|HATE)\s*", line)
        if match:
            mapping[match.group(1)] = match.group(2)
    if mapping != EXPECTED_LABELS:
        raise ValueError(f"Unverified label mapping in {path}: {mapping}")
    return mapping


def load_reference(source_root: Path) -> tuple[list[dict], str, dict[str, str]]:
    readme = source_root / "README.md"
    if not readme.is_file() or "Small-LexNormViHSD" not in readme.read_text(encoding="utf-8"):
        raise ValueError("Missing or unexpected Small-LexNormViHSD README")
    commit = subprocess.check_output(
        ["git", "-C", str(source_root), "rev-parse", "HEAD"], text=True
    ).strip()
    modified = subprocess.check_output(
        ["git", "-C", str(source_root), "status", "--porcelain", "--",
         "train_data.json", "test_data.json"], text=True
    ).strip()
    if modified:
        raise ValueError("Published JSON files have local modifications")
    rows = []
    hashes = {}
    seen_ids = set()
    for split, expected in (("train", 1962), ("test", 219)):
        path = source_root / f"{split}_data.json"
        hashes[path.name] = sha256(path)
        source_rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(source_rows, list) or len(source_rows) != expected:
            raise ValueError(f"{path} must contain exactly {expected} records")
        for record in source_rows:
            if not isinstance(record, dict) or not {"id", "input", "output"} <= record.keys():
                raise ValueError(f"Malformed {split} source record")
            record_id = record["id"]
            if not isinstance(record_id, int) or isinstance(record_id, bool):
                raise ValueError(f"Invalid {split} source record ID: {record_id!r}")
            if record_id in seen_ids:
                raise ValueError(f"Duplicate external source ID: {record_id}")
            seen_ids.add(record_id)
            before, after = record["input"], record["output"]
            if (not isinstance(before, list) or not isinstance(after, list)
                    or not all(isinstance(token, str) for token in before + after)):
                raise ValueError(f"Invalid input/output token arrays at {split}/{record_id}")
            rows.append({
                "split": split, "id": record_id,
                "input_tokens": before, "output_tokens": after,
                "original_text": " ".join(before),
                "normalized_text": " ".join(after),
            })
    if len(rows) != 2181:
        raise AssertionError("Source record count mismatch")
    return rows, commit, hashes


def load_train(path: Path) -> tuple[list[dict[str, str]], dict, dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["free_text", "label_id"]:
            raise ValueError(f"Unexpected ViHSD TRAIN schema: {reader.fieldnames}")
        rows = list(reader)
    if len(rows) != 24048:
        raise ValueError(f"Expected 24,048 ViHSD TRAIN rows, found {len(rows)}")
    compact_index = defaultdict(list)
    lexical_index = defaultdict(list)
    for index, row in enumerate(rows):
        if row["label_id"] not in EXPECTED_LABELS:
            raise ValueError(f"Unexpected ViHSD label at train row {index}")
        compact_index[compact_text(row["free_text"])].append(index)
        lexical_index[lexical_signature(row["free_text"])].append(index)
    return rows, compact_index, lexical_index


def resolve_label(item: dict, train: list[dict], compact_index: dict,
                  lexical_index: dict, label_map: dict) -> tuple[str, str]:
    """Require confirmed ID+text or a content match with one unambiguous label."""
    record_id = item["id"]
    exact_key = compact_text(item["original_text"])
    candidates = compact_index.get(exact_key, []) if exact_key else []
    if record_id in candidates:
        return label_map[train[record_id]["label_id"]], "id_and_text_verified"
    labels = {train[index]["label_id"] for index in candidates}
    if len(labels) == 1:
        return label_map[next(iter(labels))], "content_match_same_label"
    if candidates:
        return "", "conflicting_labels_for_matching_text"

    # A unique TRAIN row at the same ID with the same letters/digits can differ
    # only in punctuation or emoji. This is corroboration, not fuzzy matching.
    lexical_key = lexical_signature(item["original_text"])
    lexical_candidates = lexical_index.get(lexical_key, []) if len(lexical_key) >= 10 else []
    if lexical_candidates == [record_id]:
        return label_map[train[record_id]["label_id"]], "id_and_unique_lexical_signature"
    return "", "no_verifiable_text_match"


def render_csv(rows: list[dict]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow((
            row["original_text"], row["normalized_text"], row["label"]
        ))
    return buffer.getvalue().encode("utf-8-sig")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path,
                        default=PROJECT_ROOT.parent / "Small-LexNormViHSD")
    parser.add_argument("--vihsd-train", type=Path,
                        default=PROJECT_ROOT / "data/raw/train.csv")
    parser.add_argument("--label-config", type=Path,
                        default=PROJECT_ROOT / "configs/labels.yaml")
    parser.add_argument("--output", type=Path, default=(
        PROJECT_ROOT / "data/interim/canonical_evidence/small_lexnorm"
        / "small_lexnorm_sentence_reference.csv"
    ))
    args = parser.parse_args()
    source_root = args.source_root.resolve()
    train_path = args.vihsd_train.resolve()
    label_path = args.label_config.resolve()
    output = args.output.resolve()
    source_files = [source_root / "train_data.json", source_root / "test_data.json"]
    inputs = [*source_files, source_root / "README.md", train_path, label_path]
    for path in inputs:
        if not path.is_file():
            parser.error(f"Missing required input: {path}")
    if output in {path.resolve() for path in inputs}:
        parser.error("Output must not overwrite an input")

    before_hashes = {str(path): sha256(path) for path in inputs}
    label_map = load_label_map(label_path)
    references, commit, source_hashes = load_reference(source_root)
    train, compact_index, lexical_index = load_train(train_path)
    decision_methods = Counter()
    unresolved = []
    for item in references:
        item["label"], method = resolve_label(
            item, train, compact_index, lexical_index, label_map
        )
        decision_methods[method] += 1
        if not item["label"]:
            unresolved.append({
                "external_split": item["split"],
                "external_record_id": item["id"],
                "reason": method,
            })
    distribution = Counter(item["label"] for item in references if item["label"])
    if sum(distribution.values()) + len(unresolved) != 2181:
        raise AssertionError("Label accounting mismatch")
    if sum(item["split"] == "train" for item in references) != 1962:
        raise AssertionError("Small-LexNorm train records missing")
    if sum(item["split"] == "test" for item in references) != 219:
        raise AssertionError("Small-LexNorm test records missing")
    for item in references:
        if (item["original_text"] != " ".join(item["input_tokens"])
                or item["normalized_text"] != " ".join(item["output_tokens"])):
            raise AssertionError("Published token reconstruction changed")
    data = render_csv(references)
    if any(sha256(path) != before_hashes[str(path)] for path in inputs):
        raise AssertionError("An input changed during export")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        if output.read_bytes() != data:
            raise FileExistsError(f"Existing research output differs: {output}")
        action = "verified_existing_without_overwrite"
    else:
        with output.open("xb") as handle:
            handle.write(data)
        action = "created"
    with output.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        exported = list(reader)
    if header != list(COLUMNS) or len(exported) != 2181:
        raise AssertionError("Export schema/row-count mismatch")
    for index, (actual, item) in enumerate(zip(exported, references)):
        if actual != [item["original_text"], item["normalized_text"], item["label"]]:
            raise AssertionError(f"UTF-8 round-trip mismatch at row {index + 1}")
    if any(sha256(path) != before_hashes[str(path)] for path in inputs):
        raise AssertionError("An input changed after export")
    report = {
        "output": str(output), "output_action": action,
        "output_sha256": hashlib.sha256(data).hexdigest(),
        "source_url": SOURCE_URL, "source_root": str(source_root),
        "source_commit": commit, "source_json_sha256": source_hashes,
        "vihsd_train_path": str(train_path),
        "vihsd_train_sha256": before_hashes[str(train_path)],
        "label_config_sha256": before_hashes[str(label_path)],
        "source_records": {"train": 1962, "test": 219, "total": 2181},
        "vihsd_train_rows": len(train),
        "column_order": list(COLUMNS),
        "matched_labels": 2181 - len(unresolved),
        "unresolved_labels": len(unresolved),
        "label_distribution": dict(distribution),
        "match_methods": dict(decision_methods),
        "unresolved_records": unresolved,
        "source_inputs_unchanged": True,
        "utf8_sig_roundtrip": True,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
