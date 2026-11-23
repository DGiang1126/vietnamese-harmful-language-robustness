"""Final TEST tables; C3 metrics are computed by the frozen scorers."""
import csv
import io as stream_io
import math

from src.evaluation import c3_part1_v2_metrics as p1, c3_part2_metrics as p2
from src.evaluation.c3_source_balanced_metrics import confusion_metrics
from src.evaluation.c5_final_test_inputs import MODEL_IDS, logits
from src.models.c5_colab_training_io import LABELS, require


def original_scores(samples, labels):
    rows = [(r["gold_label_id"], label, 1) for r, label in zip(samples, labels, strict=True)]
    values = confusion_metrics(rows)
    matrix = [[int(n) for n in row] for row in values["confusion_matrix"]]
    f1s = {name: values["per_class"][i]["f1"] for i, name in LABELS.items()}
    return {"accuracy": sum(matrix[i][i] for i in LABELS) / len(samples), "macro_f1": values["macro_f1"],
            "weighted_f1": math.fsum(sum(matrix[i]) * f1s[name] for i, name in LABELS.items()) / len(samples),
            **{f"f1_{name}": score for name, score in f1s.items()}, "confusion_matrix": matrix}


def baseline_scores(data):
    """Reconcile frozen C1 artifacts without loading a model or changing evidence."""
    inputs, preds, reported = (data[k] for k in ("samples", "baseline_predictions", "baseline_metrics"))
    for part in ("part1", "part2"):
        for row in preds[part]:
            logits(row)
    measured = {"original": {m: original_scores(inputs["original"], preds["original"][m]) for m in MODEL_IDS},
                "part1": p1.score(inputs["part1"], preds["part1"], MODEL_IDS), "part2": p2.score(data["part2"], preds["part2"])}
    for model, scores in measured["original"].items():
        for key in ("accuracy", "macro_f1", "weighted_f1"):
            require(math.isclose(scores[key], reported["original"][model][key], rel_tol=0, abs_tol=1e-12), f"C1 Original frozen score differs: {model}/{key}")
        for name in LABELS.values():
            require(math.isclose(scores[f"f1_{name}"], reported["original"][model]["per_class"][name]["f1-score"], rel_tol=0, abs_tol=1e-12),
                    f"C1 Original frozen class F1 differs: {model}/{name}")
    require(measured["part1"] == reported["part1"] and measured["part2"] == reported["part2"], "C3 frozen prediction/scorer reconciliation differs")
    return measured


def score_c5(data, predictions):
    inputs = data["samples"]
    all_rows = lambda part: [row for model in MODEL_IDS for row in predictions[model][part]]
    return {"original": {m: original_scores(inputs["original"], [r["pred_label_id"] for r in predictions[m]["original"]]) for m in MODEL_IDS},
            "part1": p1.score(inputs["part1"], all_rows("part1"), MODEL_IDS),
            "part2": p2.score(data["part2"], all_rows("part2"))}


def flat_metrics(strategy, scores):
    for model, values in scores["original"].items():
        for name, value in values.items():
            if name != "confusion_matrix":
                yield (strategy, model, "Original TEST", "all", name, value)
    for row in scores["part1"]:
        prefix = strategy, row["model_id"], "C3 Part1", row["track_id"]
        yield (*prefix, "clean_macro_f1", row["clean"]["macro_f1"])
        yield (*prefix, "perturbed_source_balanced_macro_f1", row["perturbed_source_balanced"]["macro_f1"])
        for name in ("robustness_drop", "prediction_flip_rate", "clean_correct_to_perturbed_incorrect_rate"):
            yield (*prefix, name, row[name])
    for row in scores["part2"]["results"]:
        prefix = strategy, row["model_id"], "C3 Part2", row["condition_id"]
        for level in row["levels"]:
            yield (*prefix, f"macro_f1_k{level['k']}", level["metrics"]["macro_f1"])
        for case in row["comparisons"]:
            for name in ("robustness_drop", "prediction_flip_rate", "clean_correct_to_perturbed_incorrect_rate"):
                yield (*prefix, f"{name}_k{case['k']}", case[name])


def comparisons(rows):
    tables = {}
    for strategy, *key, value in rows:
        table = tables.setdefault(strategy, {})
        require(tuple(key) not in table, "Duplicate metric comparison row")
        table[tuple(key)] = value
    for left, right in (("C5_A", "C1"), ("C5_B", "C1"), ("C5_B", "C5_A")):
        require(tables[left].keys() == tables[right].keys(), "Comparison cohorts or metrics differ")
        for key, lhs in tables[left].items():
            rhs = tables[right][key]
            delta = lhs - rhs if lhs is not None and rhs is not None else None
            cost = -delta if delta is not None and key[1] == "Original TEST" and key[3] == "macro_f1" else None
            gain = -delta if delta is not None and key[3].startswith("robustness_drop") else None
            yield (left, right, *key, lhs, rhs, delta, cost, gain)


def csv_bytes(headers, rows):
    out = stream_io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")
