"""Pure matched-quartet scoring for the frozen C3 Part2 K123 design.

Public API
----------
score(benchmark, predictions, *, expected_model_ids=MODEL_IDS) -> dict
    Consume the actual reader Benchmark/Sample API and an iterable of prediction
    mappings. Require complete coverage of every benchmark record by every
    explicitly expected model. The default expects PhoBERT, ViSoBERT and XLM-R.
    Synthetic tests may supply other explicit, unique model IDs. Invalid input
    raises EvaluationError. Neither input is mutated and no files are opened.

Prediction schema
-----------------
Required fields are model_id, package_id, record_id, input_sha256,
pred_label_id, logit_0, logit_1 and logit_2. IDs/hashes are exact strings.
pred_label_id is a Python/JSON integer in {0,1,2}, excluding booleans. Logits are
finite real numbers, excluding booleans and numeric strings. Ties select the
smallest label ID. The key is (model_id, package_id, record_id).

Optional duplicated lineage fields may be any Sample field, record_key,
quartet_key, or a column in Sample.raw_row. Sample fields take precedence over
raw CSV aliases and use their normalized types. Fractions accept Fraction or
their canonical rational string, tuples accept tuples or JSON arrays, and raw
CSV fields retain exact strings. raw_row accepts the complete string mapping.
Every supplied lineage value must agree with the Sample. Unknown fields are
rejected. Runtime provenance can be stored in a separate future run manifest.

Definitions and output
----------------------
Each results entry covers one model and one condition, with four levels and
three comparisons. Confusion matrices use gold rows and predicted columns in
fixed order CLEAN=0, OFFENSIVE=1, HATE=2. Every source has unit weight at each k.
For class c, precision=TP/(TP+FP), recall=TP/(TP+FN), F1=2TP/(2TP+FP+FN).
Their zero-denominator values are zero. Macro-F1 is the mean of all three F1s.

For k=1,2,3, robustness_drop = F1(k0) - F1(k), including negative values.
prediction_flip_rate = count(pred(k) != pred(k0)) / matched_source_count.
clean_correct_to_perturbed_incorrect_rate = count(pred(k0)==gold and
pred(k)!=gold) / count(pred(k0)==gold). A zero denominator returns None with
reason NO_CLEAN_CORRECT_SOURCES. Numerators and denominators are reported.

Severity diagnostics report an E histogram, the exact Fraction(k,E) histogram,
and exact minimum/maximum/mean as canonical rational strings. K123 levels and
actual source-specific coverage are retained. Results are JSON-compatible,
sorted by model and condition, and have no pooled cross-condition score.
This function performs numerical evaluation without establishing model-run
authority or official experiment status.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import fields
from fractions import Fraction
import hashlib
import math
from numbers import Real

from src.data.c3_part2_frozen import Benchmark, LABELS, Sample
from src.evaluation.c3_source_balanced_metrics import EvaluationError, confusion_metrics
from src.models.c3_frozen_inference import MODEL_IDS


SCHEMA_VERSION = "c3-part2-severity-metrics-v1"
REQUIRED_FIELDS = frozenset(("model_id", "package_id", "record_id", "input_sha256", "pred_label_id",
                             "logit_0", "logit_1", "logit_2"))
SAMPLE_FIELDS = frozenset(field.name for field in fields(Sample))


def _require(ok, message):
    if not ok:
        raise EvaluationError(message)


def _label(value):
    _require(type(value) is int and value in (0, 1, 2), f"Invalid label ID {value!r}")
    return value


def _sample_index(benchmark):
    _require(isinstance(benchmark, Benchmark) and benchmark.samples, "A nonempty reader Benchmark is required")
    expected, quartets, conditions = {}, defaultdict(dict), defaultdict(list)
    natural_keys = {}
    for sample in benchmark.samples:
        _require(isinstance(sample, Sample), "Benchmark must contain reader Sample objects")
        _require(all(isinstance(value, str) and value for value in
                     (sample.package_id, sample.condition_id, sample.source_id, sample.source_profile_id, sample.record_id)),
                 "Empty or invalid sample identity")
        _require(sample.record_key not in expected, f"Duplicate benchmark record {sample.record_key}")
        _require(type(sample.k) is int and sample.k in range(4) and type(sample.severity_index) is int
                 and sample.severity_index == sample.k, "Sample severity_index/k mismatch")
        _require(type(sample.E) is int and sample.E >= 3 and isinstance(sample.severity_fraction, Fraction)
                 and sample.severity_fraction == Fraction(sample.k, sample.E), "Invalid exact sample k/E")
        gold = _label(sample.gold_label_id)
        _require(sample.original_gold_label in LABELS and LABELS[sample.original_gold_label] == gold,
                 "Sample gold-label mapping mismatch")
        _require(isinstance(sample.input_text, str)
                 and hashlib.sha256(sample.input_text.encode("utf-8")).hexdigest() == sample.input_sha256,
                 "Sample input text/hash mismatch")
        levels = quartets[sample.quartet_key]
        _require(sample.k not in levels, "Duplicate k in benchmark quartet")
        levels[sample.k] = sample
        natural = sample.package_id, sample.condition_id, sample.source_id
        _require(natural_keys.setdefault(natural, sample.quartet_key) == sample.quartet_key,
                 "Multiple quartet identities for one condition/source")
        expected[sample.record_key] = sample
        conditions[sample.condition_id].append(sample)

    for key, levels in quartets.items():
        _require(set(levels) == set(range(4)), f"Incomplete matched quartet {key}")
        baseline = levels[0]
        for sample in levels.values():
            _require((sample.condition_id, sample.source_id, sample.gold_label_id, sample.clean_text,
                      sample.canonical_sha256_utf8, sample.E, sample.selected_position_ids)
                     == (baseline.condition_id, baseline.source_id, baseline.gold_label_id, baseline.clean_text,
                         baseline.canonical_sha256_utf8, baseline.E, baseline.selected_position_ids),
                     "Quartet condition/source/label/canonical/E/selection changed")
            _require(sample.applied_position_ids == sample.selected_position_ids[:sample.k], "Sample applied prefix changed")

    # Verify every declared view, so a sliced population cannot silently pass.
    declared = {}
    for condition, samples in benchmark.by_condition.items():
        for sample in samples:
            _require(isinstance(sample, Sample) and sample.condition_id == condition,
                     "Benchmark condition view has incorrect pairing")
            _require(sample.record_key not in declared and expected.get(sample.record_key) == sample,
                     "Benchmark condition view differs from its samples")
            declared[sample.record_key] = sample
    _require(declared.keys() == expected.keys() and set(benchmark.by_condition) == set(conditions),
             "Benchmark condition coverage is incomplete")
    counts = Counter(sample.package_id for sample in benchmark.samples)
    package_ids = [package.package_id for package in benchmark.packages]
    _require(len(package_ids) == len(set(package_ids)) and set(package_ids) == set(counts),
             "Benchmark package coverage is inconsistent")
    _require(all(package.record_count == counts[package.package_id] for package in benchmark.packages),
             "Benchmark package population is incomplete")
    for condition, samples in conditions.items():
        _require(len({sample.package_id for sample in samples}) == 1, f"Condition spans multiple packages: {condition}")
        samples.sort(key=lambda sample: (sample.source_id, sample.source_profile_id, sample.k))
    return expected, quartets, conditions


def _lineage_equal(value, expected):
    if isinstance(expected, Fraction):
        return (isinstance(value, Fraction) and value == expected) or (isinstance(value, str) and value == str(expected))
    if isinstance(expected, tuple):
        return isinstance(value, (tuple, list)) and tuple(value) == expected
    if isinstance(expected, Mapping):
        return isinstance(value, Mapping) and dict(value) == dict(expected)
    return type(value) is type(expected) and value == expected


def _predictions(predictions, expected, models):
    _require(isinstance(predictions, Iterable), "Predictions must be an iterable of mappings")
    lookup = {}
    for row in predictions:
        _require(isinstance(row, Mapping) and REQUIRED_FIELDS <= row.keys(), "Prediction has missing required fields")
        model, package, record = row["model_id"], row["package_id"], row["record_id"]
        _require(all(isinstance(value, str) and value for value in (model, package, record)), "Invalid prediction identity")
        _require(model in models, f"Unknown or unexpected model ID {model!r}")
        sample = expected.get((package, record))
        _require(sample is not None, f"Unknown prediction record {(package, record)}")
        key = model, package, record
        _require(key not in lookup, f"Duplicate model/record prediction {key}")
        _require(row["input_sha256"] == sample.input_sha256, f"{key}: wrong frozen input SHA-256")
        predicted = _label(row["pred_label_id"])
        logits = [row[f"logit_{index}"] for index in range(3)]
        try:
            valid = all(isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value) for value in logits)
        except (ValueError, OverflowError, TypeError):
            valid = False
        _require(valid, f"{key}: logits must be finite real numbers")
        _require(predicted == max(range(3), key=logits.__getitem__), f"{key}: pred_label_id disagrees with argmax")
        for name in row.keys() - REQUIRED_FIELDS:
            if name in SAMPLE_FIELDS or name in ("record_key", "quartet_key"):
                actual = getattr(sample, name)
            else:
                _require(name in sample.raw_row, f"Unknown prediction field {name!r}")
                actual = sample.raw_row[name]
            _require(_lineage_equal(row[name], actual), f"{key}: duplicated lineage mismatch for {name}")
        lookup[key] = predicted
    _require(len(lookup) == len(models) * len(expected), "Missing predictions or incomplete expected model coverage")
    return lookup


def _severity(samples):
    fractions = Counter(sample.severity_fraction for sample in samples)
    denominators = Counter(sample.E for sample in samples)
    return {
        "source_count": len(samples),
        "E_histogram": [{"E": E, "source_count": count} for E, count in sorted(denominators.items())],
        "actual_fraction_histogram": [
            {"fraction": str(value), "numerator": value.numerator, "denominator": value.denominator, "source_count": count}
            for value, count in sorted(fractions.items())
        ],
        "minimum_exact": str(min(fractions)),
        "maximum_exact": str(max(fractions)),
        "mean_exact": str(sum((sample.severity_fraction for sample in samples), Fraction()) / len(samples)),
    }


def score(benchmark, predictions, *, expected_model_ids=MODEL_IDS):
    """Return deterministic per-model/condition severity metrics and coverage."""
    _require(isinstance(expected_model_ids, Iterable) and not isinstance(expected_model_ids, (str, bytes)),
             "Expected model IDs must be a nonempty sequence")
    models = tuple(expected_model_ids)
    _require(models and all(isinstance(model, str) and model for model in models)
             and len(set(models)) == len(models), "Empty or duplicate expected model IDs")
    models = tuple(sorted(models))
    expected, quartets, conditions = _sample_index(benchmark)
    lookup = _predictions(predictions, expected, models)
    results = []
    for model in models:
        for condition in sorted(conditions):
            samples = conditions[condition]
            baseline = [sample for sample in samples if sample.k == 0]
            clean_predictions = {sample.quartet_key: lookup[(model, *sample.record_key)] for sample in baseline}
            clean_correct = sum(clean_predictions[sample.quartet_key] == sample.gold_label_id for sample in baseline)
            levels, comparisons = [], []
            for k in range(4):
                rows = [sample for sample in samples if sample.k == k]
                metrics = confusion_metrics((sample.gold_label_id, lookup[(model, *sample.record_key)], 1) for sample in rows)
                levels.append({"k": k, "source_count": len(rows), "metrics": metrics, "severity": _severity(rows)})
                if k == 0:
                    continue
                flipped = sum(lookup[(model, *sample.record_key)] != clean_predictions[sample.quartet_key] for sample in rows)
                degraded = sum(clean_predictions[sample.quartet_key] == sample.gold_label_id
                               and lookup[(model, *sample.record_key)] != sample.gold_label_id for sample in rows)
                comparisons.append({
                    "k": k,
                    "robustness_drop": levels[0]["metrics"]["macro_f1"] - metrics["macro_f1"],
                    "flipped_source_count": flipped,
                    "flip_denominator": len(baseline),
                    "prediction_flip_rate": flipped / len(baseline),
                    "clean_correct_to_perturbed_incorrect_count": degraded,
                    "clean_correct_denominator": clean_correct,
                    "clean_correct_to_perturbed_incorrect_rate": degraded / clean_correct if clean_correct else None,
                    "zero_denominator_reason": None if clean_correct else "NO_CLEAN_CORRECT_SOURCES",
                })
            results.append({"model_id": model, "condition_id": condition, "package_id": samples[0].package_id,
                            "matched_source_count": len(baseline), "clean_correct_source_count": clean_correct,
                            "levels": levels, "comparisons": comparisons})
    return {
        "schema_version": SCHEMA_VERSION,
        "label_mapping": dict(LABELS),
        "argmax_tie_break": "LOWEST_LABEL_ID",
        "model_ids": list(models),
        "condition_ids": sorted(conditions),
        "prediction_count": len(lookup),
        "matched_quartet_count": len(quartets),
        "result_group_count": len(results),
        "macro_f1_observation_count": len(results) * 4,
        "robustness_drop_count": len(results) * 3,
        "results": results,
    }
