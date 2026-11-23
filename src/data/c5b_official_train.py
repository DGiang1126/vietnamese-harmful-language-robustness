"""C5-B strategy identifiers and adapters for the shared official TRAIN format."""
from collections import Counter
from itertools import zip_longest

from src.data import c5a_official_train as official
from src.data.c5a_source_expansion import method, require

VERSION = "c5b-official-targeted-augmented-train-s0-v1"
CSV = "c5b_targeted_augmented_train_s0_v1.csv"
JSONL = "c5b_targeted_augmented_train_s0_v1.jsonl"
FILE_NAMES = {official.CSV: CSV, official.JSONL: JSONL}
USAGE = {1: 8, 2: 3002}
AXIS_FIELDS = ("phenomenon", "gold_label_id", "severity_k")


def row_id(allocation_sha, recipe_id):
    return "c5b_aug_" + method.digest(method.compact([VERSION, allocation_sha, recipe_id]))


def materialize(spec, source, original, review, resources, edits, *, allocation_sha, revision, run_id):
    row = official.materialize(spec, source, original, review, resources, edits,
                               allocation_sha=allocation_sha, revision=revision, run_id=run_id)
    require(row["subtype"] == spec["subtype"], f"S0 subtype drift: {spec['recipe_id']}")
    return {**row, "augmented_row_id": row_id(allocation_sha, row["recipe_id"])}


def write_datasets(folder, rows):
    official.write_datasets(folder, rows)
    for shared, target in FILE_NAMES.items():
        (folder / shared).rename(folder / target)


def verify_records(rows, ids, guard, allocation_sha, marginals, reference_usage):
    usage = Counter()

    def shared_format():
        for row in rows:
            rid = row["recipe_id"]
            require(row["augmented_row_id"] == row_id(allocation_sha, rid), f"S0 augmented row ID drift: {rid}")
            usage[row["source_id"]] += 1
            # The shared validator expects the legacy C5-A ID namespace only.
            yield {**row, "augmented_row_id": official.row_id(allocation_sha, rid)}

    stats = official.verify_records(shared_format(), ids, guard, allocation_sha,
                                    expected_sources=len(reference_usage), marginals=marginals)
    require(usage == reference_usage and Counter(usage.values()) == USAGE, "S0 per-source counts differ from frozen C5-A")
    return {**stats, "usage_histogram": dict(Counter(usage.values())), "c5a_usage_match": "EXACT"}


def readback(folder, expected, ids, guard, allocation_sha, marginals, reference_usage):
    records = []
    csv_rows = official.read_csv_dataset(folder / CSV)
    jsonl_rows = official.read_jsonl_dataset(folder / JSONL)
    for a, b, native in zip_longest(csv_rows, jsonl_rows, expected):
        require(a is not None and a == b == native, f"CSV/JSONL/native typed readback mismatch at row {len(records) + 1}")
        records.append(a)
    stats = verify_records(records, ids, guard, allocation_sha, marginals, reference_usage)
    return records, stats
