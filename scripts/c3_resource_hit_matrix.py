"""Read frozen YAML inventory and audit candidates; never rerun eligibility detectors."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata

import yaml

from c3_prepare_review_preview import (
    ROOT, PreviewError, check_output_directory, explode_candidates, physical_key,
    read_candidates, verify_pilot_expectations, write_csv,
)

RESOURCE_SPECS = (
    ("teencode", "", "teencode.yaml", "mappings", "teencode"),
    ("abbreviation", "", "abbreviation.yaml", "mappings", "abbreviation"),
    ("elongation", "", "elongation_targets.yaml", "targets", "Elongation"),
    ("spacing_manipulation", "SPLIT", "spacing_split_targets.yaml", "targets", "Spacing Manipulation"),
    ("spacing_manipulation", "MERGE", "spacing_merge.yaml", "spans", "Spacing Manipulation"),
)
METRIC_COLUMNS = (
    "unique_sources", "unique_physical_positions", "candidate_records", "candidate_variants",
    "sources_label_0", "sources_label_1", "sources_label_2",
    "positions_label_0", "positions_label_1", "positions_label_2",
)
MATRIX_COLUMNS = (
    "phenomenon", "subtype", "canonical_target", "resource_version", "hit_status", *METRIC_COLUMNS,
)
OUTPUT_NAMES = ("resource_hit_matrix.csv", "RESOURCE_HIT_SUMMARY.md")


class UniqueLoader(yaml.SafeLoader):
    """Do not silently overwrite duplicate approved YAML keys."""


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise PreviewError(f"Duplicate YAML key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def lexical_key(text):
    if not isinstance(text, str) or not text.strip():
        raise PreviewError("Frozen target must be a non-empty string")
    # Whole approved token/span comparison; normalize lookup only, never source text.
    # Mapping/MERGE detectors allow whitespace-only gaps; preserve word boundaries.
    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


def load_resources(config_dir):
    inventory, provenance = [], []
    for phenomenon, subtype, filename, units_key, yaml_phenomenon in RESOURCE_SPECS:
        path = Path(config_dir) / filename
        try:
            config = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=UniqueLoader)
        except yaml.YAMLError as error:
            raise PreviewError(f"Invalid YAML {filename}: {error}") from error
        if (not isinstance(config, dict) or config.get("status") != "frozen"
                or config.get("phenomenon") != yaml_phenomenon
                or (subtype and config.get("subtype") != subtype)
                or not isinstance(config.get("version"), str)
                or not re.fullmatch(r"v[1-9][0-9]*", config["version"])):
            raise PreviewError(f"Expected frozen versioned {phenomenon}/{subtype} resource: {filename}")
        units = config.get(units_key)
        if ((units_key == "mappings" and not isinstance(units, dict))
                or (units_key != "mappings" and not isinstance(units, list)) or not units):
            raise PreviewError(f"Invalid approved resource list: {filename}")
        keys = set()
        for target in units:
            key = lexical_key(target)
            if key in keys:
                raise PreviewError(f"Duplicate target under NFC/casefold: {filename}/{target}")
            keys.add(key)
            if units_key == "mappings":
                variants = units[target]
                if (not isinstance(variants, list) or not variants
                        or any(not isinstance(v, str) or not v.strip() for v in variants)):
                    raise PreviewError(f"Invalid mapping variants: {filename}/{target}")
                forms = [lexical_key(v) for v in variants]
                if len(set(forms)) != len(forms) or key in forms:
                    raise PreviewError(f"Duplicate/no-op mapping variant: {filename}/{target}")
            inventory.append(dict(phenomenon=phenomenon, subtype=subtype,
                                  canonical_target=target, resource_version=config["version"]))
        provenance.append((filename, config["version"], hashlib.sha256(path.read_bytes()).hexdigest()))
    return inventory, provenance


def matrix_from_candidates(rows, inventory):
    # Full input validation first; this does not run detector transformations.
    explode_candidates(rows)
    index = {}
    for resource in inventory:
        key = (resource["phenomenon"], resource["subtype"], lexical_key(resource["canonical_target"]))
        if key in index:
            raise PreviewError("Duplicate inventory identity")
        index[key] = resource
    grouped = defaultdict(list)
    resource_phenomena = {r["phenomenon"] for r in inventory}
    for row in rows:
        if row["phenomenon"] not in resource_phenomena:
            continue  # Deterministic phenomena deliberately outside lexical-resource matrix.
        key = (row["phenomenon"], row["subtype"], lexical_key(row["canonical_unit"]))
        if key not in index:
            raise PreviewError(f"Candidate target outside frozen inventory: {key}")
        resource = index[key]
        if row["config_version"] != resource["resource_version"]:
            raise PreviewError(f"Resource version mismatch: {key}")
        grouped[key].append(row)
    matrix = []
    for key, resource in index.items():
        group = grouped[key]
        result = dict(resource)
        positions = {physical_key(row) for row in group}
        result.update(hit_status="HIT" if positions else "NO_HIT",
                      unique_sources=len({r["source_id"] for r in group}),
                      unique_physical_positions=len(positions), candidate_records=len(group),
                      candidate_variants=sum(int(r["num_candidate_variants"]) for r in group))
        for label in ("0", "1", "2"):
            subset = [r for r in group if r["label"] == label]
            result[f"sources_label_{label}"] = len({r["source_id"] for r in subset})
            result[f"positions_label_{label}"] = len({physical_key(r) for r in subset})
        matrix.append({col: result[col] for col in MATRIX_COLUMNS})
    for p in resource_phenomena:
        source = [r for r in rows if r["phenomenon"] == p]
        emitted = [r for r in matrix if r["phenomenon"] == p]
        if (sum(r["candidate_records"] for r in emitted) != len(source)
                or sum(r["candidate_variants"] for r in emitted)
                != sum(int(r["num_candidate_variants"]) for r in source)):
            raise PreviewError(f"Resource aggregate mismatch: {p}")
    if any(r["hit_status"] == "NO_HIT" and any(r[c] != 0 for c in METRIC_COLUMNS) for r in matrix):
        raise PreviewError("NO_HIT must have all counts zero")
    return matrix


def summary(matrix, provenance):
    lines = ["# RESOURCE HIT SUMMARY", "", "## 1. YAML files và version", "",
             "Nguồn: frozen YAML trên nhánh Giang; chỉ đối chiếu candidates.csv, không chạy lại detectors.", "",
             "| YAML file | Version | SHA256 bytes |", "|---|---|---|"]
    lines += [f"| configs/perturbations/{name} | {version} | {digest} |" for name, version, digest in provenance]
    lines += ["", "## 2. HIT / NO_HIT", "",
              "| phenomenon/subtype | total frozen targets | HIT | NO_HIT |", "|---|---:|---:|---:|"]
    for p, st, *_ in RESOURCE_SPECS:
        group = [r for r in matrix if (r["phenomenon"], r["subtype"]) == (p, st)]
        hit = sum(r["hit_status"] == "HIT" for r in group)
        lines.append(f"| {p}{('/' + st) if st else ''} | {len(group)} | {hit} | {len(group)-hit} |")
    lines += ["", "## 3. Targets HIT nhiều nhất và NO_HIT", "",
              "Xếp theo số physical positions giảm dần, tie-break canonical_target; chỉ lấy targets có HIT.", "",
              "| phenomenon/subtype | canonical_target | unique_sources | unique_physical_positions | candidate_records | candidate_variants |",
              "|---|---|---:|---:|---:|---:|"]
    for p, st, *_ in RESOURCE_SPECS:
        group = [r for r in matrix if (r["phenomenon"], r["subtype"]) == (p, st)]
        for r in sorted((r for r in group if r["hit_status"] == "HIT"),
                        key=lambda r: (-r["unique_physical_positions"], r["canonical_target"]))[:3]:
            lines.append(f"| {p}{('/'+st) if st else ''} | {r['canonical_target']} | {r['unique_sources']} | "
                         f"{r['unique_physical_positions']} | {r['candidate_records']} | {r['candidate_variants']} |")
    lines += ["", "Targets NO_HIT (giữ đủ trong matrix với tất cả số đếm bằng 0):", ""]
    for p, st, *_ in RESOURCE_SPECS:
        misses = [r["canonical_target"] for r in matrix if (r["phenomenon"], r["subtype"]) == (p, st)
                  and r["hit_status"] == "NO_HIT"]
        lines.append(f"- {p}{('/'+st) if st else ''}: {', '.join(misses) if misses else 'không có'}.")
    lines += ["", "## 4. Observations về tính tập trung coverage", ""]
    for p, st, *_ in RESOURCE_SPECS:
        group = [r for r in matrix if (r["phenomenon"], r["subtype"]) == (p, st)]
        total = sum(r["unique_physical_positions"] for r in group)
        if total:
            top = sorted(group, key=lambda r: (-r["unique_physical_positions"], r["canonical_target"]))[0]
            lines.append(f"- {p}{('/'+st) if st else ''}: target `{top['canonical_target']}` có nhiều vị trí nhất "
                         f"({top['unique_physical_positions']}/{total}, {100*top['unique_physical_positions']/total:.1f}% "
                         "tổng target-position hits). Mẫu số là tổng hits theo target, không cộng unique sources để suy ra overall sources.")
        else:
            lines.append(f"- {p}{('/'+st) if st else ''}: không có target-position hit.")
    lines += ["- Lookup chỉ NFC/casefold và chuẩn hóa whitespace trong khóa đối chiếu multi-token; không sửa canonical text/offsets.",
              "- Mỗi variant vẫn là candidate; số hit không xác nhận semantic eligibility, label preservation hoặc resource readiness."]
    return "\n".join(lines) + "\n"


def generate_matrix(input_path, config_dir, output_dir):
    rows = read_candidates(input_path)
    verify_pilot_expectations(rows, explode_candidates(rows))
    inventory, provenance = load_resources(config_dir)
    matrix = matrix_from_candidates(rows, inventory)
    protected = [input_path, *[Path(config_dir) / s[2] for s in RESOURCE_SPECS]]
    output = check_output_directory(output_dir, OUTPUT_NAMES, protected)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c3-matrix-", dir=output.parent) as temp:
        stage = Path(temp)
        write_csv(stage / "resource_hit_matrix.csv", matrix, MATRIX_COLUMNS)
        (stage / "RESOURCE_HIT_SUMMARY.md").write_text(summary(matrix, provenance), encoding="utf-8")
        output.mkdir(exist_ok=True)
        for name in OUTPUT_NAMES:
            os.replace(stage / name, output / name)
    return matrix


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--config-dir", type=Path, default=ROOT / "configs/perturbations")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "tmp/c3_review_tooling_v1")
    args = parser.parse_args(argv)
    try:
        matrix = generate_matrix(args.input, args.config_dir, args.output_dir)
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"FAIL CLOSED: {error}", file=sys.stderr)
        return 2
    print(f"PASS: {len(matrix)} frozen targets/spans; "
          f"{sum(r['hit_status'] == 'HIT' for r in matrix)} HIT; "
          f"{sum(r['hit_status'] == 'NO_HIT' for r in matrix)} NO_HIT; aggregates match audit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
