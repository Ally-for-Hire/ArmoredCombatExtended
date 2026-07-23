import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("compare_backend_hooks.py")


class CompareBackendHooksTests(unittest.TestCase):
    def test_local_function_is_not_double_counted(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "x.lua").write_text("local function Ballistics() end\nfunction Plain() end\n", encoding="utf-8")
            code = "import sys; sys.path.insert(0, r'%s'); import compare_backend_hooks as c; print(c.scan(Path(r'%s'))['counts'])" % (SCRIPT.parent, root)
            code = "from pathlib import Path; " + code
            out = subprocess.check_output([sys.executable, "-c", code], text=True)
            self.assertIn("'function': 1", out)
            self.assertIn("'local_function': 1", out)

    def test_missing_root_fails(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "nested" / "report.json"
            proc = subprocess.run([sys.executable, str(SCRIPT), "--ace", str(Path(td) / "missing"), "--acf", str(Path(td) / "missing2"), "--json", str(out)], capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
