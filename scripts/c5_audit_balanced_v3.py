"""Audit C5-A operators and two quota models against the V2 TRAIN inputs."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def sealed_obf(request, output):
    """Run inside the sealed C3 implementation, using only caller-supplied TRAIN."""
    import pandas as pd
    from src.eligibility import obf_post_lexical_candidate as v5
    from src.eligibility import obf_unicode_boundary_candidate as v7
    from src.eligibility import obf_unicode_boundary_policy as boundary
    from src.eligibility.obf_whole_span_policy import exact_matches

    catalog = json.loads(Path(v7.v6.AUTHORITY_PATH).read_bytes())["targets"]
    negatives = [{"target_id": f"negative:{i}", "surface_aliases": [surface]}
                 for i, surface in enumerate(json.loads(Path(v5.AUTHORITY_PATH).read_bytes())[
                     "negative_component_lexicon"])]
    records = json.loads(Path(request).read_bytes())
    if any(not sid.startswith("train_") for sid, _, _ in records):
        raise ValueError("Only C1 TRAIN may enter the sealed OBF detector")
    frame = pd.DataFrame(records, columns=["source_id", "canonical_draft", "label"])
    results = v7.detect_candidates(frame)
    active = defaultdict(list)
    for row in results.itertuples(index=False):
        if not row.emitted or not row.subtype or "|" in row.subtype:
            continue
        active[row.source_id].append(dict(start=row.start_char, end=row.end_char,
            subtype=row.subtype, replacements=json.loads(row.candidate_variants), origin="OBF_V7_F",
            mapping_id=row.mapping_id))
    shields, blocked = {}, []
    for sid, text, _ in records:
        plan = boundary.source_plan(text, catalog)
        if plan["blocked_reason"]:
            blocked.append(sid)
            shields[sid] = [[0, len(text)]]
            continue
        if plan["text"] != text:
            raise ValueError(f"Incorrect OBF NFC coordinate domain for {sid}")
        hits = [*plan["hits"], *plan["unsafe"], *exact_matches(text, negatives)]
        shields[sid] = sorted({(h["start"], h["end"]) for h in hits})
        if any(text[h["start"]:h["end"]] == "" for h in active[sid]):
            raise ValueError(f"Sealed OBF returned an empty span for {sid}")
    reserved = sorted({surface.casefold() for target in catalog for surface in target["surface_aliases"]})
    Path(output).write_text(json.dumps(dict(active=active, shields=shields, reserved=reserved,
        blocked=blocked, provenance=results.attrs["provenance"]), ensure_ascii=False), encoding="utf8")


if __name__ == "__main__" and len(sys.argv) == 5 and sys.argv[1] == "--obf-worker":
    sys.path.insert(0, sys.argv[2])
    sealed_obf(*sys.argv[3:])
    raise SystemExit


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import c5_audit_coverage as previous, c5_plan_balanced_capacity as prior
from src.data import c5_balanced_v3 as audit, c5_balanced_capacity as v2
from src.data import c5_canonical_review as review, c5_coverage as coverage, c5_train_candidates as c5
from src.eligibility.elongation_detector import load_elongation_targets
from src.eligibility.obfuscation_detector import load_obfuscation_leet_config
from src.perturbations.elongation import elongate_final_grapheme

COVERAGE = ROOT / "data/interim/c5_coverage"
V2 = COVERAGE / "20261119_c5a_balanced_v2"
DEFAULT_SNAPSHOT = (Path.home() / "Downloads/task_11_11/DUAL_CANONICAL_STAGE_G/OUTPUT/.work"
                    / "obf_sealed_snapshot")
DEFAULT_OUTPUT = COVERAGE / "20261119_c5a_balanced_v3"
BASE_NAMES = (
    "c5_filtered_source_pool.csv", "c5_source_expansion_shortlist.csv", "c5_balanced_capacity_plan.csv",
)
SCENARIOS = ("STRICT_63_CELLS", "GLOBAL_MARGINAL_QUOTAS")


def csv_read(path):
    import csv

    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, strict=True))


def lineage():
    report_pins = {V2 / name: review.file_sha(V2 / name) for name in BASE_NAMES}
    manifest_path = prior.AUDIT / "c5_coverage_manifest.json"
    prior.pin(manifest_path, prior.AUDIT_SHA, report_pins)
    manifest = json.loads(manifest_path.read_bytes())
    paths = {Path(item["path"]).name: Path(item["path"]) for item in manifest["inputs_and_implementation"]}
    train, dev, test, lineage_info = prior.verify_prep(
        report_pins, paths["c5_full_train.csv"], paths["c5_simple_train.csv"])
    print("Verified C1 and prior audit pins", flush=True)
    sources = c5.prepare_train(train, dev, test, lineage_info)
    held_out = {c5.technical_text(row[1]) for row in dev + test}
    statuses = review.dispositions(sources)
    canon, raw = {}, {}
    for rows, raw_basis, dest in ((csv_read(V2 / BASE_NAMES[0]), False, canon),
                                  (csv_read(V2 / BASE_NAMES[1]), True, raw)):
        for row in rows:
            sid = row["source_id"]
            source = sources[sid]
            if sid in dest or any(row[key] != str(source[key]) for key in (
                "source_row_index", "split", "original_text", "label_id", "source_hash",
            )):
                raise ValueError(f"Unverified TRAIN row {sid}")
            row["label_id"] = source["label_id"]
            row["scan_text"] = source["scan_text"]
            if raw_basis:
                if (row["source_disposition"] != "AVAILABLE" or statuses[sid][0] != "AVAILABLE"
                        or row["review_status"] != "PENDING_REVIEW" or row["proposed_canonical"]
                        or row["train_provenance"] != source["provenance"]):
                    raise ValueError(f"V2 expansion lineage changed for {sid}")
                row["text"] = row["scan_text"]
            else:
                canonical = row["label_normalized_text"]
                if c5.sha(canonical.encode()) != row["canonical_sha256"]:
                    raise ValueError(f"V2 canonical hash changed for {sid}")
                row["text"] = c5.normalize_nfc(canonical)
            if source["split_overlap"] or c5.technical_text(row["text"]) in held_out:
                raise ValueError(f"TRAIN source overlaps a held-out split: {sid}")
            dest[sid] = row
    canonical_keys = {c5.technical_text(row["text"]) for row in canon.values()}
    raw_keys = {row["text"] for row in raw.values()}
    if (len(canon) != len(canonical_keys) or len(raw) != len(raw_keys)
            or len(canon) != 1438 or len(raw) != 1611 or canon.keys() & raw.keys()
            or raw_keys & (canonical_keys | {r["scan_text"] for r in canon.values()})):
        raise ValueError("V2 source, collision or shortlist population changed")
    return canon, raw, report_pins


def old_positions(canon, raw):
    clean = defaultdict(dict)
    proxy = defaultdict(dict)
    file = "c5_source_eligibility.csv"
    for row in review.csv_rows(prior.AUDIT / file, previous.CSV_SCHEMAS[file]):
        sid = row["source_id"]
        if sid not in canon or row["source_disposition"] != "DIAGNOSTIC_ONLY":
            continue
        if (row["canonical_sha256"] != canon[sid]["canonical_sha256"]
                or int(row["label_id"]) != canon[sid]["label_id"] or row["phenomenon"] in clean[sid]):
            raise ValueError(f"Stale eligibility for {sid}")
        clean[sid][row["phenomenon"]] = json.loads(row["diagnostic_positions"])
    restored = set(canon) - clean.keys()
    if restored != {"train_000165", "train_000361"}:
        raise ValueError("Unexpected V2 collision representative set")
    findings, _ = coverage.detection([dict(source_id=sid, canonical=canon[sid]["text"],
        label_id=canon[sid]["label_id"], disposition="DIAGNOSTIC_ONLY") for sid in sorted(restored)], ROOT)
    for sid in canon:
        if sid in restored:
            clean[sid] = {ph: findings.get((sid, ph), []) for ph in c5.PHENOMENA}
        if set(clean[sid]) != set(c5.PHENOMENA):
            raise ValueError(f"Incomplete canonical baseline positions for {sid}")
    for row in review.csv_rows(previous.PRIOR / "c5_train_candidate_pool.csv", c5.POOL_FIELDS):
        sid = row["source_id"]
        if sid not in raw:
            continue
        if row["source_hash"] != raw[sid]["source_hash"] or row["phenomenon"] in proxy[sid]:
            raise ValueError(f"Stale raw proxy geometry for {sid}")
        payload = json.loads(row["candidate_positions"])
        hits = []
        for start, end, indices in payload["spans"]:
            for i in indices:
                rule, track, _, reason, allowed = payload["rules"][i]
                if allowed and reason not in {"FINAL_BASE_REPEAT_AMBIGUOUS", "CANDIDATE_CASE_PENDING"}:
                    hits.append(dict(start=start, end=end, subtype=track, rule_id=rule,
                                     replacements=("RAW_PROXY",)))
        proxy[sid][row["phenomenon"]] = hits
    return clean | proxy


def load_obf(snapshot, sources):
    if not (snapshot / "src/eligibility/obf_unicode_boundary_candidate.py").is_file():
        raise ValueError(f"Missing sealed OBF snapshot: {snapshot}")
    with tempfile.TemporaryDirectory(prefix="c5a_v3_obf_") as directory:
        request, response = (Path(directory) / name for name in ("train.json", "routes.json"))
        request.write_text(c5.compact([[sid, row["text"], row["label_id"]]
                                       for sid, row in sources.items()]), encoding="utf8")
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "--obf-worker",
                        str(snapshot), str(request), str(response)], cwd=snapshot, check=True)
        result = json.loads(response.read_bytes())
    if result["shields"].keys() != sources.keys():
        raise ValueError("OBF shields missing source IDs")
    return result


def audit_sources(canon, raw, old, obf):
    reserved = {t.casefold() for t in load_elongation_targets().targets} | {"dịch"}
    mappings = load_obfuscation_leet_config().symbol_mappings
    obf_reserved = set(obf["reserved"])
    evidence, baseline, body, capacities, duplicate_outputs = {}, {}, {}, {}, Counter()
    for sid, source in (canon | raw).items():
        text = source["text"]
        is_proxy = sid in raw
        elong, obf_general = audit.broaden(text, reserved, obf_reserved, mappings, obf["shields"][sid])
        evidence[sid], baseline[sid], body[sid] = {}, {}, {}
        for ph in c5.PHENOMENA:
            prior_hits = old.get(sid, {}).get(ph, [])
            baseline[sid][ph] = coverage.count_recipes(prior_hits)
            evidence[sid][ph] = Counter({"CACHED_HOLDS_OUTSIDE_V3": sum(
                bool(h.get("holds") and h["replacements"]) for h in prior_hits)})
            if ph == "elongation":
                el51 = prior_hits
                if is_proxy:
                    el51 = []
                    for h in prior_hits:
                        replacement = elongate_final_grapheme(text[h["start"]:h["end"]])
                        if replacement:
                            el51.append(dict(h, replacements=(replacement,)))
                hits = [*el51, *elong]
                evidence[sid][ph].update({"EL51": sum(bool(h["replacements"]) for h in el51),
                                         audit.ELONG_GENERAL: len(elong)})
            elif ph == "obfuscation":
                hits = [*obf["active"].get(sid, ()), *obf_general]
            else:
                hits = prior_hits
            body[sid][ph] = audit.profiles(text, hits, ph, proxy=is_proxy)
            if ph == "obfuscation":
                evidence[sid][ph].update({"OBF_V7_F": len({(h["start"], h["end"], h["subtype"])
                    for h in obf["active"].get(sid, ())}), "OBF_FF_GF_G": len(obf_general)})
        cells = audit.cell_witnesses(body[sid], source["label_id"])
        if not is_proxy:
            # Within one source, a literal sentence can occupy at most one quota cell.
            # Exclude cross-cell aliases conservatively before computing integer slots.
            counts = Counter(witness for options in cells.values() for witness in options)
            if any(n > 1 for n in counts.values()):
                duplicate_outputs["sources"] += 1
                duplicate_outputs["witness_occurrences_excluded"] += sum(n for n in counts.values() if n > 1)
                cells = {cell: {w: track for w, track in options.items() if counts[w] == 1}
                         for cell, options in cells.items()}
        body[sid]["cells"] = cells
        capacities[sid] = {cell: min(2, len(options)) for cell, options in cells.items() if options}
    return body, baseline, evidence, capacities, duplicate_outputs


def run_plans(capacities, canon, raw, targets):
    current = {sid: capacities[sid] for sid in canon}
    proxy = {sid: capacities[sid] for sid in v2.diverse_order(raw, raw)}
    results = {}
    for strategy in SCENARIOS:
        strict = strategy == "STRICT_63_CELLS"
        initial, existing = (v2.allocate(current, targets) if strict else
                             audit.solve(current, {}, targets, strict=False))
        if strict:
            _, joint = v2.allocate(current | proxy, targets, initial)
        else:
            _, joint = audit.solve(current, proxy, targets, strict=False, required_current=existing)
        assignment, count = audit.solve(current, proxy, targets, strict=strict,
                                        required_current=existing, target_rows=joint)
        existing_in_joint = {sid: a for sid, a in assignment.items() if sid in canon}
        expansion = {sid: a for sid, a in assignment.items() if sid in raw}
        if count != joint or sum(audit.totals(existing_in_joint).values()) != existing:
            raise ValueError(f"Independent allocation verification failed for {strategy}")
        results[strategy] = dict(initial=initial, existing=existing, current=existing_in_joint,
                                 expansion=expansion, joint=joint)
        print(f"{strategy}: {existing} current, {joint} combined, {len(expansion)} reviews", flush=True)
    strict, flexible = (results[strategy] for strategy in SCENARIOS)
    if (strict["existing"], strict["joint"], len(strict["expansion"])) == (
            flexible["existing"], flexible["joint"], len(flexible["expansion"])):
        # A strict feasible witness is also feasible under the marginal model.
        # Keep the same review workload while obtaining a marginal assignment.
        common = {sid: proxy[sid] for sid in strict["expansion"]}
        witness, count = audit.solve(current, common, targets, strict=False,
                                    required_current=flexible["existing"], target_rows=flexible["joint"])
        if count != flexible["joint"] or set(witness) & raw.keys() != common.keys():
            raise ValueError("Shared review list does not reconcile with the marginal optimum")
        flexible["current"] = {sid: a for sid, a in witness.items() if sid in canon}
        flexible["expansion"] = {sid: a for sid, a in witness.items() if sid in common}
    return results


def subtype_rows(canon, raw, body, baseline, evidence, capacities):
    rows = []
    for basis, sources in (("CANONICAL_TRAIN", canon), ("V2_RAW_SHORTLIST_PROXY", raw)):
        by_label = {label: [sid for sid in sources if sources[sid]["label_id"] == label] for label in c5.LABELS}
        for ph in c5.PHENOMENA:
            for track in ("ALL_SUBTYPES", *audit.SUBTYPES[ph]):
                for label, members in by_label.items():
                    old_e, new_e, old_slots, diagnostic = Counter(), Counter(), Counter(), Counter()
                    tech_positions, old_positions, v3_positions = 0, 0, 0
                    for sid in members:
                        old = baseline[sid][ph]
                        new = body[sid][ph]
                        if track == "ALL_SUBTYPES":
                            old_profile = {"E": max((p["E"] for p in old.values()), default=0),
                                "caps": {k: max((p["caps"][k] for p in old.values()), default=0) for k in audit.KS}}
                            spans = set().union(*(p["positions"] for p in new.values()))
                            new_e_count = max(len(p["positions"]) for p in new.values())
                            caps = {k: capacities[sid].get((ph, label, k), 0) for k in audit.KS}
                        else:
                            old_profile = old.get("DEFAULT" if track == audit.ELONG else track,
                                                  {"E": 0, "caps": dict.fromkeys(audit.KS, 0)})
                            spans = new[track]["positions"]
                            new_e_count = len(spans)
                            caps = {k: len(new[track]["witnesses"][k]) for k in audit.KS}
                        old_positions += old_profile["E"]
                        tech_positions += len(spans)
                        v3_positions += new_e_count
                        old_e.update(k for k in audit.KS if old_profile["E"] >= k)
                        new_e.update(k for k in audit.KS if new_e_count >= k)
                        old_slots.update({k: int(old_profile["caps"][k] > 0) for k in audit.KS})
                        for k, n in caps.items():
                            diagnostic[k, "sources"] += bool(n)
                            diagnostic[k, "slots"] += n
                    row = dict(basis=basis, phenomenon=ph, subtype=track, label_id=label,
                               label=c5.LABELS[label], source_population=len(members),
                               v2_max_subtype_positions=old_positions, v3_max_subtype_positions=v3_positions,
                               v3_union_technical_positions=tech_positions,
                               v3_el_general_positions=sum(evidence[sid][ph][audit.ELONG_GENERAL] for sid in members)
                               if track in {audit.ELONG, "ALL_SUBTYPES"} else 0,
                               verified_contextual_sources=0, verified_contextual_slots=0)
                    for k in audit.KS:
                        row.update({f"v2_sources_E_ge_{k}": old_e[k], f"v3_sources_E_ge_{k}": new_e[k],
                                    f"v2_sources_k{k}": old_slots[k], f"v3_sources_k{k}": diagnostic[k, "sources"],
                                    f"v3_slots_k{k}_standalone": diagnostic[k, "slots"]})
                    rows.append(row)
    return rows


def details(sid, assignments, bodies):
    rows = []
    for (ph, label, k), amount in sorted(assignments.items()):
        options = bodies[sid]["cells"][ph, label, k]
        # Each listed subtype comes from a distinct witness, even when both
        # slots use the same subtype. The sentence itself stays in memory.
        subtypes = list(options.values())[:amount]
        if len(subtypes) != amount:
            raise ValueError(f"Invalid cell witness for {sid}")
        rows.append(dict(phenomenon=ph, label_id=label, k=k, proxy_slots=amount, witness_subtypes=subtypes,
                         subtype_E={t: len(p["positions"]) for t, p in bodies[sid][ph].items()
                                    if p["witnesses"][k]}))
    return rows


def expansion_rows(raw, results, bodies):
    rows = []
    for sid, source in raw.items():
        strict, flexible = (details(sid, results[scenario]["expansion"].get(sid, {}), bodies)
                            for scenario in SCENARIOS)
        if strict and flexible:
            order = "01_BOTH"
        elif strict or flexible:
            order = "02_STRICT" if strict else "02_GLOBAL"
        else:
            order = "03_DEFER_IN_BOTH"
        proxy_eligibility = {f"{ph}:{track}": [len(p["positions"]),
            *[len(p["witnesses"][k]) for k in audit.KS]] for ph in c5.PHENOMENA
            for track, p in bodies[sid][ph].items() if p["positions"]}
        rows.append(dict(
            review_priority=order, v2_review_order=int(source["review_order"]), source_id=sid,
            source_row_index=source["source_row_index"], split=source["split"], label_id=source["label_id"],
            label=source["label"], original_text=source["original_text"], source_hash=source["source_hash"],
            train_provenance=source["train_provenance"], source_disposition="AVAILABLE", proposed_canonical="",
            review_status="PENDING_REVIEW", v2_suggested_cells=source["suggested_cells"],
            v3_raw_proxy_profiles_E_k1_k2_k3=c5.compact(proxy_eligibility),
            strict_proxy_slots=sum(r["proxy_slots"] for r in strict), strict_suggested_cells=c5.compact(strict),
            global_proxy_slots=sum(r["proxy_slots"] for r in flexible), global_suggested_cells=c5.compact(flexible),
        ))
    rows.sort(key=lambda row: (row["review_priority"], row["v2_review_order"]))
    return rows


def markdown_table(headers, rows):
    return "\n".join("| " + " | ".join(map(str, row)) + " |" for row in (
        headers, ["---"] * len(headers), *rows,
    ))


def generator_report(canon, raw, evidence, duplicates, obf, pins):
    rules = [
        ("Teencode", "Shared TC v4 trong audit C5, giữ target, mapping IDs, case/alias holds và exact spans.",
         "Tái dùng. Part 1/2 đóng băng dùng profile TC v8 và guard phạm vi TEST. V3 giữ phạm vi mapping C5 đã duyệt."),
        ("Abbreviation", "Shared ABB v4. Một target span là một vị trí, kể cả target nhiều token.",
         "Tái dùng cùng điều kiện như TC. Không thêm alias hoặc mapping, giữ các hold case. C3 frozen dùng ABB v8."),
        ("Keyboard Error", "KEY_DUP và KEY_IME giữ operators và boundaries trong audit đã pin. Các vị trí ambiguous final repeat vẫn bị giữ.",
         "Hai track riêng cho mọi k. C3 Part 2 đóng băng KEY_IME. C5 giữ thêm KEY_DUP theo rulebook §§46–48."),
        ("Elongation", "ELONG_FINAL_PLUS3, nhánh EL51 giữ final-vowel base +3, dùng target audit cho k1. Nhánh EL_GENERAL_PLUS3_v1 thêm bản sao literal của grapheme cuối đúng 3 lần.",
         "V2 bỏ sót G. Với k2/k3, F và G cùng operator family, mỗi token một vị trí. G chặn EL51, `dịch`, terminal repeat, token ngoài 3–20, case và unsafe neighbors. Không đếm số lần lặp vào k."),
        ("Missing Diacritics", "Detector v1 và operator bỏ dấu từ span token có dấu được giữ. Một token thay đổi là một vị trí.",
         "Tái dùng các spans đã pin. Nhập nhằng sau bỏ dấu, nghĩa và nhãn của từng câu cần human review."),
        ("Obfuscation", "OBF_SEP dùng `.`, `-`, `_`. OBF_SUB_LEET thay đúng một grapheme với frozen v1. OBF_MASK dùng refined M9E, một grapheme ngoài ký tự đầu và ít nhất 2 grapheme hiển thị trong G.",
         "V2 giới hạn OBF v2 target. V3 chạy F (v7) trên TRAIN và G 3–20 graphemes theo FF/GF, giữ shields và reserved aliases. Token neutral qua guard được tính. Một variant chỉ dùng 1 subtype. G ở k1 là scope audit C5; tuyển chọn frozen Part 1 vẫn giữ nguyên."),
        ("Spacing Manipulation", "SPLIT structural v2, mỗi token chèn một U+0020 và chọn vị trí split phải nhất cho k2/k3. MERGE v1 chỉ xóa space trong cohesive span được duyệt.",
         "Tái dùng. Chặn span conflict và giữ subtype trong từng variant. C3 frozen Part 2 có nhánh MERGE_ANY_SPACE; V3 giữ allowlist C5. SPLIT và MERGE chung quota Spacing."),
    ]
    sums = [(basis, sum(evidence[sid]["elongation"][audit.ELONG_GENERAL] for sid in sources),
             sum(evidence[sid]["obfuscation"]["OBF_V7_F"] for sid in sources),
             sum(evidence[sid]["obfuscation"]["OBF_FF_GF_G"] for sid in sources))
            for basis, sources in (("Canonical TRAIN", canon), ("Raw shortlist proxy", raw))]
    held_hits = {ph: sum(evidence[sid][ph]["CACHED_HOLDS_OUTSIDE_V3"] for sid in canon)
                 for ph in c5.PHENOMENA}
    v7_digest = obf["provenance"]["authority_sha256"]
    wording = [
        "# C5-A V3 · Generator audit", "",
        f"**PASS · audit kỹ thuật trên {len(canon):,} canonical TRAIN và {len(raw):,} raw TRAIN từ shortlist V2.** "
        "**BLOCKED · verified capacity cấp occurrence.**", "",
        markdown_table(("Phenomenon", "Operator và nguồn", "Phạm vi C5 V3 và đối chiếu C3"), rules), "",
        "## Kiểm tra cơ học", "",
        "V3 đọc k1 bằng cơ chế one-position và k2/k3 bằng đúng hai/ba spans không giao nhau trên NFC. "
        "Một variant chỉ dùng một subtype. Các lựa chọn replacement tại cùng span chỉ tăng số variant có thể xét ở k1. "
        "Với k2/k3, audit chọn một local form cố định mỗi span và xét các tổ hợp vị trí đến khi có tối đa hai witness khác nhau. "
        "Mọi recipe canonical được ghép tạm trong bộ nhớ để kiểm tra cả hai seam grapheme, NFC, text bên ngoài edit và reverse reconstruction. "
        "Chuỗi ghép phục vụ kiểm tra kỹ thuật và được bỏ sau audit. V3 không chạy severity quartets.", "",
        "Raw proxy dùng preliminary span evidence trên technical-normalized raw TRAIN cho các track tái sử dụng. "
        "Track OBF và EL kiểm tra literal operator và geometry F/G trực tiếp trên raw. Raw proxy chứa câu chưa qua canonical review và không dùng cho verified coverage.", "",
        "E đếm số vị trí kỹ thuật riêng biệt trước kiểm tra sentence-level, nên E ≥ k và k feasible có thể khác nhau. "
        "Hàng ALL_SUBTYPES dùng E lớn nhất trong một subtype cho mỗi source, k feasible theo union các witness hợp lệ trong một subtype, "
        "và standalone cap 2 tại ô. Cộng các hàng subtype có thể lặp cùng source. Slot counts không xác nhận semantic validity.", "",
        markdown_table(("Basis", "EL G token positions", "OBF F span × subtype", "OBF G span × subtype"), sums), "",
        f"Canonical V2 positions có replacement kèm hold được bỏ khỏi slot V3. "
        f"Teencode có {held_hits['teencode']} hit, Abbreviation có {held_hits['abbreviation']} hit, đều do case pending. "
        "Các cột V2 giữ cách đếm của audit cũ để đối chiếu.", "",
        f"V7 coordinate blocks trên input TRAIN: {len(obf['blocked'])}. "
        f"Canonical cross-cell alias quarantine: {duplicates['sources']} nguồn, {duplicates['witness_occurrences_excluded']} lượt witness. "
        "Các witness trùng literal giữa các ô được giữ ngoài phép cấp slot tại những nguồn đó.", "",
        "## Provenance và giới hạn", "",
        "C5 dùng shared dataset-vocabulary-informed mappings. Inputs gồm V2 TRAIN pool, V2 shortlist và pre-coverage positions đã pin. "
        "Hai source đại diện collision được chạy lại qua detector baseline trước khi áp V3. Frozen DEV/TEST tham gia xác minh dữ liệu và overlap. "
        "Quyết định quota dùng TRAIN geometry và quota nhóm đã cung cấp.", "",
        f"OBF v7 runtime dùng sealed C3 snapshot. Authority SHA-256 `{v7_digest}`. Snapshot thực thi toàn bộ dependency gates "
        "của v7/v6/v5. Checkout C5 hiện dừng ở pin `configs/perturbations/abbreviation.yaml` trong chain v5. "
        "Cách chạy v7 trên snapshot giữ các pin của C3 và gửi duy nhất các câu TRAIN cho detector. Snapshot path có thể chỉ định bằng `--obf-snapshot`.", "",
        "Tái sử dụng trên C5 không mở các gate contextual của frozen C3. Từng variant cần người review meaning, label, cues, "
        "recognizability và ảnh hưởng kết hợp tại k2/k3. Missing Diacritics cần rà ambiguity sau khi bỏ dấu, OBF cần rà mức nhận diện và khả năng đổi hàm ý.", "",
        "Nguồn rulebook trong `docs/rules/`, tài liệu C3 Part 1 V2, schema `src/data/c3_part2_frozen.py`, "
        "và báo cáo freeze kỹ thuật Part 2 EL +3, OBF FF/GF, KEY_IME, MD, SPLIT và MERGE. Mỗi nhánh C5 dùng quy tắc ở cấp operator "
        "và tự audit trên TRAIN. V8 TEST-selected occurrence inventory không được import để lập C5.", "",
        "### SHA-256 của inputs chính", "",
        *[f"- `{path.name}` `{digest}`" for path, digest in pins.items()
          if path.parent == V2 or path.name in {"c5_coverage_manifest.json", "c5_input_manifest.json",
                                               "c5_train_candidate_pool.csv", "c5_source_eligibility.csv"}], "",
    ]
    return "\n".join(wording)


def capacity_report(baseline_cells, targets, results, eligibility, canon, raw, bodies, expansion):
    old_current = sum(int(r["diagnostic_allocated"]) for r in baseline_cells)
    old_joint = sum(int(r["diagnostic_allocated"]) + int(r["shortlisted_proxy_slots"]) for r in baseline_cells)
    v2_obf = {int(r["k"]): int(r["residual_proxy_shortfall"]) for r in baseline_cells
              if r["phenomenon"] == "obfuscation" and r["label_id"] == "0" and r["k"] in {"2", "3"}}
    stages = [("V2 strict", old_current, old_joint - old_current, old_joint, v2.BUDGET - old_joint, len(raw))]
    sections = []
    for strategy, result in results.items():
        joint = result["joint"]
        current = result["existing"]
        stages.append((strategy, current, joint - current, joint, v2.BUDGET - joint, len(result["expansion"])))
        start_cells, main_cells, proxy_cells = (audit.totals(result[key]) for key in ("initial", "current", "expansion"))
        cells = main_cells + proxy_cells
        marginals, cell_rows, lower_bounds = [], [], []
        for axis, (name, quotas) in enumerate(zip(("Phenomenon", "Label", "k"),
                                                 (v2.PH_TOTALS, v2.LABEL_TOTALS, v2.K_TOTALS))):
            for key, quota in quotas.items():
                start = sum(n for cell, n in start_cells.items() if cell[axis] == key)
                initial = sum(n for cell, n in main_cells.items() if cell[axis] == key)
                combined = sum(n for cell, n in cells.items() if cell[axis] == key)
                label = c5.LABELS[key] if axis == 1 else key
                marginals.append((name, label, quota, start, initial, combined - initial, combined, quota - combined))
                if axis == 1:
                    lower_bounds.append((label, (quota - initial + 1) // 2, (quota - combined + 1) // 2))
        for cell, quota in targets.items():
            ph, label, k = cell
            cell_rows.append((ph, c5.LABELS[label], k, quota if strategy == SCENARIOS[0] else "—",
                              start_cells[cell], main_cells[cell], proxy_cells[cell], cells[cell],
                              quota - cells[cell] if strategy == SCENARIOS[0] else "—"))
        attrib = Counter()
        for code, source_assignments in (("Canonical", result["current"]), ("Raw proxy", result["expansion"])):
            for sid, assignment in source_assignments.items():
                for detail in details(sid, assignment, bodies):
                    if detail["phenomenon"] == "spacing_manipulation":
                        attrib.update((code, subtype, detail["k"]) for subtype in detail["witness_subtypes"])
        spacing = [(basis, subtype, *[attrib[basis, subtype, k] for k in audit.KS])
                   for basis in ("Canonical", "Raw proxy") for subtype in ("SPLIT", "MERGE")]
        strict = strategy == SCENARIOS[0]
        obf_rows = [(k, targets["obfuscation", 0, k] if strict else "—", main_cells["obfuscation", 0, k],
                     proxy_cells["obfuscation", 0, k], cells["obfuscation", 0, k],
                     targets["obfuscation", 0, k] - cells["obfuscation", 0, k] if strict else "—") for k in (2, 3)]
        status = "PASS chẩn đoán sau expansion" if joint == v2.BUDGET else "BLOCKED thiếu slot sau expansion"
        sections.extend([
            f"## {strategy}", "", f"**{status}.** Current thiếu {v2.BUDGET-current:,} slots. Sau shortlist proxy còn thiếu "
            f"{v2.BUDGET-joint:,}. Số nguồn review shortlist tối thiểu trong nghiệm tối đa là "
            f"{len(result['expansion']):,}, giữ nguyên {current:,} slots canonical hiện tại. "
            f"Có thể hoãn {len(raw)-len(result['expansion']):,} nguồn trong kịch bản này nếu proxy tồn tại sau review.", "",
            markdown_table(("Biên", "Nhóm", "Quota", "Current riêng", "Current trong nghiệm chung", "Proxy", "Tổng", "Thiếu"), marginals), "",
            markdown_table(("Label", "Cận số nguồn cần thêm từ current", "Cận còn cần sau shortlist"), lower_bounds), "",
            "Cận theo label lấy ceil(thiếu slots / 2) trên nghiệm ghi ở đây. Cận của các label cộng được. "
            "Còn phải tìm nguồn có hỗ trợ đúng k và phenomenon sau canonicalization.", "",
            "### Obfuscation × CLEAN", "",
            markdown_table(("k", "Quota ô", "Canonical", "Proxy", "Tổng", "Thiếu ô"), obf_rows), "",
            "### Spacing · attribution của nghiệm chung", "",
            markdown_table(("Basis", "Subtype", "k1", "k2", "k3"), spacing), "",
            "Attribution ghi subtype của witness đã cấp. Eligibility của từng subtype trong CSV là standalone. "
            "MERGE có thể hỗ trợ các ô phù hợp trong nghiệm khác, dùng chung quota và source cap với SPLIT.", "",
            "### 63 ô giao nhau", "",
            markdown_table(("Phenomenon", "Nhãn", "k", "Quota ô", "Current riêng", "Current trong nghiệm chung",
                            "Proxy", "Tổng", "Thiếu ô"), cell_rows), "",
        ])
    common = sum(bool(r["strict_proxy_slots"] and r["global_proxy_slots"]) for r in expansion)
    deferred = sum(r["review_priority"] == "03_DEFER_IN_BOTH" for r in expansion)
    e_rows = []
    for basis in ("CANONICAL_TRAIN", "V2_RAW_SHORTLIST_PROXY"):
        for ph, subtype in (("elongation", audit.ELONG), ("obfuscation", "OBF_SEP"),
                            ("obfuscation", "OBF_SUB_LEET"), ("obfuscation", "OBF_MASK"),
                            ("spacing_manipulation", "SPLIT"), ("spacing_manipulation", "MERGE")):
            matched = [row for row in eligibility if (row["basis"], row["phenomenon"], row["subtype"]) == (basis, ph, subtype)]
            e_rows.append((basis, subtype, *[sum(row[f"{version}_sources_k{k}"] for row in matched)
                                            for k in audit.KS for version in ("v2", "v3")]))
    shortlist_note = ("Hai phương án dùng cùng danh sách review vì nghiệm strict cũng thỏa quota biên và cả hai đạt cùng tối ưu. "
                      if common == len(expansion) - deferred else
                      "Số nguồn dùng chung được tính trên hai nghiệm tối ưu trình bày ở đây. ")
    return "\n".join([
        "# C5-A Capacity Planning V3", "",
        f"**{len(canon):,} canonical TRAIN**, **{len(raw):,} raw TRAIN proxy**, mục tiêu **{v2.BUDGET:,}**. "
        "Mỗi source có tối đa hai slots trên toàn C5-A. Verified capacity hiện ghi 0/6.012 vì chưa có bằng chứng cấp variant.", "",
        markdown_table(("Kịch bản", "Current", "Proxy thêm", "Tổng", "Thiếu sau proxy", "Shortlist review"), stages), "",
        f"Trần tuyệt đối của {len(canon):,} canonical sources là {2*len(canon):,} slots. "
        f"V3 strict tăng capacity hiện có {results[SCENARIOS[0]]['existing'] - old_current} slots so với V2 và chủ yếu bổ sung lựa chọn ở các ô trước đây bị thắt, "
        "nhờ vậy phân bổ đủ quota khi ghép thêm proxy.", "",
        "A dùng đúng grid 63 ô của V2. B đặt ceiling độc lập trên từng tổng phenomenon, label và k. "
        "Khi đạt đủ 6.012, mọi ceiling của B đều đạt đúng quota. Khi thiếu, bảng B ghi nghiệm tối đa dưới các ceiling. "
        "Các ô giao của B có giá trị phân bổ linh hoạt và không có chỉ tiêu ô riêng. Hai bảng là phương án để nhóm duyệt.", "",
        "Solver tối đa hóa current trước, sau đó tối đa hóa current + proxy với tổng current cố định, rồi tối thiểu hóa số raw sources kích hoạt. "
        "Integer optimization giữ cap trên source, đếm mỗi slot một lần và được đối soát bằng max flow ở cấp source. "
        "Việc phân bổ lại current giữa các ô trong nghiệm chung có thể thay đổi vị trí thiếu hụt. Cột Current riêng và Current trong nghiệm chung cho phép theo dõi thay đổi đó.", "",
        "## Thay đổi eligibility so với V2", "",
        markdown_table(("Basis", "Subtype", "V2 k1", "V3 k1", "V2 k2", "V3 k2", "V2 k3", "V3 k3"), e_rows), "",
        "Nhánh EL G và OBF F/G mở rộng geometry. Slot capacity của cả phenomenon diễn giải theo union các subtype và cap 2. "
        "Một source có k3 ở nhiều subtype vẫn chỉ tính một source trong hàng ALL_SUBTYPES. Hai slot có thể thuộc hai subtype nếu là hai variant độc lập.", "",
        f"Obfuscation × CLEAN trong V2 strict còn thiếu {v2_obf[2]} slots k2 và {v2_obf[3]} slots k3 sau proxy. "
        "Các dòng V3 bên dưới cho biết phần đóng góp thực tế và thiếu hụt của ô theo từng mô hình.", "",
        f"{shortlist_note}{common:,} nguồn ưu tiên chung và {deferred:,} nguồn dự phòng trong cả hai phương án. "
        "Tổng review thực tế phụ thuộc canonicalization và human validation.", "", *sections,
    ])


def publish(output, canon, raw, pins, baseline_cells, targets, body, baseline, evidence, capacities,
            duplicates, results, obf):
    eligibility = subtype_rows(canon, raw, body, baseline, evidence, capacities)
    expansion = expansion_rows(raw, results, body)
    expected_eligibility = 2 * len(c5.LABELS) * sum(1 + len(tracks) for tracks in audit.SUBTYPES.values())
    if (len(eligibility) != expected_eligibility or len(expansion) != 1611 or any(r["review_status"] != "PENDING_REVIEW"
            or r["proposed_canonical"] or r["split"] != "TRAIN" for r in expansion)):
        raise ValueError("Unexpected output schema or review population")
    for scenario, column in zip(SCENARIOS, ("strict_proxy_slots", "global_proxy_slots")):
        if sum(r[column] for r in expansion) != results[scenario]["joint"] - results[scenario]["existing"]:
            raise ValueError(f"Expansion rows do not reconcile for {scenario}")
    with tempfile.TemporaryDirectory(prefix="c5a_v3_release_", dir=output.parent) as work:
        stage = Path(work) / "artifacts"
        stage.mkdir()
        previous.write_csv(stage / "c5a_eligibility_by_subtype.csv", tuple(eligibility[0]), eligibility)
        previous.write_csv(stage / "c5a_source_expansion_v3.csv", tuple(expansion[0]), expansion)
        reports = {
            "c5a_generator_audit.md": generator_report(canon, raw, evidence, duplicates, obf, pins),
            "c5a_capacity_v3_comparison.md": capacity_report(baseline_cells, targets, results, eligibility,
                                                            canon, raw, body, expansion),
            "c5a_next_actions.md": next_actions(results, expansion),
        }
        for name, report in reports.items():
            (stage / name).write_text(report, encoding="utf8")
        for path, checksum in pins.items():
            if review.file_sha(path) != checksum:
                raise ValueError(f"Input changed during audit: {path}")
        stage.rename(output)


def next_actions(results, expansion):
    both = sum(row["review_priority"] == "01_BOTH" for row in expansion)
    lines = [
        "# C5-A V3 · Handoff cho Giang và Tín", "",
        "## DONE", "",
        "- TRAIN lineage và held-out overlap được đối soát. Audit kỹ thuật đủ bảy phenomena và các subtypes.",
        "- Đã giải hai phương án với max 2/source. Hai CSV đã qua kiểm tra schema, round-trip và đối soát slot.", "",
        "## PENDING · quyết định quota và review", "",
        "- Giang và Tín chọn quota cứng 63 ô hoặc quota marginal trước khi freeze kế hoạch allocation.",
        f"- Có thể bắt đầu review ngay {both:,} dòng `01_BOTH`. "
        "Các dòng `03_DEFER_IN_BOTH` là nguồn dự phòng trong cả hai nghiệm. "
        "Nếu CSV có dòng `02_STRICT` hoặc `02_GLOBAL`, ưu tiên theo phương án tương ứng.",
        "- Với từng dòng được chọn, canonicalize trên Original TRAIN, giữ gold label và ghi provenance review. "
        "Candidate phenomena, k và subtype trong CSV là gợi ý dựa trên raw proxy. Chạy lại detector sau canonicalization.", "",
        "## BLOCKED · verified capacity", "",
        "- Giang cần xác nhận contextual validity và gold label của từng recipe, nhất là OBF neutral, Missing Diacritics "
        "mơ hồ, và nghĩa câu sau nhiều edits. V3 chưa có occurrence-level validation để cấp verified slots.",
        "- Tín và Giang đối chiếu các canonical mới với DEV/TEST và pool đã chốt. Rà collisions và quyết định các HOLD trước khi tính coverage verified.", "",
    ]
    for scenario, result in results.items():
        missing = v2.BUDGET - result["joint"]
        if missing:
            lines.append(f"- `{scenario}` cần thêm ít nhất {(missing+1)//2:,} nguồn ngoài nghiệm shortlist nếu mỗi nguồn có hai slots đúng quota. "
                         "Xem bảng thiếu hụt theo label, phenomenon và k trong báo cáo comparison.")
        else:
            lines.append(f"- `{scenario}` đạt quota ở mức proxy. Giữ nhóm dự phòng cho những vị trí biến mất sau canonicalization hoặc review.")
    lines.extend(["", "## IN PROGRESS", "", "- Không có job đang chạy khi bàn giao.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obf-snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError(f"Use a new output directory: {args.output}")
    canon, raw, pins = lineage()
    baseline_cells = csv_read(V2 / BASE_NAMES[2])
    targets = {(r["phenomenon"], int(r["label_id"]), int(r["k"])): int(r["target_quota"])
               for r in baseline_cells}
    if set(targets) != set(v2.CELLS) or any(
        sum(n for cell, n in targets.items() if cell[axis] == key) != target
        for axis, marginal in enumerate((v2.PH_TOTALS, v2.LABEL_TOTALS, v2.K_TOTALS))
        for key, target in marginal.items()
    ):
        raise ValueError("Invalid V2 quota grid")
    old = old_positions(canon, raw)
    print("Loaded cached canonical + raw eligibility", flush=True)
    obf = load_obf(args.obf_snapshot.resolve(), canon | raw)
    print("Verified OBF v7 sealed runtime and ran TRAIN only", flush=True)
    body, baseline, evidence, capacities, duplicates = audit_sources(canon, raw, old, obf)
    print("Audited technical recipes", flush=True)
    results = run_plans(capacities, canon, raw, targets)
    publish(args.output, canon, raw, pins, baseline_cells, targets, body, baseline,
            evidence, capacities, duplicates, results, obf)


if __name__ == "__main__":
    main()
