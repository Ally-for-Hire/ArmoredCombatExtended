"""Compare accepted server-side ACE/ACF3 artifacts for one workload."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path


BALLISTIC = {"tank_duel_30s", "shooting", "rounds", "mixed_combat"}
REQUIRED_BRIDGE_REVISION = "termination-balanced-v1-20260723"


def load(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value.get("trials"), list) or not value["trials"]:
        raise ValueError(f"artifact has no trials: {path}")
    return value


def _positive_int(fixture: dict, key: str, label: str) -> int:
    value = int(fixture.get(key) or 0)
    if value <= 0:
        raise ValueError(f"{label} is missing or non-positive: {key}={value}")
    return value


def workload_signature(scenario: str, fixture: dict) -> tuple:
    if scenario == "tank_duel_30s":
        target = _positive_int(fixture, "tank_shot_target", "tank shot target")
        return (scenario, target, int(fixture.get("tank_shots_a") or 0), int(fixture.get("tank_shots_b") or 0))
    if scenario in BALLISTIC:
        target = _positive_int(fixture, "shot_target", "shot target")
        return (scenario, target, int(fixture.get("shots") or 0))
    if scenario in {"vehicle_driving", "driving"}:
        target = _positive_int(fixture, "drive_target", "drive target")
        return (scenario, target, int(fixture.get("drive_steps") or 0))
    if scenario == "entity_tracking":
        target = _positive_int(fixture, "tracking_target", "tracking target")
        return (scenario, target, int(fixture.get("tracking_scans") or 0))
    raise ValueError(f"unsupported server comparison scenario: {scenario}")


def validate_trial(report: dict, trial: dict) -> dict:
    scenario = str(report.get("scenario"))
    expected_backend = "acf" if report.get("backend") == "acf3" else report.get("backend")
    fixture = trial.get("fixture") or {}
    errors = int(fixture.get("errors") or 0) + int(fixture.get("tank_errors") or 0)
    if errors:
        raise ValueError(f"fixture errors={errors}: {fixture.get('last_error', '')}")
    if scenario in BALLISTIC:
        if int(fixture.get("profile_bullets_zero_at_stop") or 0) != 1 or int(fixture.get("profile_backend_zero_at_stop") or 0) != 1:
            raise ValueError("ballistic trial did not prove zero tracked/backend bullets at stop")
        if int(fixture.get("profile_backend_active_baseline") or 0) != 0 or int(fixture.get("profile_bullet_cleanup_errors") or 0):
            raise ValueError("ballistic trial failed baseline or cleanup invariant")
        expected_removed = 120 if scenario == "tank_duel_30s" else _positive_int(fixture, "shot_target", "shot target")
        if int(fixture.get("profile_bullets_removed") or 0) != expected_removed:
            raise ValueError(f"ballistic removal count mismatch: {fixture.get('profile_bullets_removed')} target={expected_removed}")
        if scenario == "tank_duel_30s":
            target = _positive_int(fixture, "tank_shot_target", "tank shot target")
            for side in ("a", "b"):
                for key in (f"tank_shots_{side}", f"tank_penetrations_{side}", f"tank_callback_penetrations_{side}"):
                    if int(fixture.get(key) or 0) != target:
                        raise ValueError(f"tank counter mismatch: {key}={fixture.get(key)} target={target}")
        elif int(fixture.get("shots") or 0) != _positive_int(fixture, "shot_target", "shot target"):
            raise ValueError("direct ballistic shot count does not equal target")
    elif scenario in {"vehicle_driving", "driving"}:
        if int(fixture.get("drive_steps") or 0) != _positive_int(fixture, "drive_target", "drive target"):
            raise ValueError("driving steps do not equal target")
    elif scenario == "entity_tracking":
        if int(fixture.get("tracking_scans") or 0) != _positive_int(fixture, "tracking_target", "tracking target"):
            raise ValueError("tracking scans do not equal target")
    else:
        raise ValueError(f"unsupported server comparison scenario: {scenario}")

    summary = trial.get("summary") or {}
    server = trial.get("server") or {}
    if trial.get("bridge_revision") != REQUIRED_BRIDGE_REVISION:
        raise ValueError("artifact was produced by an unsupported profiling bridge revision")
    if not trial.get("bridge_session_id"):
        raise ValueError("artifact lacks bridge process session identity")
    if trial.get("backend_detected") != expected_backend:
        raise ValueError("runtime backend marker disagrees with declared backend")
    if server.get("gprofiler") is not True:
        raise ValueError("artifact lacks active GProfiler runtime marker")
    required_server = ("map", "tick_interval", "sv_hibernate_think", "profile_warmup", "profile_duration", "profile_sample_every")
    if any(key not in server for key in required_server):
        raise ValueError("artifact lacks complete server configuration signature")
    if server["sv_hibernate_think"] != 1:
        raise ValueError("server hibernation must be disabled for timing comparison")
    if float(server["tick_interval"]) <= 0 or float(server["profile_duration"]) <= 0 or int(server["profile_sample_every"]) <= 0:
        raise ValueError("artifact has invalid server timing configuration")
    metrics = {key: float(summary[key]) for key in ("tick_delta_p95_ms", "tick_delta_p99_ms", "tick_delta_p999_ms", "tick_delta_max_ms")}
    if not all(math.isfinite(value) for value in metrics.values()):
        raise ValueError("server timing summary contains a non-finite value")
    return {
        "metrics": metrics,
        "workload": workload_signature(scenario, fixture),
        "revision": trial.get("backend_source_revision"),
        "config": tuple(server[key] for key in required_server),
        "session": trial["bridge_session_id"],
    }


def summarize(report: dict) -> dict:
    backend = report.get("backend")
    if backend not in {"ace", "acf", "acf3"}:
        raise ValueError(f"unknown backend identity: {backend}")
    trials = [validate_trial(report, trial) for trial in report["trials"]]
    revisions = {trial["revision"] for trial in trials}
    if revisions == {None} or "" in revisions or len(revisions) != 1:
        raise ValueError(f"artifact lacks one declared backend source revision: {backend}")
    configs = {trial["config"] for trial in trials}
    if len(configs) != 1:
        raise ValueError(f"artifact has inconsistent server configuration signatures: {backend}")
    sessions = {trial["session"] for trial in trials}
    if len(sessions) != 1:
        raise ValueError(f"artifact combines multiple bridge server sessions: {backend}")
    required_hitches = ("hitches_over_25ms", "hitches_over_50ms", "hitches_over_100ms")
    for trial in report["trials"]:
        summary = trial.get("summary") or {}
        missing = [key for key in required_hitches if key not in summary]
        if missing:
            raise ValueError(f"trial summary missing hitch fields: {', '.join(missing)}")
    return {
        "backend": backend,
        "scenario": report.get("scenario"),
        "candidate_id": report.get("candidate_id"),
        "backend_source_revision": next(iter(revisions)),
        "config": next(iter(configs)),
        "bridge_session_id": next(iter(sessions)),
        "trials": len(trials),
        "workloads": [trial["workload"] for trial in trials],
        "median": {key: statistics.median(trial["metrics"][key] for trial in trials) for key in trials[0]["metrics"]},
        "hitches_over_25ms": [int(report["trials"][index]["summary"]["hitches_over_25ms"]) for index in range(len(trials))],
        "hitches_over_50ms": [int(report["trials"][index]["summary"]["hitches_over_50ms"]) for index in range(len(trials))],
        "hitches_over_100ms": [int(report["trials"][index]["summary"]["hitches_over_100ms"]) for index in range(len(trials))],
    }


def compare(left: dict, right: dict) -> dict:
    ace, acf = summarize(left), summarize(right)
    if ace["backend"] != "ace" or acf["backend"] not in {"acf", "acf3"}:
        raise ValueError(f"backend identity mismatch: expected ACE then ACF3, got {ace['backend']} then {acf['backend']}")
    if ace["scenario"] != acf["scenario"] or ace["trials"] != acf["trials"] or ace["workloads"] != acf["workloads"]:
        raise ValueError("scenario, trial count, or workload signatures do not match")
    if ace["config"] != acf["config"]:
        raise ValueError("server configuration signatures do not match")
    return {
        "schema": 1,
        "warning": "Server-side workload timing only; this does not prove client smoothness or general player experience.",
        "ace": ace,
        "acf3": acf,
        "ace_minus_acf3_median": {key: ace["median"][key] - acf["median"][key] for key in ace["median"]},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("ace", type=Path)
    parser.add_argument("acf3", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = compare(load(args.ace), load(args.acf3))
    encoded = json.dumps(report, indent=2)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(encoded, encoding="utf-8")
    else:
        print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
