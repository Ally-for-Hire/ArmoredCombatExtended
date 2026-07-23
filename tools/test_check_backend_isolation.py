import tempfile
import unittest
from pathlib import Path

from check_backend_isolation import check


class BackendIsolationTests(unittest.TestCase):
    def test_accepts_matching_single_backend(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "ACF-3" / "lua").mkdir(parents=True)
            (root / "client").mkdir()
            (root / "client" / "ACF-3" / "lua").mkdir(parents=True)
            report = check(root, root / "client", "acf")
            self.assertTrue(report["ok"])

    def test_rejects_mixed_server_and_client(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "ACF-3" / "lua").mkdir(parents=True)
            (root / "client").mkdir()
            (root / "client" / "ArmoredCombatExtended" / "lua").mkdir(parents=True)
            report = check(root, root / "client", "acf")
            self.assertFalse(report["ok"])
            self.assertTrue(any("mismatch" in item for item in report["errors"]))

    def test_rejects_both_backends_in_one_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "ACF-3" / "lua").mkdir(parents=True)
            (root / "ArmoredCombatExtended" / "lua").mkdir(parents=True)
            report = check(root, None, None)
            self.assertFalse(report["ok"])
            self.assertEqual(set(report["server"]["active"]), {"ace", "acf"})
            self.assertTrue(any("exactly one" in item for item in report["errors"]))

    def test_ignores_empty_placeholder_directory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "ACF-3").mkdir()
            report = check(root, None, None)
            self.assertFalse(report["ok"])
            self.assertEqual(report["server"]["active"], {})


if __name__ == "__main__":
    unittest.main()
