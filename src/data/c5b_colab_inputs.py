"""Validate portable C5-B official inputs and index exact JSONL records."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re

from src.models.c3_frozen_inference import EXPECTED_LABELS, InferenceError, sha256_file


DATA = "official_dev"
PARTS = {"part1": 40088, "part2": 65732}
BASELINE = "C1_V2_20261115_234902_a582dece"
LAYOUT = {
    "authority/protocol_freeze_manifest.json": "95b7ab68954373d48e8b563f74108028eedcd4ace67b3631eac3661e122e9fc6",
    "authority/official_generation_manifest.json": "b1c738681910f0b62ff16e033cb1cff2bfb1b8152abf0758056214e065babb18",
    "authority/c5b_c1_v2_authority_binding_manifest.json": "63d85df510d6e2ad6ac03aec3feda86600ed41d3f2b3b96b127d11052ac2d789",
    "authority/c1_structural_snapshot.json": "d3799a54b744e9e15bda9ff57528ff7caa5a456681095c79061abede42960f16",
}
HASH = re.compile(r"[0-9a-f]{64}\Z")
LINEAGE = ("source_id", "source_row_index", "split", "gold_label_id", "gold_label", "canonical_sha256")
RECORD_AUDIT = ("record_id", "source_id", "gold_label_id", "source_row_index", "source_profile_line",
                "witness_line", "canonical_sha256", "input_sha256", "branch", "k", "recipe_id")


def require(ok, message):
    if not ok:
        raise InferenceError(message)


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def digest(payload):
    return sha256(payload).hexdigest()


def portable(root, name):
    require(isinstance(name, str) and name and "\\" not in name and ":" not in name
            and all(part not in ("", ".", "..") for part in name.split("/")), "Unsafe relative path")
    path = root.joinpath(*PurePosixPath(name).parts)
    require(path.resolve() == path.absolute() and path.is_relative_to(root), f"Nonlocal or symlink path: {name}")
    return path


def pin(path, expected, size=None):
    require(isinstance(expected, str) and HASH.fullmatch(expected) is not None, f"Invalid SHA-256: {path}")
    require(path.is_file() and (size is None or path.stat().st_size == size) and sha256_file(path) == expected,
            f"Missing or changed artifact: {path}")
    return path


def checked_json(path, expected):
    raw = path.read_bytes()
    require(isinstance(expected, str) and digest(raw) == expected, f"Missing/changed independent JSON pin: {path}")
    return json.loads(raw.decode("utf-8"))


def checksums(path):
    pins = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        checksum, name = line.split("  ", 1)
        require(HASH.fullmatch(checksum) and name not in pins, f"Invalid checksum inventory: {path}")
        pins[name] = checksum
    return pins


def verify_bundle(root, manifest_sha):
    manifest = checked_json(root / "bundle_manifest.json", manifest_sha)
    require(manifest["schema"] == "c5b-colab-preparation-bundle-v1" and manifest["baseline_id"] == BASELINE,
            "Unexpected portable bundle schema or baseline")
    files = manifest["files"]
    require(set(manifest["authority"]) == set(LAYOUT) and manifest["authority"] == LAYOUT, "Authority binding mismatch")
    for name, spec in files.items():
        pin(portable(root, name), spec["sha256"], spec["bytes"])
    require(all(files[name]["sha256"] == sha for name, sha in LAYOUT.items()), "Frozen authority hash mismatch")
    expected_inventory = {name: spec["sha256"] for name, spec in files.items()}
    expected_inventory["bundle_manifest.json"] = manifest_sha
    require(checksums(root / "SHA256SUMS.txt") == expected_inventory, "Portable checksum inventory mismatch")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() or p.is_symlink()}
    require(actual == set(expected_inventory) | {"SHA256SUMS.txt"}, "Extra or missing portable files")
    return manifest


def decode_record(raw):
    require(raw.endswith(b"\n") and not raw.endswith(b"\r\n"), "Expected UTF-8 JSONL with LF terminators")
    value = json.loads(raw.decode("utf-8"))
    require(isinstance(value, dict), "Expected one JSON object")
    return value


def records(path):
    with path.open("rb") as stream:
        offset = 0
        for raw in stream:
            yield offset, decode_record(raw)
            offset += len(raw)


@dataclass(frozen=True)
class Population:
    path: Path
    offsets: dict
    groups: dict

    def read(self, ids):
        with self.path.open("rb") as stream:
            for identity in ids:
                stream.seek(self.offsets[identity])
                row = decode_record(stream.readline())
                require(row["record_id"] == identity and digest(row["input_text"].encode("utf-8")) == row["input_sha256"],
                        "Indexed record identity/text changed")
                yield row


def check_group(part, rows):
    base = rows[0]
    require(all(tuple(r[k] for k in LINEAGE) == tuple(base[k] for k in LINEAGE) for r in rows), "Group lineage changed")
    if part == "part1":
        m = len(rows) - 1
        require(m >= 1 and [r["k"] for r in rows] == [0] + [1] * m, "Incomplete Part1 matched population")
        require(all(r["position_id"] == base["position_id"] and r["selected_distinct_variants"] == m
                    and r["weight_denominator"] == (m if r["k"] else 1) for r in rows), "Part1 position/weight mismatch")
        require(len({r["input_sha256"] for r in rows}) == len(rows), "Non-distinct Part1 variant")
        return
    require([r["k"] for r in rows] == [0, 1, 2, 3], "Incomplete Part2 quartet")
    require(len({r["input_sha256"] for r in rows}) == 4, "Non-distinct Part2 quartet")
    for r in rows:
        k, e = r["k"], r["E"]
        require(type(e) is int and e == base["E"] and e >= 3 and r["actual_severity"] == k / e
                and r["weight_denominator"] == 1 and r["operator"] == base["operator"]
                and r["subtype"] == base["subtype"] and r["phenomenon_id"] == base["phenomenon_id"]
                and r["edits"] == rows[-1]["edits"][:k]
                and r["position_footprints"] == rows[-1]["position_footprints"][:k]
                and len(r["position_footprints"]) == k, "Part2 severity, profile or cumulative recipe mismatch")


def load_official(root):
    protocol = checked_json(root / "authority/protocol_freeze_manifest.json", LAYOUT["authority/protocol_freeze_manifest.json"])
    generation = checked_json(root / "authority/official_generation_manifest.json", LAYOUT["authority/official_generation_manifest.json"])
    data = root / DATA
    specs = generation["dataset_outputs"]
    require(set(specs) == {p.name for p in data.iterdir()} and generation["dataset_version"] == "c5b-official-dev-v1",
            "Official file set/version mismatch")
    for name, spec in specs.items():
        pin(portable(data, name), spec["sha256"], spec["bytes"])
    require(checksums(data / "SHA256SUMS.txt") == {n: v["sha256"] for n, v in specs.items() if n != "SHA256SUMS.txt"},
            "Official SHA256SUMS mismatch against generation manifest")
    lineage = {}
    for _, row in records(data / "source_lineage.jsonl"):
        identity = row["source_id"]
        require(identity not in lineage and row["split"] == "DEV", "Bad source lineage")
        lineage[identity] = tuple(row[k] for k in LINEAGE)
    require(len(lineage) == specs["source_lineage.jsonl"]["records"], "Source lineage count mismatch")
    inventory = {f"{part}_inference_inputs.jsonl": [] for part in PARTS}
    for _, row in records(data / "record_hash_inventory.jsonl"):
        entries = inventory[row["artifact"]]
        require(row["record_line"] == len(entries) + 1, "Record hash inventory has an invalid line locator")
        entries.append(sha256(json_bytes(row)).digest())
    populations, all_ids, all_recipes, clean_ids = {}, set(), set(), {}
    for part, count in PARTS.items():
        name = f"{part}_inference_inputs.jsonl"
        require(len(inventory[name]) == count, "Record hash inventory count mismatch")
        key = "track_id" if part == "part1" else "condition_id"
        path = data / name
        offsets, groups, group_rows = {}, {}, []
        group = None
        for number, (offset, r) in enumerate(records(path), 1):
            rid, sid, k = r["record_id"], r["source_id"], r["k"]
            label = r["gold_label_id"]
            require(rid not in all_ids and re.fullmatch(r"dev_[0-9]{6}", sid) and type(label) is int
                    and EXPECTED_LABELS.get(label) == r["gold_label"] and tuple(r[f] for f in LINEAGE) == lineage.get(sid)
                    and r["label_preservation"] == "ASSUMED_LABEL_PRESERVATION" and r["semantic_validation"] == "UNVERIFIED"
                    and r["dataset_version"] == generation["dataset_version"], "Record identity/lineage/label mismatch")
            require(type(k) is int and 0 <= k <= (1 if part == "part1" else 3) and len(r["edits"]) == k
                    and r["branch"] == ("PERTURBED" if k else "CLEAN") and type(r["weight_numerator"]) is int
                    and r["weight_numerator"] == 1 and type(r["weight_denominator"]) is int
                    and r["input_text"].strip() and digest(r["input_text"].encode("utf-8")) == r["input_sha256"]
                    and (k != 0 or r["input_sha256"] == r["canonical_sha256"]), "Record text/branch/weight mismatch")
            token = (sid, r[key])
            if token != group:
                if group_rows:
                    check_group(part, group_rows)
                require(token not in groups, "Non-contiguous official group")
                group, group_rows = token, []
                groups[token] = []
            if part == "part1":
                require(protocol[part]["track_to_phenomenon"].get(r[key]) == r["phenomenon_id"], "Unknown Part1 track")
                if k == 0:
                    payload = json_bytes(["c5b-dev-p1-clean-v1", sid, r[key], r["canonical_sha256"]])[:-1]
                    require(rid == "c5b_p1_clean_" + digest(payload) and r["recipe_id"] is None and r["variant_id"] is None,
                            "Invalid Part1 canonical identity")
                    clean_ids[token] = rid
                else:
                    require(r["recipe_id"] == r["variant_id"] == rid and r["edits"][0]["position_id"] == r["position_id"],
                            "Invalid Part1 variant identity")
            else:
                require(r[key] in protocol[part]["conditions"] and r["recipe_id"] == rid, "Invalid Part2 condition/identity")
            if r["recipe_id"] is not None:
                require(re.fullmatch(r"c5r_[0-9a-f]{64}", rid), "Invalid recipe ID")
                all_recipes.add(rid)
            entry = {"artifact": name, "record_line": number, key: r[key], **{f: r[f] for f in RECORD_AUDIT}}
            require(number <= count and sha256(json_bytes(entry)).digest() == inventory[name][number - 1],
                    f"Record hash inventory/locator mismatch at {name}:{number}")
            all_ids.add(rid)
            offsets[rid] = offset
            groups[group].append(rid)
            group_rows.append(r)
        require(len(offsets) == count, f"Unexpected {part} population size")
        check_group(part, group_rows)
        populations[part] = Population(path, offsets, groups)
    audit = protocol["record_id_audit"]
    require(len(all_ids) == audit["total_ids"]
            and len(populations["part2"].groups) == protocol["part2"]["full_quartets"]
            and len(clean_ids) == audit["p1_clean"] and PARTS["part1"] - len(clean_ids) == audit["p1_perturbed"]
            and digest(json_bytes([clean_ids[key] for key in sorted(clean_ids)])[:-1]) == audit["p1_clean_ordered_ids_sha256"]
            and digest(json_bytes(sorted(all_recipes))[:-1]) == audit["p1_p2_recipe_id_set_sha256"], "Frozen record ID audit mismatch")
    return populations
