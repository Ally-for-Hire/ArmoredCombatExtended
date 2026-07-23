"""Fixed-budget ACE/ACF experiment loop inspired by karpathy/autoresearch.

The server and scenario stimulus are external. This controller only injects start/stop/mark
commands and records immutable JSON artifacts, so it can reuse one already-running server.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import statistics
import time

from profile_control import DEFAULT_DATA, send, wait_ack


def latest_result(output_dir: Path, backend: str, scenario: str, candidate_id: str,
                  control_nonce: str) -> dict:
    safe_scenario = re.sub(r"[^A-Za-z0-9_.-]", "_", scenario)
    candidates = sorted(output_dir.glob(f"{backend}_{safe_scenario}_*.json"), key=lambda p: p.stat().st_mtime)
    for path in reversed(candidates):
        result = json.loads(path.read_text(encoding="utf-8"))
        if str(result.get("control_nonce")) == str(control_nonce) and result.get("candidate_id") == candidate_id:
            return result
    raise RuntimeError("profile artifact was not written by the shared server")


def score(result: dict) -> float:
    return float(result.get("summary", {}).get("tick_delta_p95_ms", float("inf")))


def validate_fixture(result: dict, scenario: str) -> None:
    fixture = result.get("fixture") or {}
    errors = int(fixture.get("errors") or 0)
    if errors:
        raise RuntimeError(f"fixture rejected {errors} calls: {fixture.get('last_error', '')}")
    if scenario == "spall" and (int(fixture.get("spall_errors") or 0) or int(fixture.get("spall_calls") or 0) != 1):
        raise RuntimeError(f"spall fixture rejected: calls={fixture.get('spall_calls', 0)} errors={fixture.get('spall_errors', 0)}")
    if scenario in {"vehicle_driving", "driving"}:
        target = int(fixture.get("drive_target") or 0)
        steps = int(fixture.get("drive_steps") or 0)
        if target <= 0 or steps != target:
            raise RuntimeError(f"driving fixture incomplete: {steps}/{target} force steps")
    if scenario == "entity_tracking":
        target = int(fixture.get("tracking_target") or 0)
        scans = int(fixture.get("tracking_scans") or 0)
        if target <= 0 or scans != target:
            raise RuntimeError(f"tracking fixture incomplete: {scans}/{target} scans")
    if scenario == "networking":
        target = int(fixture.get("network_target") or 0)
        messages = int(fixture.get("network_messages") or 0)
        if target <= 0 or messages != target:
            raise RuntimeError(f"network fixture incomplete: {messages}/{target} messages")
    if scenario == "tank_duel_30s":
        if int(fixture.get("tank_errors") or 0):
            raise RuntimeError(f"tank duel rejected {fixture.get('tank_errors')} shots: {fixture.get('last_error', '')}")
        if int(fixture.get("profile_bullets_zero_at_stop") or 0) != 1 or int(fixture.get("profile_backend_zero_at_stop") or 0) != 1 or int(fixture.get("profile_backend_active_baseline") or 0) != 0 or int(fixture.get("profile_bullet_cleanup_errors") or 0):
            raise RuntimeError(f"tank duel did not prove zero active bullets: tracked={fixture.get('profile_bullets_active')}, backend={fixture.get('profile_backend_active_at_stop')}, baseline={fixture.get('profile_backend_active_baseline')}, cleanup_errors={fixture.get('profile_bullet_cleanup_errors')}")
        for side in ("a", "b"):
            shots = int(fixture.get(f"tank_shots_{side}") or 0)
            shot_target = int(fixture.get("tank_shot_target") or 0)
            penetrations = int(fixture.get(f"tank_penetrations_{side}") or 0)
            callback_penetrations = int(fixture.get(f"tank_callback_penetrations_{side}") or 0)
            entity_damage = int(fixture.get(f"tank_entity_damage_{side}") or 0)
            if shot_target <= 0 or shots != shot_target or penetrations != shot_target or callback_penetrations != shot_target:
                raise RuntimeError(f"tank duel side {side} incomplete: shots={shots}/{shot_target}, penetrations={penetrations}, callback_penetrations={callback_penetrations}, entity_damage={entity_damage}")
    if scenario == "spall":
        raise RuntimeError("spall timing is inadmissible until internally spawned fragments have per-bullet lifetime tracking")
    if scenario in {"shooting", "rounds", "mixed_combat"}:
        target = int(fixture.get("shot_target") or 0)
        shots = int(fixture.get("shots") or 0)
        if target <= 0 or shots != target:
            raise RuntimeError(f"fixture stimulus incomplete: {shots}/{target} shots")
        if int(fixture.get("profile_bullets_zero_at_stop") or 0) != 1 or int(fixture.get("profile_backend_zero_at_stop") or 0) != 1 or int(fixture.get("profile_backend_active_baseline") or 0) != 0 or int(fixture.get("profile_bullet_cleanup_errors") or 0):
            raise RuntimeError(f"fixture did not prove zero active bullets: tracked={fixture.get('profile_bullets_active')}, backend={fixture.get('profile_backend_active_at_stop')}, baseline={fixture.get('profile_backend_active_baseline')}, cleanup_errors={fixture.get('profile_bullet_cleanup_errors')}")


def validate_connected_client(result: dict, minimum_clients: int = 1) -> None:
    """Fail closed unless a client actually received and acknowledged the network fixture."""
    fixture = result.get("fixture") or {}
    messages = int(fixture.get("network_messages") or 0)
    clients = int(fixture.get("network_clients") or 0)
    acks = int(fixture.get("network_client_acks") or 0)
    duplicates = int(fixture.get("network_client_duplicates") or 0)
    missing = int(fixture.get("network_client_missing") or 0)
    unmatched = int(fixture.get("network_client_unmatched") or 0)
    frame_samples = int(fixture.get("network_client_frame_samples") or 0)
    rtt_samples = int(fixture.get("network_client_rtt_samples") or 0)
    if clients < minimum_clients:
        raise RuntimeError(f"connected-client gate requires {minimum_clients} client(s), observed {clients}")
    expected_acks = messages * clients
    if messages <= 0 or acks != expected_acks:
        raise RuntimeError(f"client receipt gate incomplete: messages={messages}, clients={clients}, acknowledgements={acks}/{expected_acks}")
    if unmatched or duplicates or missing or frame_samples < acks or rtt_samples < acks:
        raise RuntimeError(
            f"client telemetry incomplete: unmatched={unmatched}, duplicates={duplicates}, missing={missing}, frame_samples={frame_samples}/{acks}, rtt_samples={rtt_samples}/{acks}"
        )
    backend_mismatch = int(fixture.get("network_client_backend_mismatch") or 0)
    backend_states = set(fixture.get("network_client_backend_states") or [])
    expected_backend = result_backend(result)
    if not backend_states or backend_states != {expected_backend} or backend_mismatch:
        raise RuntimeError(
            f"client/backend namespace mismatch: server={expected_backend}, client_states={sorted(backend_states)}, mismatches={backend_mismatch}"
        )


def result_backend(result: dict) -> str:
    """Return the backend identity carried by a trial artifact."""
    return str(result.get("backend_detected") or result.get("backend") or "unknown")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=("ace", "acf"))
    parser.add_argument("scenario")
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--warmup", type=float, default=5)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--backend-source-revision", help="declared mounted backend Git revision recorded in each trial")
    parser.add_argument("--gprofiler", nargs="*", default=[])
    parser.add_argument("--require-connected-client", action="store_true", help="fail unless each trial has client receipts, frame samples, and RTT samples")
    parser.add_argument("--minimum-clients", type=int, default=1)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_DATA / "ace_acf_profiles")
    parser.add_argument("--stimulus", nargs=argparse.REMAINDER, help="optional external scenario command")
    parser.add_argument("--cooldown", type=float, default=2.0)
    args = parser.parse_args()

    results = []
    values = []
    started_at = time.monotonic()
    for trial in range(1, args.trials + 1):
        if trial > 1:
            time.sleep(args.cooldown)
        start_nonce = send(args.data_dir, {"op": "start", "backend": args.backend, "scenario": args.scenario,
                             "candidate_id": args.candidate_id, "backend_source_revision": args.backend_source_revision, "warmup": args.warmup,
                             "stimulus_duration": args.duration,
                             "duration": args.duration + args.warmup + 30, "sample_every": 6, "nonce": str(time.time_ns()),
                             "attribution": args.gprofiler})
        start_ack = {"ok": False}
        try:
            start_ack = wait_ack(args.data_dir, start_nonce)
            if not start_ack.get("ok"):
                raise RuntimeError(start_ack.get("error", "server rejected profile start"))
            if args.stimulus:
                subprocess.run(args.stimulus, check=True)
            time.sleep(args.duration + args.warmup + 0.25)
        finally:
            if start_ack.get("ok"):
                stop_nonce = send(args.data_dir, {"op": "stop", "reason": f"trial_{trial}", "nonce": str(time.time_ns())})
                stop_ack = wait_ack(args.data_dir, stop_nonce)
                if not stop_ack.get("ok"):
                    raise RuntimeError("server rejected profile stop")
        result = latest_result(args.output_dir, args.backend, args.scenario,
                               args.candidate_id, start_nonce)
        validate_fixture(result, args.scenario)
        if args.require_connected_client:
            validate_connected_client(result, args.minimum_clients)
        result["trial"] = trial
        result["score_tick_delta_p95_ms"] = score(result)
        values.append(result["score_tick_delta_p95_ms"])
        result["decision"] = "record-only"
        results.append(result)
        print(json.dumps({"trial": trial, "score_tick_delta_p95_ms": result["score_tick_delta_p95_ms"]}))

    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = args.output_dir / f"autoresearch_{args.backend}_{args.scenario}_{int(time.time())}.json"
    report.write_text(json.dumps({"schema": 2, "backend": args.backend, "scenario": args.scenario,
                                  "candidate_id": args.candidate_id, "trials": results,
                                  "metric": "server_tick_delta_p95_ms",
                                  "statistics": {"n": len(values), "median_ms": statistics.median(values),
                                                 "mean_ms": statistics.mean(values),
                                                 "stdev_ms": statistics.stdev(values) if len(values) > 1 else 0.0,
                                                 "min_ms": min(values), "max_ms": max(values)},
                                  "controller_elapsed_seconds": time.monotonic() - started_at}, indent=2), encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
