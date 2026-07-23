import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from compare_profile_artifacts import compare, load


def report(backend, clients=1, messages=100, server=16.0, frame=0.012, real=0.013, rtt=0.02, revision=None):
    fixture = {
        "network_messages": messages, "network_clients": clients,
        "network_client_acks": messages * clients, "network_client_duplicates": 0,
        "network_client_missing": 0, "network_client_unmatched": 0,
        "network_client_frame_samples": messages * clients,
        "network_client_rtt_samples": messages * clients,
        "network_client_frame_time_mean": frame,
        "network_client_real_frame_time_mean": real,
        "network_client_rtt_mean": rtt,
        "network_client_backend_states": [backend],
        "network_client_backend_mismatch": 0,
    }
    revision = revision or ("ace-head" if backend == "ace" else "acf-head")
    return {"backend": backend, "scenario": "networking", "candidate_id": backend, "trials": [{"backend": backend, "summary": {"tick_delta_p95_ms": server}, "fixture": fixture, "backend_source_revision": revision}]}


class CompareProfileArtifactsTests(unittest.TestCase):
    def test_compares_only_accepted_matching_workloads(self):
        result = compare(report("ace", server=16.2), report("acf", server=16.0))
        self.assertAlmostEqual(result["ace_minus_acf3_median"]["tick_p95_ms"], 0.2)
        self.assertAlmostEqual(result["ace"]["median"]["client_frame_ms"], 12.0)

    def test_rejects_server_only_artifact(self):
        bad = report("ace", clients=0, messages=0)
        with self.assertRaisesRegex(RuntimeError, "requires 1 client"):
            compare(bad, report("acf"))

    def test_rejects_client_workload_mismatch(self):
        with self.assertRaisesRegex(ValueError, "workload mismatch"):
            compare(report("ace", clients=1), report("acf", clients=2))

    def test_rejects_backend_identity_mismatch(self):
        with self.assertRaisesRegex(ValueError, "backend identity"):
            compare(report("acf"), report("ace"))

    def test_rejects_trial_count_mismatch(self):
        acf = report("acf")
        acf["trials"].append(acf["trials"][0])
        with self.assertRaisesRegex(ValueError, "workload mismatch"):
            compare(report("ace"), acf)

    def test_rejects_missing_source_revision(self):
        bad = report("ace")
        bad["trials"][0].pop("backend_source_revision")
        with self.assertRaisesRegex(ValueError, "lacks declared backend source revision"):
            compare(bad, report("acf"))

    def test_rejects_inconsistent_source_revisions(self):
        acf = report("acf")
        acf["trials"].append({**acf["trials"][0], "backend_source_revision": "other"})
        with self.assertRaisesRegex(ValueError, "inconsistent backend source revisions"):
            compare(report("ace"), acf)

    def test_rejects_mixed_missing_and_present_source_revisions_cleanly(self):
        acf = report("acf")
        acf["trials"].append({**acf["trials"][0], "backend_source_revision": None})
        with self.assertRaisesRegex(ValueError, "inconsistent backend source revisions"):
            compare(report("ace"), acf)

    def test_load_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "artifact.json"
            path.write_text(json.dumps(report("ace")), encoding="utf-8")
            self.assertEqual(load(path)["backend"], "ace")


if __name__ == "__main__":
    unittest.main()
