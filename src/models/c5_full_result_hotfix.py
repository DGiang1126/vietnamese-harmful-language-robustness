"""Strict JSON publication for full training results and epoch selection."""
import math
from pathlib import Path

from src.models import c5_colab_training_io as io


def json_history(history):
    """Preserve a strict JSON history and the exact kind/location of non-finites."""
    changes = []

    def visit(value, pointer):
        if isinstance(value, float) and not math.isfinite(value):
            token = "NaN" if math.isnan(value) else ("+Infinity" if value > 0 else "-Infinity")
            changes.append({"json_pointer": pointer, "original_value": token})
            return None
        if isinstance(value, dict):
            return {key: visit(item, f"{pointer}/{key.replace('~', '~0').replace('/', '~1')}") for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [visit(item, f"{pointer}/{index}") for index, item in enumerate(value)]
        return value

    return visit(history, ""), changes


def write_history(folder, history):
    strict, changes = json_history(history)
    io.write_json(folder / "history.json", strict)
    io.write_json(folder / "non_finite.json", {"schema": "c5-training-history-non-finite-v1", "encoding": "null_with_json_pointer",
                                               "count": len(changes), "values": changes})


def epoch_selection(history, global_step, best_path, best_metric, identity, epoch_count):
    epochs = [entry for entry in history if "eval_macro_f1" in entry]
    budget, per_epoch = identity["planned_steps"], identity["steps_per_epoch"]
    io.require(global_step == budget and len(epochs) == epoch_count
               and [e["step"] for e in epochs] == list(range(per_epoch, budget + 1, per_epoch)),
               "Full epoch or optimizer step budget differs from the accepted contract")
    for row in epochs:
        metric = row["eval_macro_f1"]
        io.require(type(metric) in (float, int) and math.isfinite(metric) and 0 <= metric <= 1,
                   f"Non-finite or invalid Original DEV selection metric at step {row['step']}")
        io.require(not json_history(row)[1], f"Non-finite epoch evaluation record at step {row['step']}")
    best = max(epochs, key=lambda row: row["eval_macro_f1"])
    io.require(best_metric == best["eval_macro_f1"] and Path(best_path).name == f"checkpoint-{best['step']}",
               "Original DEV first-best epoch selection mismatch")
    return epochs, best
