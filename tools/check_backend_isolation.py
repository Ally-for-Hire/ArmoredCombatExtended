"""Check that the server and client expose one coherent ACE/ACF backend."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


BACKEND_DIRS = {
    "ace": ("ArmoredCombatExtended",),
    "acf": ("ACF-3",),
}


def git_head(path: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def inspect_root(root: Path) -> dict:
    entries = {}
    for backend, names in BACKEND_DIRS.items():
        for name in names:
            path = root / name
            if not path.is_dir() or not ((path / "lua").is_dir() or (path / "addon.json").is_file()):
                continue
            entries[backend] = {
                "name": name,
                "path": str(path),
                "resolved": str(path.resolve()),
                "git_head": git_head(path.resolve()),
            }
    return {"root": str(root), "active": entries, "detection": "known direct addon names with lua/ or addon.json"}


def check(server_root: Path, client_root: Path | None, expected: str | None) -> dict:
    server = inspect_root(server_root)
    client = inspect_root(client_root) if client_root else None
    errors = []
    server_backends = set(server["active"])
    if len(server_backends) != 1:
        errors.append(f"server must expose exactly one backend, found {sorted(server_backends)}")
    if expected and server_backends != {expected}:
        errors.append(f"server backend is {sorted(server_backends)}, expected {expected}")
    if client:
        client_backends = set(client["active"])
        if len(client_backends) != 1:
            errors.append(f"client must expose exactly one backend, found {sorted(client_backends)}")
        if server_backends and client_backends and server_backends != client_backends:
            errors.append(f"server/client backend mismatch: server={sorted(server_backends)}, client={sorted(client_backends)}")
    return {"ok": not errors, "errors": errors, "server": server, "client": client}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-addons", type=Path, required=True)
    parser.add_argument("--client-addons", type=Path)
    parser.add_argument("--expected", choices=sorted(BACKEND_DIRS))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = check(args.server_addons.resolve(), args.client_addons.resolve() if args.client_addons else None, args.expected)
    encoded = json.dumps(report, indent=2)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(encoded, encoding="utf-8")
    print(encoded)
    if not report["ok"]:
        for error in report["errors"]:
            print(f"ERROR: {error}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
