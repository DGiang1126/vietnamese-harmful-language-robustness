"""C3 smoke QA: three-label metrics from weighted confusion counts, never official C3."""
from __future__ import annotations
from collections import defaultdict
import hashlib
import json
import math
from src.data.c3_part1_builder import Part1Build, validate_input, validate_output

LABELS = {"CLEAN": 0, "OFFENSIVE": 1, "HATE": 2}
TOLERANCE = 1e-12


class EvaluationError(ValueError):
    """Reject incomplete or conflicting evidence rather than filtering it."""


def label_id(value):
    if isinstance(value, bool):
        raise EvaluationError("Boolean label is invalid")
    if isinstance(value, str) and value in LABELS:
        return LABELS[value]
    if str(value) not in {"0", "1", "2"}:
        raise EvaluationError(f"Invalid label: {value!r}")
    return int(value)


def digest_text(text):
    if not isinstance(text, str) or not text.strip():
        raise EvaluationError("Blank/non-string input text")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _identity(row):
    serialized = json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False,
                            separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def validate_benchmark(canonical, variants, manifest, approved_input, metadata):
    """Delegate frozen-position verification to existing builder (no reselection here).

    approved_input is the full, pre-builder approved CSV; needed to verify that no
    selected alternatives were omitted. Synthetic approvals are test-only.
    """
    if metadata.get("builder_version") != "c3-part1-builder-v1" or metadata.get("selection_version") != "part1-v1" or metadata.get("validation_status") != "PASS":
        raise EvaluationError("Builder metadata/version must be PASS c3-part1-builder-v1/part1-v1")
    # Match the builder's CSV coercion, without silently fixing weights or spans.
    prepared = validate_input(approved_input)
    normalized = validate_input([{k: v for k, v in r.items() if k != "variant_weight"} for r in variants])
    for row, raw in zip(normalized, variants):
        if isinstance(raw.get("variant_weight"), bool):
            raise EvaluationError("Boolean variant weight")
        try:
            w = float(raw["variant_weight"])
        except (KeyError, ValueError, TypeError) as error:
            raise EvaluationError("Missing/invalid variant weight") from error
        if not math.isfinite(w) or w <= 0:
            raise EvaluationError("Variant weights must be positive and finite")
        row["variant_weight"] = w
    manifests = []
    integer_fields = {"eligible_physical_position_count", "selected_index", "selected_start_char", "selected_end_char", "selected_variant_count"}
    for raw in manifest:
        row = dict(raw)
        for k in integer_fields:
            val = row.get(k)
            if isinstance(val, bool) or not str(val).isdigit():
                raise EvaluationError(f"Invalid manifest integer {k}")
            row[k] = int(val)
        manifests.append(row)
    validate_output(Part1Build(normalized, manifests, metadata), prepared)
    for k, count in [("input_row_count", len(prepared)), ("output_row_count", len(normalized)), ("group_count", len(manifests))]:
        if metadata.get(k) != count:
            raise EvaluationError(f"Builder metadata count mismatch: {k}")
    refs = {}
    source_refs = {}
    for raw in canonical:
        try:
            key = (raw["source_id"], raw["phenomenon"])
            text = raw["canonical_text"]
            label = label_id(raw["label"])
        except KeyError as error:
            raise EvaluationError(f"Missing canonical column {error}") from error
        if any(not isinstance(s, str) or not s.strip() or s != s.strip() or "|" in s for s in key):
            raise EvaluationError("Invalid canonical source/phenomenon")
        digest_text(text)
        if key in refs:
            raise EvaluationError("Duplicate canonical source/phenomenon")
        if key[0] in source_refs and source_refs[key[0]] != (text, label):
            raise EvaluationError("Canonical text/label conflicts across phenomena")
        refs[key] = (text, label)
        source_refs[key[0]] = (text, label)
    groups = {(r["source_id"], r["phenomenon"]) for r in normalized}
    if not refs or set(refs) != groups:
        raise EvaluationError("Canonical/perturbed source populations differ")
    grouped = defaultdict(list)
    for r in normalized:
        key = (r["source_id"], r["phenomenon"])
        if refs[key] != (r["canonical_text"], label_id(r["label"])):
            raise EvaluationError("Canonical/variant text or label mismatch")
        grouped[key].append(r)
    for rows in grouped.values():
        if len({(r["position_id"], r["start_char"], r["end_char"]) for r in rows}) != 1:
            raise EvaluationError("Multiple selected physical positions")
        if any(not math.isclose(r["variant_weight"], 1 / len(rows), rel_tol=0, abs_tol=TOLERANCE) for r in rows):
            raise EvaluationError("Weight differs from 1/n")
        if not math.isclose(math.fsum(r["variant_weight"] for r in rows), 1, rel_tol=0, abs_tol=TOLERANCE):
            raise EvaluationError("Source weights do not sum to one")
    return normalized, refs


def make_samples(canonical, variants, manifest, approved_input, metadata):
    normalized, refs = validate_benchmark(canonical, variants, manifest, approved_input, metadata)
    samples = []
    for row in canonical:
        source, phenomenon = row["source_id"], row["phenomenon"]
        text, label = refs[(source, phenomenon)]
        identity = dict(kind="CANONICAL", source_id=source, phenomenon=phenomenon)
        samples.append({**row, "sample_kind": "CANONICAL", "sample_id": _identity(identity),
                        "input_text": text, "input_text_sha256": digest_text(text),
                        "gold_label_id": label, "position_id": "", "variant_weight": 1.0,
                        "selection_version": "part1-v1"})
    for row in normalized:
        identity = {k: row.get(k, "") for k in ("source_id", "phenomenon", "position_id", "start_char", "end_char", "subtype", "variant")}
        identity["kind"] = "PERTURBED"
        text = row["generated_variant_sentence"]
        samples.append({**row, "sample_kind": "PERTURBED", "sample_id": _identity(identity),
                        "input_text": text, "input_text_sha256": digest_text(text),
                        "gold_label_id": label_id(row["label"]), "selection_version": "part1-v1"})
    if len({r["sample_id"] for r in samples}) != len(samples):
        raise EvaluationError("Duplicate sample ID")
    return samples


def confusion_metrics(rows):
    """rows=(gold,pred,weight); fixed three classes, zero denominator F1=0."""
    buckets = [[[] for _ in range(3)] for _ in range(3)]
    for gold, pred, weight in rows:
        gold, pred = label_id(gold), label_id(pred)
        if isinstance(weight, bool):
            raise EvaluationError("Boolean weight")
        weight = float(weight)
        if not math.isfinite(weight) or weight <= 0:
            raise EvaluationError("Nonpositive/nonfinite weight")
        buckets[gold][pred].append(weight)
    matrix = [[math.fsum(cell) for cell in row] for row in buckets]
    per_class = []
    for k in range(3):
        tp = matrix[k][k]
        fp = math.fsum(matrix[i][k] for i in range(3) if i != k)
        fn = math.fsum(matrix[k][j] for j in range(3) if j != k)
        per_class.append(dict(label_id=k, tp=tp, fp=fp, fn=fn,
                              precision=tp / (tp + fp) if tp + fp else 0.0,
                              recall=tp / (tp + fn) if tp + fn else 0.0,
                              f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0))
    return dict(confusion_matrix=matrix, per_class=per_class,
                macro_f1=math.fsum(c["f1"] for c in per_class) / 3,
                zero_denominator_policy="F1=0; fixed labels 0,1,2")


def evaluate_predictions(samples, predictions, model_ids):
    if not samples or len(model_ids) != len(set(model_ids)) or not model_ids:
        raise EvaluationError("Empty benchmark/models or duplicate model IDs")
    expected = {r["sample_id"]: r for r in samples}
    if len(expected) != len(samples):
        raise EvaluationError("Duplicate sample IDs")
    lookup = {}
    protected = ("sample_kind", "source_id", "phenomenon", "position_id", "input_text_sha256", "selection_version")
    for r in predictions:
        key = r.get("model_id"), r.get("sample_id")
        if key in lookup or key[0] not in model_ids or key[1] not in expected:
            raise EvaluationError("Duplicate or unexpected prediction identity")
        sample = expected[key[1]]
        if digest_text(sample["input_text"]) != sample["input_text_sha256"]:
            raise EvaluationError("Input text changed after selection")
        if any(r.get(k) != sample[k] for k in protected):
            raise EvaluationError("Prediction metadata/text hash mismatch")
        if label_id(r.get("gold_label_id")) != sample["gold_label_id"]:
            raise EvaluationError("Prediction gold label mismatch")
        if not math.isclose(float(r.get("variant_weight", float("nan"))), sample["variant_weight"], rel_tol=0, abs_tol=TOLERANCE):
            raise EvaluationError("Prediction weight mismatch")
        label_id(r.get("pred_label_id"))
        lookup[key] = r
    if set(lookup) != {(m, sid) for m in model_ids for sid in expected}:
        raise EvaluationError("Missing predictions/model coverage")
    output = []
    for model in model_ids:
        for phenomenon in sorted({r["phenomenon"] for r in samples}):
            rows = [lookup[model, r["sample_id"]] for r in samples if r["phenomenon"] == phenomenon]
            can = [r for r in rows if r["sample_kind"] == "CANONICAL"]
            var = [r for r in rows if r["sample_kind"] == "PERTURBED"]
            if {r["source_id"] for r in can} != {r["source_id"] for r in var}:
                raise EvaluationError("Source populations differ")
            cm = confusion_metrics((r["gold_label_id"], r["pred_label_id"], 1) for r in can)
            pm = confusion_metrics((r["gold_label_id"], r["pred_label_id"], r["variant_weight"]) for r in var)
            can_preds = {r["source_id"]: label_id(r["pred_label_id"]) for r in can}
            flip = math.fsum(float(r["variant_weight"]) for r in var if label_id(r["pred_label_id"]) != can_preds[r["source_id"]]) / len(can)
            output.append(dict(model_id=model, phenomenon=phenomenon, source_count=len(can), variant_count=len(var),
                               canonical=cm, perturbed_source_balanced=pm,
                               robustness_drop=cm["macro_f1"] - pm["macro_f1"],
                               proposed_diagnostic_flip_rate=flip,
                               flip_rate_status="PROPOSED_DIAGNOSTIC_PENDING_GIANG_CONFIRMATION"))
    return output
