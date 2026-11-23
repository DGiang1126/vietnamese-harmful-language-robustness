"""170 executable, independently pinned EL51 matrix scenarios.

External certification additionally supplies the genuine archive/source manifest.
Unit runs are fixture-only checks, not release or Human Validation authority.
"""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("el51_certification", ROOT/"scripts/certify_elongation_resource.py")
cert = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cert)


class ElongationV2ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = cert.context()


def scenario_test(row):
    def test(self):
        cert.execute(row, self.context)
    test.__doc__ = row["executed_expectation"]
    return test


for row in cert.matrix_rows():
    setattr(ElongationV2ContractTests, "test_"+row["test_id"].replace("-", "_"), scenario_test(row))


if __name__ == "__main__":
    unittest.main()
