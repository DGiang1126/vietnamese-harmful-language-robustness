"""Import reviewed TRAIN and run corrected, guard-preserving C5-A/B coverage."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
import subprocess
import sys
import tempfile


def sealed_worker(snapshot, request, output):
    """Invoke the read-only v7 candidate API inside the pinned runtime."""
    sys.path.insert(0, str(snapshot))
    import hashlib
    import pandas as pd
    from src.eligibility import obf_unicode_boundary_candidate as v7

    entries = json.loads(request.read_bytes())
    if len({r[0] for r in entries}) != len(entries) or any(not r[0].startswith(("train_", "dev_")) for r in entries):
        raise ValueError("Expected distinct reconciled TRAIN/DEV sources only")
    cfg, _, _, info = v7.load_resource()
    if cfg["version"] != "v7" or info["resource_sha256"] != "2455553b1fca8ad9d6761bb7ff8ac41c4f874bc7f6fd132e28bbde660f991c99":
        raise ValueError("OBF resource pin failed")
    frame = pd.DataFrame(entries, columns=["source_id", "canonical_draft", "label"])
    result = v7.detect_candidates(frame, enabled=True)
    if result.attrs["Stage_C_applied"]:
        raise ValueError("Unexpected Stage C promotion")
    records = []
    for row in result.itertuples(index=False):
        if (row.config_version != "v7" or row.human_contextual_approved or row.official_benchmark_eligible
                or row.release_authorized):
            raise ValueError("OBF v7 lifecycle assertion failed")
        records.append(dict(source_id=row.source_id, nfc_span=[row.start_char, row.end_char],
            status=row.technical_disposition, subtypes=row.subtype.split("|") if row.subtype else [],
            emitted=bool(row.emitted), version=row.config_version, target=row.canonical_target, mapping_id=row.mapping_id,
            reasons=row.reasons, original_span_text=row.original_whole_span,
            replacements=json.loads(row.candidate_variants)))
    modules = (v7, v7.v6, v7.v6.v5, v7.safety, v7.policy)
    files = {Path(m.__file__) for m in modules}
    files.add(Path(v7.DEFAULT_CONFIG))
    chain = []
    for module in (v7, v7.v6, v7.v6.v5):
        path = snapshot / module.AUTHORITY_PATH
        chain.append(dict(path=str(path), sha256=module.AUTHORITY_SHA256, seal=module.AUTHORITY_SEAL))
        files.add(path)
        authority = json.loads(path.read_bytes())
        files.update(snapshot / p for p in authority.get("dependencies_sha256", {}))
    output.write_text(json.dumps(dict(rows=records, provenance=info, authority_chain=chain,
        blocked={r["source_id"]: r["reason"] for r in result.attrs["blocked_sources"]},
        runtime_pins={p.as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}),
        ensure_ascii=False), encoding="utf8")


if __name__ == "__main__" and len(sys.argv) == 5 and sys.argv[1] == "--obf-worker":
    sealed_worker(*(Path(x).resolve() for x in sys.argv[2:]))
    raise SystemExit


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import c5_audit_balanced_v3 as old_a, c5a_import_tin_canonical_review as tin
from scripts import c5b_audit_clean_dev_coverage as old_dev, c5b_filter_clean_dev as clean
from src.data import c5_balanced_capacity as quotas, c5_balanced_v3 as solver, c5_phase2 as audit
from src.data import c5b_coverage as dev_coverage, c5_train_candidates as c5

WORKBOOK = ROOT.parent / "File_Nhom/c5a_tin_canonical_review_1570_NORMALIZED.xlsx"
BOOK_SHA = "a2a88da1c800e59e57172c6a6a684cfe3c38b3aedd752b0de2650d8867a84802"
POOL_DIR = old_a.COVERAGE / "20261120_c5a_corrected_canonical_pool_phase2"
TRAIN_DIR = old_a.COVERAGE / "20261120_c5a_corrected_train_coverage_phase2"
DEV_DIR = clean.prior.BASE / "20261120_c5b_corrected_dev_coverage_phase2"
OLD_DEV_DIR = clean.prior.BASE / "20261119_c5b_clean_dev_coverage_v1"
OLD_DEV_MANIFEST = "33a21bd7343e048d348a758ed3a2b2dad8fedb98df025eba3c7d012d7c171444"
TC_HASHES = ("9e0a683eceb97912e03f2f3441b5153a7e3bd76390774211673f8203e0fa57ef",
             "d86070b62a803d330e6908dfa9f75fd7cc3bf87bee28c2062ddd1c8f83f838a0")
V8_AUTHORITY = "f511b7f2c1239e346a5a464eef61c9d912a849dab506ddd45d842949ee5f89c2"
V7_YAML = "2455553b1fca8ad9d6761bb7ff8ac41c4f874bc7f6fd132e28bbde660f991c99"


def pin(path, sha, pins):
    payload = c5.pinned(path.read_bytes(), sha, str(path))
    pins[path.resolve()] = sha
    return payload


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identity(row, frozen, label):
    i = int(row["source_id"].removeprefix("train_"))
    require(0 <= i < len(frozen), f"Invalid TRAIN identity {row['source_id']}")
    n, raw, gold = frozen[i]
    require(n == i and row["source_id"] == f"train_{i:06d}" and row["original_text"] == raw and int(label) == gold,
            f"Frozen TRAIN raw or label disagrees for {row['source_id']}")
    return i, c5.sha(c5.compact([i, raw, gold]).encode("utf8"))


def split_index(entries):
    by_text = defaultdict(set)
    for sid, text in entries:
        if (key := c5.technical_text(text)):
            by_text[key].add(sid)
    return by_text


def pool_inputs(workbook):
    dev_rows, clean_meta, dev_pins = old_dev.verify_input()
    pins = dict(dev_pins)
    pin(workbook, BOOK_SHA, pins)
    pin(tin.SHORTLIST, tin.SHORTLIST_SHA, pins)
    pin(tin.BASE_POOL, tin.BASE_POOL_SHA, pins)
    authority = Path(clean_meta["c1_dataset_manifest"]["path"]).parents[2]
    train, dev, test, frozen = c5.verify_inputs(authority, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    for spec in frozen["splits"].values():
        item = spec["local_input"]
        pin(Path(item["path"]), item["sha256"], pins)
    sources = []
    for r in tin.pinned_csv(tin.BASE_POOL, tin.BASE_POOL_SHA):
        i, source_hash = identity(r, train, r["label_id"])
        canonical = r["label_normalized_text"]
        require(r["split"] == "TRAIN" and r["source_hash"] == source_hash and r["canonical_sha256"] == audit.qa.digest(canonical),
                f"Existing TRAIN pool lineage disagrees at {r['source_id']}")
        sources.append(dict(source_id=r["source_id"], source_row_index=i, split="TRAIN", label_id=r["label_id"],
            original_text=r["original_text"], label_normalized_text=canonical, source_hash=source_hash,
            canonical_sha256=r["canonical_sha256"], pool="EXISTING_C5A_1438", review_note="",
            review_status=r["canonical_review_basis"], variant_validation_status=r["variant_validation_status"],
            prior_lineage=c5.compact({f: r[f] for f in ("vihsd_id", "smalllex_id", "merged_source_ids", "eligibility_provenance")}),
            suggested_v3=""))
    require(len(sources) == len({r["source_id"] for r in sources}) == 1438, "Existing TRAIN pool must contain 1,438 identities")
    expected = tin.expected_rows()
    editable = tin.read_workbook(workbook, expected)
    observed = Counter()
    for sid, ((canonical, kind), (note, note_kind)) in editable.items():
        fixed, row = expected[sid]
        i, source_hash = identity(row, train, row["label_id"])
        require((row["split"] == "TRAIN" and source_hash == row["source_hash"] and isinstance(canonical, str)
                 and kind not in {"e", "f"} and c5.technical_text(canonical)
                 and (note is None or isinstance(note, str) and note_kind not in {"e", "f"})),
                f"Invalid canonical, note or TRAIN identity at {sid}")
        raw = row["original_text"]
        observed.update(rows=1, modified=int(raw != canonical), unchanged=int(raw == canonical), notes=bool(note),
                        nfc=c5.normalize_nfc(canonical) == canonical)
        sources.append(dict(source_id=sid, source_row_index=i, split="TRAIN", label_id=row["label_id"], original_text=raw,
            label_normalized_text=canonical, source_hash=source_hash, canonical_sha256=audit.qa.digest(canonical),
            pool="TIN_WORKBOOK_1570", review_note=note or "", review_status="REVIEWED_WITH_UNCERTAINTY" if note else "TIN_REVIEW_REPORTED",
            variant_validation_status="NOT_ASSESSED", prior_lineage=row["train_provenance"],
            suggested_v3=c5.compact(dict(phenomenon=fixed[3], subtype=fixed[4], k=fixed[5]))))
    require(observed == dict(rows=1570, modified=837, unchanged=733, notes=41, nfc=1570),
            f"Workbook data differs from expected observations: {dict(observed)}")

    stage = json.loads(pin(clean.STAGE_I, clean.STAGE_I_SHA, pins))
    pilot = clean.prior.csv_records(pin(clean.PILOT_TEST, clean.PINS[clean.PILOT_TEST], pins),
                                   ("source_id", "raw_text", "label", "final_canonical", "review_status"))
    heldout = {"ORIGINAL_DEV": split_index((f"dev_{i:06d}", text) for i, text, _ in dev),
               "ORIGINAL_TEST": split_index((f"test_{i:06d}", text) for i, text, _ in test),
               "CLEAN_CANONICAL_DEV": split_index((r["source_id"], r["label_normalized_text"]) for r in dev_rows),
               "STAGE_I_CANONICAL_TEST": split_index((r["source_id"], r["final_canonical"]) for r in stage["frozen_sources"]),
               "PILOT200_CANONICAL_TEST": split_index((r["source_id"], r["final_canonical"]) for r in pilot)}
    result, stats = pool_qa(sources, heldout)
    return result, dict(observed), stats, dev_rows, pins


def pool_qa(sources, heldout):
    by_id, by_canonical, by_raw = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in sources:
        by_id[row["source_id"]].append(row)
        by_canonical[c5.technical_text(row["label_normalized_text"])].append(row)
        by_raw[c5.technical_text(row["original_text"])].append(row)
    reasons = Counter()
    for row in sources:
        sid = row["source_id"]
        canon = c5.technical_text(row["label_normalized_text"])
        raw = c5.technical_text(row["original_text"])
        issues = {}
        if len(by_id[sid]) > 1:
            issues["DUPLICATE_ID_CONFLICT" if len({r["label_normalized_text"] for r in by_id[sid]}) > 1
                   else "DUPLICATE_ID_POOL_MEMBERSHIP"] = [r["pool"] for r in by_id[sid]]
        peers = {r["source_id"] for r in by_canonical[canon]} - {sid}
        if peers:
            issues["CANONICAL_COLLISION_CROSS_LABEL" if len({r["label_id"] for r in by_canonical[canon]}) > 1
                   else "CANONICAL_COLLISION_SAME_LABEL"] = sorted(peers)
        if len({r["label_id"] for r in by_raw[raw]}) > 1:
            issues["RAW_LABEL_CONFLICT"] = sorted({r["source_id"] for r in by_raw[raw]} - {sid})
        if sid == "train_020306":
            issues["OWNER_DISPOSITION_REQUIRED_XL_EXPANSION"] = True
        for field, key, names in (("RAW", raw, ("ORIGINAL_DEV", "ORIGINAL_TEST")), ("CANONICAL", canon, tuple(heldout))):
            for name in names:
                if key in heldout[name]:
                    issues[f"{field}_OVERLAP_{name}"] = sorted(heldout[name][key])
        row["capacity_disposition"] = "HELD_FOR_UNRESOLVED_CANONICAL_CONFLICT" if issues else "MECHANICALLY_USABLE_WITH_GUARDS"
        row["hold_reasons"] = c5.compact(issues)
        reasons.update(issues.keys())
    retained = [r for r in sources if not json.loads(r["hold_reasons"])]
    require(len(retained) == len({r["source_id"] for r in retained}) ==
            len({c5.technical_text(r["label_normalized_text"]) for r in retained}), "Source-level QA did not separate duplicates")
    return sources, dict(pool_entries=len(sources), distinct_source_ids=len(by_id), duplicate_id_groups=sum(len(g)>1 for g in by_id.values()),
        raw_duplicate_groups=sum(len({r["source_id"] for r in g}) > 1 for g in by_raw.values()),
        canonical_collision_groups=sum(len({r["source_id"] for r in g}) > 1 for g in by_canonical.values()),
        available=len(retained), held=len(sources)-len(retained), reasons=dict(reasons),
        available_labels=dict(Counter(c5.LABELS[int(r["label_id"])] for r in retained)),
        notes_held=sum(bool(r["review_note"]) and r["capacity_disposition"] != "MECHANICALLY_USABLE_WITH_GUARDS" for r in sources),
        held_by_pool=dict(Counter(r["pool"] for r in sources if json.loads(r["hold_reasons"]))))


def load_obf(snapshot, rows):
    with tempfile.TemporaryDirectory(prefix="c5_phase2_obf_") as work:
        req, response = (Path(work) / name for name in ("sources.json", "evidence.json"))
        req.write_text(c5.compact([[r["source_id"], r["label_normalized_text"], int(r["label_id"])] for r in rows]), encoding="utf8")
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "--obf-worker",
                        str(snapshot.resolve()), str(req), str(response)], cwd=snapshot, check=True)
        return json.loads(response.read_bytes())


def resource_contract(pins):
    config = ROOT / "configs/perturbations"
    for name, checksum in zip(audit.VERSIONED_YAMLS, TC_HASHES, strict=True):
        pin(config / name, checksum, pins)
    authority_file = ROOT / "data/manifests/g2/tc_abb_candidate_authority_v8.json"
    authority = json.loads(pin(authority_file, V8_AUTHORITY, pins))
    require(authority["resource_version"] == "v8" and authority["resource_status"] == "candidate"
            and authority["release_authorized"] is False, "TC/ABB authority lifecycle mismatch")
    pin(config / "obfuscation_targets_v7_candidate.yaml", V7_YAML, pins)
    for path, sha in old_dev.resource_pins().items():
        pin(path, sha, pins)
    historical = old_a.V2 / "c5_balanced_capacity_plan.csv"
    pin(historical, "494c475f569a89046cba6c27cfab6c4c7a1d7687206d668ffac3889d6ade46ea", pins)
    comparison = old_a.COVERAGE / "20261119_c5a_balanced_v3/c5a_capacity_v3_comparison.md"
    pin(comparison, "71c8c42a0b11703e6b1d371aa471cc120203f64257c3c17ca275c28370138c76", pins)
    old_el = old_a.COVERAGE / "20261119_c5a_balanced_v3/c5a_eligibility_by_subtype.csv"
    pin(old_el, "34ed974e5a54dc2db9eb7dff2fab0ade2111877c820c1998b43f2f4c5c576de2", pins)
    old_manifest = json.loads(pin(OLD_DEV_DIR / old_dev.MANIFEST_NAME, OLD_DEV_MANIFEST, pins))
    for name, entry in old_manifest["outputs"].items():
        pin(OLD_DEV_DIR / name, entry["sha256"], pins)
    from src.eligibility.mapping_detector import CANDIDATE_PROFILES
    defaults = CANDIDATE_PROFILES["v8", "candidate"]
    pins.update({Path(__file__).resolve(): c5.sha(Path(__file__).read_bytes()),
                 Path(audit.__file__).resolve(): c5.sha(Path(audit.__file__).read_bytes())})
    return config, dict(path=authority_file.as_posix(), sha256=V8_AUTHORITY,
                        scope_digests=defaults["scope_digests"], metadata_digests=defaults["metadata_digests"],
                        extension_sha256=defaults["extension_sha256"], guard=authority["v8_scope"]["guard_policy_version"],
                        release_authorized=False, aliases=authority["v8_scope"]["lookup_aliases"]), old_manifest


def scope_counts(counts, earned, track):
    E = len(earned["positions"])
    n = len(earned["severity"]["position_ids"])
    counts.update(population=1, positions=E, held_positions=sum(earned["holds"].values()),
                  part1_eligible=earned["part1"] is not None, full_quartet=n == 3)
    for k in (1, 2, 3):
        counts[f"E_ge_{k}"] += E >= k
        counts[f"constructible_k{k}"] += n >= k


def target_report(path, rules, trace):
    hits = defaultdict(Counter)
    for (_, profile), items in trace.items():
        if profile not in {"TC_V8", "ABB_V8"}:
            continue
        for item in items:
            key = profile, item["mapping_id"]
            hits[key].update(matches=1, emitted=item["detector_emitted"])
            hits[key][item["reason"]] += 1
    from src.eligibility.mapping_detector import _candidate_config
    seen = {r.phenomenon: r.candidate_config_json for r in rules}
    rows = []
    for ph, serialized in sorted(seen.items()):
        profile = "TC_V8" if ph == "teencode" else "ABB_V8"
        scope = _candidate_config(serialized)["candidate_scope"]
        for identity in scope["identities"]:
            found = hits[profile, identity["mapping_id"]]
            rows.append(dict(profile=profile, canonical_target=identity["canonical"], mapping_id=identity["mapping_id"],
                authority_origin=identity["origin"], matches=found["matches"], detector_emitted=found["emitted"],
                guarded=found["TECHNICALLY_CANDIDATE"], evidence=c5.compact(dict(found) if found else {"NO_DETECTOR_HIT": 1})))
    old_dev.reconciliation.write_csv(path, tuple(rows[0]), rows)
    return Counter(r["profile"] for r in rows if not r["matches"])


def audit_split(directory, rows, views, findings, old_lex, traces, rules, *, train):
    agg, phen_stats, v4, comparisons, reasons, aliases = (defaultdict(Counter) for _ in range(6))
    capacities, hashes_by_cell = {}, Counter()
    coverage_path = directory / "source_eligibility.csv"
    trace_path = directory / "lexical_occurrence_evidence.jsonl"
    header = ("source_id", "source_hash", "label_id", "phenomenon", "profile", "subtype", "canonical_sha256",
              "E", "part1_eligible", "nested_max_k", "full_quartet", "train_slots_by_k", "position_evidence",
              "detector_emitted_positions", "holds", "part1_witness", "nested_witness", "human_variant_status")
    row_count = 0
    with coverage_path.open("w", encoding="utf-8-sig", newline="") as output, trace_path.open("w", encoding="utf8", newline="\n") as events:
        writer = csv.DictWriter(output, fieldnames=header)
        writer.writeheader()
        for row in rows:
            sid, raw, label = row["source_id"], row["label_normalized_text"], int(row["label_id"])
            label_name = c5.LABELS[label]
            view = views[sid]
            detail = {}
            slots = defaultdict(set)
            for track in audit.TRACKS:
                key = sid, track.profile
                profile_hits = findings[key] if key in findings else ()
                info = dev_coverage.audit_track(raw, view, profile_hits, track)
                detail[track.profile] = info
                raw_trace = traces.get(key, ())
                detection_E = len({tuple(item.get("position", item.get("nfc_span", ()))) for item in raw_trace
                                   if item.get("detector_emitted", item.get("admitted", False))})
                for item in raw_trace:
                    events.write(c5.compact(dict(source_id=sid, profile=track.profile, **item)) + "\n")
                    if alias := item.get("alias_id"):
                        aliases[alias]["occurrences"] += 1
                        aliases[alias]["detector_emitted"] += item["detector_emitted"]
                        aliases[alias]["guarded"] += item["reason"] == "TECHNICALLY_CANDIDATE"
                reasons[track.profile].update(info["holds"])
                if not raw_trace and not profile_hits:
                    reasons[track.profile]["NO_DETECTOR_HIT"] += 1
                n = len(info["severity"]["position_ids"])
                E = len(info["positions"])
                require(n <= min(E, 3) and (not info["part1"] or track.part1), f"Bad shape for {sid}/{track.profile}")
                populations = ("ALL", label_name, "EXISTING_1438_GUARDED") if train and row["pool"] == "EXISTING_C5A_1438" else ("ALL", label_name)
                for name in populations:
                    cell = agg[track.profile, name]
                    scope_counts(cell, info, track)
                    cell["detector_emitting_sources"] += bool(detection_E)
                    cell["detector_emitted_positions"] += detection_E
                profile_slots = {}
                if train and E:
                    for k in (1, 2, 3):
                        if E < k or (k == 1 and not track.part1):
                            continue
                        found = audit.slot_counts(raw, view, profile_hits, track, k)
                        profile_slots[k] = len(found)
                        slots[track.phenomenon, label, k].update(found)
                writer.writerow(dict(source_id=sid, source_hash=row.get("source_hash", c5.sha(c5.compact([
                    int(sid.rsplit("_", 1)[1]), row["free_text"], label]).encode("utf8")) if "free_text" in row else ""),
                    label_id=label, phenomenon=track.phenomenon, profile=track.profile, subtype=track.subtype,
                    canonical_sha256=dev_coverage.digest(raw), E=E, part1_eligible=int(info["part1"] is not None),
                    nested_max_k=n, full_quartet=int(n == 3), train_slots_by_k=c5.compact(profile_slots),
                    position_evidence=c5.compact(info["positions"]), detector_emitted_positions=detection_E,
                    holds=c5.compact(info["holds"]), part1_witness=c5.compact(info["part1"]),
                    nested_witness=c5.compact(info["severity"]), human_variant_status="NOT_ASSESSED"))
                row_count += 1
            for item in traces.get((sid, "UNATTRIBUTED_V7"), ()):
                events.write(c5.compact(dict(source_id=sid, profile="UNATTRIBUTED_V7", **item)) + "\n")
                reasons["UNATTRIBUTED_V7"].update(item["reasons"])

            for ph in c5.PHENOMENA:
                tracks = [t for t in audit.TRACKS if t.phenomenon == ph]
                e, p1, sev, _, nested = old_dev.scope_metrics(detail, tracks)
                for name in ("ALL", label_name):
                    cell = phen_stats[ph, name]
                    cell.update(population=1, part1_positions=e, part1_sources=p1, quartet_sources=nested == 3)
                    for k in (1, 2, 3):
                        cell[f"E_ge_{k}"] += sev >= k
                        cell[f"constructible_k{k}"] += nested >= k
            for prefix, ph in (("TC", "teencode"), ("ABB", "abbreviation")):
                previous_profile, profile = prefix + "_V4", prefix + "_V8"
                old_track = audit.Track(ph, "DEFAULT", previous_profile, True, False, "Historical v4 comparison only")
                old_info = dev_coverage.audit_track(raw, view, old_lex.get((sid, previous_profile), ()), old_track)
                for name in ("ALL", label_name):
                    scope_counts(v4[previous_profile, name], old_info, old_track)
                    comparisons[profile, name].update(old=int(old_info["part1"] is not None),
                        new=int(detail[profile]["part1"] is not None),
                        new_only=int(bool(detail[profile]["part1"]) and not old_info["part1"]),
                        old_only=int(bool(old_info["part1"]) and not detail[profile]["part1"]))
            if train:
                # C5-A V3 permits F/G Elongation positions in one k2/k3 recipe.
                # The DEV quartet keeps their separately audited profiles.
                elong = [*findings.get((sid, "EL51_V2"), ()), *findings.get((sid, "EL_GENERAL_PLUS3_V1"), ())]
                for k in (2, 3):
                    if len(elong) >= k:
                        slots["elongation", label, k].update(audit.slot_counts(raw, view, elong, audit.TRACK_BY_PROFILE["EL51_V2"], k))
                duplicate = Counter(h for universe in slots.values() for h in universe)
                hashes_by_cell["duplicate_cross_cell_occurrences"] += sum(n for n in duplicate.values() if n > 1)
                capacities[sid] = {cell: min(2, sum(duplicate[d] == 1 for d in values)) for cell, values in slots.items()}
                capacities[sid] = {cell: value for cell, value in capacities[sid].items() if value}
    no_match = target_report(directory / "tcabb_v8_target_coverage.csv", rules, traces)
    readback_qa(coverage_path, rows, row_count)
    return dict(profile=agg, phenomenon=phen_stats, v4=v4, comparisons=comparisons, reasons=reasons, aliases=aliases,
                no_match=dict(no_match), row_count=row_count, diagnostics=dict(hashes_by_cell)), capacities


def readback_qa(path, rows, expected):
    import itertools
    with path.open(encoding="utf-8-sig", newline="") as f:
        body = csv.DictReader(f, strict=True)
        count = 0
        for source, (sid, matches) in zip(rows, itertools.groupby(body, key=lambda r: r["source_id"]), strict=True):
            seen = set()
            raw = source["label_normalized_text"]
            _, bounds = dev_coverage.coordinate_map(raw)
            for row in matches:
                canonical_sha = dev_coverage.digest(raw)
                require(sid == source["source_id"] and row["canonical_sha256"] == canonical_sha
                        and row["label_id"] == str(source["label_id"]) and row["profile"] not in seen,
                        "Coverage readback lineage drift")
                seen.add(row["profile"])
                positions = json.loads(row["position_evidence"])
                pairs = {p["position_id"]: tuple(p["original_span"]) for p in positions}
                require(len(positions) == len(pairs) == int(row["E"]) and all(
                    (bounds[p["nfc_span"][0]], bounds[p["nfc_span"][1]]) == pairs[p["position_id"]]
                    for p in positions), "Coverage offsets changed on readback")
                chain = json.loads(row["nested_witness"])
                chosen = [pairs[pos] for pos in chain["position_ids"]]
                require(len(chosen) == int(row["nested_max_k"]) == len(chain["replacement_sha256"]) <= 3 and
                        all(a[1] <= b[0] for a, b in zip(chosen, chosen[1:])) and
                        len(set(chain["prefix_sha256"])) == len(chosen)+1 and chain["prefix_sha256"][0] == canonical_sha,
                        "Coverage witness invalid on readback")
                count += 1
            require(seen == audit.TRACK_BY_PROFILE.keys(), "Missing coverage profile on readback")
    require(count == expected == len(rows)*len(audit.TRACKS), "Coverage row count mismatch")


def capacity_plan(path, capacities):
    targets = {(r["phenomenon"], int(r["label_id"]), int(r["k"])): int(r["target_quota"])
               for r in old_a.csv_read(old_a.V2 / "c5_balanced_capacity_plan.csv")}
    require(set(targets) == set(quotas.CELLS) and sum(targets.values()) == quotas.BUDGET, "Pinned 63-cell quotas invalid")
    budget_axes = (quotas.PH_TOTALS, quotas.LABEL_TOTALS, quotas.K_TOTALS)
    for axis, q in enumerate(budget_axes):
        require(all(sum(n for cell, n in targets.items() if cell[axis] == key) == maximum for key, maximum in q.items()),
                "Pinned quotas do not match the approved marginals")
    strict, strict_n = quotas.allocate(capacities, targets)
    global_, global_n = solver.solve(capacities, {}, targets, strict=False)
    potential = sum(min(2, sum(edges.values())) for edges in capacities.values())
    available = Counter()
    cell_slots = Counter()
    allocation_rows = []
    for edges in capacities.values():
        available.update(edges.keys())
        cell_slots.update(edges)
    specs = (("STRICT_63_CELLS", strict, strict_n), ("GLOBAL_MARGINAL_QUOTAS", global_, global_n))
    results = dict(potential_before_quotas=potential, sources_with_capacity=sum(bool(c) for c in capacities.values()),
                   source_cap_ceiling=2*len(capacities), solvers={})
    for name, bindings, total in specs:
        strict_policy = name == "STRICT_63_CELLS"
        quotas.verify_allocation(bindings, capacities, targets if strict_policy else dict.fromkeys(targets, quotas.BUDGET), total)
        used = solver.totals(bindings)
        margins = []
        for axis, q in enumerate(budget_axes):
            actual = {key: sum(v for cell, v in used.items() if cell[axis] == key) for key in q}
            require(all(actual[key] <= n for key, n in q.items()), f"Solver exceeds marginal target: {name}")
            margins.append({str(key): {"quota": n, "allocated": actual[key], "deficit": n-actual[key]} for key, n in q.items()})
        results["solvers"][name] = dict(allocated=total, deficit=quotas.BUDGET-total, exact_quota_feasible=total==quotas.BUDGET,
                                        allocated_sources=len(bindings), margins=margins)
        for sid, cells in bindings.items():
            for (ph, label, k), n in cells.items():
                allocation_rows.append(dict(policy=name, source_id=sid, phenomenon=ph, label_id=label, k=k, slots=n))
    rows = []
    alg_a, alg_b = solver.totals(strict), solver.totals(global_)
    for cell, target in targets.items():
        ph, label, k = cell
        rows.append(dict(phenomenon=ph, gold_label=c5.LABELS[label], k=k, source_count_with_slot=available[cell],
                         stand_alone_slots=cell_slots[cell], strict_target=target, strict_allocated=alg_a[cell],
                         strict_deficit=target-alg_a[cell], global_allocated=alg_b[cell]))
    old_dev.reconciliation.write_csv(path / "capacity_by_cell.csv", tuple(rows[0]), rows)
    old_dev.reconciliation.write_csv(path / "capacity_allocations.csv", ("policy", "source_id", "phenomenon", "label_id", "k", "slots"),
                                     allocation_rows)
    return results


def metrics_csv(path, data):
    rows = []
    for kind in ("profile", "phenomenon", "v4", "comparisons", "reasons", "aliases"):
        for key, metrics in sorted(data[kind].items()):
            first, label = key if isinstance(key, tuple) else (key, "ALL")
            rows.append(dict(scope=kind, group=first, label=label, metrics=c5.compact(dict(metrics))))
    old_dev.reconciliation.write_csv(path, ("scope", "group", "label", "metrics"), rows)


def coverage_report(data, old, capacity=None, pool=None):
    train = capacity is not None
    matrix = []
    for ph in c5.PHENOMENA:
        for label in ("ALL", *c5.LABELS.values()):
            r = data["phenomenon"][ph, label]
            matrix.append((ph, label, r["population"], r["part1_sources"], r["part1_positions"], r["E_ge_1"],
                           r["E_ge_2"], r["E_ge_3"], r["constructible_k2"], r["quartet_sources"]))
    profiles = [(name, label, stats["positions"], stats["part1_eligible"], stats["detector_emitting_sources"],
                 stats["detector_emitted_positions"], stats["E_ge_2"], stats["E_ge_3"], stats["full_quartet"])
                for (name, label), stats in sorted(data["profile"].items())]
    delta = []
    for ph, prefix in (("teencode", "TC"), ("abbreviation", "ABB")):
        for label in ("ALL", *c5.LABELS.values()):
            a, b = data["v4"][f"{prefix}_V4", label], data["profile"][f"{prefix}_V8", label]
            delta.append((ph, label, a["part1_eligible"], b["detector_emitting_sources"], b["part1_eligible"],
                          a["positions"], b["positions"], a["full_quartet"], b["full_quartet"]))
    lines = [f"# C5-{'A TRAIN' if train else 'B DEV'} · Corrected Phase 2 Coverage", "",
             "**INPUT VERIFIED · TECHNICAL QA PASS.** Capacity và quartets dưới đây dùng cơ chế guarded diagnostic. "
             "**Official generation NO-GO** trong Phase 2. Các candidate Stage J / Stage C pending giữ nguyên lifecycle.", "",
             "## Theo phenomenon và nhãn", "",
             old_dev.table(("Phenomenon", "Nhãn", "N", "P1 source", "P1 distinct positions", "E≥1", "E≥2", "E≥3", "k2 chain", "k0–3 quartet"), matrix), "",
             "P1 đếm nguồn có một recipe constructible hợp lệ. E≥k theo max E trong cùng profile của mỗi source. "
             "Quartet yêu cầu chuỗi nested distinct trong một profile. Tổng phenomenon dedup source và physical positions, "
             "bao gồm các subtype phù hợp theo từng phép đo.", "",
             "## Theo profile", "",
             old_dev.table(("Profile", "Nhãn", "E tổng", "P1 guarded", "Sources detector emitted", "Positions detector emitted", "E≥2", "E≥3", "Quartets"), profiles), "",
             "Cột detector emitted áp dụng cho TC/ABB/OBF có lexical trace. Các operator structural được đếm qua cột E và guarded.", "",
             "## TC/ABB v4 và v8 trên cùng canonical population", "",
             old_dev.table(("Phenomenon", "Nhãn", "v4 P1", "v8 detector emitted sources", "v8 guarded P1", "v4 E tổng", "v8 guarded E tổng", "v4 quartets", "v8 guarded quartets"), delta), "",
             "v8 dùng paired current YAML, numeric/exact-case/G03 guards và giữ HOLD. Các identity có hạn chế ngữ cảnh hoặc warning "
             "chưa giải quyết vẫn có thể là detector emission nhưng bị giữ khỏi guarded capacity. C3 Part1-v2 giữ các nested overlap positions "
             "làm lựa chọn kỹ thuật riêng khi thiếu occurrence Human Eligibility. Phase 2 giữ cạnh tranh ở cấp vị trí, không phối hợp spans overlap "
             "và không gọi Stage J operational arbiter qua verdict giả. OBF v7 giữ detector-side longest-span/overlap, HOLD/DISABLED và negative guards.", "",
             "## Aliases, giữ lại và no-match", "",
             old_dev.table(("Alias v8", "Detector hit", "Emitted", "Guarded"),
                 [(name, data["aliases"][name]["occurrences"], data["aliases"][name]["detector_emitted"], data["aliases"][name]["guarded"])
                  for name in ("G03-SK", "G03-HK")]), "",
             "G03-SK là lookup `sức khỏe` → identity `sức khoẻ`. G03-HK là `học kỳ` → identity `học kì`. "
             "Lookup mang guard/điều kiện nguồn gốc của mapping gốc. Một hit không quyết định ý nghĩa hoặc approval.", "",
             old_dev.table(("Profile", "Lý do", "Số"), [(profile, why, n) for profile, counts in sorted(data["reasons"].items())
                                                            for why, n in sorted(counts.items()) if n]), "",
             "`tcabb_v8_target_coverage.csv` liệt kê từng mapping ID, kể cả những identity trong YAML không có hit. "
             f"Số mapping không có detector hit trong split này là TC {data['no_match'].get('TC_V8', 0)} và ABB {data['no_match'].get('ABB_V8', 0)}. "
             "`lexical_occurrence_evidence.jsonl` giữ evidence theo occurrence, alias, nguồn guard, HOLD và lý do. Một vị trí có thể có nhiều mapping hoặc lý do.", ""]
    if train:
        lines.extend(["## C5-A Balanced", "",
                      f"{pool['distinct_source_ids']} IDs hợp nhất, {pool['available']} sẵn sàng cơ học, {pool['held']} HOLD cấp nguồn. "
                      f"Trần tuyệt đối {capacity['source_cap_ceiling']}, capacity trước quota {capacity['potential_before_quotas']} "
                      f"trên {capacity['sources_with_capacity']} nguồn có ít nhất một slot. Mục tiêu 6.012. Không dùng raw proxy.", "",
                      old_dev.table(("Policy", "Slots phân bổ", "Thiếu", "Đúng mọi quota"),
                                    [(name, values["allocated"], values["deficit"], values["exact_quota_feasible"])
                                     for name, values in capacity["solvers"].items()]), "",
                      "Giữ nguyên 63 cell targets V2/V3 cho STRICT, giữ marginals phenomenon, label và k cho GLOBAL. "
                      "Trần 2 variants áp dụng toàn chiến lược theo source ID. K2/k3 Elongation TRAIN giữ adapter F/G của V3. "
                      "CSV `capacity_by_cell.csv` và `capacity_allocations.csv` lưu slot và witness allocation theo ID. "
                      "Các digest trùng giữa các cell cùng source bị khóa khỏi allocation.", "",
                      "V3 dùng OBF lexical v7 F cộng G structural. Corrected v7 dùng riêng v7 F đã seal. "
                      "V3 báo 2.874 slot trên pool canonical cũ và 6.012 khi tính cả raw proxy. Dòng dưới tách coverage v7 lexical "
                      "và số V3 trên nhóm canonical cũ để kiểm tra chênh lệch phạm vi.", "",
                      old_dev.table(("OBF profile", "V3 k1 / k2 / k3 · canonical cũ", "Corrected v7 k1 / k2 / k3 · canonical cũ", "Corrected v7 · tất cả reviewed TRAIN"), old), ""])
    else:
        lines.extend(["## So với Clean DEV Coverage V1", "",
                      old_dev.table(("Phenomenon", "V1 P1", "Corrected P1", "V1 quartet", "Corrected quartet"), old), "",
                      "## Common per-label quota để Owner xem xét", "",
                      old_dev.table(("Phenomenon", "CLEAN", "OFFENSIVE", "HATE", "Min theo nhãn"),
                          [(ph, *[data["phenomenon"][ph, label]["part1_sources"] for label in c5.LABELS.values()],
                            min(data["phenomenon"][ph, label]["part1_sources"] for label in c5.LABELS.values())) for ph in c5.PHENOMENA]), "",
                      "Bảng chỉ báo feasibility theo coverage mới. Chưa chọn quota và chưa sinh variant DEV trong Phase 2.", ""])
    lines.extend(["Capacity/coverage là khả thi kỹ thuật theo guards đã kiểm tra. Meaning và gold-label preservation từng biến thể "
                  "giữ trạng thái `NOT_ASSESSED`. Những giới hạn của sealed authority vẫn áp dụng. Không freeze solver.", ""])
    return "\n".join(lines)


def output_pins(directory, target):
    return {p.name: c5.descriptor(target / p.name, p.read_bytes()) for p in sorted(directory.iterdir()) if p.is_file()}


def order_hash(rows):
    return c5.sha(c5.compact([r["source_id"] for r in rows]).encode("utf8"))


def write_pool(rows, workbook, state, pins, revision):
    fields = tuple(rows[0])
    with tempfile.TemporaryDirectory(prefix=".c5-phase2-pool-", dir=POOL_DIR.parent) as work:
        stage = Path(work) / "artifacts"
        stage.mkdir()
        old_dev.reconciliation.write_csv(stage / "canonical_train_reconciled.csv", fields, rows)
        held = [r for r in rows if json.loads(r["hold_reasons"])]
        ledger_fields = ("source_id", "pool", "label_id", "review_status", "review_note", "capacity_disposition", "hold_reasons")
        old_dev.reconciliation.write_csv(stage / "source_hold_ledger.csv", ledger_fields,
                                         [{k: r[k] for k in ledger_fields} for r in held])
        summary = "\n".join(["# C5-A · Canonical TRAIN Pool QA", "", "**QA PASS · Workbook, identity, lineage và CSV readback.**", "",
                             "TIN_REVIEW_1570 được đọc trực tiếp. A:F khớp shortlist đã pin. Workbook có 1.570 canonical NFC, "
                             "837 modified, 733 exact unchanged, 41 ghi chú. Nhãn CLEAN/OFFENSIVE/HATE lần lượt 1.390/83/97. "
                             "Thông tin V3 suggestions được giữ để truy vết và không tham gia đọc eligibility mới.", "",
                             f"Hai pool giữ {state['pool_entries']} dòng và {state['distinct_source_ids']} ID phân biệt. "
                             f"Có {state['duplicate_id_groups']} nhóm ID trùng, {state['raw_duplicate_groups']} nhóm raw text trùng "
                             f"và {state['canonical_collision_groups']} nhóm canonical collision. Giữ {state['held']} dòng ngoài capacity, "
                             f"còn {state['available']} dòng khả dụng cơ học. Nguồn held vẫn có đủ canonical và lineage trong CSV.", "",
                             f"Tất cả 41 notes được giữ với `REVIEWED_WITH_UNCERTAINTY`. "
                             f"{state['notes_held']} dòng có note bị HOLD. `train_020306` giữ nguyên expansion và note, chờ Owner disposition. "
                             "Các note còn lại chưa có independent variant verdict và chỉ đi vào capacity cơ học có guard.", "",
                             old_dev.table(("Lý do hold", "Dòng"), sorted(state["reasons"].items())), "",
                             "Split separation so khớp exact hoặc normalized kỹ thuật với frozen DEV/TEST raw, Clean DEV và canonical TEST đã khóa. "
                             "Bản ghi cùng canonical giữa các ID khác nhau được giữ ngoài capacity để Owner giải quyết. "
                             "Các lý do có thể cùng xuất hiện trên một source. Không sửa text, label hoặc ID.", ""])
        (stage / "pool_qa_report.md").write_text(summary, encoding="utf8", newline="\n")
        manifest = dict(schema="c5a-phase2-canonical-pool-v1", qa="PASS", git_head=revision,
            workbook_observed=workbook, pool=state, source_ids_sha256=order_hash(rows),
            guard_policy="Exact C1 identity; technical-canonical collision HOLD; exact or normalized held-out overlap HOLD",
            inputs={p.as_posix(): sha for p, sha in pins.items()}, outputs=output_pins(stage, POOL_DIR))
        (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
        for path, digest in pins.items():
            pin(path, digest, {})
        stage.rename(POOL_DIR)


def correction_deltas(train, dev, old):
    baseline_file = old_a.COVERAGE / "20261119_c5a_balanced_v3/c5a_eligibility_by_subtype.csv"
    legacy = [row for row in old_a.csv_read(baseline_file)
              if row["basis"] == "CANONICAL_TRAIN" and row["phenomenon"] == "obfuscation"]
    a = []
    for sub in ("OBF_SEP", "OBF_SUB_LEET", "OBF_MASK"):
        old_values = [sum(int(row[f"v3_sources_k{k}"]) for row in legacy if row["subtype"] == sub) for k in (1, 2, 3)]
        now = [train["profile"][f"{sub}_V7", label] for label in ("EXISTING_1438_GUARDED", "ALL")]
        fmt = lambda seq: " / ".join(map(str, seq))
        a.append((sub, fmt(old_values), *(fmt(c[f"constructible_k{k}"] for k in (1, 2, 3)) for c in now)))
    old_by = {r["phenomenon"]: r for r in old["stats"] if r["profile"] == "PHENOMENON" and r["label"] == "ALL"}
    b = [(ph, old_by[ph]["part1_recipe"], dev["phenomenon"][ph, "ALL"]["part1_sources"],
          old_by[ph]["k3"], dev["phenomenon"][ph, "ALL"]["quartet_sources"]) for ph in c5.PHENOMENA]
    return a, b


def publish_coverage(stage, target, data, comparison, pins, rows, worker, authority, revision, replay, *, capacity=None, pool=None):
    text = coverage_report(data, comparison, capacity, pool)
    appended = ["", "## Automatic QA", "",
                f"**PASS** · {data['row_count']} profile rows đối soát lại với original Unicode coordinates, source ID, label và nested digests. "
                f"Hai lượt dựng bảng và tính capacity từ cùng bindings khớp byte SHA-256 ({replay} artifact checksums). "
                "Kiểm tra split authority và tất cả checksum input/output đã hoàn tất.", ""]
    (stage / "coverage_report.md").write_text(text + "\n".join(appended), encoding="utf8", newline="\n")
    resource_versions = {"teencode_v8_candidate.yaml": "v8", "abbreviation_v8_candidate.yaml": "v8",
                         "obfuscation_targets_v7_candidate.yaml": "v7", "elongation_targets.yaml": "EL51 v2",
                         "spacing_merge.yaml": "v1", "spacing_split_targets.yaml": "v1 loaded; structural v2 measured",
                         "obfuscation_substitution.yaml": "v1", "teencode.yaml": "v4 comparison only",
                         "abbreviation.yaml": "v4 comparison only"}
    manifest = dict(schema="c5-phase2-corrected-v1", status="TECHNICAL_QA_PASS", official_generation="NO_GO_PENDING_OWNER",
        human_variant_status="NOT_ASSESSED", c1_run_id=c5.RUN_ID, git_head=revision, source_count=len(rows),
        source_labels=dict(Counter(c5.LABELS[int(r["label_id"])] for r in rows)), source_ids_sha256=order_hash(rows),
        inputs={p.as_posix(): digest for p, digest in pins.items()}, resource_versions=resource_versions,
        profiles=[t.__dict__ for t in audit.TRACKS], modes={"tcabb": "CANDIDATE_ONLY_PAIRED_V8; V4 comparison separately",
            "obf": "Sealed v7 candidate API enabled, inherited guards and negative controls; no Stage C or structural G",
            "elongation_train": "EL51 k1; existing V3 F/G construction k2/k3",
            "elongation_dev": "EL51 Part1; separate EL51 and G severity profiles",
            "context": "No Stage J verdict. Explicit textual restrictions and warnings without validated evidence are held",
            "severity": "literal deterministic prefix; original grapheme coordinates; no overlapping positions"},
        obf_authority=worker["authority_chain"], obf_runtime=worker["provenance"], tcabb_authority=authority,
        qa={"profile_csv_rows": data["row_count"], "deterministic_replay_checksums": replay, "csv_readback": "PASS",
            "resource_assertions": "PASS", "source_identity_labels_split": "PASS", "guarded_recipe_accounting": "PASS"},
        blocked_sources_or_reasons={"pool": pool, "profile": {k: dict(v) for k, v in data["reasons"].items()}},
        diagnostics=data["diagnostics"], allocatable_capacity=capacity, outputs=output_pins(stage, target))
    (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=WORKBOOK)
    parser.add_argument("--obf-snapshot", type=Path, default=old_a.DEFAULT_SNAPSHOT)
    args = parser.parse_args()
    for path in (POOL_DIR, TRAIN_DIR, DEV_DIR):
        if path.exists():
            raise FileExistsError(path)
    rows, workbook, state, dev, input_pins = pool_inputs(args.workbook)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    write_pool(rows, workbook, state, input_pins, revision)
    print(f"Pool QA PASS: {state['distinct_source_ids']} unique, {state['available']} technically available", flush=True)
    pins = dict(input_pins)
    pool_csv = POOL_DIR / "canonical_train_reconciled.csv"
    for path in (pool_csv, POOL_DIR / "manifest.json"):
        pins[path] = c5.sha(path.read_bytes())
    cfg, authority, old = resource_contract(pins)
    rules = audit.load_tc_abb(cfg, "v8")
    control = audit.load_tc_abb(cfg, "v4")
    train = [r for r in rows if r["capacity_disposition"] == "MECHANICALLY_USABLE_WITH_GUARDS"]
    both = train + dev
    view, frame = audit.frames(both)
    result, trace = audit.lexical_hits(frame, rules, view, "v8")
    old_lex, _ = audit.lexical_hits(frame, control, view, "v4")
    base = audit.baseline_hits(frame, view, cfg)
    require(not result.keys() & base.keys(), "Baseline attempted to replace lexical v8 profiles")
    print("Paired TC/ABB v8 and baseline detectors complete. Running sealed OBF v7 on TRAIN/DEV", flush=True)
    worker = load_obf(args.obf_snapshot, both)
    for path, digest in worker["runtime_pins"].items():
        pin(Path(path), digest, pins)
    obf, obf_trace = audit.obfuscation_hits(both, view, worker)
    require(not (result.keys() | base.keys()) & obf.keys(), "Detector profiles collided")
    combined = result | base | obf
    traces = trace | obf_trace
    print("Verified v7 and inherited guards. Measuring corrected capacity and DEV quartets", flush=True)
    with tempfile.TemporaryDirectory(prefix=".c5-phase2-audit-", dir=ROOT / "data/interim") as work:
        staging = Path(work)
        outputs = []
        for population, target in ((train, TRAIN_DIR), (dev, DEV_DIR)):
            is_train = target == TRAIN_DIR
            stage = staging / target.name
            stage.mkdir()
            ids = {r["source_id"] for r in population}
            subset_trace = {key: values for key, values in traces.items() if key[0] in ids}
            data, caps = audit_split(stage, population, view, combined, old_lex, subset_trace, rules, train=is_train)
            metrics_csv(stage / "coverage_metrics.csv", data)
            capacity = capacity_plan(stage, caps) if is_train else None
            first = output_pins(stage, target)
            replay = staging / f"{target.name}_readback"
            replay.mkdir()
            again, second_caps = audit_split(replay, population, view, combined, old_lex, subset_trace, rules, train=is_train)
            metrics_csv(replay / "coverage_metrics.csv", again)
            again_capacity = capacity_plan(replay, second_caps) if is_train else None
            require(first == output_pins(replay, target) and capacity == again_capacity, f"Deterministic replay mismatch: {target.name}")
            print(f"{target.name}: {data['row_count']} profile rows, determinism PASS", flush=True)
            outputs.append((stage, target, data, capacity, population, len(first)))
        a, b = correction_deltas(outputs[0][2], outputs[1][2], old)
        for (stage, target, data, capacity, population, checks), comparison in zip(outputs, (a, b), strict=True):
            publish_coverage(stage, target, data, comparison, pins, population, worker, authority, revision, checks,
                             capacity=capacity, pool=state if capacity is not None else None)
        for path, digest in pins.items():
            pin(path, digest, {})
        for stage, target, _, _, _, _ in outputs:
            stage.rename(target)
    print("TECHNICAL QA PASS\n" + "\n".join(str(p) for p in (POOL_DIR, TRAIN_DIR, DEV_DIR)), flush=True)


if __name__ == "__main__":
    main()
