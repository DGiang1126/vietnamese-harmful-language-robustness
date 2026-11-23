"""Exact C5-A TRAIN materialization, typed serialization and file QA."""
from collections import Counter
import csv
import json

from src.data import c5_c3_aligned as method, c5_train_candidates as c1
from src.data.c5a_source_expansion import CAP, MARGINALS, require

VERSION = "c5a-official-balanced-augmented-train-v2"
CSV = "c5a_balanced_augmented_train_v2.csv"
JSONL = "c5a_balanced_augmented_train_v2.jsonl"
FIELDS = {
    "allocation_ordinal": ("integer", "One-based row in the frozen V2 allocation"),
    "augmented_row_id": ("string", "Stable ID from dataset version, allocation SHA and recipe ID"),
    "recipe_id": ("string", "Exact selected native V2 recipe ID"),
    "source_id": ("string", "Frozen C1 ViHSD TRAIN identity"),
    "original_train_row_index": ("integer", "Zero-based frozen C1 TRAIN row index"),
    "split": ("string", "TRAIN"),
    "original_raw_text": ("string", "Exact raw C1 TRAIN text"),
    "canonical_text": ("string", "Exact recorded or reviewed canonical text"),
    "perturbed_text": ("string", "Exact native augmented text and eventual model training input"),
    "gold_label_id": ("integer", "Frozen Original TRAIN label ID 0/1/2"),
    "gold_label_name": ("string", "Frozen label name CLEAN/OFFENSIVE/HATE"),
    "label_provenance": ("string", "C1 run, ViHSD revision, identity locator and frozen split SHA"),
    "label_preservation_status": ("string", "ASSUMED_LABEL_PRESERVATION"),
    "variant_semantic_validation": ("string", "UNVERIFIED at variant level"),
    "phenomenon": ("string", "Native C5-A phenomenon"),
    "subtype": ("string", "Explicit native route, binding subtype or structural Spacing operator. Empty when unspecified."),
    "severity_k": ("integer", "Number of distinct original physical edit positions"),
    "track_or_profile": ("string", "Native C5-A track/condition ID"),
    "original_edit_positions_json": ("array", "Original zero-based half-open Unicode offsets, position IDs, footprints and origins"),
    "edit_operations_json": ("array", "Ordered witnessed edits and their native bindings"),
    "mapping_or_operator_ids_json": ("object", "Operator, mapping and rule IDs from the witnessed bindings"),
    "recipe_origin": ("string", "BASELINE or STEP4_REVIEWED_EXPANSION source pool"),
    "allocation_retention": ("string", "RETAINED_V1 or REPLACEMENT as recorded by V2"),
    "source_review_provenance": ("object", "Recorded canonical review state and pinned evidence locators"),
    "resource_profile_id": ("string", "Profile key used to look up authority and resource pins"),
    "resource_authority_hashes_json": ("object", "Named profile resource and authority SHA-256 pins, expanded in the manifest"),
    "source_identity_sha256": ("string", "C1 digest of compact (original row index, exact raw text, gold label)"),
    "canonical_text_sha256": ("string", "SHA-256 of exact canonical UTF-8 text"),
    "perturbed_text_sha256": ("string", "SHA-256 of exact perturbed UTF-8 text"),
    "generator_revision": ("string", "Git revision of the pinned native renderer checkout"),
    "generation_run_id": ("string", "Versioned C5-A generation run identity"),
}


def row_id(allocation_sha, recipe_id):
    return "c5a_aug_" + method.digest(method.compact([VERSION, allocation_sha, recipe_id]))


def bound_edits(source, profile, witness, positions, footprints):
    edits = []
    for e in witness["edits"]:
        p = positions[e["position_id"]]
        literal = next((item for item in p.literals if item.replacement == e["replacement"]), None)
        require(literal is not None and p.origin in ("F", "G"), f"Unbound literal: {witness['recipe_id']}")
        edits.append(method.Edit(p, literal))
    pos = tuple(e.position for e in edits)
    require([list(p.footprint) if p.footprint else None for p in pos] == footprints,
            f"Frozen footprints differ: {witness['recipe_id']}")
    require(source.source_id == witness["source_id"] and profile.id == witness["profile"], "Witness source or profile mismatch")
    return tuple(edits)


def materialize(spec, source, original, lineage, resources, edits, *, allocation_sha, revision, run_id):
    rid = spec["recipe_id"]
    profile = method.PROFILES[spec["profile"]]
    k = int(spec["k"])
    positions = tuple(e.position for e in edits)
    require(profile in (method.PART1 if k == 1 else method.PART2) and k in (1, 2, 3) and len(edits) == k
            and len({(p.start, p.end) for p in positions}) == k and method._compatible(positions), f"Invalid physical edit contract: {rid}")
    method._check_route(profile, positions)
    rendered = method._render(source, profile, edits)
    require(isinstance(rendered, str) and rendered != source.canonical, f"Native renderer rejected recipe: {rid}")
    recipe = method.Recipe(source, profile, edits, rendered)
    witness = recipe.witness()
    require(method.compact(witness) == method.compact(json.loads(spec["witness"])) and recipe.id == rid
            and source.canonical_sha256 == spec["canonical_sha256"] and witness["rendered_sha256"] == spec["rendered_sha256"],
            f"Native witness, canonical or rendered text hash failure: {rid}")
    require((spec["source_id"], spec["label_id"], spec["source_sha256"], spec["split"], spec["label_preservation"]) ==
            (source.source_id, str(original["label_id"]), original["source_hash"], "TRAIN", method.ASSUMPTION)
            and source.label_id == original["label_id"] and original["split"] == "TRAIN"
            and (profile.phenomenon, profile.operator, profile.route) == (spec["phenomenon"], spec["operator"], spec["route"]),
            f"Frozen TRAIN label or resource binding mismatch: {rid}")
    bindings = [b for e in edits for b in e.literal.bindings]
    subtypes = {b.subtype for b in bindings if b.subtype}
    require(len(subtypes) <= 1 and (not profile.route or not subtypes or subtypes == {profile.route}), f"Mixed subtype: {rid}")
    subtype = profile.route or next(iter(subtypes), "")
    if not subtype and profile.phenomenon == "spacing_manipulation":
        subtype = profile.operator
    return dict(allocation_ordinal=int(spec["allocation_ordinal"]), augmented_row_id=row_id(allocation_sha, rid), recipe_id=rid,
        source_id=source.source_id, original_train_row_index=original["source_row_index"], split="TRAIN",
        original_raw_text=original["original_text"], canonical_text=source.canonical, perturbed_text=rendered,
        gold_label_id=source.label_id, gold_label_name=c1.LABELS[source.label_id], label_provenance=original["provenance"],
        label_preservation_status=method.ASSUMPTION, variant_semantic_validation="UNVERIFIED", phenomenon=profile.phenomenon,
        subtype=subtype, severity_k=k, track_or_profile=profile.id,
        original_edit_positions_json=[dict(position_id=p.id, start=p.start, end=p.end, origin=p.origin,
                                           footprint=list(p.footprint) if p.footprint else None) for p in positions],
        edit_operations_json=json.loads(method.compact(witness["edits"])),
        mapping_or_operator_ids_json={"operator": profile.operator, "mapping_ids": sorted({b.mapping_id for b in bindings if b.mapping_id}),
                                      "rule_ids": sorted({b.rule_id for b in bindings})},
        recipe_origin="STEP4_REVIEWED_EXPANSION" if spec["source_pool"] == "STEP4_REVIEWED_EXPANSION" else "BASELINE",
        allocation_retention=spec["retention"], source_review_provenance=lineage, resource_profile_id=profile.id,
        resource_authority_hashes_json=resources, source_identity_sha256=original["source_hash"],
        canonical_text_sha256=source.canonical_sha256, perturbed_text_sha256=witness["rendered_sha256"],
        generator_revision=revision, generation_run_id=run_id)


def write_datasets(folder, rows):
    with (folder / CSV).open("x", encoding="utf-8", newline="") as c, (folder / JSONL).open("x", encoding="utf-8", newline="\n") as j:
        writer = csv.DictWriter(c, FIELDS, lineterminator="\n", quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: method.compact(value) if FIELDS[key][0] in ("array", "object") else value for key, value in row.items()})
            j.write(method.compact(row) + "\n")


def read_csv_dataset(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames == list(FIELDS), "CSV schema or field order mismatch")
        for row in reader:
            require(None not in row and None not in row.values(), f"Missing/additional CSV fields: {row.get('recipe_id')}")
            yield {key: json.loads(value) if FIELDS[key][0] in ("array", "object") else int(value) if FIELDS[key][0] == "integer" else value
                   for key, value in row.items()}


def read_jsonl_dataset(path):
    with path.open("rb") as stream:
        for line in stream:
            require(line.endswith(b"\n") and not line.endswith(b"\r\n"), "Expected JSONL UTF-8 LF")
            row = json.loads(line.decode("utf-8"))
            require(isinstance(row, dict) and list(row) == list(FIELDS), "JSONL schema or field order mismatch")
            yield row


def verify_records(rows, ids, guard, allocation_sha, *, expected_sources=3010, marginals=MARGINALS):
    by_source, origin, retention = Counter(), Counter(), Counter()
    axes = (Counter(), Counter(), Counter())
    hashes, seen, augmented_ids = set(), set(), set()
    count = 0
    for count, row in enumerate(rows, 1):
        rid, sid = row["recipe_id"], row["source_id"]
        require(count <= len(ids) and count == row["allocation_ordinal"] and rid == ids[count-1] and rid not in seen,
                f"Unexpected allocation count, order or recipe ID at row {count}: {rid}")
        require(row["augmented_row_id"] == row_id(allocation_sha, rid) and row["augmented_row_id"] not in augmented_ids
                and row["split"] == "TRAIN" and sid.startswith("train_")
                and type(row["gold_label_id"]) is int and c1.LABELS[row["gold_label_id"]] == row["gold_label_name"]
                and row["label_preservation_status"] == method.ASSUMPTION and row["variant_semantic_validation"] == "UNVERIFIED",
                f"Identity, label or split QA failed: {rid}")
        sha = method.digest(row["perturbed_text"])
        matches = guard.check(row["perturbed_text"], sid)
        require(sha == row["perturbed_text_sha256"] and sha not in hashes and not matches
                and row["perturbed_text"] != row["canonical_text"] and method.digest(row["canonical_text"]) == row["canonical_text_sha256"],
                f"Materialized collision, text hash drift or no-op: {rid} / {matches}")
        k = row["severity_k"]
        spread = row["original_edit_positions_json"]
        require(type(k) is int and len({(p["start"], p["end"]) for p in spread}) == k
                and len(spread) == len(row["edit_operations_json"]) == k, f"Physical edit readback failed: {rid}")
        hashes.add(sha)
        seen.add(rid)
        augmented_ids.add(row["augmented_row_id"])
        by_source[sid] += 1
        origin[row["recipe_origin"]] += 1
        retention[row["allocation_retention"]] += 1
        for axis, value in zip(axes, (row["phenomenon"], row["gold_label_id"], k), strict=True):
            axis[value] += 1
    require(count == len(ids) and len(by_source) == expected_sources and max(by_source.values(), default=0) <= CAP,
            "Row count, source count or global cap failed")
    require(axes == marginals, "Output marginal quotas differ")
    return {"rows": count, "unique_sources": len(by_source), "max_per_source": max(by_source.values()), "marginals": axes,
            "origin": dict(origin), "allocation_retention": dict(retention)}
