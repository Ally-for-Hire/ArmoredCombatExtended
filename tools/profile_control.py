"""Control the mounted ACE/ACF profiler without restarting the shared server."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import time


DEFAULT_DATA = Path(os.environ.get(
    "ACE_ACF_PROFILE_DATA_DIR",
    r"C:\Users\dabes\gmodds\server\garrysmod\data",
))


def send(data_dir: Path, payload: dict) -> str:
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "ace_acf_profile_control.json"
    temp = data_dir / f".ace_acf_profile_control.{time.time_ns()}.tmp"
    temp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    temp.replace(target)
    return str(payload["nonce"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    sub = parser.add_subparsers(dest="op", required=True)

    start = sub.add_parser("start")
    start.add_argument("backend", choices=("ace", "acf"))
    start.add_argument("scenario")
    start.add_argument("--duration", type=float, default=0)
    start.add_argument("--sample-every", type=int, default=6)
    start.add_argument("--warmup", type=float, default=0)
    start.add_argument("--candidate-id", default=None)
    start.add_argument("--backend-source-revision", default=None, help="declared mounted backend Git revision recorded in the artifact")
    start.add_argument("--gprofiler", nargs="*", default=[])

    stop = sub.add_parser("stop")
    stop.add_argument("--reason", default="control")

    mark = sub.add_parser("mark")
    mark.add_argument("name")
    mark.add_argument("--amount", type=int, default=1)

    args = parser.parse_args()
    payload = {"op": args.op, "nonce": str(time.time_ns())}
    if args.op == "start":
        payload.update(backend=args.backend, scenario=args.scenario, duration=args.duration,
                       sample_every=args.sample_every, warmup=args.warmup,
                       candidate_id=args.candidate_id, backend_source_revision=args.backend_source_revision,
                       attribution=args.gprofiler)
    elif args.op == "stop":
        payload["reason"] = args.reason
    else:
        payload.update(name=args.name, amount=args.amount)
    send(args.data_dir, payload)
    print(json.dumps(payload, indent=2))
    return 0


def wait_ack(data_dir: Path, nonce: str, timeout: float = 5.0) -> dict:
    """Wait for the server's nonce-correlated acknowledgement."""
    deadline = time.time() + timeout
    ack_path = data_dir / "ace_acf_profile_ack.json"
    while time.time() < deadline:
        if ack_path.exists():
            try:
                ack = json.loads(ack_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                ack = None
            if ack and str(ack.get("nonce")) == nonce:
                return ack
        time.sleep(0.05)
    raise TimeoutError(f"Timed out waiting for profiler ack nonce {nonce}")


if __name__ == "__main__":
    raise SystemExit(main())
