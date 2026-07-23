import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from compare_backend_hooks import require_upstream_dev
import compare_backend_hooks


SCRIPT = Path(__file__).with_name("compare_backend_hooks.py")


class CompareBackendHooksTests(unittest.TestCase):
    def test_upstream_dev_helper_rejects_non_upstream_remote(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
            (root / "x.lua").write_text("", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "x.lua"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "init"], check=True)
            subprocess.run(["git", "-C", str(root), "remote", "add", "upstream", "https://example.invalid/ace.git"], check=True)
            with self.assertRaisesRegex(ValueError, "allowed ACE upstream"):
                require_upstream_dev(root, "HEAD", "refs/heads/dev", {"https://github.com/ace-project-team/armoredcombatextended.git"})

    def test_upstream_dev_helper_queries_upstream_remote(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
            (root / "x.lua").write_text("", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "x.lua"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "init"], check=True)
            subprocess.run(["git", "-C", str(root), "remote", "add", "upstream", "https://github.com/ACE-Project-Team/ArmoredCombatExtended.git"], check=True)
            subprocess.run(["git", "-C", str(root), "remote", "add", "origin", "https://example.invalid/fork.git"], check=True)
            with mock.patch.object(compare_backend_hooks, "live_ref", return_value="ignored") as live:
                with self.assertRaisesRegex(ValueError, "stale"):
                    require_upstream_dev(root, "HEAD", "refs/heads/dev", {"https://github.com/ace-project-team/armoredcombatextended.git"})
            self.assertEqual(live.call_args.args[2], "upstream")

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

    def test_source_evidence_emits_review_targets(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ace_root, acf_root = base / "ace", base / "acf"
            ace_root.mkdir(); acf_root.mkdir()
            (ace_root / "ballistics.lua").write_text(
                "function ACF_ManageBullets()\n for k, v in pairs(ACF.Bullet) do end\n net.Start('ace')\n", encoding="utf-8")
            (acf_root / "ballistics.lua").write_text(
                "function ACF_OnTick()\n ActiveFrame = ActiveFrame + 1\n if bullet.KillTime then return end\n net.Start('acf')\n net.Receive('acf', function() end)\n", encoding="utf-8")
            code = "from pathlib import Path; import sys; sys.path.insert(0, r'%s'); import compare_backend_hooks as c; print([x['id'] for x in c.compare(c.scan(Path(r'%s')), c.scan(Path(r'%s')))['optimization_opportunities']])" % (SCRIPT.parent, ace_root, acf_root)
            out = subprocess.check_output([sys.executable, "-c", code], text=True)
            self.assertIn("lifetime-termination-parity", out)
            self.assertIn("active-set-iteration", out)
            self.assertIn("network-surface", out)

    def test_symmetric_mechanisms_do_not_create_false_targets(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ace_root, acf_root = base / "ace", base / "acf"
            ace_root.mkdir(); acf_root.mkdir()
            source = "for k, v in pairs(ACF.Bullet) do end\nActiveFrame = ActiveFrame + 1\nnet.Start('same')\n"
            (ace_root / "x.lua").write_text(source, encoding="utf-8")
            (acf_root / "x.lua").write_text(source, encoding="utf-8")
            import sys
            sys.path.insert(0, str(SCRIPT.parent))
            import compare_backend_hooks as comparator
            report = comparator.compare(comparator.scan(ace_root), comparator.scan(acf_root))
            ids = {item["id"] for item in report["optimization_opportunities"]}
            self.assertNotIn("active-set-iteration", ids)
            self.assertNotIn("network-surface", ids)

    def test_network_target_uses_channel_names_not_call_counts(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ace_root, acf_root = base / "ace", base / "acf"
            ace_root.mkdir(); acf_root.mkdir()
            (ace_root / "x.lua").write_text("net.Start('ace')\nnet.Start('ace')\n", encoding="utf-8")
            (acf_root / "x.lua").write_text("net.Start('acf')\nnet.Receive('acf', function() end)\n", encoding="utf-8")
            import sys
            sys.path.insert(0, str(SCRIPT.parent))
            import compare_backend_hooks as comparator
            report = comparator.compare(comparator.scan(ace_root), comparator.scan(acf_root))
            ids = {item["id"] for item in report["optimization_opportunities"]}
            self.assertIn("network-surface", ids)

    def test_expiry_audit_ignores_unrelated_lifetime_symbols(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "effects.lua").write_text("local Lifetime = 0\nparticle:SetLifeTime(0)\n", encoding="utf-8")
            (root / "ballistics.lua").write_text("if Bullet.KillTime and Clock >= Bullet.KillTime then return end\n", encoding="utf-8")
            result = compare_backend_hooks.scan(root)
            self.assertEqual(len(result["expiry"]), 1)
            self.assertEqual(result["expiry"][0]["file"], "ballistics.lua")

    def test_expiry_audit_uses_root_relative_paths(self):
        with tempfile.TemporaryDirectory(prefix="bullet-ballistic-") as td:
            root = Path(td)
            (root / "effects.lua").write_text("local Lifetime = 0\nparticle:SetLifeTime(0)\n", encoding="utf-8")
            self.assertEqual(compare_backend_hooks.scan(root)["expiry"], [])


if __name__ == "__main__":
    unittest.main()
