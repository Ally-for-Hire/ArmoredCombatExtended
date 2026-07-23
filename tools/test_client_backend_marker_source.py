import unittest
from pathlib import Path


CLIENT_MARKER = Path(__file__).parents[1] / "lua" / "autorun" / "client" / "ace_acf_profile_client.lua"


class ClientBackendMarkerSourceTests(unittest.TestCase):
    def test_uses_client_side_ace_identity_and_gates_compat_acf_marker(self):
        source = CLIENT_MARKER.read_text(encoding="utf-8")
        self.assertIn("ACE.GetMaterialData", source)
        self.assertIn("ACE.ArmorTypes", source)
        self.assertIn("ACF.DefineSetting", source)
        self.assertNotIn("not ace_marker and ACF", source)
        self.assertNotIn("ACE_PerformHitResolution", source)


if __name__ == "__main__":
    unittest.main()
