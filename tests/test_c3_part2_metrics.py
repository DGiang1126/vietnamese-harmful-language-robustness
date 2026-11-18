"""Independent numerical goldens and strict prediction-contract regressions."""
from collections import Counter, defaultdict
from dataclasses import replace
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import random
from types import MappingProxyType

import pytest

from src.data.c3_part2_frozen import Benchmark, Package, Sample
from src.evaluation.c3_part2_metrics import EvaluationError, score
from src.models.c3_frozen_inference import MODEL_IDS


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_benchmark(conditions=("fixture",), labels=(0, 1, 2), same_text=False):
    samples, by_condition = [], defaultdict(list)
    label_names = ("CLEAN", "OFFENSIVE", "HATE")
    for condition in conditions:
        package_id = "package-OBF" if condition.startswith("OBF_") else "package-" + condition
        for index, gold in enumerate(labels):
            source = f"test_{index + 1:06d}"
            pair = condition + "|" + source
            clean = f"canonical {source}"
            if same_text:
                clean = f"identical text for label {gold}"
            E = (3, 5, 7)[index % 3]
            selected = tuple(f"{source}-p{j}" for j in range(1, 4))
            for k in range(4):
                text = clean if k == 0 else clean + f" changed-k{k}"
                sample = Sample(
                    package_id=package_id, condition_id=condition, source_profile_id=pair, source_id=source,
                    record_id=pair + "|k" + str(k), severity_raw=("CLEAN", "LOW", "MEDIUM", "HIGH")[k],
                    severity_index=k, k=k, E=E, severity_fraction=Fraction(k, E), original_gold_label=label_names[gold],
                    gold_label_id=gold, input_column="perturbed_text", input_text=text, input_sha256=digest(text),
                    clean_text=clean, canonical_sha256_utf8=digest(clean), output_sha256_utf8=digest(text),
                    source_evidence_sha256="a" * 64, source_evidence_record=index + 2,
                    selected_position_ids=selected, applied_position_ids=selected[:k],
                    raw_row={"profile": condition, "source_rank": str(index + 1), "source_role": "MAIN",
                             "gold_label_basis": "SYNTHETIC_FIXTURE", "generation_policy_version": "SYNTHETIC_FIXTURE"},
                )
                samples.append(sample)
                by_condition[condition].append(sample)
    package_counts = Counter(sample.package_id for sample in samples)
    packages = tuple(Package(package, Path("synthetic.csv"), Path("synthetic.json"), "SYNTHETIC_FIXTURE",
                             "b" * 64, "c" * 64, count) for package, count in sorted(package_counts.items()))
    return Benchmark(Path("SYNTHETIC_FIXTURE"), packages, tuple(samples),
                     MappingProxyType({key: tuple(value) for key, value in by_condition.items()}), ())


def predictions(benchmark, choose=None, models=("synthetic",)):
    result = []
    for model in models:
        for sample in benchmark.samples:
            predicted = sample.gold_label_id if choose is None else choose(model, sample)
            logits = [-1.0, -1.0, -1.0]
            logits[predicted] = 1.0
            result.append({"model_id": model, "package_id": sample.package_id, "record_id": sample.record_id,
                           "input_sha256": sample.input_sha256, "pred_label_id": predicted,
                           "logit_0": logits[0], "logit_1": logits[1], "logit_2": logits[2]})
    return result


def by_level(values):
    def choose(model, sample):
        index = int(sample.source_id.split("_")[1]) - 1
        return values[sample.k][index]
    return choose


def reference_macro_f1(gold, predicted):
    """Independent integer/Fraction reference without production helpers."""
    per_class = []
    for label in range(3):
        tp = sum(g == label and p == label for g, p in zip(gold, predicted))
        fp = sum(g != label and p == label for g, p in zip(gold, predicted))
        fn = sum(g == label and p != label for g, p in zip(gold, predicted))
        denominator = 2 * tp + fp + fn
        per_class.append(Fraction(2 * tp, denominator) if denominator else Fraction())
    return sum(per_class, Fraction()) / 3


@pytest.fixture
def benchmark():
    return make_benchmark()


def evaluate(benchmark, rows):
    return score(benchmark, rows, expected_model_ids=("synthetic",))["results"][0]


def test_all_correct_golden(benchmark):
    result = evaluate(benchmark, predictions(benchmark))
    assert result["matched_source_count"] == 3
    assert result["clean_correct_source_count"] == 3
    for level in result["levels"]:
        assert level["metrics"]["macro_f1"] == 1
        assert level["metrics"]["confusion_matrix"] == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        assert [row["f1"] for row in level["metrics"]["per_class"]] == [1, 1, 1]
    for comparison in result["comparisons"]:
        assert comparison["robustness_drop"] == 0
        assert comparison["prediction_flip_rate"] == 0
        assert comparison["clean_correct_to_perturbed_incorrect_rate"] == 0


def test_all_class_zero_and_positive_drop_golden(benchmark):
    result = evaluate(benchmark, predictions(benchmark, lambda model, sample: sample.gold_label_id if sample.k == 0 else 0))
    assert reference_macro_f1([0, 1, 2], [0, 0, 0]) == Fraction(1, 6)
    for level in result["levels"][1:]:
        metrics = level["metrics"]
        assert metrics["macro_f1"] == pytest.approx(Fraction(1, 6))
        assert metrics["confusion_matrix"] == [[1, 0, 0], [1, 0, 0], [1, 0, 0]]
        assert metrics["per_class"][0]["precision"] == pytest.approx(Fraction(1, 3))
        assert metrics["per_class"][0]["recall"] == 1
        assert metrics["per_class"][0]["f1"] == Fraction(1, 2)
    for comparison in result["comparisons"]:
        assert comparison["robustness_drop"] == pytest.approx(Fraction(5, 6))
        assert comparison["flipped_source_count"] == 2
        assert comparison["flip_denominator"] == 3
        assert comparison["prediction_flip_rate"] == pytest.approx(Fraction(2, 3))
        assert comparison["clean_correct_to_perturbed_incorrect_count"] == 2
        assert comparison["clean_correct_denominator"] == 3
        assert comparison["clean_correct_to_perturbed_incorrect_rate"] == pytest.approx(Fraction(2, 3))


def test_negative_drop_golden(benchmark):
    result = evaluate(benchmark, predictions(benchmark, lambda model, sample: 0 if sample.k == 0 else sample.gold_label_id))
    assert result["levels"][0]["metrics"]["macro_f1"] == pytest.approx(Fraction(1, 6))
    for comparison in result["comparisons"]:
        assert comparison["robustness_drop"] == pytest.approx(-Fraction(5, 6))
        assert comparison["prediction_flip_rate"] == pytest.approx(Fraction(2, 3))
        assert comparison["clean_correct_denominator"] == 1
        assert comparison["clean_correct_to_perturbed_incorrect_rate"] == 0


def test_clean_correct_conditional_denominator_golden(benchmark):
    result = evaluate(benchmark, predictions(benchmark, by_level([[0, 0, 2], [1, 1, 2], [0, 0, 0], [0, 1, 2]])))
    comparison = result["comparisons"][0]
    assert comparison["prediction_flip_rate"] == pytest.approx(Fraction(2, 3))
    assert comparison["clean_correct_to_perturbed_incorrect_count"] == 1
    assert comparison["clean_correct_denominator"] == 2
    assert comparison["clean_correct_to_perturbed_incorrect_rate"] == Fraction(1, 2)
    assert comparison["zero_denominator_reason"] is None


def test_no_clean_correct_sources_returns_null(benchmark):
    result = evaluate(benchmark, predictions(benchmark, lambda model, sample: (sample.gold_label_id + 1) % 3 if sample.k == 0 else sample.gold_label_id))
    assert result["clean_correct_source_count"] == 0
    for comparison in result["comparisons"]:
        assert comparison["clean_correct_to_perturbed_incorrect_count"] == 0
        assert comparison["clean_correct_denominator"] == 0
        assert comparison["clean_correct_to_perturbed_incorrect_rate"] is None
        assert comparison["zero_denominator_reason"] == "NO_CLEAN_CORRECT_SOURCES"


def test_confusion_orientation_and_independent_fraction_reference():
    benchmark = make_benchmark(labels=(0, 0, 1, 1, 2, 2))
    values = [0, 1, 2, 2, 0, 2]
    result = evaluate(benchmark, predictions(benchmark, by_level([values] * 4)))
    expected = reference_macro_f1([0, 0, 1, 1, 2, 2], values)
    assert expected == Fraction(3, 10)
    for level in result["levels"]:
        metrics = level["metrics"]
        assert metrics["confusion_matrix"] == [[1, 1, 0], [0, 0, 2], [1, 0, 1]]
        assert metrics["macro_f1"] == pytest.approx(expected)
        assert metrics["per_class"][0]["f1"] == Fraction(1, 2)
        assert metrics["per_class"][2]["precision"] == pytest.approx(Fraction(1, 3))
        assert metrics["per_class"][2]["recall"] == Fraction(1, 2)
        assert metrics["per_class"][2]["f1"] == pytest.approx(Fraction(2, 5))


@pytest.mark.parametrize("mutation,message", [("unknown_record", "Unknown prediction record"),
                                              ("unknown_package", "Unknown prediction record"),
                                              ("unknown_model", "model ID"), ("duplicate", "Duplicate model/record"),
                                              ("missing", "Missing predictions"), ("hash", "SHA-256"),
                                              ("missing_field", "missing required fields"), ("unknown_field", "Unknown prediction field")])
def test_prediction_identity_and_coverage_rejections(benchmark, mutation, message):
    rows = predictions(benchmark)
    if mutation == "unknown_record":
        rows[0]["record_id"] = "unknown"
    elif mutation == "unknown_package":
        rows[0]["package_id"] = "unknown"
    elif mutation == "unknown_model":
        rows[0]["model_id"] = "unexpected"
    elif mutation == "duplicate":
        rows.append(dict(rows[0]))
    elif mutation == "missing":
        rows.pop()
    elif mutation == "hash":
        rows[0]["input_sha256"] = "0" * 64
    elif mutation == "missing_field":
        del rows[0]["logit_2"]
    else:
        rows[0]["typo_condition"] = "ignored?"
    with pytest.raises(EvaluationError, match=message):
        evaluate(benchmark, rows)


@pytest.mark.parametrize("label", [-1, 3, True, 0.0, "0", None])
def test_invalid_prediction_labels(benchmark, label):
    rows = predictions(benchmark)
    rows[0]["pred_label_id"] = label
    with pytest.raises(EvaluationError, match="label ID"):
        evaluate(benchmark, rows)


@pytest.mark.parametrize("logit", [float("nan"), float("inf"), -float("inf"), True, "1.0", None, 1 + 2j, 10 ** 1000])
def test_invalid_logits(benchmark, logit):
    rows = predictions(benchmark)
    rows[0]["logit_0"] = logit
    with pytest.raises(EvaluationError, match="finite real numbers"):
        evaluate(benchmark, rows)


def test_argmax_and_lowest_label_ties(benchmark):
    rows = predictions(benchmark)
    rows[0].update(logit_0=2, logit_1=2, logit_2=1, pred_label_id=0)
    evaluate(benchmark, rows)
    rows[0]["pred_label_id"] = 1
    with pytest.raises(EvaluationError, match="argmax"):
        evaluate(benchmark, rows)
    rows[0].update(logit_0=0, logit_1=1, logit_2=2, pred_label_id=0)
    with pytest.raises(EvaluationError, match="argmax"):
        evaluate(benchmark, rows)


@pytest.mark.parametrize("field,value", [("condition_id", "wrong"), ("source_id", "test_999999"),
                                       ("source_profile_id", "wrong"), ("gold_label_id", True), ("E", 99),
                                       ("k", 1), ("severity_index", 1), ("profile", "wrong"),
                                       ("source_rank", 1), ("input_text", "changed"), ("quartet_key", ["wrong", "pair"])])
def test_duplicated_lineage_must_match(benchmark, field, value):
    rows = predictions(benchmark)
    rows[0][field] = value
    with pytest.raises(EvaluationError, match="duplicated lineage mismatch"):
        evaluate(benchmark, rows)


def test_optional_lineage_accepts_exact_sample_and_json_views(benchmark):
    rows = predictions(benchmark)
    for row, sample in zip(rows, benchmark.samples):
        row.update(condition_id=sample.condition_id, source_id=sample.source_id,
                   severity_fraction=str(sample.severity_fraction), record_key=list(sample.record_key),
                   quartet_key=list(sample.quartet_key), raw_row=dict(sample.raw_row),
                   selected_position_ids=list(sample.selected_position_ids), gold_label_id=sample.gold_label_id,
                   k=sample.k, E=sample.E, profile=sample.raw_row["profile"])
    assert evaluate(benchmark, rows)["levels"][0]["metrics"]["macro_f1"] == 1


def test_prediction_and_benchmark_shuffle_no_mutation(benchmark):
    rows = predictions(benchmark, by_level([[0, 1, 2], [0, 0, 0], [2, 1, 1], [1, 2, 0]]))
    before = json.dumps(rows, sort_keys=True)
    expected = evaluate(benchmark, rows)
    assert json.dumps(rows, sort_keys=True) == before
    rng = random.Random(20261116)
    rng.shuffle(rows)
    samples = list(benchmark.samples)
    rng.shuffle(samples)
    changed = replace(benchmark, samples=tuple(samples))
    assert evaluate(changed, rows) == expected


def test_duplicate_input_texts_remain_independent_observations():
    benchmark = make_benchmark(labels=(0, 0, 1, 2), same_text=True)
    rows = predictions(benchmark, lambda model, sample: 1 if sample.source_id == "test_000002" else sample.gold_label_id)
    result = evaluate(benchmark, rows)
    assert len({sample.input_sha256 for sample in benchmark.samples}) == 12
    assert result["matched_source_count"] == 4
    assert result["levels"][0]["metrics"]["confusion_matrix"] == [[1, 1, 0], [0, 1, 0], [0, 0, 1]]


def test_obf_conditions_and_multiple_expected_models_stay_separate():
    conditions = ("OBF_FF_GF_SEP", "OBF_FF_GF_LEET", "OBF_FF_GF_MASK")
    benchmark = make_benchmark(conditions=conditions)
    models = ("synthetic-B", "synthetic-A")
    rows = predictions(benchmark, lambda model, sample: 0 if model == "synthetic-B" and sample.condition_id.endswith("SEP") else sample.gold_label_id, models)
    result = score(benchmark, rows, expected_model_ids=models)
    assert result["model_ids"] == ["synthetic-A", "synthetic-B"]
    assert result["matched_quartet_count"] == 9
    assert result["prediction_count"] == 72
    assert result["result_group_count"] == 6
    for group in result["results"]:
        assert group["matched_source_count"] == 3
        expected = Fraction(1, 6) if group["model_id"] == "synthetic-B" and group["condition_id"].endswith("SEP") else 1
        assert group["levels"][0]["metrics"]["macro_f1"] == pytest.approx(expected)
    assert "macro_f1" not in result


def test_default_models_and_partial_model_populations_rejected(benchmark):
    rows = predictions(benchmark, models=(MODEL_IDS[0],))
    with pytest.raises(EvaluationError, match="Missing predictions"):
        score(benchmark, rows)
    rows = predictions(benchmark, models=("A",))
    with pytest.raises(EvaluationError, match="Missing predictions"):
        score(benchmark, rows, expected_model_ids=("A", "B"))


@pytest.mark.parametrize("models", [(), ("A", "A"), ("",), "A", (None,), None])
def test_invalid_expected_model_configuration(benchmark, models):
    with pytest.raises(EvaluationError):
        score(benchmark, [], expected_model_ids=models)


def test_expected_full_result_shape_on_small_complete_fixtures():
    conditions = tuple(f"condition-{index}" for index in range(7)) + ("OBF_FF_GF_SEP", "OBF_FF_GF_LEET", "OBF_FF_GF_MASK")
    benchmark = make_benchmark(conditions=conditions)
    report = score(benchmark, predictions(benchmark, models=MODEL_IDS))
    assert report["prediction_count"] == 360
    assert report["result_group_count"] == 30
    assert report["macro_f1_observation_count"] == 120
    assert report["robustness_drop_count"] == 90
    assert len(report["condition_ids"]) == 10
    json.dumps(report, allow_nan=False)


def test_exact_fraction_diagnostics_and_high_coverage(benchmark):
    levels = evaluate(benchmark, predictions(benchmark))["levels"]
    assert levels[0]["severity"]["mean_exact"] == "0"
    low = levels[1]["severity"]
    assert low["minimum_exact"] == "1/7"
    assert low["maximum_exact"] == "1/3"
    assert low["mean_exact"] == "71/315"
    assert [item["fraction"] for item in low["actual_fraction_histogram"]] == ["1/7", "1/5", "1/3"]
    assert low["E_histogram"] == [{"E": 3, "source_count": 1}, {"E": 5, "source_count": 1}, {"E": 7, "source_count": 1}]
    high = levels[3]["severity"]
    assert high["minimum_exact"] == "3/7"
    assert high["maximum_exact"] == "1"
    assert high["mean_exact"] == "71/105"


@pytest.mark.parametrize("change", ["source", "condition", "missing_level", "duplicate_record", "condition_view", "package_count", "fraction"])
def test_corrupted_benchmark_population_or_pairing_rejected(benchmark, change):
    samples = list(benchmark.samples)
    if change == "source":
        samples[1] = replace(samples[1], source_id="test_999999")
    elif change == "condition":
        samples[1] = replace(samples[1], condition_id="other")
    elif change == "missing_level":
        samples.pop()
    elif change == "duplicate_record":
        samples.append(samples[0])
    elif change == "condition_view":
        benchmark = replace(benchmark, by_condition={"fixture": benchmark.samples[:-1]})
    elif change == "package_count":
        benchmark = replace(benchmark, packages=(replace(benchmark.packages[0], record_count=1800),))
    else:
        samples[1] = replace(samples[1], severity_fraction=Fraction(1, 99))
    changed = replace(benchmark, samples=tuple(samples))
    with pytest.raises(EvaluationError):
        evaluate(changed, predictions(changed))


def test_same_record_id_in_different_packages_is_namespaced():
    benchmark = make_benchmark(conditions=("first", "second"))
    samples = tuple(replace(sample, record_id=f"{sample.source_id}|k{sample.k}") for sample in benchmark.samples)
    views = {condition: tuple(s for s in samples if s.condition_id == condition) for condition in benchmark.by_condition}
    benchmark = replace(benchmark, samples=samples, by_condition=MappingProxyType(views))
    report = score(benchmark, predictions(benchmark), expected_model_ids=("synthetic",))
    assert len({sample.record_id for sample in samples}) == 12
    assert report["prediction_count"] == 24
    assert report["result_group_count"] == 2


@pytest.mark.parametrize("rows", [None, [None], ["not a mapping"]])
def test_invalid_prediction_containers(benchmark, rows):
    with pytest.raises(EvaluationError):
        evaluate(benchmark, rows)
