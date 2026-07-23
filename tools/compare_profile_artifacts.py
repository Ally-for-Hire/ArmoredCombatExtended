"""Compare two controller artifacts only after connected-client acceptance passes."""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from autoresearch_profile import validate_connected_client


def load(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value.get("trials"), list) or not value["trials"]:
        raise ValueError(f"artifact has no trials: {path}")
    return value


def accepted_trials(report: dict) -> list[dict]:
    accepted = []
    for trial in report["trials"]:
        validate_connected_client(trial)
        fixture = trial.get("fixture") or {}
        accepted.append({
            "tick_p95_ms": float(trial.get("summary", {}).get("tick_delta_p95_ms")),
            "client_frame_ms": float(fixture.get("network_client_frame_time_mean")) * 1000,
            "client_real_frame_ms": float(fixture.get("network_client_real_frame_time_mean")) * 1000,
            "rtt_ms": float(fixture.get("network_client_rtt_mean")) * 1000,
            "clients": int(fixture.get("network_clients")),
            "messages": int(fixture.get("network_messages")),
        })
    return accepted


def summarize(report: dict) -> dict:
    trials = accepted_trials(report)
    revisions = {trial.get("backend_source_revision") for trial in report["trials"]}
    if revisions == {None} or "" in revisions:
        raise ValueError(f"artifact lacks declared backend source revision: {report.get('backend')}")
    if len(revisions) != 1:
        display_revisions = sorted((repr(value) for value in revisions))
        raise ValueError(f"artifact has inconsistent backend source revisions: {display_revisions}")
    return {
        "backend": report.get("backend"),
        "scenario": report.get("scenario"),
        "candidate_id": report.get("candidate_id"),
        "backend_source_revision": next(iter(revisions)),
        "trials": len(trials),
        "clients": sorted({trial["clients"] for trial in trials}),
        "messages": sorted({trial["messages"] for trial in trials}),
        "trial_workloads": [(trial["clients"], trial["messages"]) for trial in trials],
        "median": {key: statistics.median(trial[key] for trial in trials) for key in ("tick_p95_ms", "client_frame_ms", "client_real_frame_ms", "rtt_ms")},
    }


def compare(left: dict, right: dict) -> dict:
    ace, acf = summarize(left), summarize(right)
    if ace["backend"] != "ace" or acf["backend"] not in {"acf", "acf3"}:
        raise ValueError(f"backend identity mismatch: expected ACE then ACF3, got {ace['backend']} then {acf['backend']}")
    if ace["scenario"] != acf["scenario"]:
        raise ValueError(f"scenario mismatch: {ace['scenario']} vs {acf['scenario']}")
    if ace["trials"] != acf["trials"] or ace["trial_workloads"] != acf["trial_workloads"]:
        raise ValueError("connected-client workload mismatch")
    return {
        "schema": 1,
        "warning": "This is connected-client telemetry, not proof of visual parity, socket bandwidth, loss, or general player experience.",
        "ace": ace,
        "acf3": acf,
        "ace_minus_acf3_median": {key: ace["median"][key] - acf["median"][key] for key in ace["median"]},
    }


def markdown(report: dict) -> str:
    lines = ["# ACE vs ACF3 connected-client comparison", "", report["warning"], "", "| Metric | ACE | ACF3 | ACE − ACF3 |", "|---|---:|---:|---:|"]
    for key, label in (("tick_p95_ms", "Server tick p95 (ms)"), ("client_frame_ms", "Client FrameTime mean (ms)"), ("client_real_frame_ms", "Client RealFrameTime mean (ms)"), ("rtt_ms", "ACK RTT mean (ms)")):
        lines.append(f"| {label} | {report['ace']['median'][key]:.6f} | {report['acf3']['median'][key]:.6f} | {report['ace_minus_acf3_median'][key]:+.6f} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("ace", type=Path)
    parser.add_argument("acf3", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    report = compare(load(args.ace), load(args.acf3))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown(report), encoding="utf-8")
    if not args.json and not args.markdown:
        print(markdown(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
