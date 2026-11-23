"""Current v4 defaults, explicit frozen v2 fixtures and historical v1 recovery."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

import pandas as pd

from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules


ROOT = Path(__file__).resolve().parents[1]
HISTORICAL = "7d9e0d08e9b1c93aba30848cdd4eac734452482d"
V2_PINS = {
    "teencode": (25, "924bd6f03338fc558f20223736e2dc684d89282edb6ab8180f05cb03ff2e70f8"),
    "abbreviation": (76, "100c847644794dadd9fec0a99bb88b6bd167225138c4dd8055e902c34c576a38"),
}
V1_PINS = {
    "teencode": (7, "26a08ae7b34b04c0084f4c271f8b203edae706b4db89e63674a828107aaba2bf"),
    "abbreviation": (6, "b289a6d7384c129eb28c066ea60c7d5dbaa38b59da3719cf817bddb4affa2830"),
}


class CurrentLexicalConfigTests(unittest.TestCase):
    def test_default_paths_select_v4_and_historical_v2_remains_pinned(self):
        runner = runpy.run_path(str(ROOT / "scripts/05_run_eligibility.py"))
        self.assertEqual(runner["DEFAULT_CONFIGS"], [
            "configs/perturbations/teencode.yaml", "configs/perturbations/abbreviation.yaml"])
        for ph, (count, digest) in V2_PINS.items():
            current = load_mapping_rules(ROOT / "configs/perturbations" / f"{ph}.yaml")
            self.assertTrue(all(r.config_version == "v4" and r.config_status == "candidate" for r in current))
            self.assertEqual(sum(len(r.variants) for r in current), {"teencode":32,"abbreviation":135}[ph])
            path = ROOT / "tests/fixtures/tc_abb_wave2" / f"{ph}_v2.yaml"
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            rules = load_mapping_rules(path)
            self.assertEqual(sum(len(r.variants) for r in rules), count)
            self.assertTrue(all(r.config_version == "v2" and r.config_status == "frozen" for r in rules))

    def test_legacy_cli_labels_v2_outputs_as_candidates_without_official_authority(self):
        with tempfile.TemporaryDirectory(prefix="SYNTHETIC_STAGE_A_") as tmp:
            folder = Path(tmp)
            source, output, counts = [folder / name for name in ("input.csv", "out.csv", "counts.csv")]
            pd.DataFrame([{"source_id": "SYN_STAGE_A", "canonical_draft": "MÌNH Sài Gòn vô", "label": 0}]).to_csv(source, index=False)
            result = subprocess.run([
                sys.executable, "-B", str(ROOT / "scripts/05_run_eligibility.py"),
                "--input", str(source), "--output", str(output), "--counts-output", str(counts),
                "--configs", str(ROOT/"tests/fixtures/tc_abb_wave2/teencode_v2.yaml"),
                str(ROOT/"tests/fixtures/tc_abb_wave2/abbreviation_v2.yaml"),
            ], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("teencode=v2/frozen", result.stdout)
            self.assertIn("abbreviation=v2/frozen", result.stdout)
            self.assertIn("CANDIDATE_ONLY", result.stderr)
            self.assertIn("occurrence HOLDs are not enforced here", result.stderr)
            self.assertIn("Not Official A2 activation or A3 execution", result.stderr)
            rows = pd.read_csv(output)
            self.assertEqual(set(rows.config_version), {"v2"})
            self.assertEqual(set(rows.eligibility_status), {"candidate"})
            self.assertNotIn("run_id", rows.columns)
            self.assertNotIn("resource_manifest_sha256", rows.columns)
            teen = rows[(rows.phenomenon == "teencode") & (rows.canonical_unit == "MÌNH")]
            self.assertEqual(json.loads(teen.iloc[0].candidate_variants), ["MIK", "MK"])
            sg = rows[rows.canonical_unit == "Sài Gòn"]
            self.assertEqual(json.loads(sg.iloc[0].candidate_variants), ["sg"])

    def test_help_distinguishes_stage_a_from_official_execution(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/05_run_eligibility.py"), "--help"],
                                cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not Official A2 activation or A3 execution", " ".join(result.stdout.split()))
        self.assertIn("external official-run approvals remain required", " ".join(result.stdout.split()))

    def test_historical_v1_bytes_and_detector_result_remain_reproducible(self):
        with tempfile.TemporaryDirectory(prefix="HISTORICAL_V1_QA_") as tmp:
            rules = []
            for ph, (count, digest) in V1_PINS.items():
                raw = subprocess.check_output(["git", "show", f"{HISTORICAL}:configs/perturbations/{ph}.yaml"], cwd=ROOT)
                self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
                path = Path(tmp) / f"{ph}.yaml"
                path.write_bytes(raw)
                loaded = load_mapping_rules(path)
                self.assertEqual(sum(len(r.variants) for r in loaded), count)
                self.assertTrue(all(r.config_version == "v1" and r.config_status == "frozen" for r in loaded))
                rules.extend(loaded)
            frame = pd.DataFrame([{"source_id": "SYN_V1", "canonical_draft": "Mọi người không được yêu.", "label": 0}])
            rows = detect_mapping_candidates(frame, rules)
            self.assertEqual(len(rows), 5)
            self.assertEqual(set(rows.config_version), {"v1"})
            self.assertEqual(set(rows.eligibility_status), {"candidate"})

    def test_no_redundant_current_release_yaml_copy(self):
        redundant = ROOT / "resources/releases/G2_RESOURCES_V2_20261018_R1"
        self.assertFalse(any(redundant.glob("*.yaml")))


if __name__ == "__main__":
    unittest.main()
