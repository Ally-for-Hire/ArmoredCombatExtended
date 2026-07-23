import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autoresearch_profile import validate_connected_client


def fixture(**overrides):
    values = {
        "network_messages": 100,
        "network_clients": 1,
        "network_client_acks": 100,
        "network_client_duplicates": 0,
        "network_client_missing": 0,
        "network_client_unmatched": 0,
        "network_client_frame_samples": 100,
        "network_client_rtt_samples": 100,
        "network_client_backend_states": ["acf"],
    }
    values.update(overrides)
    return {"backend": "acf", "fixture": values}


class ConnectedClientValidationTests(unittest.TestCase):
    def test_accepts_complete_client_evidence(self):
        validate_connected_client(fixture())

    def test_rejects_server_only_artifact(self):
        with self.assertRaisesRegex(RuntimeError, "requires 1 client"):
            validate_connected_client(fixture(network_clients=0, network_client_acks=0, network_client_frame_samples=0, network_client_rtt_samples=0))

    def test_rejects_unmatched_or_incomplete_telemetry(self):
        with self.assertRaisesRegex(RuntimeError, "telemetry incomplete"):
            validate_connected_client(fixture(network_client_unmatched=1))

    def test_accepts_two_clients_when_every_client_acks_every_message(self):
        validate_connected_client(fixture(network_clients=2, network_client_acks=200, network_client_frame_samples=200, network_client_rtt_samples=200))

    def test_rejects_partial_multi_client_receipts(self):
        with self.assertRaisesRegex(RuntimeError, "acknowledgements=150/200"):
            validate_connected_client(fixture(network_clients=2, network_client_acks=150, network_client_frame_samples=150, network_client_rtt_samples=150))

    def test_accepts_matching_backend_marker(self):
        result = fixture(network_client_backend_states=["acf"])
        result["backend"] = "acf"
        validate_connected_client(result)

    def test_rejects_mixed_backend_marker(self):
        result = fixture(network_client_backend_states=["ace", "acf"], network_client_backend_mismatch=1)
        result["backend"] = "acf"
        with self.assertRaisesRegex(RuntimeError, "namespace mismatch"):
            validate_connected_client(result)

    def test_rejects_missing_backend_marker(self):
        result = fixture(network_client_backend_states=[])
        with self.assertRaisesRegex(RuntimeError, "namespace mismatch"):
            validate_connected_client(result)


if __name__ == "__main__":
    unittest.main()
