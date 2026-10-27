"""Keep historical EL20 assertions and lock the active EL51 candidate scope."""

from pathlib import Path
import unittest
import hashlib

import yaml


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "tests/fixtures/elongation_targets_v1.yaml"
APPROVED = [
    "nào", "này", "nữa", "ơi", "với", "cay", "dài", "đã", "đau", "đây",
    "đẹp", "đi", "điên", "gì", "luôn", "nha", "quá", "sao", "thôi", "vãi",
]
REJECTED = {"dụng", "học", "lạ", "mùa", "ta", "yên"}


class ElongationTargetConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))

    def test_frozen_header(self):
        self.assertEqual(hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                         "7d928e513f009ac2eb33904464a684b79a5630d2735eb158d6e8c3eb40331066")
        self.assertEqual(self.config["version"], "v1")
        self.assertEqual(self.config["status"], "frozen")
        self.assertEqual(self.config["phenomenon"], "Elongation")

    def test_exact_approved_unique_targets(self):
        targets = self.config["targets"]
        self.assertEqual(targets, APPROVED)
        self.assertEqual(len(targets), 20)
        self.assertEqual(len(set(targets)), 20)
        self.assertTrue(all(isinstance(t, str) and t for t in targets))
        self.assertFalse(REJECTED.intersection(targets))

    def test_canonical_targets_only(self):
        # Exact approved strings above exclude every observed elongated variant.
        self.assertEqual(set(self.config), {
            "version", "status", "phenomenon", "provenance", "targets",
        })
        self.assertTrue(all(not isinstance(t, dict) for t in self.config["targets"]))

    def test_review_provenance(self):
        provenance = self.config["provenance"]
        self.assertEqual(provenance["source"],
                         "data/interim/elongation_target_review_final.xlsx")
        self.assertEqual(provenance["sheet"], "Target Review")
        self.assertEqual(provenance["reviewer"], "Đỗ Đông Giang")
        self.assertEqual(provenance["review_date"], "2026-09-28")
        self.assertEqual(provenance["selection"], "review_status == approved")
        self.assertEqual(provenance["reviewed_targets"], 26)
        self.assertEqual(provenance["approved_targets"], 20)
        self.assertEqual(provenance["rejected_targets"], 6)
        self.assertEqual(provenance["source_sha256"],
                         "49fed7b4669e7dd7fe837fe197daaa74cfa225306a333f9f80489c828c28d7a6")


class CurrentElongationTargetConfigTests(unittest.TestCase):
    def test_current_EL51_and_combined_provenance(self):
        from src.eligibility.elongation_detector import load_elongation_targets
        config = yaml.safe_load((ROOT / "configs/perturbations/elongation_targets.yaml").read_text("utf-8"))
        loaded = load_elongation_targets()
        self.assertEqual((loaded.version, loaded.status, len(loaded.targets)), ("v2", "candidate", 51))
        self.assertEqual(config["targets"][:20], APPROVED)
        self.assertNotIn("dịch", config["targets"])
        self.assertEqual(len(config["provenance"]["wave2"]["approved_proposal_ids"]), 31)
        self.assertEqual(config["provenance"]["verified_support"]["thật"], ["EL_B3_EVID_002375"])
        self.assertNotIn("V2_VLN_PAIR_000140", str(config["provenance"]["verified_support"]))


if __name__ == "__main__":
    unittest.main()
