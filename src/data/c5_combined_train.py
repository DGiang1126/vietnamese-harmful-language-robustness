"""Deterministic preparation and typed readback for paired C5 TRAIN datasets."""
from collections import Counter
import csv
from itertools import zip_longest
import json

from src.data.c5a_source_expansion import method, require

CSV, JSONL = "combined_train.csv", "combined_train.jsonl"
SCHEMA_ID = "c5-combined-train-v1"
ORIGINAL, AUGMENTED = "ORIGINAL", "AUGMENTED"
STRATEGIES = ("C5_A", "C5_B")
FIELDS = {
    "free_text": ("string", False, "Exact C1 model-facing text or frozen perturbed_text"),
    "label_id": ("integer", False, "Frozen Original TRAIN gold label ID"),
    "record_id": ("string", False, "C1 namespace plus source ID for Original, frozen augmented_row_id for augmentation"),
    "record_type": ("string", False, "ORIGINAL or AUGMENTED"),
    "strategy": ("string", False, "SHARED for Original, C5_A or C5_B for augmentation"),
    "source_id": ("string", False, "Frozen C1 TRAIN identity"),
    "source_row_index": ("integer", False, "Zero-based C1 TRAIN source_row_index"),
    "recipe_id": ("string", True, "Frozen native recipe ID"),
    "augmented_row_id": ("string", True, "Frozen strategy-specific augmentation ID"),
    "allocation_ordinal": ("integer", True, "Original one-based frozen augmentation order"),
    "source_identity_sha256": ("string", False, "Frozen C1 source tuple fingerprint"),
    "text_sha256": ("string", False, "SHA-256 of exact UTF-8 free_text"),
    "canonical_text_sha256": ("string", True, "Frozen augmentation canonical text fingerprint"),
    "frozen_release_id": ("string", True, "Frozen augmented release identifier"),
    "phenomenon": ("string", True, "Frozen augmentation phenomenon"),
    "subtype": ("string", True, "Frozen augmentation subtype, including unspecified empty value"),
    "severity_k": ("integer", True, "Distinct original physical edits in frozen augmented record"),
    "label_preservation_status": ("string", True, "Frozen variant label-preservation assumption"),
    "variant_semantic_validation": ("string", True, "Frozen variant validation status"),
}
SCHEMA = {
    "schema_id": SCHEMA_ID,
    "columns": [{"name": name, "type": kind, "nullable": nullable, "description": detail}
                for name, (kind, nullable, detail) in FIELDS.items()],
    "model_input": {"text": "free_text", "label": "label_id"},
    "labels": {"0": "CLEAN", "1": "OFFENSIVE", "2": "HATE"},
    "csv": {"encoding": "UTF-8 no BOM", "record_terminator": "LF", "quoting": "all fields",
            "null_encoding": "empty field in nullable columns; augmented subtype empty string is preserved"},
    "jsonl": {"encoding": "UTF-8 no BOM", "record_terminator": "LF", "null_encoding": "native JSON null"},
    "order": ["Original TRAIN by source_row_index", "Augmented by source_row_index then allocation_ordinal"],
}


def original_record(source):
    sid, text = source["source_id"], source["original_text"]
    return {**dict.fromkeys(FIELDS), "free_text": text, "label_id": source["label_id"], "record_id": f"c1_v2:{sid}",
            "record_type": ORIGINAL, "strategy": "SHARED", "source_id": sid, "source_row_index": source["source_row_index"],
            "source_identity_sha256": source["source_hash"], "text_sha256": method.digest(text)}


def augmented_record(row, source, strategy, release_id):
    require(row["split"] == source["split"] == "TRAIN" and row["source_id"] == source["source_id"]
            and row["original_train_row_index"] == source["source_row_index"] and row["gold_label_id"] == source["label_id"]
            and row["source_identity_sha256"] == source["source_hash"] and row["original_raw_text"] == source["original_text"],
            f"Invalid frozen source lineage: {row['recipe_id']}")
    require(row["label_preservation_status"] == method.ASSUMPTION and row["variant_semantic_validation"] == "UNVERIFIED",
            f"Invalid variant review status: {row['recipe_id']}")
    return dict(free_text=row["perturbed_text"], label_id=row["gold_label_id"], record_id=row["augmented_row_id"], record_type=AUGMENTED,
                strategy=strategy, source_id=row["source_id"], source_row_index=row["original_train_row_index"], recipe_id=row["recipe_id"],
                augmented_row_id=row["augmented_row_id"], allocation_ordinal=row["allocation_ordinal"],
                source_identity_sha256=row["source_identity_sha256"], text_sha256=row["perturbed_text_sha256"],
                canonical_text_sha256=row["canonical_text_sha256"], frozen_release_id=release_id, phenomenon=row["phenomenon"],
                subtype=row["subtype"], severity_k=row["severity_k"], label_preservation_status=row["label_preservation_status"],
                variant_semantic_validation=row["variant_semantic_validation"])


def ordered_augmentation(rows):
    keys = [(row["source_row_index"], row["allocation_ordinal"]) for row in rows]
    require(len(set(keys)) == len(keys), "Frozen augmentation has an ordering tie")
    return sorted(rows, key=lambda row: (row["source_row_index"], row["allocation_ordinal"]))


def write_payload(folder, rows):
    with (folder / CSV).open("x", encoding="utf-8", newline="") as c, (folder / JSONL).open("x", encoding="utf-8", newline="\n") as j:
        writer = csv.DictWriter(c, FIELDS, lineterminator="\n", quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            j.write(method.compact(row) + "\n")


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames == list(FIELDS), "Combined TRAIN CSV schema mismatch")
        for row in reader:
            require(None not in row and None not in row.values(), "Combined TRAIN CSV width mismatch")
            for name, (kind, nullable, _) in FIELDS.items():
                value = row[name]
                if not value and nullable and (name != "subtype" or row["record_type"] == ORIGINAL):
                    row[name] = None
                elif kind == "integer":
                    row[name] = int(value)
                    require(str(row[name]) == value, f"Non-canonical integer in {name}")
            yield row


def read_jsonl(path):
    def unique_object(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Duplicate JSON field")
        return obj

    with path.open("rb") as stream:
        for line in stream:
            require(line.endswith(b"\n") and not line.endswith(b"\r\n"), "Expected UTF-8 JSONL with LF record terminator")
            row = json.loads(line.decode("utf-8"), object_pairs_hook=unique_object)
            require(isinstance(row, dict) and list(row) == list(FIELDS), "Combined TRAIN JSONL schema mismatch")
            require(all((value is None and FIELDS[name][1]) or type(value) is (int if FIELDS[name][0] == "integer" else str)
                        for name, value in row.items()), "Combined TRAIN JSONL field type mismatch")
            yield row


def verify_payload(folder, expected, guard):
    """Read both physical files and compare every typed field against the pinned projection."""
    records, ids, augmented_hashes = [], set(), set()
    labels, counts = {ORIGINAL: Counter(), AUGMENTED: Counter()}, Counter()
    for number, (csv_row, json_row, source) in enumerate(zip_longest(read_csv(folder / CSV), read_jsonl(folder / JSONL), expected), 1):
        require(csv_row is not None and json_row is not None and source is not None, f"Combined TRAIN row count mismatch at row {number}")
        require(csv_row == json_row, f"CSV/JSONL typed record mismatch at row {number}")
        changed = [name for name in FIELDS if csv_row[name] != source[name]]
        require(not changed, f"Pinned text, label, order or lineage mismatch at row {number}: {', '.join(changed)}")
        row = csv_row
        rid, typ, label = row["record_id"], row["record_type"], row["label_id"]
        require(rid and rid not in ids and label in (0, 1, 2) and row["source_id"].startswith("train_"),
                f"Invalid or duplicate TRAIN record identity at row {number}")
        digest = method.digest(row["free_text"])
        require(digest == row["text_sha256"], f"Exact text SHA-256 mismatch at row {number}")
        if typ == AUGMENTED:
            require(digest not in augmented_hashes and digest != row["canonical_text_sha256"] and not guard.check(row["free_text"], row["source_id"]),
                    f"Augmented duplicate, no-op or prohibited corpus overlap at row {number}")
            augmented_hashes.add(digest)
        ids.add(rid)
        counts[typ] += 1
        labels[typ][label] += 1
        records.append(row)
    return records, {"rows": len(records), "record_counts": dict(counts), "labels_by_record_type": labels,
                     "combined_labels": labels[ORIGINAL] + labels[AUGMENTED]}


def source_slots(rows):
    seen = Counter()
    slots = []
    for row in rows:
        sid = row["source_id"]
        slots.append([row["source_row_index"], sid, seen[sid]])
        seen[sid] += 1
    return slots, seen


def verify_pair(a, b, original_count, slot_sha):
    require(a[:original_count] == b[:original_count], "Original TRAIN prefix differs between strategies")
    a_slots, a_counts = source_slots(a[original_count:])
    b_slots, b_counts = source_slots(b[original_count:])
    require(a_slots == b_slots and a_counts == b_counts and method.digest(method.compact(a_slots)) == slot_sha,
            "Paired augmentation source-slot alignment mismatch")
    return {"shared_original_rows": original_count, "shared_augmented_sources": len(a_counts), "aligned_augmented_slots": len(a_slots),
            "source_slot_sha256": slot_sha, "source_usage_histogram": dict(Counter(a_counts.values()))}
