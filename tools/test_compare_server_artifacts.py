import unittest

from compare_server_artifacts import compare, summarize


def trial(backend, scenario="shooting", revision="rev", p95=16.0, shots=100):
    fixture = {
        "errors": 0,
        "shot_target": shots,
        "shots": shots,
        "profile_bullets_zero_at_stop": 1,
        "profile_backend_zero_at_stop": 1,
        "profile_backend_active_baseline": 0,
        "profile_bullet_cleanup_errors": 0,
        "profile_bullets_removed": shots,
    }
    return {"backend": backend, "backend_detected": backend, "bridge_revision": "termination-balanced-v1-20260723", "bridge_session_id": "session-1", "backend_source_revision": revision, "summary": {
        "tick_delta_p95_ms": p95, "tick_delta_p99_ms": p95 + 0.1,
        "tick_delta_p999_ms": p95 + 0.2, "tick_delta_max_ms": p95 + 0.3,
        "hitches_over_25ms": 0, "hitches_over_50ms": 0, "hitches_over_100ms": 0,
    }, "server": {"gprofiler": True, "map": "gm_construct", "tick_interval": 0.015, "sv_hibernate_think": 1, "profile_warmup": 5.0, "profile_duration": 10.0, "profile_sample_every": 6}, "fixture": fixture}


def report(backend, scenario="shooting", revision="rev", p95=16.0, shots=100):
    return {"backend": backend, "scenario": scenario, "candidate_id": backend,
            "trials": [trial(backend, scenario, revision, p95, shots) for _ in range(3)]}


class ServerArtifactTests(unittest.TestCase):
    def test_accepts_balanced_server_workload(self):
        result = compare(report("ace", p95=16.2), report("acf", p95=16.0))
        self.assertAlmostEqual(result["ace_minus_acf3_median"]["tick_delta_p95_ms"], 0.2)

    def test_rejects_nonzero_active_bullets(self):
        bad = report("ace")
        bad["trials"][0]["fixture"]["profile_backend_zero_at_stop"] = 0
        with self.assertRaisesRegex(ValueError, "zero tracked/backend"):
            summarize(bad)

    def test_rejects_workload_mismatch(self):
        with self.assertRaisesRegex(ValueError, "workload"):
            compare(report("ace", shots=100), report("acf", shots=99))

    def test_rejects_missing_revision(self):
        with self.assertRaisesRegex(ValueError, "revision"):
            summarize(report("ace", revision=None))

    def test_rejects_removal_mismatch(self):
        bad = report("ace")
        bad["trials"][0]["fixture"]["profile_bullets_removed"] = 99
        with self.assertRaisesRegex(ValueError, "removal count"):
            summarize(bad)

    def test_rejects_missing_hitch_fields(self):
        bad = report("ace")
        del bad["trials"][0]["summary"]["hitches_over_25ms"]
        with self.assertRaisesRegex(ValueError, "hitch fields"):
            summarize(bad)

    def test_rejects_missing_runtime_provenance(self):
        bad = report("ace")
        del bad["trials"][0]["bridge_session_id"]
        with self.assertRaisesRegex(ValueError, "session identity"):
            summarize(bad)

    def test_rejects_backend_marker_mismatch(self):
        bad = report("ace")
        bad["trials"][0]["backend_detected"] = "acf"
        with self.assertRaisesRegex(ValueError, "backend marker"):
            summarize(bad)

    def test_rejects_server_configuration_mismatch(self):
        ace = report("ace")
        acf = report("acf")
        acf["trials"][1]["server"]["profile_duration"] = 9.0
        with self.assertRaisesRegex(ValueError, "configuration signatures"):
            summarize(acf)

    def test_accepts_acf3_alias_for_runtime_acf_marker(self):
        acf3 = report("acf")
        acf3["backend"] = "acf3"
        result = compare(report("ace"), acf3)
        self.assertEqual(result["acf3"]["backend"], "acf3")

    def test_rejects_mixed_bridge_sessions(self):
        bad = report("ace")
        bad["trials"][1]["bridge_session_id"] = "session-2"
        with self.assertRaisesRegex(ValueError, "multiple bridge server sessions"):
            summarize(bad)


if __name__ == "__main__":
    unittest.main()
