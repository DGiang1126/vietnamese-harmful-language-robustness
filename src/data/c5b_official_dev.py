"""Materialize the pinned Step 3 DEV witnesses without selecting any edits."""

from collections import Counter
from contextlib import ExitStack
import csv
from dataclasses import dataclass
from fractions import Fraction
from hashlib import file_digest
from itertools import product
import json
from pathlib import Path

from src.data import c5_c3_aligned as method, c5_c3_aligned_io as aligned_io


VERSION = "c5b-official-dev-v1"
LABELS = {0: "CLEAN", 1: "OFFENSIVE", 2: "HATE"}
PART1 = "part1_inference_inputs.jsonl"
PART2 = "part2_inference_inputs.jsonl"
SOURCES = "source_lineage.jsonl"
RECORDS = "record_hash_inventory.jsonl"
MERGE = "part1_merge_eligibility.jsonl"
SENSITIVITY = "part1_sensitivity_membership.json"
STREAMS = (PART1, PART2, SOURCES, RECORDS, MERGE)
ANCHORS = {
    "protocol": ("results/c5/20261120_c5b_evaluation_protocol_freeze_v1/protocol_freeze_manifest.json",
                 "95b7ab68954373d48e8b563f74108028eedcd4ace67b3631eac3661e122e9fc6"),
    "step3": ("results/c5/20261120_c3_aligned_step3_coverage_v3/input_output_manifest.json",
              "a8070a2cbbba9e0a0b4a15d01e1d644ab8ca069a29ae6c64a8dd99de988dcc92"),
    "c1": ("results/c5/20261120_c5b_c1_v2_authority_binding_v1/c5b_c1_v2_authority_binding_manifest.json",
           "63d85df510d6e2ad6ac03aec3feda86600ed41d3f2b3b96b127d11052ac2d789"),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def file_pin(path):
    with path.open("rb") as stream:
        return {"sha256": file_digest(stream, "sha256").hexdigest(), "bytes": path.stat().st_size}


def json_line(value):
    return (method.compact(value) + "\n").encode("utf-8")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def read_jsonl(path):
    with path.open("rb") as stream:
        for line, raw in enumerate(stream, 1):
            try:
                yield line, json.loads(raw)
            except ValueError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{line}") from exc


@dataclass
class FrozenInputs:
    protocol: dict
    c1: dict
    sources: tuple
    paths: dict
    pins: dict


def load_inputs(root):
    paths, pins = {}, {}

    def pin(name, path, checksum, size=None):
        observed = file_pin(path)
        require(observed["sha256"] == checksum and (size is None or observed["bytes"] == size),
                f"Input pin mismatch: {path}")
        paths[name] = path
        pins[name] = {"path": str(path), **observed}

    for name, (relative, checksum) in ANCHORS.items():
        pin(name, root / relative, checksum)
    protocol, step3, c1 = (json.loads(paths[name].read_bytes()) for name in ANCHORS)
    require(protocol["protocol_status"] == "FROZEN" and protocol["gates"]["PROTOCOL_FREEZE"] == "PASS"
            and protocol["part1"]["required"] and protocol["part2"]["required"]
            and step3["qa_status"]["DEV"] == "PASS", "Freeze or Step 3 QA gate failed")
    require(c1["c1_authority"]["checkpoint_binding"] == "PASS"
            and c1["c1_authority"]["run_id"] == "C1_OPTUNA_V2_20261115_234902_a582dece"
            and not c1["model_loading_policy"]["fallback_allowed"], "C1 V2 binding drift")
    for model, model_dir in c1["owner_confirmed_primary_directories"].items():
        binding = c1["models"][model]
        contract = binding["execution_input_contract"]
        require(binding["best_model_path"] == model_dir and contract["use_fast"] is False
                and contract["max_length"] == 128 and contract["truncation"] is True
                and contract["external_segmentation"] == "NONE"
                and contract["input_contract"] == "EXACT_TEXT_NO_EXTERNAL_PREPROCESSING"
                and c1["runtime"]["pinned_inference_numeric_contract"]["dtype"] == "float32",
                f"Future C1 tokenizer or checkpoint contract drift: {model}")
    require(set(c1["models"]) == set(c1["owner_confirmed_primary_directories"]) ==
            set(protocol["scoring"]["model_ids"]), "C1 model roster drift")
    require({v: k for k, v in LABELS.items()} == c1["label_mapping"] == protocol["scoring"]["label_ids"],
            "Fixed label registry drift")

    coverage_folder = Path(step3["output_dirs"]["DEV"])
    dev_files = {Path(rel): rec for rel, rec in step3["outputs"]["DEV"].items()}
    protocol_pins = {Path(name): rec["sha256"] for name, rec in protocol["inputs"].items()}
    for name in ("manifest.json", "source_profiles.jsonl", "part1_selected_witnesses.jsonl",
                 "part2_quartet_witnesses.jsonl", "part1_source_status.csv", "part2_source_status.csv",
                 "part1_coverage_by_track.csv", "part2_coverage_by_condition.csv", "exclusion_reasons.csv"):
        relative = coverage_folder / name
        expected = dev_files[relative]
        require(expected["sha256"] == protocol_pins[relative], f"Protocol/Step 3 pin conflict: {relative}")
        pin(name, root / relative, expected["sha256"], expected["bytes"])
    for name in ("C5B_DEV_EVALUATION_PROTOCOL_FROZEN.md", "owner_decision_register_frozen.csv"):
        expected = protocol["output_artifacts"][name]
        pin(name, paths["protocol"].parent / name, expected["sha256"], expected["bytes"])
    qa = Path(ANCHORS["step3"][0]).parent / "qa_decision.md"
    expected = {Path(n): x for n, x in step3["outputs"]["SUMMARY"].items()}[qa]
    pin("step3_qa_decision", root / qa, expected["sha256"], expected["bytes"])

    cov = json.loads(paths["manifest.json"].read_bytes())
    sources, source_pins = aligned_io.load_population(root, "DEV")
    (canonical, checksum), = source_pins.items()
    pin("canonical_dev", Path(canonical), checksum)
    require(cov["split"] == "DEV" and cov["source_pins"] == source_pins
            and protocol_pins[Path(canonical)] == checksum
            and cov["source_count"] == len(sources) == protocol["verified_counts"]["dev_sources"]
            and cov["source_digest"] == aligned_io.source_digest(sources) == step3["population_source_digests"]["DEV"]
            and cov["method"] == method.VERSION and cov["label_preservation"] == method.ASSUMPTION,
            "Canonical DEV identity or method drift")
    require(cov["method_pins"] == aligned_io.method_pins(), "Step 3 method bytes changed")
    require(cov["profiles"] == list(method.PROFILES)
            and protocol["part1"]["tracks"] == [p.id for p in method.PART1]
            and protocol["part2"]["conditions"] == [p.id for p in method.PART2]
            and protocol["part1"]["track_to_phenomenon"] == {p.id: p.phenomenon for p in method.PART1},
            "Frozen Part 1/Part 2 registry drift")
    require(cov["outputs"]["source_profiles.jsonl"] ==
            {"sha256": pins["source_profiles.jsonl"]["sha256"], "rows": len(sources)*len(method.PROFILES)},
            "Position grid manifest drift")
    return FrozenInputs(protocol, c1, sources, paths, pins)


def clean_record_id(source, track, identity):
    return identity["clean_prefix"] + method.digest(method.compact(
        [identity["clean_hash_domain"], source.source_id, track, source.canonical_sha256]))


def position_from_evidence(row):
    literals = tuple(method.Literal(form["replacement"], tuple(
        method.Binding(**{**b, "warnings": tuple(b["warnings"])}) for b in form["bindings"]))
        for form in row["literals"])
    return method.Position(row["id"], row["start"], row["end"], row["original"], literals,
                           row["origin"], tuple(row["holds"]), tuple(row["footprint"]) if row["footprint"] else None)


def replay_witness(source, profile, witness, frozen_positions):
    """Bind exactly the witnessed literals, then execute the frozen renderer."""
    context = f"{source.source_id}/{profile.id}/{witness.get('recipe_id')}"
    try:
        require(type(witness["k"]) is int and len(witness["edits"]) == witness["k"],
                "Witness edit count differs from k")
        edits = []
        for edit in witness["edits"]:
            p = frozen_positions[edit["position_id"]]
            require((p.start, p.end, p.original, p.origin) ==
                    (edit["start"], edit["end"], edit["original"], edit["origin"]),
                    "Original span or F/G origin drift")
            literal = next((v for v in p.literals if v.replacement == edit["replacement"]), None)
            require(literal is not None and p.origin in ("F", "G"), "Literal not pinned at this position")
            edits.append(method.Edit(p, literal))
        method._check_route(profile, [e.position for e in edits])
        rendered = method._render(source, profile, edits)
        require(rendered is not None, "Frozen renderer rejected the edits")
        recipe = method.Recipe(source, profile, tuple(edits), rendered)
        require(method.compact(recipe.witness()) == method.compact(witness),
                "Witness identity, binding or rendered SHA-256 mismatch")
        return rendered, [e.position.footprint for e in edits]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{context}: {exc}") from exc


def validate_quartet(witnesses, where):
    require([w["k"] for w in witnesses] == [0, 1, 2, 3]
            and len({w["recipe_id"] for w in witnesses}) == 4
            and len({w["rendered_sha256"] for w in witnesses}) == 4
            and len({e["position_id"] for e in witnesses[-1]["edits"]}) == 3
            and all(w["edits"] == witnesses[-1]["edits"][:k] for k, w in enumerate(witnesses)),
            f"Invalid full quartet or cumulative edit order: {where}")


def required_next(stream, where):
    value = next(stream, None)
    require(value is not None, f"Missing frozen record at {where}")
    return value


def validate_profile_row(source, profile, row, status, is_part1):
    where = f"{source.source_id}/{profile.id}"
    binding = (source.source_id, source.label_id, source.canonical_sha256, profile.id)
    require((row["source_id"], row["label_id"], row["canonical_sha256"], row["profile"]) == binding
            and (status["source_id"], int(status["label_id"]), status["canonical_sha256"], status["profile"]) == binding
            and status["gold_label"] == LABELS[source.label_id] and status["phenomenon"] == profile.phenomenon
            and status["operator"] == profile.operator and status["subtype"] == profile.route
            and status["semantic_validation"] == "UNVERIFIED"
            and (row["E"], row["unavailable"]) == (int(status["E"]), status["unavailable"]),
            f"Frozen source/profile lineage mismatch: {where}")
    witnesses = row["witnesses"]
    require(bool(witnesses) == (status["status"] == "REPLAYABLE")
            and not (row["unavailable"] and witnesses), f"Frozen evidence availability mismatch: {where}")
    if is_part1:
        position = status["selected_position_id"]
        require(len(witnesses) == int(status["selected_distinct_variants"])
                and bool(position) == bool(witnesses)
                and all(w["k"] == 1 and len(w["edits"]) == 1 and w["edits"][0]["position_id"] == position for w in witnesses)
                and len({w["rendered_sha256"] for w in witnesses}) == len(witnesses),
                f"Part 1 frozen position or alternatives mismatch: {where}")
    else:
        require(bool(witnesses) == (status["full_quartet"] == "1")
                and [w["recipe_id"] for w in witnesses] == json.loads(status["recipe_ids"]),
                f"Part 2 frozen recipe membership drift: {where}")
        if witnesses:
            validate_quartet(witnesses, where)


def common(source, profile, text, rid, branch, source_index, profile_line, witness_line, denominator=1):
    return dict(dataset_version=VERSION, split="DEV", source_id=source.source_id,
                gold_label_id=source.label_id, gold_label=LABELS[source.label_id],
                canonical_sha256=source.canonical_sha256, phenomenon_id=profile.phenomenon, operator=profile.operator,
                subtype=profile.route, record_id=rid, branch=branch, input_text=text, input_sha256=method.digest(text),
                weight_numerator=1, weight_denominator=denominator, label_preservation=method.ASSUMPTION,
                semantic_validation="UNVERIFIED", source_row_index=source_index,
                source_profile_line=profile_line, witness_line=witness_line)


def profile_records(inputs, streams, source, source_index, profile, row, status, profile_line, is_part1):
    where = f"{source.source_id}/{profile.id}"
    witnesses = row["witnesses"]
    if not witnesses:
        return
    positions = row["positions"]
    edited = {e["position_id"] for w in witnesses for e in w["edits"]}
    pool = {p["id"]: position_from_evidence(p) for p in positions if p["id"] in edited}
    require(set(pool) == edited, f"Witness references absent original position: {where}")
    if is_part1:
        ids = inputs.protocol["part1"]["record_identity"]
        pos = status["selected_position_id"]
        clean = common(source, profile, source.canonical, clean_record_id(source, profile.id, ids),
                       "CLEAN", source_index, profile_line, None)
        yield PART1, dict(**clean, track_id=profile.id, k=0, position_id=pos, variant_id=None, recipe_id=None,
                          selected_distinct_variants=len(witnesses), edits=[])
        for w in witnesses:
            ln, exported = required_next(streams[PART1], where)
            require(exported == w, f"Part 1 exported witness differs at line {ln}: {where}/{w['recipe_id']}")
            rendered, _ = replay_witness(source, profile, w, pool)
            p = common(source, profile, rendered, w["recipe_id"], "PERTURBED", source_index, profile_line,
                       ln, len(witnesses))
            yield PART1, dict(**p, track_id=profile.id, k=1, position_id=pos, variant_id=w["recipe_id"],
                              recipe_id=w["recipe_id"], selected_distinct_variants=len(witnesses), edits=w["edits"])
    else:
        ln, exported = required_next(streams[PART2], where)
        E = row["E"]
        require(type(E) is int and E >= 3 and exported ==
                dict(source_id=source.source_id, label_id=source.label_id, profile=profile.id, E=E,
                     actual_severity=[k/E for k in range(4)], witnesses=witnesses),
                f"Part 2 exported quartet differs at line {ln}: {where}")
        for k, w in enumerate(witnesses):
            rendered, footprints = replay_witness(source, profile, w, pool)
            require(k != 0 or rendered == source.canonical, f"k0 canonical bytes drift: {where}")
            p = common(source, profile, rendered, w["recipe_id"], "CLEAN" if k == 0 else "PERTURBED",
                       source_index, profile_line, ln)
            yield PART2, dict(**p, condition_id=profile.id, k=k, E=E, actual_severity=exported["actual_severity"][k],
                              recipe_id=w["recipe_id"], edits=w["edits"], position_footprints=footprints)


def expected_rows(inputs):
    paths = inputs.paths
    native = read_jsonl(paths["source_profiles.jsonl"])
    status_streams = {PART1: read_csv(paths["part1_source_status.csv"]),
                      PART2: read_csv(paths["part2_source_status.csv"])}
    streams = {PART1: read_jsonl(paths["part1_selected_witnesses.jsonl"]),
               PART2: read_jsonl(paths["part2_quartet_witnesses.jsonl"])}
    merge_errors = {}
    for row in read_csv(paths["exclusion_reasons.csv"]):
        if (row["part"], row["profile"]) == ("PART1", "Spacing_v2_MERGE"):
            require(row["source_id"] not in merge_errors, f"Duplicate MERGE disposition: {row['source_id']}")
            merge_errors[row["source_id"]] = row
    for source_index, source in enumerate(inputs.sources):
        require(source.source_id.startswith("dev_"), f"Unexpected split: {source.source_id}")
        yield SOURCES, dict(source_id=source.source_id, source_row_index=source_index, split="DEV",
                            gold_label_id=source.label_id, gold_label=LABELS[source.label_id],
                            canonical_text=source.canonical, canonical_sha256=source.canonical_sha256)
        split_count = None
        for profile in (*method.PART1, *method.PART2):
            name = PART1 if profile in method.PART1 else PART2
            where = f"{source.source_id}/{profile.id}"
            profile_line, row = required_next(native, where)
            status = required_next(status_streams[name], where)
            validate_profile_row(source, profile, row, status, name == PART1)
            if profile.id == "Spacing_v2_SPLIT":
                split_count = len(row["witnesses"])
            if profile.id == "Spacing_v2_MERGE":
                exclusion = merge_errors.pop(source.source_id, None)
                require((exclusion is None) == bool(row["witnesses"]), f"MERGE ledger/witness disagreement: {where}")
                if exclusion:
                    kind = "RUNTIME_OR_GUARD_UNAVAILABLE" if row["unavailable"] else "NO_WITNESS"
                    reason = row["unavailable"] or "NO_ADMITTED_POSITION"
                    require(exclusion["gold_label"] == LABELS[source.label_id] and exclusion["kind"] == kind
                            and exclusion["reason"] == reason, f"MERGE exclusion lineage differs: {where}")
                yield MERGE, dict(source_id=source.source_id, gold_label_id=source.label_id,
                                  gold_label=LABELS[source.label_id], canonical_sha256=source.canonical_sha256,
                                  profile=profile.id, status=status["status"], E=row["E"], unavailable=row["unavailable"],
                                  merge_witness_count=len(row["witnesses"]), split_witness_count=split_count,
                                  exclusion=exclusion, source_profile_line=profile_line)
            yield from profile_records(inputs, streams, source, source_index, profile, row, status,
                                       profile_line, name == PART1)
    require(not merge_errors, "Unmatched MERGE exclusions")
    for stream in (native, *streams.values(), *status_streams.values()):
        require(next(stream, None) is None, "Extra frozen records after DEV replay")


def roundtrip_records(inputs):
    counts = Counter()
    for name, row in expected_rows(inputs):
        counts[name] += 1
        yield name, row
        if name in (PART1, PART2):
            keys = ("record_id", "source_id", "gold_label_id", "source_row_index", "source_profile_line",
                    "witness_line", "canonical_sha256", "input_sha256", "branch", "k", "recipe_id")
            profile_key = "track_id" if name == PART1 else "condition_id"
            yield RECORDS, dict(artifact=name, record_line=counts[name], **{k: row[k] for k in (*keys, profile_key)})


def verify_cohorts(inputs, counts, strata, p1_groups, p2_groups, clean_ids, recipes, merge_counts):
    protocol = inputs.protocol
    expected = protocol["verified_counts"]
    require(counts == {PART1: protocol["part1"]["logical_records_per_model"],
                       PART2: protocol["part2"]["logical_records_per_model"],
                       SOURCES: expected["dev_sources"], MERGE: expected["dev_sources"],
                       RECORDS: protocol["record_id_audit"]["total_ids"]}, f"Output census drift: {counts}")
    require(len(p1_groups) == expected["part1_matched_pairs"] and len(p2_groups) == expected["part2_complete_quartets"],
            "Missing matched Part 1 pairs or Part 2 quartets")
    for where, group in p1_groups.items():
        m, branches, total = group
        require(branches == {"CLEAN": 1, "PERTURBED": m} and total == 1,
                f"Part 1 branches or source-balanced weights drift: {where}")
    require(all(levels == {0, 1, 2, 3} for levels in p2_groups.values()), "Part 2 k cohort is incomplete")
    frozen_ids = protocol["record_id_audit"]
    require(method.digest(method.compact([clean_ids[k] for k in sorted(clean_ids)])) ==
            frozen_ids["p1_clean_ordered_ids_sha256"]
            and method.digest(method.compact(sorted(recipes))) == frozen_ids["p1_p2_recipe_id_set_sha256"],
            "Frozen logical clean or recipe ID inventory drift")
    tracks = {}
    for x in read_csv(inputs.paths["part1_coverage_by_track.csv"]):
        profile, label = x["profile"], x["gold_label"]
        clean = strata[PART1, profile, label, 0]
        bad = strata[PART1, profile, label, 1]
        require((clean, bad) == (int(x["witness_sources"]), int(x["selected_distinct_variants"])),
                f"Part 1 track/label census differs: {profile}/{label}")
        tracks.setdefault(profile, {})[label] = {"clean": clean, "perturbed": bad}
    conditions = {}
    p2_scope = {row["condition"]: row for row in protocol["part2"]["full_quartets_by_label"]}
    for x in read_csv(inputs.paths["part2_coverage_by_condition.csv"]):
        profile, label = x["profile"], x["gold_label"]
        nums = [strata[PART2, profile, label, k] for k in range(4)]
        n = int(x["full_quartets"])
        require(nums == [n]*4 and n == p2_scope[profile][label], f"Part 2 condition/label census differs: {profile}/{label}")
        conditions.setdefault(profile, {})[label] = {f"k{k}": value for k, value in enumerate(nums)}
    require(dict(merge_counts) == protocol["merge_unavailable"]["census"], "Frozen MERGE and separate SPLIT census drift")
    return tracks, conditions


def verify_sensitivity(protocol, p1_groups, source_labels):
    sensitivity = protocol["sensitivity"]
    expected = set(product(protocol["part1"]["tracks"], LABELS))
    seen, variant_count, members = set(), 0, 0
    for group in sensitivity["strata"]:
        track, label = group["track_id"], group["label_id"]
        key = track, label
        rows = group["ordered_membership"]
        require(key in expected and key not in seen and group["gold_label"] == LABELS[label]
                and len(rows) == sensitivity["count_per_stratum"], f"Sensitivity group drift: {key}")
        seen.add(key)
        ids = [x["source_id"] for x in rows]
        require(len(ids) == len(set(ids))
                and method.digest(method.compact(ids)) == group["ordered_source_ids_sha256"],
                f"Frozen sensitivity membership/order drift: {key}")
        order = []
        for rank, row in enumerate(rows, 1):
            sid = row["source_id"]
            digest = method.digest(method.compact([sensitivity["namespace"], track, label, sid]))
            require(row["rank"] == rank and row["rank_sha256"] == digest and source_labels.get(sid) == label
                    and (sid, track) in p1_groups and p1_groups[sid, track][0] == row["variants"],
                    f"Frozen sensitivity member/alternatives drift: {track}/{sid}")
            order.append((digest, sid))
            variant_count += row["variants"]
        require(order == sorted(order), f"Frozen sensitivity rank order drift: {key}")
        members += len(rows)
    require(seen == expected and members == sensitivity["source_track_pairs"]
            and variant_count == sensitivity["perturbed_witness_references"], "Sensitivity census drift")
    return {"strata": len(seen), "source_track_pairs": members, "perturbed_witness_references": variant_count}


def materialize(inputs, staged):
    """Write deterministic UTF-8/LF files into an unpublished run directory."""
    with ExitStack() as stack:
        writers = {name: stack.enter_context((staged / name).open("xb")) for name in STREAMS}
        for name, row in roundtrip_records(inputs):
            writers[name].write(json_line(row))
    with (staged / SENSITIVITY).open("xb") as stream:
        stream.write(json_line(inputs.protocol["sensitivity"]))


def verify_readback(inputs, staged):
    """Exhaustively compare binary readback to an independent replay pass."""
    counts, strata = Counter(), Counter()
    p1_groups, p2_groups = {}, {}
    source_labels, clean_ids, records, recipes = {}, {}, set(), set()
    merge_counts = {label: Counter(coverage_denominator=0, matched_merge_cohort=0, unavailable_cases=0,
                                   without_position=0, unavailable_with_valid_merge=0,
                                   unavailable_with_valid_split=0) for label in (*LABELS.values(), "ALL")}
    with ExitStack() as stack:
        readers = {name: stack.enter_context((staged / name).open("rb")) for name in STREAMS}
        for name, expected in roundtrip_records(inputs):
            counts[name] += 1
            raw = readers[name].readline()
            where = f"{name}:{counts[name]} {expected.get('source_id')}/{expected.get('record_id', '')}"
            require(raw == json_line(expected), f"Output bytes differ from frozen replay: {where}")
            row = json.loads(raw)
            sid = row["source_id"]
            if name == SOURCES:
                require(sid not in source_labels and row["split"] == "DEV"
                        and method.digest(row["canonical_text"]) == row["canonical_sha256"],
                        f"Source identity or canonical SHA drift: {where}")
                source_labels[sid] = row["gold_label_id"]
            elif name == MERGE:
                available, unavailable = bool(row["merge_witness_count"]), bool(row["unavailable"])
                require(not (available and unavailable), f"Unavailable MERGE source has a record: {where}")
                for label in (row["gold_label"], "ALL"):
                    merge_counts[label].update(coverage_denominator=1, matched_merge_cohort=int(available),
                        unavailable_cases=int(unavailable), without_position=int(not available and not unavailable),
                        unavailable_with_valid_merge=int(unavailable and available),
                        unavailable_with_valid_split=int(unavailable and bool(row["split_witness_count"])))
            elif name in (PART1, PART2):
                rid, label, k = row["record_id"], row["gold_label"], row["k"]
                profile = row["track_id"] if name == PART1 else row["condition_id"]
                branch = row["branch"]
                require(rid not in records and row["split"] == "DEV" and sid.startswith("dev_")
                        and source_labels.get(sid) == row["gold_label_id"] and LABELS[row["gold_label_id"]] == label
                        and method.digest(row["input_text"]) == row["input_sha256"]
                        and branch == ("CLEAN" if k == 0 else "PERTURBED")
                        and (row["input_sha256"] == row["canonical_sha256"]) == (k == 0),
                        f"Record identity, branch, split, label or text hash drift: {where}")
                records.add(rid)
                if row["recipe_id"] is not None:
                    require(rid == row["recipe_id"], f"Frozen recipe ID drift: {where}")
                    recipes.add(rid)
                strata[name, profile, label, k] += 1
                strata[name, profile, "ALL", k] += 1
                weight = Fraction(row["weight_numerator"], row["weight_denominator"])
                group = sid, profile
                if name == PART1:
                    m = row["selected_distinct_variants"]
                    size, branches, total = p1_groups.get(group, (m, Counter(), Fraction()))
                    require(size == m and weight == Fraction(1, 1 if k == 0 else m),
                            f"Part 1 weight drift: {where}")
                    branches[branch] += 1
                    p1_groups[group] = (m, branches, total + (weight if k else 0))
                    if k == 0:
                        require(group not in clean_ids, f"Duplicate clean pair: {where}")
                        clean_ids[group] = rid
                else:
                    levels = p2_groups.setdefault(group, set())
                    require(k not in levels and weight == 1 and row["actual_severity"] == k/row["E"],
                            f"Part 2 level, weight or severity drift: {where}")
                    levels.add(k)
        for name, reader in readers.items():
            require(not reader.read(1), f"Extra bytes in {name}")
    tracks, conditions = verify_cohorts(inputs, counts, strata, p1_groups, p2_groups, clean_ids,
                                       recipes, merge_counts)
    sens = verify_sensitivity(inputs.protocol, p1_groups, source_labels)
    require((staged / SENSITIVITY).read_bytes() == json_line(inputs.protocol["sensitivity"]),
            "Sensitivity metadata differs from the frozen ordered strata")
    return dict(rows=dict(counts), logical_record_ids=len(records), canonical_sources=len(source_labels),
                part1_matched_pairs=len(p1_groups), part2_quartets=len(p2_groups), part1_by_track=tracks,
                part2_by_condition=conditions, merge_census=merge_counts, sensitivity=sens,
                utf8_text_hashes_verified=len(records),
                deterministic_byte_readback="PASS")
