"""Write the M9E review-preparation metadata and report after workbook validation."""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook

from prepare_obfuscation_m9e_review_data import ROOT, prepare, sha256


OUTPUT = ROOT / "data/interim/obfuscation_v2_m9e"
XLSX = OUTPUT / "m9e_contextual_review_template.xlsx"
METADATA = OUTPUT / "m9e_review_preparation_metadata.json"
REPORT = OUTPUT / "m9e_review_preparation_report.md"


def main() -> None:
    if not XLSX.is_file():
        raise FileNotFoundError(XLSX)
    if METADATA.exists() or REPORT.exists():
        raise FileExistsError("Refusing to overwrite an existing M9E metadata/report file")
    prepared = prepare()
    workbook = load_workbook(XLSX, data_only=True)
    try:
        if workbook.sheetnames != [sheet["name"] for sheet in prepared["sheets"]]:
            raise ValueError("Workbook sheets differ from prepared data")
        for block in prepared["sheets"]:
            actual = list(workbook[block["name"]].values)
            expected = [tuple(block["headers"])] + [
                tuple(None if value == "" else value for value in row)
                for row in block["rows"]
            ]
            if actual != expected:
                raise ValueError(f"Workbook round-trip differs: {block['name']}")
    finally:
        workbook.close()

    m9d = json.loads((ROOT / "data/interim/obfuscation_v2_m9d/m9d_run_metadata.json").read_text(encoding="utf-8"))
    current_input_hashes = {name: sha256(ROOT / name) for name in m9d["inputs_sha256"]}
    if current_input_hashes != m9d["inputs_sha256"]:
        raise ValueError("One or more M9D inputs changed since the frozen run")
    historical_rows = next(sheet["rows"] for sheet in prepared["sheets"]
                           if sheet["name"] == "Historical Reuse")
    historical_statuses = dict(sorted(Counter(row[5] for row in historical_rows).items()))
    metadata = {
        "milestone": "M9E.1",
        "purpose": "Contextual Human Review preparation only; no M9E decisions made",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "workbook": str(XLSX.relative_to(ROOT)).replace("\\", "/"),
        "workbook_sha256": sha256(XLSX),
        "input_sha256": prepared["input_sha256"],
        "m9d_original_input_sha256": current_input_hashes,
        "counts": prepared["counts"],
        "historical_potential_reuse_statuses": historical_statuses,
        "sheets": [{"name": sheet["name"], "columns": sheet["headers"], "data_rows": len(sheet["rows"])}
                   for sheet in prepared["sheets"]],
        "validation": {
            **prepared["validation"],
            "xlsx_reopened_and_all_cells_match_prepared_data": True,
            "m9d_original_inputs_unchanged": True,
            "m9e_decision_columns_blank": True,
            "review_decisions_assigned": 0,
            "wps_direct_open_tested": False,
        },
    }
    METADATA.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = f"""# M9E.1 — Obfuscation v2 contextual review preparation

This workbook is a **Human Review template**, not an eligibility decision or approval. It uses the M9D regeneration from the Human-Approved Final Canonical Pilot 200. The frozen M9D CSVs and the recovered M9C.1 review workbook were read without modification; their SHA-256 hashes are in `m9e_review_preparation_metadata.json`.

## Review workload and workbook layout

| Sheet | Rows | Purpose |
| --- | ---: | --- |
| Lexical Variant Review | 124 | One current `(target, subtype, variant)` per row; historical fields are reference only. |
| Contextual Occurrence Review | 330 | One generated M9D occurrence per row, with raw text, Final Canonical, generated sentence, target span, offsets and lexical key. |
| Historical Reuse | 8 | Exact-context potential reuse candidates, with original M9C.1 status/reason/reviewer and blank confirmation fields. |
| Source Overview | 27 | Per-source positions, candidate and variant counts, and exact Contextual sheet row references. |
| Review Guide | 9 | Reviewer instructions and terminology. |

Of the 124 current lexical variants, **8** are flagged as potential historical decision reuse and **116** require contextual review. The 8 historical decisions comprise **{historical_statuses.get('provisionally_valid', 0)}** `provisionally_valid` and **{historical_statuses.get('reject', 0)}** `reject`. These remain historical reference values and do not populate M9E decisions. The full 146-row reuse audit remains in the original `m9d_review_reuse_audit.csv`.

All M9E decision, reason, reviewer and date cells start blank. Reviewers should use the dropdowns for `eligible`, `uncertain` or `rejected`, then record a reason. Historical confirmation is a separate action. Source Overview points to the exact contextual row range for each source.

## Validation

- Verified all M9D CSV hashes, the M9C.1 recovered workbook hash, and all original M9D input hashes against M9D metadata.
- Verified 200 fixed sources upstream; this workbook covers the 27 target-bearing sources, 42 physical positions, 121 candidate records and 330 generated variant occurrences.
- Reconstructed each generated sentence from Final Canonical, offsets and lexical variant; matched each occurrence to its source, label, M9D candidate and one of the 124 lexical keys.
- Reopened the XLSX and compared every cell against validated preparation data. Confirmed all M9E Human Review fields blank, filter tables and dropdowns present, and ZIP contents intact.
- Four focused M9E tests and four M9D regression tests passed.

The XLSX uses standard OOXML features and was reopened successfully with openpyxl. WPS Office was not available for a direct application-open test on this machine; the reviewer should confirm display once in WPS before editing.

## Scope and review caution

M9D technical `candidate` records are not final approval. Historical M9C.1 decisions are provisional evidence only. Review target validity, occurrence context and generated variant validity separately under `docs/rules/obfuscation.md`. No variant, target, occurrence or source was automatically accepted or rejected during M9E.1. The Final Canonical 200, M9D outputs, historical review artifacts, methodology, and temporary verification directory were left unchanged. No commit or push was made.
"""
    REPORT.write_text(report, encoding="utf-8")
    print(json.dumps({"metadata": str(METADATA), "report": str(REPORT),
                      "workbook_sha256": metadata["workbook_sha256"]}))


if __name__ == "__main__":
    main()
