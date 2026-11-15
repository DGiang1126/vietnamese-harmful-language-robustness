"""Matched Part1-v2 scoring keyed by original frozen record identities."""
from collections import defaultdict
from fractions import Fraction

from src.data.c3_part1_v2_frozen import LABELS, PAIR, TRACKS, require
from src.evaluation.c3_source_balanced_metrics import confusion_metrics, label_id


def score(samples, predictions, model_ids):
    """Score only fully covered model × record sets. Metrics follow the freeze protocol."""
    expected = {s.record_id: s for s in samples}
    require(expected and len(expected) == len(samples) and model_ids and len(set(model_ids)) == len(model_ids),
            "Empty or duplicate evaluation identities")
    by_track = defaultdict(list)
    for s in samples:
        by_track[s.row["track_id"]].append(s)
    require(set(by_track) <= set(TRACKS), "Unexpected evaluation track")
    lookup = {}
    for row in predictions:
        model, rid = row["model_id"], row["record_id"]
        key = model, rid
        require(model in model_ids and rid in expected and key not in lookup,
                f"Unexpected or duplicate prediction {key}")
        sample = expected[rid]
        require(row["input_sha256"] == sample.input_sha256 and row["input_text"] == sample.input_text,
                f"{key}: prediction text/hash mismatch")
        require(row[PAIR] == sample.pair_id and row["branch"] == sample.branch
                and all(row[k] == sample.row[k] for k in ("source_id", "track_id", "benchmark_version", "original_gold_label"))
                and row["variant_id"] == sample.row.get("variant_id") and row["gold_label_id"] == sample.label_id
                and (row["weight_numerator"], row["weight_denominator"]) == (sample.weight.numerator, sample.weight.denominator),
                f"{key}: prediction lineage or weight mismatch")
        lookup[key] = label_id(row["pred_label_id"])
    missing = {(m, rid) for m in model_ids for rid in expected} - lookup.keys()
    require(not missing, f"Missing predictions ({len(missing)}): {sorted(missing)[:5]}")

    def mean(value, denominator):
        return float(value / denominator) if denominator else None

    results = []
    for model in model_ids:
        for track in (t for t in TRACKS if t in by_track):
            rows = by_track[track]
            branches = {"CLEAN": [], "PERTURBED": []}
            clean_predictions = {}
            for s in rows:
                p = lookup[model, s.record_id]
                branches[s.branch].append((s.label_id, p, s.weight))
                if s.branch == "CLEAN":
                    require(s.pair_id not in clean_predictions, f"{track}: duplicate clean pair {s.pair_id}")
                    clean_predictions[s.pair_id] = p
            flipped, degraded = Fraction(), Fraction()
            n_correct = 0
            perturbed_pairs = set()
            for s in rows:
                if s.branch == "CLEAN":
                    n_correct += clean_predictions[s.pair_id] == s.label_id
                    continue
                require(s.pair_id in clean_predictions, f"{track}: missing clean pair {s.pair_id}")
                perturbed_pairs.add(s.pair_id)
                p = lookup[model, s.record_id]
                c = clean_predictions[s.pair_id]
                if p != c:
                    flipped += s.weight
                if c == s.label_id and p != s.label_id:
                    degraded += s.weight
            require(clean_predictions.keys() == perturbed_pairs and clean_predictions, f"{track}: unmatched branches")
            clean = confusion_metrics(branches["CLEAN"])
            perturbed = confusion_metrics(branches["PERTURBED"])
            require(len(clean["per_class"]) == len(perturbed["per_class"]) == len(LABELS), "Unexpected class count")
            drop = clean["macro_f1"] - perturbed["macro_f1"]
            n = len(clean_predictions)
            results.append({
                "model_id": model, "track_id": track, "matched_source_count": n,
                "variant_count": len(branches["PERTURBED"]), "clean": clean, "perturbed_source_balanced": perturbed,
                "robustness_drop": drop, "delta_macro_f1": -drop,
                "prediction_flip_rate": mean(flipped, n),
                "clean_correct_source_count": n_correct,
                "clean_correct_to_perturbed_incorrect_rate": mean(degraded, n_correct),
            })
    return results
