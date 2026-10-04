"""Download pinned NSW JSON, match Raw ViHSD Test, export CSV/XLSX evidence."""
from __future__ import annotations

import argparse
import csv
import json
import platform
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd
from src.eligibility.vilexnorm_relevance import verify_sources
from src.canonical.visolex_evidence import sha256
from src.canonical.nsw_dictionary import (
    LOOKUP_COLUMNS, MAPPING_COLUMNS, RULES, build_evidence, download_dictionary,
)

OUTPUT = ROOT / "data/interim/canonical_evidence/nsw_dictionary"
STEM = "nsw_dictionary_mapping_vihsd_relevant"
QUICK_COLUMNS = ["variant_core", "canonical_core", "candidate_count_for_key", "vihsd_source_count",
                 "vihsd_position_count", "review_status", "example_source_id", "example_raw_text"]
QUICK_HEADERS = ["Variant", "Canonical candidate", "Candidates", "Sentences", "Positions",
                 "Review status", "Example source ID", "Original Raw example"]


def load_raw():
    raw_path = ROOT / "data/raw/test.csv"
    lineage_path = ROOT / "data/interim/canonical_draft_with_source_id.csv"
    manifest = json.loads((ROOT / "data/interim/pilot/pilot_manifest.json").read_text(encoding="utf-8"))
    if sha256(raw_path) != manifest["reference_sha256"] or sha256(lineage_path) != manifest["source_sha256"]:
        raise ValueError("Frozen original Test/lineage hash mismatch")
    # Reuse established full-Test order/text/label verifier. No draft text is
    # carried into sources. csv newline='' also preserves embedded CR/LF.
    def read(path):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))
    raw = read(raw_path)
    linked, stats = verify_sources(pd.DataFrame(read(lineage_path)), pd.DataFrame(raw))
    sources = [{"source_id": sid, "raw_text": row["free_text"], "label": row["label_id"]}
               for sid, row in zip(linked.source_id, raw)]
    return sources, {"raw_test_sha256": sha256(raw_path), "lineage_sha256": sha256(lineage_path),
                     "lineage_verification": stats, "labels": {"0": "CLEAN", "1": "OFFENSIVE", "2": "HATE"}}


def protected_snapshot(output):
    return {str(p.relative_to(ROOT)): sha256(p) for base in (ROOT / "data", ROOT / "configs")
            for p in base.rglob("*") if p.is_file() and not p.resolve().is_relative_to(output.resolve())}


def write_csv(path, fields, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, quoting=csv.QUOTE_ALL, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def preserve_xlsx_carriage_returns(path, mapping):
    """Repair Artifact Tool's CRLF-to-LF export loss using standard OOXML.

    Only cells whose authoritative source contains CR are touched. Append an
    exact shared string, encode CR as an XML character reference, and repoint
    that cell. This fills an export capability gap; Artifact Tool authors all
    workbook content and layout. No source/CSV string is changed.
    """
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    tag = lambda name: f"{{{ns}}}{name}"
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    strings = ET.fromstring(members["xl/sharedStrings.xml"])
    fixed = 0
    for number, fields in ((1, QUICK_COLUMNS), (2, MAPPING_COLUMNS)):
        name = f"xl/worksheets/sheet{number}.xml"
        sheet = ET.fromstring(members[name])
        cells = {c.attrib["r"]: c for c in sheet.iter(tag("c"))}
        changed = False
        for rownum, row in enumerate(mapping, 2):
            for colnum, field in enumerate(fields):
                value = row[field]
                if not isinstance(value, str) or "\r" not in value:
                    continue
                cell = cells[f"{chr(65 + colnum)}{rownum}"]
                storage = cell.attrib.get("t")
                if storage not in {"s", "str"}:
                    raise ValueError("Unexpected XLSX string storage for CR preservation")
                old_value = cell.find(tag("v"))
                prior = "".join(strings[int(old_value.text)].itertext()) if storage == "s" else old_value.text
                if prior != value.replace("\r\n", "\n").replace("\r", "\n"):
                    raise ValueError("XLSX text mismatch exceeds known newline export issue")
                if storage == "s":
                    old_value.text = str(len(strings))
                    item = ET.SubElement(strings, tag("si"))
                    ET.SubElement(item, tag("t"), {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}).text = value
                else:
                    old_value.text = value
                changed = True
                fixed += 1
        if changed:
            members[name] = ET.tostring(sheet, encoding="utf-8", xml_declaration=True).replace(b"\r", b"&#13;")
    if fixed:
        strings.set("uniqueCount", str(len(strings)))
        members["xl/sharedStrings.xml"] = ET.tostring(strings, encoding="utf-8", xml_declaration=True).replace(b"\r", b"&#13;")
        temporary = path.with_suffix(".preserving-cr.xlsx")
        with zipfile.ZipFile(temporary, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in members.items():
                archive.writestr(name, content)
        temporary.replace(path)
    return fixed


def validate_outputs(sources, dictionary, lookup_path, mapping_path, xlsx_path):
    """Independent readback of source, CSV and serialized workbook values."""
    from collections import defaultdict
    from openpyxl import load_workbook  # Read-only validation, never authoring.
    def read(path):
        if not path.read_bytes().startswith(b"\xef\xbb\xbf"):
            raise AssertionError("CSV must be UTF-8 with BOM")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))
    a, b = read(lookup_path), read(mapping_path)
    assert len(a) == len(sources) == 6680 and len({r["source_id"] for r in a}) == 6680
    counts, ids = defaultdict(int), defaultdict(set)
    source_map = {r["source_id"]: r for r in sources}
    for original, row in zip(sources, a):
        assert all(original[k] == row[k] for k in ("source_id", "raw_text", "label"))
        hits = json.loads(row["dictionary_matches_json"])
        assert len(hits) == int(row["dictionary_hit_count"])
        assert row["lookup_status"] == ("MATCH" if hits else "NO_MATCH")
        seen = set()
        for hit in hits:
            key = hit["dictionary_key"]
            start, end = hit["start_char"], hit["end_char"]
            assert 0 <= start < end <= len(row["raw_text"])
            assert row["raw_text"][start:end] == hit["matched_surface"]
            assert hit["normalized_candidates"] == dictionary[key]
            assert (key, start, end) not in seen
            seen.add((key, start, end))
            counts[key] += 1
            ids[key].add(row["source_id"])
    pairs = {(r["variant_core"], r["canonical_core"]) for r in b}
    assert len(pairs) == len(b)
    assert pairs == {(key, candidate) for key in counts for candidate in dictionary[key]}
    for row in b:
        key = row["dictionary_key"]
        assert row["variant_core"] == key and row["canonical_core"] in dictionary[key]
        assert json.loads(row["all_candidates_json"]) == dictionary[key]
        assert int(row["candidate_count_for_key"]) == len(dictionary[key])
        assert int(row["vihsd_source_count"]) == len(ids[key])
        assert int(row["vihsd_position_count"]) == counts[key]
        for label, name in (("0", "clean"), ("1", "offensive"), ("2", "hate")):
            assert int(row[f"vihsd_{name}_source_count"]) == sum(source_map[sid]["label"] == label for sid in ids[key])
        assert row["example_source_id"] in ids[key]
        assert row["example_raw_text"] == source_map[row["example_source_id"]]["raw_text"]
        assert row["review_status"] == "needs_review"
    wb = load_workbook(xlsx_path, read_only=True, data_only=False)
    assert wb.sheetnames == ["Quick Review", "Full Mapping", "Read Me"]
    for sheet_name, columns in (("Quick Review", QUICK_COLUMNS), ("Full Mapping", MAPPING_COLUMNS)):
        values = list(wb[sheet_name].iter_rows(values_only=True))
        assert list(values[0]) == (QUICK_HEADERS if sheet_name == "Quick Review" else columns)
        assert len(values) == len(b) + 1
        for row, expected in zip(values[1:], b):
            assert [str(value) if value is not None else "" for value in row] == [expected[k] for k in columns]
        assert not any(cell.data_type == "f" for row in wb[sheet_name] for cell in row)
    wb.close()
    return {"test_rows": len(a), "unique_source_ids": 6680, "raw_labels_order_preserved": True,
            "all_offsets_valid": True, "all_candidates_from_published_json": True,
            "mapping_pairs_unique": True, "occurrence_and_class_counts_valid": True,
            "csv_bom": True, "csv_xlsx_all_cells_consistent": True, "xlsx_data_cells_are_literal": True}


def export(args):
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    names = ["nsw_dictionary_lookup_test6680.csv", STEM + ".csv", STEM + ".xlsx", "nsw_dictionary_run_metadata.json"]
    if any((out / name).exists() for name in names):
        raise FileExistsError("Evidence output exists; select a new --output-dir, never overwrite review results")
    before = protected_snapshot(out)
    dictionary, resource = download_dictionary(out / "vi-nsw-dict.json")
    sources, lineage = load_raw()
    lookup, mapping, coverage = build_evidence(sources, dictionary)
    print(json.dumps(coverage), flush=True)
    write_csv(out / names[0], LOOKUP_COLUMNS, lookup)
    write_csv(out / names[1], MAPPING_COLUMNS, mapping)
    meta = {"created_at_utc": datetime.now(timezone.utc).isoformat(), "resource": resource,
            "input": lineage, "matching_rules": RULES, "coverage": coverage,
            "python": platform.python_version(), "status": "XLSX_PENDING"}
    work = ROOT / "tmp/m10c"
    work.mkdir(parents=True, exist_ok=True)
    modules = work / "node_modules"
    if not modules.exists():
        if sys.platform == "win32":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(modules), str(args.node_modules)], check=True, capture_output=True)
        else:
            modules.symlink_to(args.node_modules, target_is_directory=True)
    builder = work / "export_nsw_workbook.mjs"
    shutil.copyfile(ROOT / "scripts/export_nsw_workbook.mjs", builder)
    payload = work / "workbook_payload.json"
    payload.write_text(json.dumps({"mapping": mapping, "columns": MAPPING_COLUMNS,
                                  "quick_columns": QUICK_COLUMNS, "quick_headers": QUICK_HEADERS,
                                  "metadata": meta}, ensure_ascii=False), encoding="utf-8")
    try:
        subprocess.run([str(args.node), str(builder), str(payload), str(out / names[2]), str(work)], check=True)
        inspection = out / (names[2] + ".inspect.ndjson")
        if inspection.exists():
            shutil.move(str(inspection), str(work / "workbook.inspect.ndjson"))
        meta["xlsx_carriage_return_cells_preserved"] = preserve_xlsx_carriage_returns(out / names[2], mapping)
        meta["validation"] = validate_outputs(sources, dictionary, out / names[0], out / names[1], out / names[2])
        after = protected_snapshot(out)
        if before != after or sha256(out / "vi-nsw-dict.json") != resource["sha256"]:
            raise RuntimeError("Existing research artifact or published dictionary changed")
        meta["protected_artifacts"] = {"unchanged": True, "count": len(before), "sha256": before}
        meta["outputs_sha256"] = {name: sha256(out / name) for name in names[:3]}
        meta["implementation_sha256"] = {str(p.relative_to(ROOT)): sha256(p) for p in (
            Path(__file__), ROOT / "src/canonical/nsw_dictionary.py", ROOT / "scripts/export_nsw_workbook.mjs")}
        meta["status"] = "COMPLETE"
    except Exception as exc:
        meta["status"] = "INCOMPLETE"
        meta["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        with (out / names[3]).open("x", encoding="utf-8") as stream:
            json.dump(meta, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    print("M10C COMPLETE; all CSV/XLSX cells and protected hashes verified", flush=True)


if __name__ == "__main__":
    runtime = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--node", type=Path, default=runtime / "bin/node.exe")
    parser.add_argument("--node-modules", type=Path, default=runtime / "node_modules")
    export(parser.parse_args())
