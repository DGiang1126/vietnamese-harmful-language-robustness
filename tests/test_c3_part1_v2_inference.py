"""Part1-v2 reader, metrics and C1 authorization regression tests."""
from collections import Counter
import csv
from fractions import Fraction
import io
import json
import random
from types import SimpleNamespace

import pytest

from scripts import c3_part1_v2_inference as runner
from src.data import c3_part1_v2_frozen as frozen
from src.evaluation.c3_part1_v2_metrics import score
from src.models import c3_part1_v2_authority as authority
from src.models.c3_frozen_inference import InferenceError, MODEL_IDS


@pytest.fixture
def tables():
    clean, perturbed, cohort = [], [], []
    original = "Mo\u0323̂t,\r\ncâu."
    choices = (["Một", "Mọt"], ["Một"], ["Mọt"])
    for i, (label, variants) in enumerate(zip(frozen.LABELS, choices, strict=True)):
        sid = f"test_{i+1:06d}"
        track = frozen.TRACKS[0]
        source = {k: "" for k in frozen.COMMON}
        source.update({"benchmark_version": frozen.VERSION, frozen.PAIR: frozen.identity("part1v2src_", sid, track),
                       "source_id": sid, "track_id": track, "original_gold_label": label,
                       "gold_label_basis": frozen.BASIS, "final_canonical": original,
                       "final_canonical_sha256_utf8": frozen.digest(original), "raw_text_sha256_utf8": frozen.digest(original),
                       "position_id": f"pos_{i+1}", "position_rank": "1", "start_char": "0", "end_char": str(original.index(",")),
                       "exact_target_text": original[:original.index(",")], "distinct_variant_count": str(len(variants)),
                       "admission_status": "FROZEN_RULE_TECHNICALLY_ADMITTED", "human_occurrence_approved": "false",
                       "original_assignment": "MAIN"})
        cohort.append({**source, "frozen_technical_alternatives_json": json.dumps(variants, ensure_ascii=False)})
        clean.append({**source, "model_input_text": original, "model_input_sha256_utf8": frozen.digest(original),
                      "weight_numerator": "1", "weight_denominator": "1"})
        for literal in variants:
            text = literal + original[original.index(","):]
            vid = frozen.identity("part1v2_", sid, track, source["position_id"], source["final_canonical_sha256_utf8"], literal)
            perturbed.append({**source, "variant_id": vid, "exact_replacement": literal, "perturbed_sentence": text,
                              "perturbed_sentence_sha256_utf8": frozen.digest(text), "weight_numerator": "1",
                              "weight_denominator": str(len(variants))})
    return clean, perturbed, cohort


def test_exact_input_and_declared_weights(tables):
    clean, perturbed, _ = tables
    samples = frozen.validate_rows(*tables)
    assert len(samples) == 7
    assert len({s.record_id for s in samples}) == 7
    assert len({s.input_text for s in samples}) == 3
    assert [s.input_text for s in samples] == [r["model_input_text"] for r in clean] + [r["perturbed_sentence"] for r in perturbed]
    assert all("\r\n" in s.input_text for s in samples)
    for branch in ("CLEAN", "PERTURBED"):
        totals = Counter()
        for s in samples:
            if s.branch == branch:
                totals[s.pair_id] += s.weight
        assert len(totals) == 3
        assert set(totals.values()) == {Fraction(1)}


def golden_predictions(samples):
    values = [1, 1, 2, 0, 1, 1, 2]
    return [runner.prediction(s, "PhoBERT", {"pred_label_id": p}, "SYNTHETIC_FIXTURE")
            for s, p in zip(samples, values, strict=True)]


def test_golden_weighted_metrics_and_shuffle_invariance(tables):
    samples = frozen.validate_rows(*tables)
    predictions = golden_predictions(samples)
    actual = score(samples, predictions, ("PhoBERT",))
    r, = actual
    assert r["clean"]["confusion_matrix"] == [[0, 1, 0], [0, 1, 0], [0, 0, 1]]
    assert r["perturbed_source_balanced"]["confusion_matrix"] == [[.5, .5, 0], [0, 1, 0], [0, 0, 1]]
    assert r["clean"]["macro_f1"] == pytest.approx(Fraction(5, 9))
    assert r["perturbed_source_balanced"]["macro_f1"] == pytest.approx(Fraction(37, 45))
    assert r["robustness_drop"] == pytest.approx(-Fraction(4, 15))
    assert r["delta_macro_f1"] == -r["robustness_drop"]
    assert r["prediction_flip_rate"] == pytest.approx(Fraction(1, 6))
    assert r["clean_correct_source_count"] == 2
    assert r["clean_correct_to_perturbed_incorrect_rate"] == 0.0
    rng = random.Random(20261115)
    a, b = list(samples), list(predictions)
    rng.shuffle(a)
    rng.shuffle(b)
    assert score(a, b, ("PhoBERT",)) == actual


def test_fixed_classes_and_conditional_denominator(tables):
    samples = [s for s in frozen.validate_rows(*tables) if s.label_id == 0]
    predictions = [runner.prediction(s, "PhoBERT", {"pred_label_id": 1 if s.branch == "CLEAN" else 0}, "SYNTHETIC_FIXTURE")
                   for s in samples]
    r, = score(samples, predictions, ("PhoBERT",))
    assert len(r["clean"]["per_class"]) == 3
    assert r["perturbed_source_balanced"]["macro_f1"] == pytest.approx(1/3)
    assert r["clean"]["per_class"][2]["f1"] == 0
    assert r["clean_correct_source_count"] == 0
    assert r["clean_correct_to_perturbed_incorrect_rate"] is None


def test_weighted_clean_correct_transition(tables):
    samples = [s for s in frozen.validate_rows(*tables) if s.label_id == 0]
    ps = [runner.prediction(s, "PhoBERT", {"pred_label_id": k}, "SYNTHETIC_FIXTURE")
          for s, k in zip(samples, (0, 1, 0), strict=True)]
    r, = score(samples, ps, ("PhoBERT",))
    assert r["clean_correct_source_count"] == 1
    assert r["clean_correct_to_perturbed_incorrect_rate"] == .5


@pytest.mark.parametrize("table_index", [0, 1, 2])
@pytest.mark.parametrize("duplicate", [True, False])
def test_missing_or_duplicate_benchmark_rows(tables, table_index, duplicate):
    rows = tables[table_index]
    if duplicate:
        rows.append(dict(rows[0]))
    else:
        rows.pop(0)
    with pytest.raises(frozen.BenchmarkError):
        frozen.validate_rows(*tables)


@pytest.mark.parametrize("change", [
    {"original_gold_label": "TOXIC"}, {"benchmark_version": "part1-v1"},
    {"weight_numerator": "1.0"}, {"weight_denominator": "NaN"}, {"weight_denominator": "inf"},
    {"weight_denominator": "0"}, {"weight_denominator": "3"}, {"weight_numerator": "-1"},
])
def test_wrong_row_version_label_or_weights(tables, change):
    tables[1][0].update(change)
    with pytest.raises(frozen.BenchmarkError):
        frozen.validate_rows(*tables)


def test_cross_source_pairing_rejected(tables):
    clean, perturbed, _ = tables
    perturbed[0][frozen.PAIR] = clean[1][frozen.PAIR]
    with pytest.raises(frozen.BenchmarkError, match="cohort metadata"):
        frozen.validate_rows(*tables)


def test_bad_gold_label_rejected_in_cohort(tables):
    tables[2][0]["original_gold_label"] = "2"
    with pytest.raises(frozen.BenchmarkError, match="original label"):
        frozen.validate_rows(*tables)


@pytest.mark.parametrize("change", ["missing", "duplicate", "unexpected", "text", "text_hash", "label", "pair", "weight"])
def test_prediction_integrity(tables, change):
    samples = frozen.validate_rows(*tables)
    ps = golden_predictions(samples)
    if change == "missing":
        ps.pop()
    elif change == "duplicate":
        ps.append(ps[0])
    elif change == "unexpected":
        ps[0]["record_id"] = "new"
    elif change == "text":
        ps[0]["input_text"] += " "
    elif change == "text_hash":
        ps[0]["input_sha256"] = "changed"
    elif change == "pair":
        ps[0][frozen.PAIR] = ps[1][frozen.PAIR]
    elif change == "weight":
        ps[0]["weight_denominator"] = float("nan")
    else:
        ps[0]["pred_label_id"] = 3
    with pytest.raises(ValueError):
        score(samples, ps, ("PhoBERT",))


def test_missing_and_tampered_manifest(tmp_path):
    with pytest.raises(frozen.BenchmarkError, match="Missing frozen file"):
        frozen.load_official(tmp_path)
    (tmp_path / frozen.MANIFEST).write_bytes(b"{}")
    with pytest.raises(frozen.BenchmarkError, match="SHA-256 mismatch"):
        frozen.load_official(tmp_path)


def test_pinned_companion_file_tampering(tmp_path, monkeypatch):
    candidate = min(frozen.FILES)
    payload = b"expected bytes"
    m = {"schema_version": "1.0", "benchmark_version": frozen.VERSION, "status": frozen.STATUS,
         "csv": {"encoding": "UTF-8", "line_terminator": "CRLF"}, "human_occurrence_approval": False,
         "artifacts": {n: {"sha256": frozen.digest(payload)} for n in frozen.FILES}}
    raw = json.dumps(m).encode()
    (tmp_path / frozen.MANIFEST).write_bytes(raw)
    monkeypatch.setattr(frozen, "OFFICIAL_MANIFEST_SHA256", frozen.digest(raw))
    (tmp_path / candidate).write_bytes(payload + b"!")
    with pytest.raises(frozen.BenchmarkError, match="SHA-256 mismatch"):
        frozen.load_official(tmp_path)


@pytest.mark.parametrize("key, value", [("schema_version", "2.0"), ("benchmark_version", "part1-v1"), ("status", "PENDING")])
def test_exact_manifest_guards(key, value):
    m = {"schema_version": "1.0", "benchmark_version": frozen.VERSION, "status": frozen.STATUS}
    m[key] = value
    with pytest.raises(frozen.BenchmarkError, match="Unsupported"):
        frozen.manifest_contract(m)


def test_strict_header_and_exact_embedded_crlf(tables):
    row = tables[0][0]
    result = io.StringIO(newline="")
    w = csv.DictWriter(result, fieldnames=frozen.HEADERS[frozen.CLEAN], lineterminator="\r\n")
    w.writeheader()
    w.writerow(row)
    payload = result.getvalue().encode("utf-8")
    assert frozen.read_csv(payload, frozen.CLEAN) == [row]
    with pytest.raises(frozen.BenchmarkError, match="header"):
        frozen.read_csv(payload.replace(b"model_input_text", b"canonical_text", 1), frozen.CLEAN)


@pytest.fixture
def model_authority(tmp_path, monkeypatch):
    path = tmp_path / "approved.json"
    p = tmp_path / "snapshot.json"
    e = tmp_path / "train-time.txt"
    p.write_text("{}", encoding="utf-8")
    e.write_text("test fixture only", encoding="utf-8")
    spec = {"input_contract": authority.RAW_CONTRACT, "external_segmentation": "NONE",
            "max_length": 128, "truncation": True, "padding": "DYNAMIC_BATCH", "use_fast": False,
            "tokenizer_class": "TestTokenizer", "component_sha256": {"weights": "mock"},
            "train_time_input_evidence": {"path": e.name, "sha256": frozen.digest(e.read_bytes())}}
    a = {"schema_version": authority.AUTHORITY_VERSION, "benchmark_version": frozen.VERSION,
         "benchmark_manifest_sha256": frozen.OFFICIAL_MANIFEST_SHA256, "owner": "Giang", "decision": "APPROVED",
         "approved_modes": ["real-smoke"], "checkpoint_manifest": {"path": p.name, "sha256": frozen.digest(p.read_bytes())},
         "runtime_packages": dict.fromkeys(authority.PACKAGES, "test"),
         "models": {m: dict(spec) for m in MODEL_IDS}}
    monkeypatch.setattr(authority, "version", lambda _: "test")
    monkeypatch.setattr(authority, "verify_checkpoint", lambda *args: (tmp_path, {
        "checkpoint_sha256_manifest": frozen.digest(p.read_bytes()), "component_hashes": {"weights": "mock"}
    }))

    def check(mode="real-smoke"):
        path.write_text(json.dumps(a), encoding="utf-8")
        return authority.load_authority(path, frozen.digest(path.read_bytes()), mode, tmp_path)

    return a, check


def test_separate_owner_smoke_and_full_modes(model_authority):
    _, check = model_authority
    assert set(check()[4]) == set(MODEL_IDS)
    with pytest.raises(InferenceError, match="Giang approval for full"):
        check("full")


def test_unknown_phobert_segmentation_is_blocked(model_authority):
    a, check = model_authority
    a["models"]["PhoBERT"]["external_segmentation"] = "UNKNOWN"
    with pytest.raises(InferenceError, match="PhoBERT.*input contract"):
        check()


def test_checkpoint_pins_must_match_owner_record(model_authority):
    a, check = model_authority
    a["models"]["XLM-R"]["component_sha256"] = {}
    with pytest.raises(InferenceError, match="checkpoint components"):
        check()


def test_tokenizer_class_and_fast_setting_are_verified():
    class Tokenizer:
        is_fast = False

    classifier = SimpleNamespace(tokenizer=Tokenizer())
    authority.verify_tokenizer(classifier, "PhoBERT", {"tokenizer_class": "Tokenizer", "use_fast": False})
    with pytest.raises(InferenceError, match="loaded tokenizer"):
        authority.verify_tokenizer(classifier, "PhoBERT", {"tokenizer_class": "Tokenizer", "use_fast": True})


def test_real_driver_pins_input_and_tokenizer_with_test_double(model_authority, tables, monkeypatch):
    import sys

    _, get_authority = model_authority
    accepted = get_authority()
    samples = frozen.validate_rows(*tables)
    calls = []
    torch = SimpleNamespace(use_deterministic_algorithms=lambda _: None, get_num_threads=lambda: 1,
                            are_deterministic_algorithms_enabled=lambda: True,
                            backends=SimpleNamespace(cudnn=SimpleNamespace(benchmark=True)))
    monkeypatch.setitem(sys.modules, "torch", torch)

    class TestTokenizer:
        is_fast = False

    class TestClassifier:
        def __init__(self, manifest, model, **kwargs):
            assert manifest == accepted[2] and kwargs["frozen_root"] == accepted[3]
            assert kwargs["use_fast"] is False and kwargs["max_length"] == 128
            self.provenance = accepted[4][model]
            self.tokenizer = TestTokenizer()

        def predict(self, texts):
            calls.append(list(texts))
            return [{"pred_label_id": 0, "logit_0": 1.0, "logit_1": 0.0, "logit_2": 0.0} for _ in texts]

    monkeypatch.setattr(runner, "FrozenClassifier", TestClassifier)
    results, evidence = runner.classifier_predictions(SimpleNamespace(device="cpu", batch_size=2), samples, accepted)
    assert calls == [[s.input_text for s in samples]] * 3
    assert len(results) == 21 and Counter(r["model_id"] for r in results) == dict.fromkeys(MODEL_IDS, 7)
    assert all(r["input_sha256"] == frozen.digest(r["input_text"]) for r in results)
    assert all(not e["tokenizer_is_fast"] for e in evidence.values())
