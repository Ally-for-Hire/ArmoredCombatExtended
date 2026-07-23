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
import time

from profile_control import DEFAULT_DATA, send, wait_ack


def latest_result(output_dir: Path, backend: str, scenario: str, started_after: float,
                  candidate_id: str, control_nonce: int) -> dict:
    safe_scenario = re.sub(r"[^A-Za-z0-9_.-]", "_", scenario)
    candidates = sorted(output_dir.glob(f"{backend}_{safe_scenario}_*.json"), key=lambda p: p.stat().st_mtime)
    for path in reversed(candidates):
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("control_nonce") == control_nonce and result.get("candidate_id") == candidate_id:
            return result
    raise RuntimeError("profile artifact was not written by the shared server")


def score(result: dict) -> float:
    return float(result.get("summary", {}).get("frametime_p95", float("inf")))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=("ace", "acf"))
    parser.add_argument("scenario")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--warmup", type=float, default=5)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--gprofiler", nargs="*", default=[])
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_DATA / "ace_acf_profiles")
    parser.add_argument("--stimulus", nargs=argparse.REMAINDER, help="optional external scenario command")
    args = parser.parse_args()

    results = []
    incumbent = None
    for trial in range(1, args.trials + 1):
        started_after = time.time()
        start_nonce = send(args.data_dir, {"op": "start", "backend": args.backend, "scenario": args.scenario,
                             "candidate_id": args.candidate_id, "warmup": args.warmup,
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
        result = latest_result(args.output_dir, args.backend, args.scenario, started_after,
                               args.candidate_id, start_nonce)
        result["trial"] = trial
        result["score_tick_delta_p95_ms"] = float(result.get("summary", {}).get("tick_delta_p95_ms", float("inf")))
        result["decision"] = "record-only" if incumbent is None else ("keep" if result["score_tick_delta_p95_ms"] <= incumbent else "discard")
        incumbent = min(incumbent, result["score_tick_delta_p95_ms"]) if incumbent is not None else result["score_tick_delta_p95_ms"]
        results.append(result)
        print(json.dumps({"trial": trial, "score_tick_delta_p95_ms": result["score_tick_delta_p95_ms"], "decision": result["decision"]}))

    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = args.output_dir / f"autoresearch_{args.backend}_{args.scenario}_{int(time.time())}.json"
    report.write_text(json.dumps({"schema": 1, "backend": args.backend, "scenario": args.scenario,
                                  "candidate_id": args.candidate_id, "trials": results,
                                  "metric": "server_tick_delta_p95_ms"}, indent=2), encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
