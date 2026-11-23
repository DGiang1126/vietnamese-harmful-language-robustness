"""CPU-only checks for Final TEST adapters on disposable synthetic rows."""
from types import SimpleNamespace

import pytest

from scripts import c5_final_test as runner
from src.evaluation import c5_final_test_inputs as inputs, c5_final_test_scoring as scoring


def test_original_duplicate_rows_contribute_with_original_multiplicity():
    samples = [{"gold_label_id": 0, "input_text": "x"}, {"gold_label_id": 0, "input_text": "x"}, {"gold_label_id": 1, "input_text": "y"}]
    metrics = scoring.original_scores(samples, [0, 1, 1])
    assert metrics["confusion_matrix"] == [[1, 1, 0], [0, 1, 0], [0, 0, 0]]
    assert metrics["accuracy"] == pytest.approx(2 / 3)
    assert metrics["weighted_f1"] == pytest.approx(2 / 3)
    assert metrics["macro_f1"] == pytest.approx(4 / 9)


def test_two_ways_to_report_signed_delta_and_missing_flip_rate():
    rows = []
    for name, macro, drop in (("C1", .6, .2), ("C5_A", .5, .1), ("C5_B", .7, -.1)):
        rows.extend([(name, "XLM-R", "Original TEST", "all", "macro_f1", macro),
                     (name, "XLM-R", "C3 Part2", "test_condition", "robustness_drop_k3", drop),
                     (name, "XLM-R", "C3 Part2", "test_condition", "prediction_flip_rate_k3", None)])
    delta = list(scoring.comparisons(rows))
    assert delta[0][-3:] == (pytest.approx(-.1), pytest.approx(.1), None)
    assert delta[1][-3:] == (pytest.approx(-.1), None, pytest.approx(.1))
    assert delta[2][-3:] == (None, None, None)
    assert delta[7][-3:] == (pytest.approx(-.2), None, pytest.approx(.2))


def test_completed_prediction_resume_checks_hash_and_frozen_lineage(tmp_path):
    samples = [{"source_row_index": i, "gold_label_id": 0, "input_text": "duplicate", "input_sha256": "text-pin"} for i in range(2)]
    data = {"samples": {"original": samples}}
    pub = {"C5_A": {"PhoBERT": {"receipt_sha256": "receipt-pin"}}}
    context = {"synthetic": True}
    calls = []

    def predict(texts):
        calls.extend(texts)
        return [{"pred_label_id": 0, "logit_0": 1, "logit_1": 0, "logit_2": 0} for _ in texts]

    classifier = SimpleNamespace(torch=SimpleNamespace(use_deterministic_algorithms=lambda x: None), predict=predict)
    runner.write_shard(tmp_path, context, data, pub, "C5_A", "PhoBERT", "original", classifier)
    path = runner.shard_path(tmp_path, "C5_A", "PhoBERT", "original") / "predictions.jsonl"
    original_bytes = path.read_bytes()
    for _ in range(2):
        rows, _ = runner.verify_shard(tmp_path, context, data, pub, "C5_A", "PhoBERT", "original")
        assert [r["source_row_index"] for r in rows] == [0, 1]
    assert calls == ["duplicate", "duplicate"] and path.read_bytes() == original_bytes
    with pytest.raises(ValueError, match="pins differ"):
        runner.verify_shard(tmp_path, {"synthetic": False}, data, pub, "C5_A", "PhoBERT", "original")
    path.write_bytes(original_bytes.replace(b"duplicate", b"different", 1))
    with pytest.raises(ValueError, match="pins differ"):
        runner.verify_shard(tmp_path, context, data, pub, "C5_A", "PhoBERT", "original")


def test_checkpoint_selection_is_first_best_on_dev_and_requires_matching_weights():
    epochs = [{"step": 2, "eval_macro_f1": .7}, {"step": 4, "eval_macro_f1": .7}]
    identity = {"planned_steps": 4, "steps_per_epoch": 2}
    data = {"epochs": epochs, "selected": epochs[0], "selected_weight_sha256": "best-pin"}
    assert inputs.selection(data, identity, "best-pin")["step"] == 2
    with pytest.raises(ValueError, match="Original DEV best"):
        inputs.selection({**data, "selected": epochs[1]}, identity, "best-pin")
    with pytest.raises(ValueError, match="Original DEV best"):
        inputs.selection(data, identity, "wrong-pin")
