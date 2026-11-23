"""Validate Tín's C5-A review workbook and rerun diagnostic TRAIN eligibility."""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from unicodedata import category

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import c5_audit_balanced_v3 as v3
from scripts import c5_audit_coverage as prior
from src.data import c5_coverage as coverage
from src.data import c5_train_candidates as c5


REVIEW_SHEET = "TIN_REVIEW_1570"
HEADERS = ("source_id", "original_text", "gold_label", "suggested_phenomenon", "suggested_subtype",
           "suggested_k", "canonical_text", "review_note")
EXPECTED_LABELS = {"CLEAN": 1390, "OFFENSIVE": 83, "HATE": 97}
SHORTLIST = v3.DEFAULT_OUTPUT / "c5a_source_expansion_v3.csv"
SHORTLIST_SHA = "f1e94c3d891a53c3c7830cdadb990d5af6ab986a46943006b5483f5132ce6462"
BASE_POOL = v3.V2 / v3.BASE_NAMES[0]
BASE_POOL_SHA = "741dc71289537c8443e5951b042ad4a5a319109f70b350c7bbda1e4800ecd205"


def pinned_csv(path, digest):
    payload = c5.pinned(path.read_bytes(), digest, str(path))
    return list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True))


def expected_rows():
    rows = {}
    for row in pinned_csv(SHORTLIST, SHORTLIST_SHA):
        if row["review_priority"] != "01_BOTH":
            continue
        sid = row["source_id"]
        if sid in rows or row["split"] != "TRAIN" or row["label"] != c5.LABELS[int(row["label_id"])]:
            raise ValueError(f"Invalid V3 identity: {sid}")
        # Each line across D:F represents one exact V3 tuple. Deduplicate
        # identical tuples across witnesses and across the two quota models.
        suggestions = dict.fromkeys(
            (cell["phenomenon"], subtype, str(cell["k"]))
            for key in ("strict_suggested_cells", "global_suggested_cells")
            for cell in json.loads(row[key])
            for subtype in cell["witness_subtypes"]
        )
        if not suggestions:
            raise ValueError(f"Missing V3 suggestions: {sid}")
        readonly = (sid, row["original_text"], row["label"], *map("\n".join, zip(*suggestions)))
        rows[sid] = (readonly, row)
    if Counter(row["label"] for _, row in rows.values()) != EXPECTED_LABELS:
        raise ValueError("V3 shortlist differs from the 1,570-source review population")
    return rows


def read_workbook(path, expected):
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    fields = {}
    try:
        if REVIEW_SHEET not in workbook.sheetnames:
            raise ValueError(f"Missing worksheet: {REVIEW_SHEET}")
        sheet = workbook[REVIEW_SHEET]
        sheet.reset_dimensions()
        records = sheet.iter_rows()
        header = next(records, ())
        if (tuple(cell.value for cell in header[:8]) != HEADERS
                or any(cell.value is not None for cell in header[8:])):
            raise ValueError(f"Unexpected columns in {REVIEW_SHEET}")
        for line, cells in enumerate(records, 2):
            if all(cell.value is None for cell in cells):
                continue
            if len(cells) < 6 or any(cell.value is not None for cell in cells[8:]):
                raise ValueError(f"Unexpected layout at Excel row {line}")
            sid = cells[0].value
            if sid not in expected or sid in fields:
                raise ValueError(f"Unknown or duplicate source_id at Excel row {line}: {sid!r}")
            if (tuple(cell.value for cell in cells[:6]) != expected[sid][0]
                    or any(cell.data_type in {"f", "e"} for cell in cells[:6])):
                raise ValueError(f"Source fields A:F changed for {sid} at Excel row {line}")
            editable = [(cell.value, cell.data_type) for cell in cells[6:8]]
            canonical, note = [*editable, (None, "n"), (None, "n")][:2]
            fields[sid] = (canonical, note)
        if fields.keys() != expected.keys():
            missing = sorted(expected.keys() - fields.keys())
            raise ValueError(f"Missing {len(missing)} source IDs: {', '.join(missing[:5])}")
    finally:
        workbook.close()
    return fields


def split_authority(bundle, expected):
    manifest_path = prior.PRIOR / "c5_input_manifest.json"
    manifest = json.loads(c5.pinned(manifest_path.read_bytes(), prior.PRIOR_SHA, str(manifest_path)))
    bundle = bundle or Path(manifest["c1_v2"]["dataset_manifest"]["path"]).parents[2]
    train, dev, test, provenance = c5.verify_inputs(bundle, ROOT / "data/raw/train.csv", ROOT / "data/raw/dev.csv")
    source_index = c5.prepare_train(train, dev, test, provenance)
    for sid, (_, row) in expected.items():
        source = source_index[sid]
        if (any(row[k] != str(source[k]) for k in ("source_row_index", "split", "label_id",
                                                  "original_text", "source_hash"))
                or row["train_provenance"] != source["provenance"] or source["split_overlap"]):
            raise ValueError(f"V3 source no longer agrees with frozen C1 TRAIN: {sid}")
    held_out = {name: set(c5.text_index(rows, c5.technical_text))
                for name, rows in (("DEV", dev), ("TEST", test))}
    return held_out, provenance


def check_canonical(expected, editable, held_out, existing):
    input_keys = defaultdict(list)
    for sid, ((value, kind), _) in editable.items():
        if isinstance(value, str) and kind not in {"f", "e"} and (key := c5.technical_text(value)):
            input_keys[key].append(sid)

    ledger, accepted = [], []
    for sid, (_, source) in expected.items():
        (value, kind), (note, note_kind) = editable[sid]
        filled = value is not None and value != ""
        reasons, peers = [], []
        note_is_text = note is None or (isinstance(note, str) and note_kind not in {"f", "e"})
        if not note_is_text:
            reasons.append("REVIEW_NOTE_MUST_BE_LITERAL_TEXT")
        if not filled:
            reasons.append("CANONICAL_NOT_ENTERED")
        elif not isinstance(value, str) or kind in {"f", "e"}:
            reasons.append("CANONICAL_MUST_BE_LITERAL_TEXT")
        else:
            key = c5.technical_text(value)
            if not key:
                reasons.append("CANONICAL_EMPTY_AFTER_TECHNICAL_NORMALIZATION")
            if any(category(ch) in {"Cc", "Cs"} and ch not in "\r\n\t" for ch in value):
                reasons.append("CANONICAL_CONTAINS_UNSUPPORTED_CONTROL")
            if key:
                reasons.extend(f"OVERLAP_{name}" for name, texts in held_out.items() if key in texts)
                peers = sorted(set(input_keys[key]) - {sid} | existing.get(key, set()))
                if peers:
                    reasons.append("CANONICAL_COLLISION")
        status = "TECHNICAL_PASS" if not reasons else "TECHNICAL_HOLD" if filled else "UNFILLED"
        ledger.append(dict(source_id=sid, gold_label=source["label"], canonical_cell_filled=filled,
                           technical_result=status, reason_codes=c5.compact(reasons),
                           collision_source_ids=c5.compact(peers), review_note=note if note_is_text else ""))
        if status == "TECHNICAL_PASS":
            accepted.append(dict(
                source_id=sid, source_row_index=source["source_row_index"], split=source["split"],
                original_text=source["original_text"], label_id=int(source["label_id"]), gold_label=source["label"],
                canonical_text=value, review_note=note or "", source_hash=source["source_hash"],
                canonical_sha256=c5.sha(value.encode("utf8")), train_provenance=source["train_provenance"],
            ))
    return ledger, accepted


def rerun_eligibility(accepted, snapshot):
    if not accepted:
        return []
    inputs = {r["source_id"]: dict(r, canonical=r["canonical_text"],
                                   text=c5.normalize_nfc(r["canonical_text"]), disposition="DIAGNOSTIC_ONLY")
              for r in accepted}
    findings, _ = coverage.detection(inputs.values(), ROOT)
    baseline = {sid: {ph: findings.get((sid, ph), []) for ph in c5.PHENOMENA} for sid in inputs}
    obf = v3.load_obf(snapshot.resolve(), inputs)
    body, _, _, capacities, _ = v3.audit_sources(inputs, {}, baseline, obf)
    return [
        dict(source_id=sid, gold_label=r["gold_label"], phenomenon=ph,
             profiles=c5.compact({track: dict(E=len(data["positions"]),
                                             k_slots={k: len(witnesses) for k, witnesses in data["witnesses"].items()})
                                  for track, data in body[sid][ph].items()}),
             k1_slots=capacities[sid].get((ph, r["label_id"], 1), 0),
             k2_slots=capacities[sid].get((ph, r["label_id"], 2), 0),
             k3_slots=capacities[sid].get((ph, r["label_id"], 3), 0),
             eligibility_scope="DIAGNOSTIC_ONLY")
        for sid, r in inputs.items() for ph in c5.PHENOMENA
    ]


def write_outputs(output, ledger, accepted, eligible, summary):
    schemas = {
        "c5a_tin_import_ledger.csv": (ledger, ("source_id", "gold_label", "canonical_cell_filled",
            "technical_result", "reason_codes", "collision_source_ids", "review_note")),
        "c5a_tin_canonical_technical_pass.csv": (accepted, ("source_id", "source_row_index", "split", "original_text",
            "label_id", "gold_label", "canonical_text", "review_note", "source_hash", "canonical_sha256", "train_provenance")),
        "c5a_tin_diagnostic_eligibility.csv": (eligible, ("source_id", "gold_label", "phenomenon", "profiles",
            "k1_slots", "k2_slots", "k3_slots", "eligibility_scope")),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c5a_tin_import_", dir=output.parent) as temp:
        stage = Path(temp) / "artifacts"
        stage.mkdir()
        for name, (rows, columns) in schemas.items():
            with (stage / name).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
        (stage / "c5a_tin_import_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        if output.exists():
            raise FileExistsError(f"Output directory already exists: {output}")
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path, help="Completed .xlsx returned by Tín")
    parser.add_argument("--output-dir", required=True, type=Path, help="New directory for import artifacts")
    parser.add_argument("--c1-bundle", type=Path, help="Override the frozen C1 V2 bundle path from the C5 manifest")
    parser.add_argument("--obf-snapshot", type=Path, default=v3.DEFAULT_SNAPSHOT,
                        help="Path to the sealed Obfuscation v7 runtime used by C5-A V3")
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error(f"Output directory already exists: {args.output_dir}")
    workbook_source = c5.descriptor(args.workbook)
    expected = expected_rows()
    editable = read_workbook(args.workbook, expected)
    if c5.descriptor(args.workbook) != workbook_source:
        raise ValueError("Input workbook changed during read")
    held_out, c1 = split_authority(args.c1_bundle, expected)
    existing = defaultdict(set)
    for r in pinned_csv(BASE_POOL, BASE_POOL_SHA):
        existing[c5.technical_text(r["label_normalized_text"])].add(r["source_id"])
    ledger, accepted = check_canonical(expected, editable, held_out, existing)
    eligible = rerun_eligibility(accepted, args.obf_snapshot)
    summary = dict(input_workbook=workbook_source, v3_shortlist_sha256=SHORTLIST_SHA,
                   existing_canonical_pool_sha256=BASE_POOL_SHA, c1_run_id=c1["run_id"],
                   total_sources=len(expected), canonical_cells_filled=sum(r["canonical_cell_filled"] for r in ledger),
                   technical_results=Counter(r["technical_result"] for r in ledger),
                   diagnostic_eligibility_rows=len(eligible), verified_perturbation_capacity=0)
    write_outputs(args.output_dir, ledger, accepted, eligible, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
