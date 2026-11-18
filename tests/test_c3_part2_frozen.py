"""Deterministic synthetic release fixtures. Official OUTPUT is never written."""
from collections import Counter
from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
import csv
import io
import json
import random
import shutil
from types import MappingProxyType

import pytest

from src.data import c3_part2_frozen as frozen


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def csv_bytes(columns, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def put(container, keys, value):
    for key in keys[:-1]:
        container = container.setdefault(key, {})
    container[keys[-1]] = value


class FixtureRelease:
    def __init__(self, tmp_path, monkeypatch, kind="MD", per_label=1):
        self.root = tmp_path / "OUTPUT"
        self.root.mkdir()
        self.spec = replace(next(s for s in frozen.RELEASES.values() if s.kind == kind), sources_per_label=per_label)
        self.directory = self.root / self.spec.package_id
        self.directory.mkdir()
        self.monkeypatch = monkeypatch
        self.manifest = {"status": self.spec.status}
        put(self.manifest, self.spec.header_path, list(self.spec.columns))
        put(self.manifest, self.spec.publication_path, self.spec.publication_version)
        self.rows, main, positions, literals = [], [], [], []
        for condition in self.spec.conditions:
            for label, label_id in frozen.LABELS.items():
                for rank in range(1, per_label + 1):
                    source_id = f"test_{label_id * 100 + rank:06d}"
                    clean = label + " AA BB CC e\u0302\r\n embedded\n tail  "
                    start = len(label) + 1
                    spans = [[start + i * 3, start + i * 3 + 2] for i in range(3)]
                    selected = [f"synthetic_{i}" for i in range(3)]
                    bindings, views = [], []
                    for i, (pid, span) in enumerate(zip(selected, spans)):
                        literal = ["xx", "yy", "zz"][i]
                        checksum = frozen._digest(literal)
                        if kind in ("TC", "ABB"):
                            entry = {"profile_id": condition, "source_id": source_id, "position_id": pid,
                                     "original_start_char": str(span[0]), "original_end_char": str(span[1]),
                                     "exact_original_surface": clean[span[0]:span[1]], "role": "MAIN",
                                     "protected_footprint_start_char": str(span[0]), "protected_footprint_end_char": str(span[1]),
                                     "selected_exact_literal": literal, "selected_literal_sha256_utf8": checksum,
                                     "selected_emitting_mapping_ids_json": encoded(["SYNTHETIC_MAPPING"])}
                            entry.update(original_gold_label=label, source_rank=str(rank), canonical_sha256_utf8=frozen._digest(clean),
                                         compatible_E="7", technical_compatible_E="7", prefix_order=str(i + 1), position_slot=f"P{i + 1}")
                            view = {"position_id": pid, "original_span": span, "original_surface": clean[span[0]:span[1]],
                                    "protected_footprint": span, "literal_sha256_utf8": checksum,
                                    "exact_literal" if kind == "TC" else "literal": literal}
                            positions.append(entry)
                            literals.append({"profile_id": condition, "source_id": source_id, "position_id": pid,
                                             "literal": literal, "literal_sha256_utf8": checksum,
                                             "emitting_mapping_ids_json": encoded(["SYNTHETIC_MAPPING"]),
                                             "protected_footprint_json": encoded(span)})
                            bindings.append({**entry, **literals[-1]} if kind == "ABB" else entry)
                            views.append(view)
                        elif kind == "OBF":
                            bindings.append({"position_id": pid, "alternative_id": "alt_" + pid, "authority": "GENERALIZED",
                                             "start_char": span[0], "end_char": span[1], "exact_replacement": literal,
                                             "exact_replacement_sha256_utf8": checksum})
                        elif kind == "SPLIT":
                            bindings.append({"position_id": pid, "original_parent_interval": span,
                                             "chosen_native_alternative": {"literal_parent_replacement": literal, "literal_sha256_utf8": checksum}})
                        else:
                            literal_key = "selected_replacement" if kind == "EL" else "replacement"
                            bindings.append({"position_id": pid, "start": span[0], "end": span[1], literal_key: literal,
                                             "replacement_sha256_utf8": checksum})
                    digest = frozen._digest(clean)
                    main.append({"source_id": source_id, "original_gold_label": label, "profile_id": condition, "profile": condition,
                                 "role": "MAIN", "source_role": "MAIN", "official_assignment": "MAIN",
                                 "canonical_sha256_utf8": digest, "final_canonical_sha256_utf8": digest,
                                 "source_rank": str(rank), "stratum_rank": str(rank), "rank_within_label": str(rank),
                                 "official_source_rank": str(rank), "source_rank_sha256": "a" * 64, "rank_sha256": "a" * 64,
                                 "rank_digest": "a" * 64, "E": "7", "E_ime": "7", "compatible_E": "7",
                                 "technical_compatible_E": "7", "compatible_union_e": "7", "eligible_physical_positions_E": "7",
                                 "eligible_boundary_count_E": "7", "option_a_selected_native_ids_json": encoded(selected),
                                 "option_A_native_ids_json": encoded(selected), "ordered_selected_positions_json": encoded(bindings),
                                 "ordered_literal_alternatives_json": encoded(bindings)})
                    for k in range(4):
                        row = {name: "SYNTHETIC" for name in self.spec.columns}
                        row.update({name: "[]" for name in self.spec.columns if name.endswith("_json")})
                        for flag in ("canonical_is_nfc", "output_is_nfc", "clean_is_nfc"):
                            if flag in row:
                                row[flag] = "0" if kind == "ABB" else "false"
                        if "qa_status" in row:
                            row["qa_status"] = "TECHNICAL_ONLY" if kind == "TC" else "TECHNICAL_PASS"
                        row.update({self.spec.profile_column: condition, "source_id": source_id, "original_gold_label": label,
                                    self.spec.k_column: str(k), self.spec.E_column: "7", "source_role": "MAIN",
                                    "source_rank": str(rank), "source_rank_sha256": "a" * 64, "clean_text": clean,
                                    "canonical_sha256_utf8": digest, "severity": f"k{k}" if kind in ("TC", "ABB") else frozen.LEVELS[k],
                                    "generation_policy_version": self.spec.generation_version, "gold_label_basis": self.spec.label_basis})
                        if self.spec.row_version is not None:
                            row["dataset_version"] = self.spec.row_version
                        if kind == "OBF":
                            row["subtype"] = {"OBF_FF_GF_SEP": "OBF_SEP", "OBF_FF_GF_LEET": "OBF_SUB_LEET", "OBF_FF_GF_MASK": "OBF_MASK"}[condition]
                        if kind == "KEY":
                            row.update(subtype="KEY_IME", operator="KEY_IME_TELEX_CANONICAL_RAW")
                        if kind in ("TC", "ABB"):
                            pair = condition + "|" + source_id
                            row.update(source_profile_id=pair, record_id=pair + "|k" + str(k))
                        else:
                            pair = self.spec.source_prefix + frozen._digest(encoded([self.spec.generation_version, condition, source_id]))
                            row.update(source_profile_id=pair, record_id=self.spec.record_prefix + frozen._digest(encoded([self.spec.generation_version, pair, k])))
                        selected_col = "selected_position_ids_json" if kind == "ABB" else "selected_position_ids"
                        applied_col = "applied_position_ids_json" if kind == "ABB" else "applied_position_ids"
                        row[selected_col], row[applied_col] = encoded(selected), encoded(selected[:k])
                        if kind == "ABB":
                            row["applied_original_spans_json"] = encoded(spans[:k])
                        else:
                            row["original_position_intervals"] = encoded(spans)
                            row["applied_original_position_intervals"] = encoded(spans[:k])
                        positions_values = [(span, literal, frozen._digest(literal)) for span, literal in zip(spans, ("xx", "yy", "zz"))]
                        if kind != "OBF":
                            hash_col = "applied_literal_sha256_utf8_json" if kind == "ABB" else "applied_replacement_sha256_utf8_json"
                            row[hash_col] = encoded([p[2] for p in positions_values[:k]])
                        if kind in ("TC", "ABB"):
                            view_col = "selected_frozen_bindings_json" if kind == "ABB" else "selected_positions_json"
                            row[view_col] = encoded(views)
                            row["applied_protected_footprints_json"] = encoded(spans[:k])
                            row["applied_emitting_mapping_ids_json"] = encoded([["SYNTHETIC_MAPPING"] for _ in range(k)])
                        elif kind == "OBF":
                            alternatives = [b["alternative_id"] for b in bindings]
                            row["selected_alternative_ids"] = encoded(alternatives)
                            row["applied_alternative_ids"] = encoded(alternatives[:k])
                            row["operator_or_route_provenance"] = encoded([{key: b[key] for key in ("position_id", "alternative_id", "authority", "exact_replacement_sha256_utf8")} for b in bindings[:k]])
                        else:
                            row["selected_positions_json"] = encoded(bindings)
                            row["operator_or_route_provenance"] = encoded(bindings[:k])
                        output = clean
                        for span, literal, _ in sorted(positions_values[:k], reverse=True):
                            output = output[:span[0]] + literal + output[span[1]:]
                        row.update(perturbed_text=output, output_sha256_utf8=frozen._digest(output))
                        if kind != "OBF":
                            row[self.spec.exact_column] = str(Fraction(k, 7)) if kind in ("TC", "ABB") else f"{k}/7"
                        if kind != "ABB":
                            row[self.spec.decimal_column] = format(k / 7, ".17g") if kind == "TC" else str(round(k / 7, 8)) if kind == "OBF" else f"{k / 7:.8f}"
                        self.rows.append(row)
        main_ref = self.write_evidence("main.csv", csv_bytes(tuple(main[0]), main), len(main))
        source_manifest = {}
        if kind == "OBF":
            put(source_manifest, self.spec.main_path, main_ref)
        else:
            put(self.manifest, self.spec.main_path, main_ref)
        source_ref = self.write_evidence("source.json", encoded(source_manifest).encode("utf-8"))
        put(self.manifest, self.spec.source_manifest_path, source_ref)
        self.main_ref = main_ref
        if kind == "TC":
            self.manifest["frozen_bindings"] = self.write_evidence("positions.csv", csv_bytes(tuple(positions[0]), positions), len(positions))
        elif kind == "ABB":
            self.manifest["source_cohort"]["frozen_position_receipt"] = self.write_evidence("positions.csv", csv_bytes(tuple(positions[0]), positions), len(positions))
            self.manifest["source_cohort"]["frozen_literal_receipt"] = self.write_evidence("literals.csv", csv_bytes(tuple(literals[0]), literals), len(literals))
        for row in self.rows:
            row["source_freeze_manifest_sha256" if kind == "ABB" else "official_source_freeze_manifest_sha256"] = source_ref["sha256"]
            main_col = "source_cohort_sha256" if kind == "ABB" else "official_main_csv_sha256"
            if main_col in row:
                row[main_col] = main_ref["sha256"]
        self.publish()

    def write_evidence(self, name, payload, rows=None):
        path = self.root / "SYNTHETIC_SOURCE" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(payload)
        ref = {"path": str(path), "sha256": frozen._digest(payload), "bytes": len(payload)}
        if rows is not None:
            ref["rows"] = rows
        return ref

    def publish(self, payload=None):
        if payload is None:
            payload = csv_bytes(self.spec.columns, self.rows)
        path = self.directory / self.spec.csv_name
        path.write_bytes(payload)
        pin = frozen._digest(payload)
        self.manifest["artifacts"] = {self.spec.csv_name: {"path": str(path), "sha256": pin, "bytes": len(payload)}}
        mp = self.directory / self.spec.manifest_name
        mp.write_bytes(encoded(self.manifest).encode("utf-8"))
        self.spec = replace(self.spec, csv_sha256=pin, manifest_sha256=frozen._digest(mp.read_bytes()))
        self.monkeypatch.setattr(frozen, "RELEASES", MappingProxyType({self.spec.package_id: self.spec}))

    def load(self):
        return frozen.load_official(self.root)


@pytest.fixture
def release(tmp_path, monkeypatch):
    return FixtureRelease(tmp_path, monkeypatch)


@pytest.mark.parametrize("kind", ["TC", "ABB", "MD", "KEY", "EL", "OBF", "SPLIT", "MERGE"])
def test_valid_release_all_schema_families(tmp_path, monkeypatch, kind):
    fixture = FixtureRelease(tmp_path, monkeypatch, kind)
    benchmark = fixture.load()
    assert len(benchmark.samples) == fixture.spec.expected_rows
    assert benchmark.quartet_count == len(fixture.spec.conditions) * 3
    assert set(benchmark.by_condition) == set(fixture.spec.conditions)
    assert all(s.severity_fraction == Fraction(s.k, 7) for s in benchmark.samples)
    assert all(s.k != 3 or s.severity_fraction == Fraction(3, 7) for s in benchmark.samples)
    assert frozen.reverify_inputs(benchmark) == benchmark.verified_files


def test_valid_complete_quartet_and_immutability(release):
    benchmark = release.load()
    quartet = benchmark.samples[:4]
    frozen._validate_quartets(quartet)
    assert [s.k for s in quartet] == [0, 1, 2, 3]
    with pytest.raises(FrozenInstanceError):
        quartet[0].k = 99
    with pytest.raises(TypeError):
        quartet[0].raw_row["k"] = "99"
    with pytest.raises(TypeError):
        benchmark.by_condition["changed"] = ()


@pytest.mark.parametrize("change", ["missing", "duplicate"])
def test_missing_or_duplicate_k_level(release, change):
    quartet = list(release.load().samples[:4])
    if change == "missing":
        quartet.pop()
    else:
        quartet[3] = quartet[2]
    with pytest.raises(frozen.BenchmarkError, match="missing or duplicate k"):
        frozen._validate_quartets(quartet)


@pytest.mark.parametrize("column,value,message", [
    ("original_gold_label", "HATE", "gold label"),
    ("source_id", "test_999999", "ID"),
    ("profile", "UNKNOWN_PROFILE", "condition/profile"),
    ("applied_position_ids", '["synthetic_2"]', "nested prefix"),
    ("k_over_E_exact", "1/3", "exact k/E"),
    ("k_over_E", "0.25000000", "k/E"),
    ("output_sha256_utf8", "0" * 64, "text hash"),
    ("record_id", "invalid", "record ID"),
    ("source_profile_id", "invalid", "record ID"),
    ("source_role", "RESERVE", "role/rank/E"),
    ("official_source_freeze_manifest_sha256", "0" * 64, "lineage"),
    ("source_rank_sha256", "0" * 64, "role/rank/E"),
    ("E", "0", "below"),
    ("k", "01", "integer"),
])
def test_invalid_row_rejected_against_synthetic_pins(release, column, value, message):
    release.rows[1][column] = value
    release.publish()
    with pytest.raises(frozen.BenchmarkError, match=message):
        release.load()


def test_changed_text_and_hash_still_must_match_frozen_literal(release):
    release.rows[1]["perturbed_text"] += "x"
    release.rows[1]["output_sha256_utf8"] = frozen._digest(release.rows[1]["perturbed_text"])
    release.publish()
    with pytest.raises(frozen.BenchmarkError, match="pinned original/literal splice"):
        release.load()


@pytest.mark.parametrize("target", ["csv", "manifest", "main"])
def test_incorrect_file_sha256(release, target):
    paths = {"csv": release.directory / release.spec.csv_name,
             "manifest": release.directory / release.spec.manifest_name,
             "main": release.root / "SYNTHETIC_SOURCE/main.csv"}
    with paths[target].open("ab") as stream:
        stream.write(b"tampered")
    with pytest.raises(frozen.BenchmarkError, match="SHA-256 mismatch"):
        release.load()


@pytest.mark.parametrize("payload", [b"wrong,header\r\na,b\r\n", b"a,b\r\n1\r\n", b"a,b\r\n1,2,3\r\n",
                                      b"a,a\r\n1,2\r\n", b'a,b\r\n"unterminated,2\r\n', b"a,b\r\n\xff,2\r\n",
                                      b"a,b\r\n1,2\r\n\r\n"])
def test_invalid_csv_headers_widths_encoding_and_quotes(payload):
    with pytest.raises(frozen.BenchmarkError):
        frozen._read_csv(payload, "synthetic.csv", ("a", "b"))


def test_embedded_newlines_non_nfc_and_whitespace(release):
    samples = release.load().samples
    assert all("e\u0302\r\n embedded\n tail  " in s.input_text for s in samples)
    assert samples[0].input_sha256 == frozen._digest(samples[0].input_text)
    assert samples[0].input_text.endswith("  ")


def test_accepted_same_text_collisions_keep_every_identity(tmp_path, monkeypatch):
    fixture = FixtureRelease(tmp_path, monkeypatch, "MD", per_label=2)
    benchmark = fixture.load()
    assert len(benchmark.samples) == 24
    duplicates = Counter((s.condition_id, s.input_sha256) for s in benchmark.samples)
    assert set(duplicates.values()) == {2}
    assert len({s.record_key for s in benchmark.samples}) == 24


def test_obf_reads_combined_csv_once_and_separates_conditions(tmp_path, monkeypatch):
    fixture = FixtureRelease(tmp_path, monkeypatch, "OBF")
    original = frozen._read_csv
    calls = []
    def tracked(payload, name, columns=None):
        calls.append(name)
        return original(payload, name, columns)
    monkeypatch.setattr(frozen, "_read_csv", tracked)
    benchmark = fixture.load()
    assert calls.count(fixture.spec.csv_name) == 1
    assert len(benchmark.by_condition) == 3
    assert {len(v) for v in benchmark.by_condition.values()} == {12}
    assert len({s.source_id for s in benchmark.samples}) == 3
    assert benchmark.quartet_count == 9
    fixture.rows[0]["subtype"] = "OBF_MASK"
    fixture.publish()
    with pytest.raises(frozen.BenchmarkError, match="profile/subtype"):
        fixture.load()


def test_keyboard_rejects_key_dup(tmp_path, monkeypatch):
    fixture = FixtureRelease(tmp_path, monkeypatch, "KEY")
    fixture.rows[0]["subtype"] = "KEY_DUP"
    fixture.publish()
    with pytest.raises(frozen.BenchmarkError, match="KEY_IME/KEY_DUP"):
        fixture.load()


@pytest.mark.parametrize("change", ["missing", "unexpected"])
def test_missing_or_unexpected_package(release, change):
    if change == "missing":
        release.directory.rename(release.root / "removed")
    else:
        (release.root / "PART2_UNKNOWN_OFFICIAL_TECHNICAL_DATASET_FREEZE_V1").mkdir()
    with pytest.raises(frozen.BenchmarkError, match="Missing or unexpected package"):
        release.load()


@pytest.mark.parametrize("kind", ["TC", "ABB", "MD", "KEY", "EL", "OBF", "SPLIT", "MERGE"])
def test_input_column_mapping(tmp_path, monkeypatch, kind):
    fixture = FixtureRelease(tmp_path, monkeypatch, kind)
    for sample in fixture.load().samples:
        expected = "clean_text" if kind in ("TC", "ABB") and sample.k == 0 else "perturbed_text"
        assert sample.input_column == expected
        assert sample.input_text == sample.raw_row[expected]


def test_deterministic_readback_after_row_and_source_enumeration_changes(release):
    before = release.load()
    rng = random.Random(20261116)
    rng.shuffle(release.rows)
    main_path = release.root / "SYNTHETIC_SOURCE/main.csv"
    main_rows = frozen._read_csv(main_path.read_bytes(), "main.csv")
    rng.shuffle(main_rows)
    new_main = csv_bytes(tuple(main_rows[0]), main_rows)
    main_path.write_bytes(new_main)
    release.main_ref.update(sha256=frozen._digest(new_main), bytes=len(new_main))
    for row in release.rows:
        row["official_main_csv_sha256"] = release.main_ref["sha256"]
    release.publish()
    after = release.load()
    assert [(s.record_key, s.input_text, s.k) for s in before.samples] == [(s.record_key, s.input_text, s.k) for s in after.samples]


def test_relocation_uses_explicit_evidence_root(release, tmp_path):
    target = tmp_path / "relocated"
    target.mkdir()
    shutil.copytree(release.directory, target / release.spec.package_id)
    actual = frozen.load_official(target, evidence_root=release.root)
    assert actual.samples == release.load().samples
    assert actual.packages[0].dataset_path.parent.parent == target


def test_artifact_size_and_post_validation_rehash(release):
    release.manifest["artifacts"][release.spec.csv_name] = {}
    release.publish()
    ref = release.manifest["artifacts"][release.spec.csv_name]
    ref["bytes"] += 1
    mp = release.directory / release.spec.manifest_name
    mp.write_text(encoded(release.manifest), encoding="utf-8")
    changed = replace(release.spec, manifest_sha256=frozen._digest(mp.read_bytes()))
    release.monkeypatch.setattr(frozen, "RELEASES", MappingProxyType({changed.package_id: changed}))
    with pytest.raises(frozen.BenchmarkError, match="Byte size"):
        release.load()
    release.publish()
    benchmark = release.load()
    (release.directory / release.spec.csv_name).write_bytes(b"changed")
    with pytest.raises(frozen.BenchmarkError, match="changed after validation"):
        frozen.reverify_inputs(benchmark)


@pytest.mark.parametrize("kind,raw", [("TC", "2/6"), ("ABB", "2/6"), ("MD", "1/3")])
def test_package_specific_fraction_spelling(tmp_path, monkeypatch, kind, raw):
    fixture = FixtureRelease(tmp_path, monkeypatch, kind)
    row = dict(fixture.rows[2])
    row[fixture.spec.exact_column] = raw
    with pytest.raises(frozen.BenchmarkError, match="exact k/E"):
        frozen._ratios(fixture.spec, row, 2, 6)


@pytest.mark.parametrize("kind", ["TC", "ABB"])
def test_selected_lexical_views_must_match_pinned_evidence(tmp_path, monkeypatch, kind):
    fixture = FixtureRelease(tmp_path, monkeypatch, kind)
    column = "selected_positions_json" if kind == "TC" else "selected_frozen_bindings_json"
    literal_column = "exact_literal" if kind == "TC" else "literal"
    for row in fixture.rows:
        values = json.loads(row[column])
        values[0][literal_column] = "fabricated"
        row[column] = encoded(values)
    fixture.publish()
    with pytest.raises(frozen.BenchmarkError, match="Selected lexical binding"):
        fixture.load()


@pytest.mark.parametrize("column,value", [("selected_positions_json", "{bad json}"), ("canonical_is_nfc", "true"), ("source_id", "")])
def test_malformed_metadata_and_empty_fields(release, column, value):
    release.rows[0][column] = value
    release.publish()
    with pytest.raises(frozen.BenchmarkError):
        release.load()


def test_cross_label_text_collision_rejected(release):
    samples = release.load().samples
    changed = list(samples)
    for k in range(4):
        changed[4 + k] = replace(changed[4 + k], output_sha256_utf8=samples[k].output_sha256_utf8)
    with pytest.raises(frozen.BenchmarkError, match="Cross-label or cross-k"):
        frozen._validate_quartets(changed)


def test_unmanifested_package_artifact_rejected(release):
    (release.directory / "unexpected.txt").write_text("synthetic", encoding="utf-8")
    with pytest.raises(frozen.BenchmarkError, match="unmanifested"):
        release.load()
