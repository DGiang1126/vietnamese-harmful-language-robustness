"""Read the pinned C3 Part2 release and validate matched K123 quartets.

``load_official(root, evidence_root=None)`` accepts an OUTPUT directory containing
the eight official package folders. Upstream MAIN/binding evidence is resolved
relative to evidence_root (default root). Relocation preserves file bytes and
the relative paths below OUTPUT. No detector, generator or model is imported.
``reverify_inputs(benchmark)`` rehashes every input used by the reader.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import re
from types import MappingProxyType
from typing import Mapping
import unicodedata

from src.models.c3_frozen_inference import sha256_file


LABELS = MappingProxyType({"CLEAN": 0, "OFFENSIVE": 1, "HATE": 2})
LEVELS = ("CLEAN", "LOW", "MEDIUM", "HIGH")
PACKAGE_PATTERN = "PART2_*OFFICIAL_TECHNICAL_DATASET_FREEZE*"


class BenchmarkError(ValueError):
    """Frozen bytes, identities or matched cohorts could not be verified."""


def _require(ok, message):
    if not ok:
        raise BenchmarkError(message)


def _digest(value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _json(value):
    try:
        return json.loads(value)
    except (ValueError, TypeError) as error:
        raise BenchmarkError("Invalid frozen JSON field") from error


def _at(value, keys):
    for key in keys:
        value = value[key]
    return value


@dataclass(frozen=True)
class PackageSpec:
    package_id: str
    kind: str
    csv_name: str
    manifest_name: str
    csv_sha256: str
    manifest_sha256: str
    columns: tuple[str, ...]
    conditions: tuple[str, ...]
    header_path: tuple[str, ...]
    main_path: tuple[str, ...]
    source_manifest_path: tuple[str, ...]
    publication_path: tuple[str, ...]
    publication_version: str
    status: str
    generation_version: str
    row_version: str | None
    label_basis: str
    source_prefix: str = ""
    record_prefix: str = ""
    sources_per_label: int = 150

    @property
    def expected_rows(self):
        return len(self.conditions) * len(LABELS) * self.sources_per_label * 4

    @property
    def profile_column(self):
        return "profile_id" if self.kind == "ABB" else "profile"

    @property
    def k_column(self):
        return "k_ime" if self.kind == "KEY" else "k"

    @property
    def E_column(self):
        return "E_ime" if self.kind == "KEY" else "E"

    @property
    def exact_column(self):
        return "k_over_E_ime_exact" if self.kind == "KEY" else "k_over_E_exact"

    @property
    def decimal_column(self):
        return "k_over_E_ime" if self.kind == "KEY" else "k_over_E"


# The fixed registry below is transcribed from the independent freeze audit and
# actual official CSV headers. No filesystem discovery supplies trusted pins.
_RELEASE_SPECS = (
    PackageSpec(
        package_id='PART2_ABB_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1',
        kind='ABB',
        csv_name='PART2_ABB_K123_SEVERITY_DATASET.csv',
        manifest_name='PART2_ABB_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='b711fabfe39953263a351d6d8d0e6f460873bac0c541b94f3cee2daa2f1aaca6',
        manifest_sha256='4ff11be41c7bd684e1e7a60a8a9536d8742fb19f366bb4bca36e2d7f97c53b89',
        columns=tuple((
            'record_id source_profile_id source_id profile_id track_id original_gold_label source_role source_rank '
            'source_rank_sha256 severity k E k_over_E_exact clean_text perturbed_text canonical_sha256_utf8 '
            'output_sha256_utf8 raw_text_sha256_utf8 source_freeze_manifest_sha256 source_cohort_sha256 '
            'position_bindings_sha256 alternative_bindings_sha256 stage_i_manifest_sha256 frozen_profile_sha256 '
            'admission_policy generation_policy_version dataset_version gold_label_basis selected_position_ids_json '
            'applied_position_ids_json applied_original_spans_json applied_protected_footprints_json '
            'selected_frozen_bindings_json applied_literal_sha256_utf8_json applied_emitting_mapping_ids_json '
            'clean_is_nfc output_is_nfc original_code_points output_code_points original_graphemes output_graphemes '
            'original_utf8_bytes output_utf8_bytes grapheme_original_units_replaced '
            'grapheme_replacement_units_inserted_by_splice grapheme_original_units_deleted_by_splice '
            'grapheme_substitutions grapheme_insertions grapheme_deletions grapheme_net_length_delta '
            'utf8_byte_original_units_replaced utf8_byte_replacement_units_inserted_by_splice '
            'utf8_byte_original_units_deleted_by_splice utf8_byte_substitutions utf8_byte_insertions '
            'utf8_byte_deletions utf8_byte_net_length_delta '
        ).split()),
        conditions=('ABBREVIATION_K123_v1',),
        header_path=('dataset_schema', 'columns'),
        main_path=('source_cohort', 'source_cohort_receipt'),
        source_manifest_path=('inputs', 'source_freeze'),
        publication_path=('freeze_version',),
        publication_version='PART2_ABB_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1',
        status='ABB_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='abb-part2-k123-severity-generation-v1',
        row_version='20261115_V1',
        label_basis='INHERITED_ORIGINAL_VIHSD_GOLD_UNDER_LABEL_PRESERVATION_ASSUMPTION',
        source_prefix='',
        record_prefix='',
    ),
    PackageSpec(
        package_id='PART2_EL_PLUS3_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1',
        kind='EL',
        csv_name='PART2_EL_PLUS3_SEVERITY_DATASET.csv',
        manifest_name='PART2_EL_PLUS3_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='273591737189f36825965a9261979132b90436261131ea958a0b37aa8b4e76d0',
        manifest_sha256='891da2006418c25b2eaca40c67d7da482cd6ab435cb1f68ab77660a57312cf65',
        columns=tuple((
            'record_id source_profile_id source_id profile original_gold_label severity k clean_text perturbed_text '
            'canonical_sha256_utf8 output_sha256_utf8 source_rank source_role source_rank_sha256 '
            'official_source_freeze_manifest_sha256 official_main_csv_sha256 stage_i_freeze_manifest_sha256 '
            'selector_version selector_evidence_file selector_evidence_sha256 el51_frozen_profile_sha256 '
            'selected_position_ids applied_position_ids selected_parent_ids applied_parent_ids '
            'original_position_intervals applied_original_position_intervals selected_replacement_sha256_utf8_json '
            'applied_replacement_sha256_utf8_json selected_positions_json operator_or_route_provenance '
            'frozen_generalized_composition applied_frozen_count applied_generalized_count E k_over_E k_over_E_exact '
            'net_grapheme_delta copied_codepoints_before_nfc codepoints_removed_by_parent_nfc net_codepoint_delta '
            'canonical_is_nfc output_is_nfc unicode_drift_flag unicode_witness_evidence_json dataset_version '
            'generation_policy_version qa_status gold_label_basis '
        ).split()),
        conditions=('EL_GENERAL_PLUS3_v1',),
        header_path=('dataset_schema', 'ordered_csv_columns'),
        main_path=('verified_input_references', 'official_main'),
        source_manifest_path=('verified_input_references', 'source_freeze_manifest'),
        publication_path=('dataset_version',),
        publication_version='part2-el-plus3-official-technical-dataset-freeze-20261114-v1',
        status='PART2_EL_PLUS3_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='part2-el-plus3-severity-generation-20261114-v1',
        row_version='part2-el-plus3-severity-generation-20261114-v1',
        label_basis='VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED',
        source_prefix='p2elsrc_',
        record_prefix='p2elsev_',
    ),
    PackageSpec(
        package_id='PART2_KEYBOARD_IME_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1',
        kind='KEY',
        csv_name='PART2_KEY_IME_K123_SEVERITY_DATASET.csv',
        manifest_name='PART2_KEY_IME_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='6fb28c3d0cdf26540578a243a418fad043d903b17eecd4f9a88292d2c7056de9',
        manifest_sha256='9eff853a69ca00370b937ae956272afe8b939331a20bf6fd886c8833b6ef7d73',
        columns=tuple((
            'record_id source_profile_id source_id profile original_gold_label severity k_ime E_ime k_over_E_ime '
            'k_over_E_ime_exact clean_text perturbed_text canonical_sha256_utf8 output_sha256_utf8 subtype operator '
            'operator_version source_role source_rank source_rank_sha256 official_source_freeze_manifest_sha256 '
            'official_main_csv_sha256 stage_i_freeze_manifest_sha256 preflight_manifest_sha256 position_selector '
            'position_ranking_authority_sha256 encoder_sha256 detector_sha256 guard_sha256 offset_projector_sha256 '
            'selected_position_ids applied_position_ids original_position_intervals '
            'applied_original_position_intervals selected_positions_json operator_or_route_provenance '
            'applied_replacement_sha256_utf8_json semantic_risk_json uppercase_and_mixed_case_diagnostics_json '
            'canonical_is_nfc dataset_version generation_policy_version gold_label_basis qa_status output_is_nfc '
            'grapheme_edit_distance modified_original_graphemes codepoint_edit_distance utf8_byte_edit_distance '
            'original_code_points output_code_points original_utf8_bytes output_utf8_bytes original_graphemes '
            'output_graphemes net_utf8_byte_delta net_codepoint_delta net_grapheme_delta '
        ).split()),
        conditions=('KEYBOARD_IME_K123_v1',),
        header_path=('schema', 'ordered_columns'),
        main_path=('official_main',),
        source_manifest_path=('official_source_freeze',),
        publication_path=('publication_version',),
        publication_version='part2-keyboard-ime-k123-official-technical-dataset-freeze-20261114-v1',
        status='PART2_KEY_IME_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='part2-keyboard-ime-k123-severity-policy-v1',
        row_version='part2-keyboard-ime-k123-severity-generation-20261114-v1',
        label_basis='VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED',
        source_prefix='p2keyimesrc_',
        record_prefix='p2keyimesev_',
    ),
    PackageSpec(
        package_id='PART2_MERGE_ANY_SPACE_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1',
        kind='MERGE',
        csv_name='PART2_MERGE_ANY_SPACE_SEVERITY_DATASET.csv',
        manifest_name='PART2_MERGE_ANY_SPACE_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='8309a1f0964dfa3e4495e50a870eb12146aa3a3501f2c231eac222c554ece21d',
        manifest_sha256='f2f7ef8a523742e29be4df8112a4e2501d303a518c32264d5d90bcff75474a09',
        columns=tuple((
            'record_id source_profile_id source_id profile scenario_id guard_version original_gold_label severity k '
            'clean_text perturbed_text canonical_sha256_utf8 output_sha256_utf8 source_rank source_role '
            'source_rank_sha256 official_source_freeze_manifest_sha256 official_main_csv_sha256 '
            'stage_i_freeze_manifest_sha256 preflight_manifest_sha256 acceptance_manifest_sha256 '
            'selector_evidence_sha256 selector_version selected_position_ids applied_position_ids '
            'original_position_intervals applied_original_position_intervals selected_positions_json '
            'operator_or_route_provenance deleted_original_codepoints_json applied_replacement_sha256_utf8_json '
            'position_authority operator applied_generalized_count historical_frozen_status '
            'selected_frozen_geometric_overlap applied_frozen_geometric_overlap E k_over_E k_over_E_exact '
            'deleted_utf8_bytes deleted_code_points net_removed_graphemes canonical_is_nfc output_is_nfc '
            'reconstruction_method dataset_version generation_policy_version gold_label_basis '
        ).split()),
        conditions=('MERGE_ANY_SPACE_v1',),
        header_path=('schema', 'ordered_actual_columns'),
        main_path=('input_pins', 'official_main'),
        source_manifest_path=('input_pins', 'source_freeze_manifest'),
        publication_path=('dataset_version',),
        publication_version='part2-merge-any-space-official-technical-dataset-freeze-20261114-v1',
        status='PART2_MERGE_ANY_SPACE_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='part2-merge-any-space-severity-generation-20261114-v1',
        row_version='part2-merge-any-space-severity-generation-20261114-v1',
        label_basis='VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED',
        source_prefix='p2mergesrc_',
        record_prefix='p2mergesev_',
    ),
    PackageSpec(
        package_id='PART2_MISSING_DIACRITICS_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1',
        kind='MD',
        csv_name='PART2_MD_K123_SEVERITY_DATASET.csv',
        manifest_name='PART2_MD_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='5bb718cd948511b22f22f0d18a522ac52be6b588e7945c009522c423e7417d51',
        manifest_sha256='b0f30ba2d39533278d75462fc8cbf81f20f4f770a02b2c08773d881b38a234f3',
        columns=tuple((
            'record_id source_profile_id source_id profile operator operator_version original_gold_label severity k '
            'clean_text perturbed_text canonical_sha256_utf8 output_sha256_utf8 source_rank source_role '
            'source_rank_sha256 official_source_freeze_manifest_sha256 official_main_csv_sha256 '
            'stage_i_freeze_manifest_sha256 preflight_manifest_sha256 position_selector '
            'position_ranking_authority_sha256 selected_position_ids applied_position_ids original_position_intervals '
            'applied_original_position_intervals selected_positions_json operator_or_route_provenance '
            'applied_replacement_sha256_utf8_json semantic_risk_flags_json E k_over_E k_over_E_exact '
            'original_code_points output_code_points original_utf8_bytes output_utf8_bytes original_graphemes '
            'output_graphemes modified_accented_graphemes modified_codepoint_edit_distance '
            'modified_utf8_byte_edit_distance net_codepoint_delta net_utf8_byte_delta net_grapheme_delta '
            'canonical_is_nfc output_is_nfc dataset_version generation_policy_version gold_label_basis qa_status '
        ).split()),
        conditions=('MISSING_DIACRITICS_K123_v1',),
        header_path=('schema', 'ordered_columns'),
        main_path=('official_main',),
        source_manifest_path=('official_source_freeze',),
        publication_path=('publication_version',),
        publication_version='part2-missing-diacritics-k123-official-technical-dataset-freeze-20261114-v1',
        status='PART2_MD_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='part2-missing-diacritics-k123-severity-policy-v1',
        row_version='part2-missing-diacritics-k123-severity-generation-20261114-v1',
        label_basis='VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED',
        source_prefix='p2mdsrc_',
        record_prefix='p2mdsev_',
    ),
    PackageSpec(
        package_id='PART2_OBF_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1',
        kind='OBF',
        csv_name='PART2_OBF_SEVERITY_DATASET.csv',
        manifest_name='PART2_OBF_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='6258f01079476df4e32ff85f5185aa2a5bfc3796286d98126d0d396347259004',
        manifest_sha256='2b79459372c07228f4567c9be8edab12032cf7bcddc10079ee97b3639074a1a2',
        columns=tuple((
            'record_id source_profile_id source_id profile subtype original_gold_label severity k clean_text '
            'perturbed_text canonical_sha256_utf8 output_sha256_utf8 source_rank source_role source_rank_sha256 '
            'official_source_freeze_manifest_sha256 stage_i_freeze_manifest_sha256 selector_version '
            'selected_position_ids applied_position_ids selected_alternative_ids applied_alternative_ids '
            'original_position_intervals applied_original_position_intervals frozen_generalized_composition '
            'applied_frozen_count applied_generalized_count E k_over_E operator_or_route_provenance '
            'grapheme_change_count codepoint_change_count unicode_drift_flag unicode_witness_evidence_json '
            'generation_policy_version qa_status gold_label_basis '
        ).split()),
        conditions=('OBF_FF_GF_LEET', 'OBF_FF_GF_MASK', 'OBF_FF_GF_SEP'),
        header_path=('ordered_csv_schema',),
        main_path=('artifacts', 'PART2_OBF_OFFICIAL_MAIN_SOURCES.csv'),
        source_manifest_path=('input_refs', 'source_freeze_manifest'),
        publication_path=('dataset_version',),
        publication_version='part2-obf-official-technical-dataset-freeze-20261114-v1',
        status='PART2_OBF_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='part2-obf-severity-generation-20261114-v1',
        row_version=None,
        label_basis='VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED',
        source_prefix='p2obfsrc_',
        record_prefix='p2obfsev_',
    ),
    PackageSpec(
        package_id='PART2_SPACING_SPLIT_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261114_V1',
        kind='SPLIT',
        csv_name='PART2_SPLIT_K123_SEVERITY_DATASET.csv',
        manifest_name='PART2_SPLIT_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='20bcd0dd962c54f2f45f9edf1cc9803259f6f41b33699234126a0c667dc714ff',
        manifest_sha256='91709cee0647199e01e690055aa66bbd0417b73bb09d5e67676c886a77c09484',
        columns=tuple((
            'record_id source_profile_id source_id profile operator_version original_gold_label severity k clean_text '
            'perturbed_text canonical_sha256_utf8 output_sha256_utf8 source_rank source_role source_rank_sha256 '
            'official_source_freeze_manifest_sha256 official_main_csv_sha256 stage_i_freeze_manifest_sha256 '
            'selector_evidence_sha256 selector_version selector_adapter_version selected_position_ids '
            'applied_position_ids original_position_intervals applied_original_position_intervals '
            'selected_positions_json operator_or_route_provenance applied_variant_ids_json '
            'applied_insertion_offsets_json applied_replacement_sha256_utf8_json E k_over_E k_over_E_exact '
            'inserted_utf8_bytes inserted_code_points net_grapheme_delta canonical_is_nfc output_is_nfc '
            'dataset_version generation_policy_version qa_status gold_label_basis '
        ).split()),
        conditions=('SPACING_SPLIT_K123_v1',),
        header_path=('schema', 'ordered_columns'),
        main_path=('official_main',),
        source_manifest_path=('source_freeze_manifest',),
        publication_path=('publication_version',),
        publication_version='part2-spacing-split-k123-official-technical-dataset-freeze-20261114-v1',
        status='PART2_SPLIT_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='part2-spacing-split-k123-severity-policy-v1',
        row_version='part2-spacing-split-k123-severity-generation-20261114-v1',
        label_basis='VIHSD_INHERITED_LABEL_PRESERVATION_ASSUMED',
        source_prefix='p2splitsrc_',
        record_prefix='p2splitsev_',
    ),
    PackageSpec(
        package_id='PART2_TC_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_20261115_V1',
        kind='TC',
        csv_name='PART2_TC_K123_SEVERITY_DATASET.csv',
        manifest_name='PART2_TC_K123_OFFICIAL_DATASET_FREEZE_MANIFEST.json',
        csv_sha256='ce9512357980c81ae6e46186ad6da689e38058cca2ad620f1c6c5155b35d592c',
        manifest_sha256='d4c30f2d1356d13efeca867b700b719e36c675386a4483d94e8804d1090ae8ca',
        columns=tuple((
            'record_id source_profile_id source_id profile track_id original_gold_label severity k E k_over_E '
            'k_over_E_exact clean_text perturbed_text canonical_sha256_utf8 output_sha256_utf8 raw_text_sha256_utf8 '
            'source_role source_rank source_rank_sha256 official_source_freeze_manifest_sha256 '
            'official_main_csv_sha256 frozen_position_bindings_csv_sha256 stage_i_freeze_manifest_sha256 '
            'stage_h_profile_sha256 preflight_manifest_sha256 mapping_authority_sha256 operator operator_version '
            'position_selector position_ranking_authority_sha256 selected_position_ids applied_position_ids '
            'original_position_intervals applied_original_position_intervals applied_protected_footprints_json '
            'selected_positions_json applied_replacement_sha256_utf8_json applied_emitting_mapping_ids_json '
            'semantic_risk_flags_json canonical_is_nfc output_is_nfc original_code_points output_code_points '
            'original_utf8_bytes output_utf8_bytes dataset_version generation_policy_version gold_label_basis '
            'qa_status '
        ).split()),
        conditions=('TEENCODE_K123_v1',),
        header_path=('csv', 'field_names'),
        main_path=('frozen_main',),
        source_manifest_path=('source_freeze_manifest',),
        publication_path=('publication_version',),
        publication_version='20261115_V1',
        status='PART2_TC_K123_OFFICIAL_TECHNICAL_DATASET_FREEZE_READY',
        generation_version='part2-teencode-k123-generation-v1',
        row_version='20261115_V1',
        label_basis='ORIGINAL_VIHSD_GOLD_UNDER_LABEL_PRESERVATION_ASSUMPTION',
        source_prefix='',
        record_prefix='',
    ),
)
RELEASES = MappingProxyType({spec.package_id: spec for spec in _RELEASE_SPECS})


@dataclass(frozen=True)
class VerifiedFile:
    path: Path
    sha256: str
    size: int


@dataclass(frozen=True)
class Sample:
    package_id: str
    condition_id: str
    source_profile_id: str
    source_id: str
    record_id: str
    severity_raw: str
    severity_index: int
    k: int
    E: int
    severity_fraction: Fraction
    original_gold_label: str
    gold_label_id: int
    input_column: str
    input_text: str
    input_sha256: str
    clean_text: str
    canonical_sha256_utf8: str
    output_sha256_utf8: str
    source_evidence_sha256: str
    source_evidence_record: int
    selected_position_ids: tuple[str, ...]
    applied_position_ids: tuple[str, ...]
    raw_row: Mapping[str, str]

    def __post_init__(self):
        object.__setattr__(self, "raw_row", MappingProxyType(dict(self.raw_row)))

    @property
    def quartet_key(self):
        return self.package_id, self.source_profile_id

    @property
    def record_key(self):
        return self.package_id, self.record_id


@dataclass(frozen=True)
class Package:
    package_id: str
    dataset_path: Path
    manifest_path: Path
    publication_version: str
    csv_sha256: str
    manifest_sha256: str
    record_count: int


@dataclass(frozen=True)
class Benchmark:
    root: Path
    packages: tuple[Package, ...]
    samples: tuple[Sample, ...]
    by_condition: Mapping[str, tuple[Sample, ...]]
    verified_files: tuple[VerifiedFile, ...]

    @property
    def quartet_count(self):
        return len(self.samples) // 4


class _Files:
    def __init__(self, root):
        self.root = root
        self.verified = {}

    def read(self, path, expected, size=None):
        path = Path(path).resolve()
        _require(re.fullmatch(r"[0-9a-f]{64}", expected or ""), f"Invalid SHA-256 pin for {path}")
        _require(path.is_file(), f"Missing frozen input {path}")
        payload = path.read_bytes()
        actual = _digest(payload)
        _require(actual == expected, f"SHA-256 mismatch for {path}: expected {expected}, got {actual}")
        _require(size is None or len(payload) == size, f"Byte size mismatch for {path}")
        previous = self.verified.get(path)
        current = VerifiedFile(path, actual, len(payload))
        _require(previous is None or previous == current, f"Conflicting or changed frozen input {path}")
        self.verified[path] = current
        return payload

    def reference(self, ref):
        # All upstream files consumed here have a pinned path beneath OUTPUT.
        # Do not silently fall back to a historical absolute location.
        parts = PureWindowsPath(ref["path"]).parts
        _require("OUTPUT" in parts, f"Evidence is outside the OUTPUT tree: {ref['path']}")
        relative = parts[parts.index("OUTPUT") + 1:]
        _require(relative and not any(p in (".", "..") for p in relative), "Invalid evidence path")
        path = (self.root.joinpath(*relative)).resolve()
        _require(path.is_relative_to(self.root), "Evidence path escapes the evidence root")
        return self.read(path, ref["sha256"], ref.get("bytes"))


def _references(value):
    if isinstance(value, dict):
        if "path" in value and "sha256" in value:
            yield value
        for child in value.values():
            yield from _references(child)
    elif isinstance(value, list):
        for child in value:
            yield from _references(child)


def _read_csv(payload, name, columns=None):
    _require(not payload.startswith(b"\xef\xbb\xbf") and payload.endswith(b"\r\n"),
             f"{name}: expected UTF-8 without BOM and CRLF record terminator")
    try:
        stream = io.StringIO(payload.decode("utf-8", errors="strict"), newline="")
        reader = csv.reader(stream, strict=True)
        fields = next(reader, None)
        _require(fields and all(fields) and len(fields) == len(set(fields)), f"{name}: missing or duplicate CSV headers")
        _require(columns is None or tuple(fields) == tuple(columns), f"{name}: exact ordered CSV header mismatch")
        rows = []
        for values in reader:
            _require(len(values) == len(fields), f"{name}: malformed CSV row width")
            rows.append(dict(zip(fields, values)))
    except (UnicodeError, csv.Error) as error:
        raise BenchmarkError(f"{name}: invalid UTF-8 or malformed CSV") from error
    return rows


def _integer(value, where, minimum=0):
    _require(isinstance(value, str) and re.fullmatch(r"0|[1-9][0-9]*", value), f"{where}: invalid integer {value!r}")
    number = int(value)
    _require(number >= minimum, f"{where}: integer below {minimum}")
    return number


def _array(row, column):
    value = _json(row[column])
    _require(isinstance(value, list), f"{column}: expected JSON array")
    return value


@dataclass(frozen=True)
class _Source:
    row: Mapping[str, str]
    record_number: int
    evidence_sha256: str
    label: str
    canonical_hash: str
    rank: str
    rank_hash: str
    E: str
    selected: tuple[str, ...]
    bindings: tuple[dict, ...]


def _source_rows(spec, manifest, source_manifest, files):
    owner = source_manifest if spec.kind == "OBF" else manifest
    ref = _at(owner, spec.main_path)
    rows = _read_csv(files.reference(ref), ref["path"])
    if "rows" in ref:
        _require(len(rows) == ref["rows"], "Frozen MAIN evidence row count mismatch")
    result = {}
    for number, row in enumerate(rows, 2):
        role_column = {"KEY": "source_role", "MD": "source_role", "OBF": "official_assignment"}.get(spec.kind, "role")
        if row[role_column] != "MAIN":
            _require(spec.kind == "ABB", "Unexpected non-MAIN evidence row")
            continue
        condition = row["profile"] if spec.kind == "OBF" else row["profile_id"]
        key = condition, row["source_id"]
        _require(condition in spec.conditions and key not in result, f"Duplicate or unknown MAIN source {key}")
        rank_col = {"EL": "stratum_rank", "MERGE": "stratum_rank", "SPLIT": "rank_within_label", "OBF": "official_source_rank"}.get(spec.kind, "source_rank")
        rank_hash_col = {"EL": "rank_digest", "MERGE": "rank_digest", "MD": "rank_sha256", "KEY": "rank_sha256"}.get(spec.kind, "source_rank_sha256")
        E_col = {"TC": "compatible_E", "ABB": "technical_compatible_E", "EL": "eligible_physical_positions_E", "MERGE": "eligible_boundary_count_E", "KEY": "E_ime", "OBF": "compatible_union_e"}.get(spec.kind, "E")
        canonical_col = "final_canonical_sha256_utf8" if spec.kind == "OBF" else "canonical_sha256_utf8"
        bindings = ()
        if spec.kind == "TC":
            selected = _array(row, "option_a_selected_native_ids_json")
        elif spec.kind == "ABB":
            selected = _array(row, "option_A_native_ids_json")
        else:
            column = "ordered_literal_alternatives_json" if spec.kind == "OBF" else "ordered_selected_positions_json"
            bindings = tuple(_array(row, column))
            selected = [p["position_id"] for p in bindings]
        result[key] = _Source(MappingProxyType(dict(row)), number, ref["sha256"], row["original_gold_label"],
                              row[canonical_col], row[rank_col], row[rank_hash_col], row[E_col], tuple(selected), bindings)
    _require(len(result) == len(spec.conditions) * len(LABELS) * spec.sources_per_label, "Frozen MAIN cohort size mismatch")
    return result


def _lexical_bindings(spec, manifest, files):
    if spec.kind == "TC":
        references = (manifest["frozen_bindings"],)
    elif spec.kind == "ABB":
        cohort = manifest["source_cohort"]
        references = (cohort["frozen_position_receipt"], cohort["frozen_literal_receipt"])
    else:
        return {}
    tables = []
    for ref in references:
        rows = _read_csv(files.reference(ref), ref["path"])
        _require(len(rows) == ref["rows"], "Frozen position/literal evidence count mismatch")
        table = {}
        for row in rows:
            key = row["profile_id"], row["source_id"], row["position_id"]
            _require(key not in table, f"Duplicate frozen binding {key}")
            table[key] = row
        tables.append(table)
    if spec.kind == "TC":
        return tables[0]
    _require(tables[0].keys() == tables[1].keys(), "ABB position/literal evidence populations differ")
    for key in tables[0]:
        shared = tables[0][key].keys() & tables[1][key].keys()
        _require(all(tables[0][key][name] == tables[1][key][name] for name in shared), "Conflicting ABB position/literal metadata")
    return {key: {**tables[0][key], **tables[1][key]} for key in tables[0]}


def _position(spec, binding):
    """Interpret exact frozen literals without invoking transformation logic."""
    if spec.kind in ("TC", "ABB"):
        span = [int(binding["original_start_char"]), int(binding["original_end_char"])]
        if spec.kind == "TC":
            return span, binding["selected_exact_literal"], binding["selected_literal_sha256_utf8"]
        return span, binding["literal"], binding["literal_sha256_utf8"]
    if spec.kind == "OBF":
        return [binding["start_char"], binding["end_char"]], binding["exact_replacement"], binding["exact_replacement_sha256_utf8"]
    if spec.kind == "SPLIT":
        alternative = binding["chosen_native_alternative"]
        return binding["original_parent_interval"], alternative["literal_parent_replacement"], alternative["literal_sha256_utf8"]
    if spec.kind == "EL":
        return [binding["start"], binding["end"]], binding["selected_replacement"], binding["replacement_sha256_utf8"]
    return [binding["start"], binding["end"]], binding["replacement"], binding["replacement_sha256_utf8"]


def _identity(spec, row, condition, k):
    source = row["source_id"]
    _require(re.fullmatch(r"test_[0-9]{6}", source), f"Invalid source identity {source!r}")
    if spec.kind in ("TC", "ABB"):
        pair = condition + "|" + source
        record = pair + "|k" + str(k)
    else:
        def hashed(prefix, values):
            return prefix + _digest(json.dumps(values, ensure_ascii=False, separators=(",", ":")))
        pair = hashed(spec.source_prefix, [spec.generation_version, condition, source])
        record = hashed(spec.record_prefix, [spec.generation_version, pair, k])
    _require(row["source_profile_id"] == pair and row["record_id"] == record, "Invalid source-profile or record ID")


def _ratios(spec, row, k, E):
    # Binary floats reproduce frozen decimal spelling only. Scientific severity
    # is always the exact Fraction derived from the integer columns.
    exact = Fraction(k, E)
    if spec.kind != "OBF":
        expected = str(exact) if spec.kind in ("TC", "ABB") else f"{k}/{E}"
        _require(row[spec.exact_column] == expected, f"{row['record_id']}: exact k/E serialization mismatch")
    if spec.kind != "ABB":
        value = row[spec.decimal_column]
        if spec.kind == "TC":
            expected = format(k / E, ".17g")
            _require(value == expected, "TC numeric k/E serialization mismatch")
        elif spec.kind == "OBF":
            _require(value == str(round(k / E, 8)), "OBF rounded k/E serialization mismatch")
        else:
            _require(value == f"{k / E:.8f}", "Eight-place k/E serialization mismatch")
        _require(abs(Decimal(value) - Decimal(k) / Decimal(E)) <= Decimal("0.0000000051"), "Rounded k/E differs from exact severity")
    return exact


def _lexical_views(spec, row, bindings, positions, k):
    column = "selected_frozen_bindings_json" if spec.kind == "ABB" else "selected_positions_json"
    views = _array(row, column)
    _require(len(views) == 3, "Incomplete selected lexical binding views")
    footprints, mapping_ids = [], []
    for index, (view, binding, (span, literal, checksum)) in enumerate(zip(views, bindings, positions), 1):
        E_column = "compatible_E" if spec.kind == "TC" else "technical_compatible_E"
        _require(binding["original_gold_label"] == row["original_gold_label"] and binding["role"] == "MAIN"
                 and binding["source_rank"] == row["source_rank"]
                 and binding["canonical_sha256_utf8"] == row["canonical_sha256_utf8"]
                 and binding[E_column] == row["E"] and binding["prefix_order"] == str(index)
                 and binding["position_slot"] == f"P{index}", "Lexical binding source/slot metadata mismatch")
        if spec.kind == "TC":
            footprint = [int(binding["protected_footprint_start_char"]), int(binding["protected_footprint_end_char"])]
            mapping_ids.append(_json(binding["selected_emitting_mapping_ids_json"]))
            literal_column = "exact_literal"
        else:
            footprint = _array(binding, "protected_footprint_json")
            mapping_ids.append(_json(binding["emitting_mapping_ids_json"]))
            literal_column = "literal"
        footprints.append(footprint)
        _require(view["position_id"] == binding["position_id"] and view["original_span"] == span
                 and view["original_surface"] == binding["exact_original_surface"]
                 and view[literal_column] == literal and view["literal_sha256_utf8"] == checksum
                 and view["protected_footprint"] == footprint, "Selected lexical binding differs from frozen evidence")
        _require(row["clean_text"][span[0]:span[1]] == binding["exact_original_surface"], "Original lexical surface mismatch")
    _require(_array(row, "applied_protected_footprints_json") == footprints[:k], "Applied protected footprints mismatch")
    _require(_array(row, "applied_emitting_mapping_ids_json") == mapping_ids[:k], "Applied mapping identities mismatch")
    ordered = sorted(footprints)
    _require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])), "Overlapping protected footprints")


def _validate_rows(spec, rows, sources, lexical, source_manifest_hash):
    _require(len(rows) == spec.expected_rows, f"{spec.package_id}: official CSV row count mismatch")
    samples, records = [], set()
    subtypes = {"OBF_FF_GF_SEP": "OBF_SEP", "OBF_FF_GF_LEET": "OBF_SUB_LEET", "OBF_FF_GF_MASK": "OBF_MASK"}
    for row in rows:
        _require(all(isinstance(value, str) and value != "" for value in row.values()), "Empty or non-string official CSV field")
        for name, value in row.items():
            if name.endswith("_json"):
                _json(value)
        condition = row[spec.profile_column]
        _require(condition in spec.conditions, f"Unknown condition/profile {condition!r}")
        if spec.kind == "OBF":
            _require(row["subtype"] == subtypes[condition], "Wrong OBF profile/subtype pairing")
        if spec.kind == "KEY":
            _require(row["subtype"] == "KEY_IME" and row["operator"] == "KEY_IME_TELEX_CANONICAL_RAW", "KEY_IME/KEY_DUP or operator mixing")
        k = _integer(row[spec.k_column], "k")
        E = _integer(row[spec.E_column], "E", 3)
        _require(k in range(4), "Unsupported applied edit count")
        level = f"k{k}" if spec.kind in ("TC", "ABB") else LEVELS[k]
        _require(row["severity"] == level, "Severity/k mismatch")
        _require(row["generation_policy_version"] == spec.generation_version, "Generation version mismatch")
        if spec.row_version is not None:
            _require(row["dataset_version"] == spec.row_version, "Row dataset version mismatch")
        _require(row["gold_label_basis"] == spec.label_basis, "Inherited gold-label basis mismatch")
        if "qa_status" in row:
            expected_qa = "TECHNICAL_ONLY" if spec.kind == "TC" else "TECHNICAL_PASS"
            _require(row["qa_status"] == expected_qa, "Unexpected technical QA status")
        _identity(spec, row, condition, k)
        _require(row["record_id"] not in records, "Duplicate record ID or k level")
        records.add(row["record_id"])
        source = sources.get((condition, row["source_id"]))
        _require(source is not None, "Source is absent from the pinned MAIN cohort")
        _require(row["original_gold_label"] in LABELS and row["original_gold_label"] == source.label, "Original gold label differs from frozen MAIN")
        _require(row["source_role"] == "MAIN" and row["source_rank"] == source.rank
                 and row["source_rank_sha256"] == source.rank_hash and str(E) == source.E,
                 "Source role/rank/E differs from frozen MAIN")
        _integer(row["source_rank"], "source rank", 1)
        clean, output = row["clean_text"], row["perturbed_text"]
        _require(clean and output and _digest(clean) == row["canonical_sha256_utf8"] == source.canonical_hash,
                 "Canonical text hash differs from frozen MAIN")
        _require(_digest(output) == row["output_sha256_utf8"], "Output text hash mismatch")
        for flag, text in (("clean_is_nfc" if spec.kind == "ABB" else "canonical_is_nfc", clean), ("output_is_nfc", output)):
            if flag in row:
                expected = str(int(unicodedata.is_normalized("NFC", text))) if spec.kind == "ABB" else str(unicodedata.is_normalized("NFC", text)).lower()
                _require(row[flag] == expected, "NFC diagnostic differs from exact stored text")
        _require((clean == output) == (k == 0), "Clean/output severity identity mismatch")
        lineage_col = "source_freeze_manifest_sha256" if spec.kind == "ABB" else "official_source_freeze_manifest_sha256"
        _require(row[lineage_col] == source_manifest_hash, "Source-freeze lineage mismatch")
        main_hash_col = "source_cohort_sha256" if spec.kind == "ABB" else "official_main_csv_sha256"
        if main_hash_col in row:
            _require(row[main_hash_col] == source.evidence_sha256, "MAIN evidence lineage mismatch")
        for name in ("operator", "operator_version", "guard_version", "scenario_id", "selector_adapter_version"):
            if name in row and name in source.row:
                _require(row[name] == source.row[name], f"{name} differs from frozen MAIN")
        if "stage_i_manifest_sha256" in source.row:
            stage_column = "stage_i_manifest_sha256" if spec.kind == "ABB" else "stage_i_freeze_manifest_sha256"
            _require(row[stage_column] == source.row["stage_i_manifest_sha256"], "Stage I lineage mismatch")
        selected_col = "selected_position_ids_json" if spec.kind == "ABB" else "selected_position_ids"
        applied_col = "applied_position_ids_json" if spec.kind == "ABB" else "applied_position_ids"
        selected, applied = _array(row, selected_col), _array(row, applied_col)
        _require(len(selected) == len(set(selected)) == 3 and tuple(selected) == source.selected,
                 "Selected frozen position order differs from MAIN")
        _require(applied == selected[:k], "Applied position IDs differ from the nested prefix")
        bindings = source.bindings
        if spec.kind in ("TC", "ABB"):
            bindings = tuple(lexical[(condition, row["source_id"], pid)] for pid in selected)
        positions = [_position(spec, binding) for binding in bindings]
        spans = [p[0] for p in positions]
        _require(len(positions) == 3, "Frozen selected triple is incomplete")
        for span, literal, checksum in positions:
            _require(len(span) == 2 and all(type(v) is int for v in span)
                     and 0 <= span[0] < span[1] <= len(clean) and _digest(literal) == checksum,
                     "Frozen binding span or literal hash mismatch")
        ordered = sorted(spans)
        _require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])), "Overlapping frozen selected positions")
        if spec.kind == "ABB":
            _require(_array(row, "applied_original_spans_json") == spans[:k], "Applied original spans mismatch")
        else:
            _require(_array(row, "original_position_intervals") == spans
                     and _array(row, "applied_original_position_intervals") == spans[:k], "Original position intervals mismatch")
        hashes_col = "applied_literal_sha256_utf8_json" if spec.kind == "ABB" else "applied_replacement_sha256_utf8_json"
        if spec.kind != "OBF":
            _require(_array(row, hashes_col) == [p[2] for p in positions[:k]], "Applied literal hashes mismatch")
        if spec.kind in ("TC", "ABB"):
            _lexical_views(spec, row, bindings, positions, k)
        if spec.kind not in ("TC", "ABB", "OBF"):
            _require(_array(row, "selected_positions_json") == list(bindings)
                     and _array(row, "operator_or_route_provenance") == list(bindings[:k]), "Frozen binding objects or applied provenance mismatch")
        if spec.kind == "OBF":
            alternatives = [p["alternative_id"] for p in bindings]
            _require(_array(row, "selected_alternative_ids") == alternatives
                     and _array(row, "applied_alternative_ids") == alternatives[:k], "OBF alternative identity mismatch")
            provenance = _array(row, "operator_or_route_provenance")
            _require(len(provenance) == k, "OBF applied provenance count mismatch")
            for item, binding in zip(provenance, bindings):
                _require(all(item[key] == binding[key] for key in ("position_id", "alternative_id", "authority", "exact_replacement_sha256_utf8")), "OBF applied binding mismatch")
        reconstructed = clean
        for span, literal, _ in sorted(positions[:k], key=lambda p: p[0], reverse=True):
            reconstructed = reconstructed[:span[0]] + literal + reconstructed[span[1]:]
        _require(output == reconstructed, "Output differs from the pinned original/literal splice")
        fraction = _ratios(spec, row, k, E)
        input_column = "clean_text" if spec.kind in ("TC", "ABB") and k == 0 else "perturbed_text"
        input_hash = row["canonical_sha256_utf8"] if input_column == "clean_text" else row["output_sha256_utf8"]
        samples.append(Sample(spec.package_id, condition, row["source_profile_id"], row["source_id"], row["record_id"],
                              level, k, k, E, fraction, source.label, LABELS[source.label], input_column, row[input_column],
                              input_hash, clean, row["canonical_sha256_utf8"], row["output_sha256_utf8"],
                              source.evidence_sha256, source.record_number, tuple(selected), tuple(applied), row))
    _validate_quartets(samples)
    for condition in spec.conditions:
        population = [s for s in samples if s.condition_id == condition]
        observed = Counter((s.original_gold_label, s.k) for s in population)
        expected = {(label, k): spec.sources_per_label for label in LABELS for k in range(4)}
        _require(observed == expected, f"{condition}: original-label/severity census mismatch")
        _require(len({s.source_id for s in population}) == 3 * spec.sources_per_label, "Condition source count mismatch")
    return tuple(samples)


def _validate_quartets(samples):
    groups = defaultdict(list)
    natural = {}
    for sample in samples:
        groups[sample.quartet_key].append(sample)
        key = sample.package_id, sample.condition_id, sample.source_id
        _require(natural.setdefault(key, sample.quartet_key) == sample.quartet_key, "Multiple quartets for one condition/source")
    for key, quartet in groups.items():
        _require(len(quartet) == 4 and Counter(s.k for s in quartet) == Counter(range(4)), f"{key}: missing or duplicate k level")
        first = quartet[0]
        constant = [name for name in first.raw_row if
                    name.startswith("selected_") or ("sha256" in name and not name.startswith(("output_", "applied_")))]
        for sample in quartet:
            _require((sample.source_id, sample.condition_id, sample.original_gold_label, sample.clean_text, sample.E)
                     == (first.source_id, first.condition_id, first.original_gold_label, first.clean_text, first.E),
                     f"{key}: inconsistent quartet source/condition/label/canonical/E")
            _require(all(sample.raw_row[name] == first.raw_row[name] for name in constant), f"{key}: inconsistent frozen selection/lineage")
    collisions = defaultdict(list)
    for sample in samples:
        collisions[sample.condition_id, sample.output_sha256_utf8].append(sample)
    for group in collisions.values():
        _require(len({(s.original_gold_label, s.k) for s in group}) == 1, "Cross-label or cross-k exact-text collision")
        _require(len({s.quartet_key for s in group}) == len(group), "Within-quartet exact-text collision")


def _load_package(spec, directory, files):
    manifest_path = directory / spec.manifest_name
    manifest = _json(files.read(manifest_path, spec.manifest_sha256))
    _require(manifest["status"] == spec.status and _at(manifest, spec.publication_path) == spec.publication_version,
             "Official manifest version/status mismatch")
    _require(tuple(_at(manifest, spec.header_path)) == spec.columns, "Manifest/registry schema mismatch")
    local = {}
    for ref in _references(manifest):
        original = PureWindowsPath(ref["path"])
        if original.parent.name == spec.package_id:
            _require(original.name not in local or local[original.name] == ref["sha256"], "Conflicting package-local pin")
            files.read(directory / original.name, ref["sha256"], ref.get("bytes"))
            local[original.name] = ref["sha256"]
    _require(local.get(spec.csv_name) == spec.csv_sha256, "CSV pin differs between manifest and registry")
    _require({p.name for p in directory.iterdir()} == set(local) | {spec.manifest_name}, "Missing or unmanifested package-local artifact")
    source_ref = _at(manifest, spec.source_manifest_path)
    source_manifest = _json(files.reference(source_ref))
    sources = _source_rows(spec, manifest, source_manifest, files)
    lexical = _lexical_bindings(spec, manifest, files)
    rows = _read_csv(files.read(directory / spec.csv_name, spec.csv_sha256), spec.csv_name, spec.columns)
    samples = _validate_rows(spec, rows, sources, lexical, source_ref["sha256"])
    package = Package(spec.package_id, directory / spec.csv_name, manifest_path, spec.publication_version,
                      spec.csv_sha256, spec.manifest_sha256, len(samples))
    return package, samples


def reverify_inputs(benchmark):
    """Return the same immutable file receipts after verifying all bytes again."""
    for item in benchmark.verified_files:
        _require(item.path.is_file() and item.path.stat().st_size == item.size
                 and sha256_file(item.path) == item.sha256, f"Frozen input changed after validation: {item.path}")
    return benchmark.verified_files


def load_official(root, *, evidence_root=None):
    """Load all eight official packages or raise BenchmarkError.

    evidence_root contains the pinned upstream source-freeze folders under the
    same relative OUTPUT layout. It may differ from root for relocated packages.
    The registry and independent release pins cannot be overridden by callers.
    Samples are sorted by condition, original gold-label order, MAIN rank, source
    ID and k, independent of filesystem or source-ledger enumeration order.
    """
    root = Path(root).resolve()
    evidence_root = root if evidence_root is None else Path(evidence_root).resolve()
    _require(root.is_dir() and evidence_root.is_dir(), "Missing package or evidence root")
    actual = {p.name for p in root.glob(PACKAGE_PATTERN) if p.is_dir()}
    _require(actual == set(RELEASES), f"Missing or unexpected package folders: missing={sorted(set(RELEASES)-actual)}, unexpected={sorted(actual-set(RELEASES))}")
    files = _Files(evidence_root)
    packages, samples = [], []
    try:
        for spec in RELEASES.values():
            package, rows = _load_package(spec, root / spec.package_id, files)
            packages.append(package)
            samples.extend(rows)
    except (KeyError, IndexError, TypeError) as error:
        raise BenchmarkError(f"Malformed official manifest, row or binding evidence: {error}") from error
    samples.sort(key=lambda s: (s.condition_id, s.gold_label_id, int(s.raw_row["source_rank"]), s.source_id, s.k))
    _require(len({s.record_key for s in samples}) == len(samples), "Duplicate release record identity")
    grouped = defaultdict(list)
    for sample in samples:
        grouped[sample.condition_id].append(sample)
    conditions = {c for spec in RELEASES.values() for c in spec.conditions}
    _require(set(grouped) == conditions and len(samples) == sum(spec.expected_rows for spec in RELEASES.values()), "Incomplete release coverage")
    benchmark = Benchmark(root, tuple(packages), tuple(samples), MappingProxyType({k: tuple(v) for k, v in sorted(grouped.items())}),
                          tuple(sorted(files.verified.values(), key=lambda item: str(item.path))))
    reverify_inputs(benchmark)
    return benchmark
