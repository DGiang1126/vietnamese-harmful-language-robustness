"""Run with Python only. Classifiers, GPU inspection and authorities are synthetic."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import c5b_colab_inference as runner
from src.data.c5b_colab_inputs import Population, digest, json_bytes, records
from src.models.c3_frozen_inference import InferenceError, MODEL_IDS
from src.models.c5b_colab_authority import compatibility, probe_storage, require_approval, verify_parity
from src.models.c5b_colab_predictions import execute_grid, select_ids, shard_manifest, verify_completion


class SyntheticPredictor:
    def __init__(self, seen):
        self.seen = seen

    def predict(self, texts):
        self.seen.extend(texts)
        return [{"pred_label_id": 1, "logit_0": -1.0, "logit_1": 1.0, "logit_2": 0.0} for _ in texts]


def fake_populations(root):
    populations = {}
    for part, sizes in {"part1": (3, 2), "part2": (4, 4)}.items():
        path = root / f"{part}.jsonl"
        rows, groups = [], {}
        for group, size in enumerate(sizes):
            key = (f"dev_{group:06}", f"{part}-profile")
            groups[key] = []
            for i in range(size):
                record_id = f"{part}-{group}-{i}"
                text = "  Ti\u1ebfng\tVi\u00ea\u0323t\n\U0001f642  "
                rows.append({"record_id": record_id, "source_id": key[0], "input_text": text,
                             "input_sha256": digest(text.encode("utf-8")), "gold_label_id": group,
                             "k": i if part == "part2" else min(1, i), "weight_numerator": 1, "weight_denominator": size})
                groups[key].append(record_id)
        path.write_bytes(b"".join(json_bytes(row) for row in rows))
        populations[part] = Population(path, {row["record_id"]: pos for pos, row in records(path)}, groups)
    return populations


class ColabInferenceQA(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.populations = fake_populations(self.root)
        self.ids = select_ids(self.populations)
        self.context = {"mode": "full", "compatibility": {"bundle_manifest_sha256": "3" * 64, "chunk_records": 2}}
        self.output = self.root / "run"
        self.seen = []

    def factory(self, model):
        self.assertIn(model, MODEL_IDS)
        return SyntheticPredictor(self.seen)

    def execute(self, factory=None, **kwargs):
        return execute_grid(self.output, self.context, self.populations, self.ids, factory or self.factory, **kwargs)

    def test_grid_keeps_duplicate_text_all_metadata_and_exact_bytes(self):
        manifest = self.execute()
        self.assertEqual(manifest["prediction_rows"], 39)
        self.assertEqual(len(self.seen), 39)
        self.assertEqual(set(self.seen), {"  Ti\u1ebfng\tVi\u00ea\u0323t\n\U0001f642  "})
        complete = self.output / "complete"
        pin = digest((complete / "completion_manifest.json").read_bytes())
        self.assertEqual(verify_completion(complete, pin, "3" * 64, self.populations), manifest)
        for part, ids in self.ids.items():
            actual = [(r["model_id"], r["record_id"]) for _, r in records(complete / f"predictions_{part}.jsonl")]
            self.assertEqual(actual, [(model, rid) for model in MODEL_IDS for rid in ids])

    def test_interruption_resume_skips_verified_chunks_and_keeps_staging(self):
        fake = self.factory(MODEL_IDS[0])
        with patch.object(fake, "predict", side_effect=[fake.predict(["prior synthetic text", "prior synthetic text"]), OSError("interrupted")]):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.execute(lambda model: fake)
        shard = next((self.output / "shards").iterdir())
        previous = (shard / "predictions.jsonl").read_bytes()
        self.assertFalse((self.output / "complete").exists())
        uncommitted = self.output / ".staging/abandoned"
        uncommitted.mkdir()
        self.seen.clear()
        final = self.execute(resume=True)
        self.assertEqual(final["prediction_rows"], 39)
        self.assertEqual(len(self.seen), 37)
        self.assertEqual((shard / "predictions.jsonl").read_bytes(), previous)
        self.assertTrue(uncommitted.is_dir())
        self.execute(lambda model: self.fail("Complete resume loaded classifier"), resume=True)

    def test_resume_rejects_changed_context(self):
        self.execute()
        self.context["compatibility"]["chunk_records"] = 3
        with self.assertRaisesRegex(ValueError, "changed authority"):
            self.execute(resume=True)

    def test_resume_rejects_even_rehashed_duplicate_or_extra_key(self):
        self.execute()
        shard = next((self.output / "shards").iterdir())
        path = shard / "predictions.jsonl"
        rows = [r for _, r in records(path)]
        evidence = shard / "shard_manifest.json"
        import json
        manifest = json.loads(evidence.read_bytes())
        data = json_bytes(rows[0]) * len(rows)
        path.write_bytes(data)
        manifest["predictions_sha256"] = digest(data)
        evidence.write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(InferenceError, "metadata changed"):
            self.execute(resume=True)

    def test_invalid_label_fails_without_committing_shard(self):
        fake = self.factory(MODEL_IDS[0])
        with patch.object(fake, "predict", return_value=[{"pred_label_id": 3, "logit_0": 0, "logit_1": 1, "logit_2": 2}] * 2):
            with self.assertRaisesRegex(InferenceError, "out-of-range label"):
                self.execute(lambda model: fake)
        self.assertFalse(list((self.output / "shards").iterdir()))

    def test_smoke_selection_keeps_groups_and_enforces_explicit_bound(self):
        selection = {"schema": "c5b-colab-smoke-selection-v1", "groups": {
            "part1": [["dev_000001", "part1-profile"]], "part2": [["dev_000000", "part2-profile"]]}, "max_logical_records": 6}
        self.assertEqual({p: len(v) for p, v in select_ids(self.populations, selection).items()}, {"part1": 2, "part2": 4})
        selection["max_logical_records"] = 5
        with self.assertRaisesRegex(InferenceError, "approved bound"):
            select_ids(self.populations, selection)

    def test_full_cannot_use_preflight_go(self):
        path = self.root / "preflight.json"
        kwargs = ("3" * 64, self.root / "C1_V2_ACTUAL_BUNDLE", self.root / "state")
        data = {"schema": "c5b-colab-execution-approval-v1", "decision": "GO", "owner": "Giang", "mode": "preflight",
                "scope": "C5B_OFFICIAL_DEV", "run_id": "synthetic-preflight", "compatibility": compatibility(*kwargs, 2, 4),
                "storage_policy_acknowledged": True}
        path.write_bytes(json_bytes(data))
        pin = digest(path.read_bytes())
        self.assertEqual(require_approval(path, pin, "preflight", *kwargs, self.root / "bundle"), data)
        with self.assertRaisesRegex(InferenceError, "Owner GO"):
            require_approval(path, pin, "full", *kwargs, self.root / "bundle")

    def test_full_stops_before_gpu_when_parity_is_unavailable(self):
        args = SimpleNamespace(mode="full", bundle_manifest_sha256="3" * 64, model_root=self.root, state_root=self.root,
                               approval=self.root / "approval.json", approval_sha256="4" * 64)
        with patch.multiple(runner, verify_bundle=unittest.mock.DEFAULT, model_pins=unittest.mock.DEFAULT,
                            load_official=unittest.mock.DEFAULT, require_approval=unittest.mock.DEFAULT,
                            verify_model_root=unittest.mock.DEFAULT, verify_runtime_approval=unittest.mock.DEFAULT,
                            inspect_gpu=unittest.mock.DEFAULT, FrozenClassifier=unittest.mock.DEFAULT) as mocked:
            mocked["model_pins"].return_value = ({}, {})
            mocked["require_approval"].return_value = {"smoke_parity_acceptance_sha256": "0" * 64}
            with self.assertRaises(FileNotFoundError):
                runner.run(args, self.root)
            mocked["inspect_gpu"].assert_not_called()
            mocked["FrozenClassifier"].assert_not_called()

    def test_synthetic_storage_and_no_model_libraries(self):
        self.assertEqual(probe_storage(self.root)["status"], "PASS")
        self.assertFalse({"torch", "transformers", "sentencepiece"} & sys.modules.keys())


if __name__ == "__main__":
    unittest.main()
