"""M9C runner checks use only the frozen 200-source pilot and temporary outputs."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from scripts.run_obfuscation_v2_pilot import (
    OUTPUT_NAMES, read_frozen_sources, run,
)
from src.eligibility.candidate_utils import CANDIDATE_COLUMNS


class ObfuscationV2PilotTests(unittest.TestCase):
    def test_frozen_source_membership_including_blank_text(self):
        frame, manifest = read_frozen_sources()
        self.assertEqual(len(frame), 200)
        self.assertEqual(frame.source_id.nunique(), 200)
        self.assertEqual(frame.source_id.tolist(), manifest["selected_source_ids"])
        self.assertEqual(frame.loc[frame.canonical_text.eq(""), "source_id"].tolist(),
                         manifest["pilot_empty_source_ids"])

    def test_full_outputs_deterministic_and_reconciled_without_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            first_dir, second_dir = Path(temp) / "first", Path(temp) / "second"
            first, second = run(first_dir), run(second_dir)
            self.assertEqual(first, second)
            for name in OUTPUT_NAMES:
                digest = lambda directory: hashlib.sha256((directory / name).read_bytes()).hexdigest()
                self.assertEqual(digest(first_dir), digest(second_dir), name)
            with self.assertRaises(FileExistsError):
                run(first_dir)

            candidates = pd.read_csv(first_dir / OUTPUT_NAMES[0])
            source_matches = pd.read_csv(first_dir / OUTPUT_NAMES[3], keep_default_na=False,
                                         dtype={"source_id": str})
            frequency = pd.read_csv(first_dir / OUTPUT_NAMES[2])
            frame, manifest = read_frozen_sources()
            self.assertEqual(list(candidates.columns), CANDIDATE_COLUMNS)
            self.assertEqual(source_matches.source_id.tolist(), frame.source_id.tolist())
            self.assertEqual(source_matches.canonical_text.tolist(), frame.canonical_text.tolist())
            self.assertEqual(source_matches.loc[source_matches.blank_text, "source_id"].tolist(),
                             manifest["pilot_empty_source_ids"])
            self.assertEqual(len(frequency), first["approved_target_count"])
            self.assertEqual(int(frequency.position_count.sum()), first["unique_matched_token_positions"])
            self.assertEqual(len(candidates), first["candidate_records"])
            self.assertEqual(set(candidates.eligibility_status), {"candidate"})
            self.assertTrue(first["preliminary_lexical_coverage_comparison"]["position_sets_equal"])
            self.assertTrue(first["saved_m8b_v1_comparison"]
                            ["v2_records_exact_subset_of_saved_v1_except_config_version"])
            self.assertEqual(first, json.loads((first_dir / OUTPUT_NAMES[1]).read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
