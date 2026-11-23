"""Generic, model-independent C3 Part 1 selection and source balancing.

Input is one human-approved variant per row. No detector or generator runs here.
Offsets are Python string offsets (start inclusive, end exclusive).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Any, Iterable, Mapping

BUILDER_VERSION = "c3-part1-builder-v1"
SELECTION_VERSION = "part1-v1"
SUPPORTED_PHENOMENA = (
    "teencode", "abbreviation", "missing_diacritics", "keyboard_error",
    "elongation", "obfuscation", "spacing_manipulation",
)
REQUIRED = (
    "source_id", "phenomenon", "label", "position_id", "start_char",
    "end_char", "canonical_text", "variant", "generated_variant_sentence",
)
APPROVAL_COLUMNS = ("final_decision", "validation_status", "eligibility_status")
APPROVED = frozenset({"eligible", "approved", "human_validated"})


class BuildValidationError(ValueError):
    """Invalid input/output: stop before emitting benchmark files."""


@dataclass(frozen=True)
class Part1Build:
    variants: list[dict[str, Any]]
    manifest: list[dict[str, Any]]
    metadata: dict[str, Any]


def selection_for(source_id: str, phenomenon: str, position_count: int) -> tuple[str, str, int]:
    """Exact frozen part1-v1 contract, including the full SHA-256 digest."""
    if phenomenon not in SUPPORTED_PHENOMENA or position_count < 1:
        raise BuildValidationError("Invalid phenomenon or empty position set")
    key = f"{source_id}|{phenomenon}|{SELECTION_VERSION}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return key, digest, int(digest, 16) % position_count


def _text(value: Any, column: str, row_number: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BuildValidationError(f"Row {row_number}: {column} must be nonblank text")
    return value


def _offset(value: Any, column: str, row_number: int) -> int:
    if isinstance(value, bool) or not (
        isinstance(value, int) or isinstance(value, str) and re.fullmatch(r"[0-9]+", value)
    ):
        raise BuildValidationError(f"Row {row_number}: {column} must be an integer")
    return int(value)


def _row_key(row: Mapping[str, Any]) -> str:
    return json.dumps(dict(row), ensure_ascii=False, sort_keys=True, allow_nan=False)


def validate_input(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Validate ALL rows, including positions later not selected. Never filter silently."""
    prepared = []
    seen_rows, seen_variants = set(), set()
    group_references, source_references, position_offsets, span_ids = {}, {}, {}, {}
    for number, raw in enumerate(rows, 1):
        row = dict(raw)
        missing = [column for column in REQUIRED if column not in row]
        if missing:
            raise BuildValidationError(f"Row {number}: missing columns {missing}")
        for column in ("source_id", "phenomenon", "position_id"):
            value = _text(row[column], column, number)
            if value != value.strip() or "|" in value:
                raise BuildValidationError(f"Row {number}: malformed identity {column}")
        if row["phenomenon"] not in SUPPORTED_PHENOMENA:
            raise BuildValidationError(f"Row {number}: unsupported phenomenon {row['phenomenon']!r}")
        approvals = [column for column in APPROVAL_COLUMNS if column in row]
        if not approvals or any(row[column] not in APPROVED for column in approvals):
            raise BuildValidationError(f"Row {number}: explicit human approval required")
        if isinstance(row["label"], bool) or str(row["label"]) not in {
            "0", "1", "2", "CLEAN", "OFFENSIVE", "HATE",
        }:
            raise BuildValidationError(f"Row {number}: invalid ViHSD label")
        for column in ("canonical_text", "variant", "generated_variant_sentence"):
            _text(row[column], column, number)
        start = _offset(row["start_char"], "start_char", number)
        end = _offset(row["end_char"], "end_char", number)
        row["start_char"], row["end_char"] = start, end
        canonical = row["canonical_text"]
        if not 0 <= start < end <= len(canonical):
            raise BuildValidationError(f"Row {number}: invalid span bounds")
        if "matched_surface" in row and row["matched_surface"] != canonical[start:end]:
            raise BuildValidationError(f"Row {number}: matched_surface differs from canonical span")
        expected = canonical[:start] + row["variant"] + canonical[end:]
        if expected != row["generated_variant_sentence"] or expected == canonical:
            raise BuildValidationError(f"Row {number}: sentence must change only the declared span")
        group = row["source_id"], row["phenomenon"]
        reference = (canonical, str(row["label"]))
        if group in group_references and group_references[group] != reference:
            raise BuildValidationError(f"Row {number}: inconsistent canonical/label within group")
        group_references[group] = reference
        source = row["source_id"]
        if source in source_references and source_references[source] != reference:
            raise BuildValidationError(
                f"Row {number}: inconsistent canonical_text/label across phenomena for source_id {source!r}"
            )
        source_references[source] = reference
        identity = (*group, row["position_id"])
        span = (*group, start, end)
        if identity in position_offsets and position_offsets[identity] != (start, end):
            raise BuildValidationError(f"Row {number}: position_id has conflicting offsets")
        if span in span_ids and span_ids[span] != row["position_id"]:
            raise BuildValidationError(f"Row {number}: same physical span has conflicting IDs")
        position_offsets[identity], span_ids[span] = (start, end), row["position_id"]
        fingerprint = _row_key(row)
        # Even different occurrence IDs cannot hide repeated identical variant operations.
        variant_key = (*group, start, end, row["position_id"], row.get("subtype", ""), row["variant"])
        if fingerprint in seen_rows or variant_key in seen_variants:
            raise BuildValidationError(f"Row {number}: duplicate variant row/operation")
        seen_rows.add(fingerprint)
        seen_variants.add(variant_key)
        prepared.append(row)
    if not prepared:
        raise BuildValidationError("Input contains no approved variants")
    return prepared


def validate_output(build: Part1Build, input_rows: list[dict[str, Any]]) -> None:
    """Recompute selection and verify completeness, no leakage and source weights."""
    expected_groups = defaultdict(list)
    emitted_groups = defaultdict(list)
    for row in input_rows:
        expected_groups[row["source_id"], row["phenomenon"]].append(row)
    for row in build.variants:
        emitted_groups[row["source_id"], row["phenomenon"]].append(row)
    manifests = {(r["source_id"], r["phenomenon"]): r for r in build.manifest}
    if (set(expected_groups) != set(emitted_groups) or set(manifests) != set(expected_groups)
            or len(manifests) != len(build.manifest)):
        raise BuildValidationError("Output/manifest group coverage mismatch")
    for group, rows in expected_groups.items():
        positions = sorted({(r["start_char"], r["end_char"], r["position_id"]) for r in rows})
        key, digest, index = selection_for(*group, len(positions))
        start, end, pid = positions[index]
        expected = [r for r in rows if (r["start_char"], r["end_char"], r["position_id"]) == positions[index]]
        actual = emitted_groups[group]
        stripped = [{k: v for k, v in r.items() if k != "variant_weight"} for r in actual]
        if sorted(map(_row_key, expected)) != sorted(map(_row_key, stripped)):
            raise BuildValidationError("Output omitted or leaked variants")
        n = len(expected)
        if any(not math.isclose(r["variant_weight"], 1 / n, rel_tol=0, abs_tol=1e-12) for r in actual):
            raise BuildValidationError("Incorrect variant weights")
        if not math.isclose(math.fsum(r["variant_weight"] for r in actual), 1, abs_tol=1e-12):
            raise BuildValidationError("Source weights do not sum to one")
        wanted = dict(source_id=group[0], phenomenon=group[1],
                      eligible_physical_position_count=len(positions), selection_version=SELECTION_VERSION,
                      selection_key=key, selection_hash_sha256=digest, selected_index=index,
                      selected_position_id=pid, selected_start_char=start, selected_end_char=end,
                      selected_variant_count=n)
        if manifests[group] != wanted:
            raise BuildValidationError("Manifest does not match frozen selection")


def build_part1(rows: Iterable[Mapping[str, Any]], *, input_sha256: str | None = None) -> Part1Build:
    """Return a fully validated build without writing or mutating input data."""
    prepared = validate_input(rows)
    if any("variant_weight" in row for row in prepared):
        raise BuildValidationError("Input already contains variant_weight; use approved pre-build rows")
    groups = defaultdict(list)
    for row in prepared:
        groups[row["source_id"], row["phenomenon"]].append(row)
    variants, manifest = [], []
    for (source, phenomenon), group_rows in sorted(groups.items()):
        positions = sorted({(r["start_char"], r["end_char"], r["position_id"]) for r in group_rows})
        key, digest, index = selection_for(source, phenomenon, len(positions))
        start, end, pid = positions[index]
        selected = sorted((r for r in group_rows if
                           (r["start_char"], r["end_char"], r["position_id"]) == positions[index]), key=_row_key)
        n = len(selected)
        variants.extend({**row, "variant_weight": 1 / n} for row in selected)
        manifest.append(dict(source_id=source, phenomenon=phenomenon,
                             eligible_physical_position_count=len(positions), selection_version=SELECTION_VERSION,
                             selection_key=key, selection_hash_sha256=digest, selected_index=index,
                             selected_position_id=pid, selected_start_char=start, selected_end_char=end,
                             selected_variant_count=n))
    metadata = dict(builder_version=BUILDER_VERSION, selection_version=SELECTION_VERSION,
                    supported_phenomena=list(SUPPORTED_PHENOMENA), input_row_count=len(prepared),
                    output_row_count=len(variants), group_count=len(groups), validation_status="PASS")
    if input_sha256 is not None:
        metadata["input_sha256"] = input_sha256
    build = Part1Build(variants, manifest, metadata)
    validate_output(build, prepared)
    return build
