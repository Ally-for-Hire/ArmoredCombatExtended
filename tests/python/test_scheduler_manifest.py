"""Regression tests for the fail-closed ACE scheduler surface inventory."""

from pathlib import Path
import shutil
import tempfile
import unittest
from collections import Counter

from tools import ace_scheduler_manifest as manifest


REPO = Path(__file__).resolve().parents[2]


class SchedulerManifestTests(unittest.TestCase):
    def test_current_inventory_is_explicit_and_evidenced(self):
        rows = manifest.scan(REPO)
        self.assertEqual(len(rows), 218)
        self.assertEqual(Counter(row["status"] for row in rows), Counter({"migrated": 73, "engine-bound": 87, "blocked": 58}))
        self.assertEqual({row["status"] for row in rows}, {"migrated", "engine-bound", "blocked"})
        self.assertTrue(all("evidence_state" in row for row in rows if row["status"] == "migrated"))
        migrated = {(row["source"], row["line"], row["occurrence"]) for row in rows if row["status"] == "migrated"}
        self.assertEqual(migrated, set(manifest.EXPECTED_MIGRATED_PRIMITIVES))
        self.assertEqual(
            {row["reason"] for row in rows if row["status"] == "migrated"},
            set(manifest.MIGRATED_EVIDENCE),
        )

    def test_reviewed_source_mutation_becomes_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(REPO / "lua", root / "lua")
            target = root / "lua/acf/server/sv_ace_renderqueue.lua"
            source = target.read_text(encoding="utf-8")
            target.write_text(source.replace("ACE.Scheduler.RegisterAdapter", "timer.Simple", 1), encoding="utf-8")

            rows = manifest.scan(root)
            self.assertTrue(any(row["status"] == "pending" for row in rows))

    def test_same_line_surfaces_are_not_collapsed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lua").mkdir()
            (root / "lua/manifest_probe.lua").write_text(
                "timer.Simple(0, callback); timer.Simple(0, callback)\n",
                encoding="utf-8",
            )

            rows = manifest.scan(root)
            self.assertEqual(len(rows), 2)
            self.assertEqual({row["occurrence"] for row in rows}, {1, 2})
            self.assertTrue(all(row["status"] == "pending" for row in rows))

        status, _ = manifest.disposition(
            "lua/acf/server/sv_ace_renderqueue.lua", 94, 1, "ACE.Scheduler.RegisterAdapter("
        )
        self.assertEqual(status, "migrated")
        status, _ = manifest.disposition(
            "lua/acf/server/sv_ace_renderqueue.lua", 94, 2, "ACE.Scheduler.RegisterAdapter("
        )
        self.assertEqual(status, "pending")

    def test_migrated_row_requires_its_reviewed_primitive(self):
        status, _ = manifest.disposition(
            "lua/acf/server/sv_ace_renderqueue.lua", 94, 1, "timer.Simple"
        )
        self.assertEqual(status, "pending")


if __name__ == "__main__":
    unittest.main()
