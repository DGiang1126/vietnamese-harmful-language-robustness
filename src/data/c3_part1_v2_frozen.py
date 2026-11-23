"""Read the exact Part1-v2 release without rebuilding any benchmark inputs."""
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re

VERSION = "part1-v2-automated-benchmark-20261113-v1"
STATUS = "PART1_V2_BENCHMARK_FREEZE_READY"
TRACKS = (
    "teencode_v8", "abbreviation_v8", "missing_diacritics_v1", "keyboard_v1",
    "EL51", "OBF_v7", "Spacing_v2_SPLIT", "Spacing_v2_MERGE",
)
LABELS = {"CLEAN": 0, "OFFENSIVE": 1, "HATE": 2}
BASIS = "VIHSD_ORIGINAL_INHERITED_LABEL_PRESERVATION_ASSUMED"
PAIR = "benchmark_source_track_id"
MANIFEST = "PART1_V2_BENCHMARK_FREEZE_MANIFEST.json"
QA = "PART1_V2_BENCHMARK_QA.json"
CLEAN = "PART1_V2_BENCHMARK_CLEAN.csv"
PERTURBED = "PART1_V2_BENCHMARK_PERTURBED.csv"
COHORT = "PART1_V2_BENCHMARK_COHORT.csv"
RESERVES = "PART1_V2_RESERVE_REPLACEMENT_LEDGER.csv"
FILES = {CLEAN, PERTURBED, COHORT, RESERVES, QA,
         "PART1_V2_AUTOMATED_EVALUATION_PROTOCOL.md", "PART1_V2_BENCHMARK_FREEZE_REPORT.md"}
OFFICIAL_MANIFEST_SHA256 = "b7b950f275092c4c5ca5ed9ed47f4e50d6501e89f5336bbaf35653ec138269d0"
CSV_COUNTS = {CLEAN: 3600, PERTURBED: 8704, COHORT: 3600, RESERVES: 47}

COMMON = (
    "benchmark_version benchmark_source_track_id source_id track_id original_gold_label gold_label_basis "
    "final_canonical final_canonical_sha256_utf8 raw_text_sha256_utf8 stage_i_decision stage_i_review_authority "
    "original_assignment original_source_sampling_rank original_source_sampling_digest sampling_seed "
    "original_reserve_order effective_main_slot_rank displaced_main_source_id displaced_main_sampling_digest "
    "position_id position_rank position_rank_sha256 start_char end_char exact_target_text detector_start_char "
    "detector_end_char detector_target technical_position_count distinct_variant_count admission_status "
    "human_occurrence_approved stage_h_manifest_sha256 stage_i_manifest_sha256 stage_i_technical_snapshot_sha256 "
    "technical_snapshot_jsonl_line track_profile_sha256 profile_freeze_manifest_sha256 position_ranking_csv_sha256"
).split()
WEIGHTS = ["weight_numerator", "weight_denominator"]
HEADERS = {
    CLEAN: COMMON + ["model_input_text", "model_input_sha256_utf8"] + WEIGHTS,
    COHORT: COMMON + (
        "stage_i_technical_mode frozen_technical_alternatives_json frozen_position_bindings_json "
        "frozen_position_routes_json tc_abb_overlap_with_unselected_position historical_guard_evidence_json"
    ).split(),
    PERTURBED: COMMON + (
        "variant_id exact_replacement perturbed_sentence perturbed_sentence_sha256_utf8 pinned_operator_variant_id "
        "mapping_or_operator_ids_json frozen_variant_bindings_json frozen_position_routes_json variant_origin "
        "initial_preview_csv_sha256 diagnostics_status historical_screening_status historical_screen_policy_version "
        "historical_screen_rule_ids_json historical_risk_flags_json historical_context_evidence_json"
    ).split() + WEIGHTS,
    RESERVES: (
        "track_id label sampling_seed effective_main_slot_rank displaced_main_source_id displaced_main_original_rank "
        "displaced_main_sha256_rank_digest displaced_main_snapshot_line displaced_main_technical_state "
        "displaced_main_reason reserve_source_id reserve_original_rank reserve_order reserve_sha256_rank_digest "
        "reserve_snapshot_line reserve_technical_state outcome reason selected_position_id selected_position_rank "
        "selected_distinct_alternatives"
    ).split(),
}


class BenchmarkError(ValueError):
    """The input is incomplete, modified, or inconsistent with this release."""


def require(ok, message):
    if not ok:
        raise BenchmarkError(message)


def digest(value):
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def identity(prefix, *items):
    return prefix + digest(json.dumps(items, ensure_ascii=False, separators=(",", ":")))


def pinned_bytes(path, expected):
    require(path.is_file(), f"Missing frozen file {path}")
    payload = path.read_bytes()
    actual = digest(payload)
    require(actual == expected, f"SHA-256 mismatch for {path}: expected {expected}, got {actual}")
    return payload


def read_csv(payload, name):
    require(payload.endswith(b"\r\n"), f"{name}: expected CRLF record terminator")
    with io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames == HEADERS[name], f"{name}: exact ordered CSV header mismatch")
        rows = list(reader)
    require(all(None not in row and None not in row.values() for row in rows), f"{name}: malformed CSV row")
    return rows


@dataclass(frozen=True)
class Sample:
    record_id: str
    branch: str
    row: dict
    input_text: str
    input_sha256: str
    weight: Fraction

    @property
    def label_id(self):
        return LABELS[self.row["original_gold_label"]]

    @property
    def pair_id(self):
        return self.row[PAIR]


@dataclass(frozen=True)
class Benchmark:
    root: Path
    hashes: dict
    samples: tuple
    strata: tuple


def integer(value, where, minimum=1):
    require(isinstance(value, str) and re.fullmatch(r"0|[1-9][0-9]*", value),
            f"{where}: expected integer, got {value!r}")
    result = int(value)
    require(result >= minimum, f"{where}: integer below {minimum}")
    return result


def weight(row, denominator, where):
    a, b = (integer(row[k], f"{where}/{k}") for k in WEIGHTS)
    require((a, b) == (1, denominator), f"{where}: weight must be exactly 1/{denominator}, got {a}/{b}")
    return Fraction(a, b)


def validate_rows(clean, perturbed, cohort):
    """Validate joins, original-byte witnesses and rational weights. No selection."""
    by_pair, sources = {}, {}
    spans, alternatives = {}, {}
    for row in cohort:
        pair, source, track = row[PAIR], row["source_id"], row["track_id"]
        gold, canonical = row["original_gold_label"], row["final_canonical"]
        require(row["benchmark_version"] == VERSION, f"{pair}: unexpected benchmark version")
        require(re.fullmatch(r"test_[0-9]{6}", source) and track in TRACKS and gold in LABELS,
                f"{pair}: invalid source/track/original label {source!r}/{track!r}/{gold!r}")
        require(pair == identity("part1v2src_", source, track) and pair not in by_pair,
                f"{pair}: duplicate or mismatched cohort identity")
        ref = (canonical, gold, row["raw_text_sha256_utf8"])
        require(ref == sources.setdefault(source, ref), f"{source}: cross-track Final/label/Raw hash mismatch")
        require(canonical.strip() and digest(canonical) == row["final_canonical_sha256_utf8"],
                f"{pair}: invalid Final Canonical or text hash")
        require(row["admission_status"] == "FROZEN_RULE_TECHNICALLY_ADMITTED"
                and row["gold_label_basis"] == BASIS and row["human_occurrence_approved"] == "false"
                and row["position_rank"] == "1" and row["position_id"],
                f"{pair}: unexpected admission, position, or label basis")
        a, b = (integer(row[k], f"{pair}/{k}", minimum=0) for k in ("start_char", "end_char"))
        require(a < b <= len(canonical) and canonical[a:b] == row["exact_target_text"],
                f"{pair}: original code-point span differs")
        values = json.loads(row["frozen_technical_alternatives_json"])
        m = integer(row["distinct_variant_count"], pair)
        require(isinstance(values, list) and all(isinstance(x, str) for x in values) and len(set(values)) == len(values) == m,
                f"{pair}: invalid frozen alternative set")
        alternatives[pair], spans[pair], by_pair[pair] = set(values), (a, b, m), row

    def matching(row):
        pair = row[PAIR]
        require(pair in by_pair and all(row[k] == by_pair[pair][k] for k in COMMON),
                f"{pair}: row does not match exact cohort metadata/version")
        return pair

    samples, ids, clean_pairs = [], set(), set()
    for row in clean:
        pair = matching(row)
        t = row["model_input_text"]
        require(pair not in clean_pairs and t == row["final_canonical"]
                and digest(t) == row["model_input_sha256_utf8"], f"{pair}: duplicate or inconsistent clean row")
        samples.append(Sample(pair, "CLEAN", row, t, row["model_input_sha256_utf8"], weight(row, 1, pair)))
        clean_pairs.add(pair)
        ids.add(pair)

    observed, total = defaultdict(set), defaultdict(Fraction)
    for row in perturbed:
        pair = matching(row)
        vid, t, literal = row["variant_id"], row["perturbed_sentence"], row["exact_replacement"]
        vid_expected = identity("part1v2_", row["source_id"], row["track_id"], row["position_id"],
                                row["final_canonical_sha256_utf8"], literal)
        require(vid == vid_expected and vid not in ids, f"{pair}/{vid}: duplicate or mismatched variant identity")
        a, b, m = spans[pair]
        original = row["final_canonical"]
        require(literal in alternatives[pair] and literal not in observed[pair] and t.strip()
                and t != original and t[:a] == original[:a] and t[a:a+len(literal)] == literal
                and t[a+len(literal):] == original[b:]
                and digest(t) == row["perturbed_sentence_sha256_utf8"], f"{pair}/{vid}: inconsistent frozen variant")
        w = weight(row, m, vid)
        samples.append(Sample(vid, "PERTURBED", row, t, row["perturbed_sentence_sha256_utf8"], w))
        observed[pair].add(literal)
        total[pair] += w
        ids.add(vid)

    require(bool(by_pair) and clean_pairs == by_pair.keys() == observed.keys(), "Clean/perturbed/cohort populations differ")
    for pair in by_pair:
        require(observed[pair] == alternatives[pair] and total[pair] == 1,
                f"{pair}: missing variants or total weight differs from 1")
    return tuple(samples)


def manifest_contract(manifest):
    require(manifest.get("schema_version") == "1.0" and manifest.get("benchmark_version") == VERSION
            and manifest.get("status") == STATUS, "Unsupported freeze manifest schema/version/status")
    require(manifest["csv"]["encoding"] == "UTF-8" and manifest["csv"]["line_terminator"] == "CRLF"
            and manifest["human_occurrence_approval"] is False and set(manifest["artifacts"]) == FILES,
            "Unexpected CSV authority or freeze release inventory")


def strata_contract(manifest, samples, reserves):
    by_stratum = {(t, l): Counter() for t in TRACKS for l in LABELS}
    multiplicity = defaultdict(Counter)
    active = set()
    for s in samples:
        row = s.row
        st = row["track_id"], row["original_gold_label"]
        count = by_stratum[st]
        reserve = row["original_assignment"] == "RESERVE"
        require(row["original_assignment"] in ("MAIN", "RESERVE"), f"{s.record_id}: unknown source assignment")
        if s.branch == "CLEAN":
            count["final_clean"] += 1
            multiplicity[st][row["distinct_variant_count"]] += 1
            if reserve:
                active.add((*st, row["source_id"], row["effective_main_slot_rank"], row["displaced_main_source_id"]))
        else:
            count["final_perturbed"] += 1
            count["activated_reserve_variants"] += reserve
    ledger_active = []
    for r in reserves:
        st = r["track_id"], r["label"]
        require(st in by_stratum, f"Invalid reserve stratum {st}")
        if r["outcome"] == "ACTIVATED_RESERVE":
            by_stratum[st]["reserve_activated"] += 1
            by_stratum[st]["main_technical_no"] += 1
            ledger_active.append((*st, r["reserve_source_id"], r["effective_main_slot_rank"], r["displaced_main_source_id"]))
        else:
            require(r["outcome"] == "SKIPPED_RESERVE_TECHNICAL_NO", f"Unknown ledger outcome {r['outcome']}")
            by_stratum[st]["reserve_no_skipped"] += 1
    require(len(ledger_active) == len(active) == 44 and set(ledger_active) == active, "Activated reserve ledger mismatch")
    strata = []
    for row in manifest["strata"]:
        st = row["track_id"], row["label"]
        want = by_stratum.pop(st, None)
        require(want is not None and want["final_clean"] == 150, f"Unexpected quota or duplicate/unknown stratum {st}")
        require(all(row[k] == want[k] for k in (
            "final_clean", "final_perturbed", "activated_reserve_variants", "reserve_activated",
            "main_technical_no", "reserve_no_skipped",
        )), f"{st}: frozen stratum census mismatch")
        strata.append({**row, "variant_multiplicity_histogram": dict(multiplicity[st])})
    require(not by_stratum, f"Missing strata {list(by_stratum)}")
    return tuple(strata)


def load_official(root):
    """Accept the official byte pins even when the directory has been relocated."""
    root = Path(root).resolve()
    manifest = json.loads(pinned_bytes(root / MANIFEST, OFFICIAL_MANIFEST_SHA256))
    manifest_contract(manifest)
    hashes = {MANIFEST: OFFICIAL_MANIFEST_SHA256}
    tables = {}
    for name in sorted(FILES):
        ref = manifest["artifacts"][name]
        payload = pinned_bytes(root / name, ref["sha256"])
        hashes[name] = ref["sha256"]
        if name in CSV_COUNTS:
            rows = read_csv(payload, name)
            require(len(rows) == ref["rows"] == CSV_COUNTS[name], f"{name}: official row count mismatch")
            tables[name] = rows
        if name == QA:
            qa = json.loads(payload)
    flags = qa["mandatory_qa"]
    require(qa["version"] == VERSION and qa["status"] == STATUS and not qa["blockers"]
            and flags and all(x is True for x in flags.values()) and qa["strata"] == manifest["strata"]
            and all(qa["output_artifacts"][n] == {"sha256": hashes[n], "rows": c} for n, c in CSV_COUNTS.items()),
            "Freeze QA failed or differs from the manifest")
    samples = validate_rows(tables[CLEAN], tables[PERTURBED], tables[COHORT])
    return Benchmark(root, hashes, samples, strata_contract(manifest, samples, tables[RESERVES]))
