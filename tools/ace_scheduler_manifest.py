"""Generate a source-derived ACE scheduling-surface inventory.

The output is deliberately an inventory, not an approval mechanism: rows that do not match a
known disposition are emitted as ``pending`` so a future migration cannot hide an unreviewed
callback behind a broad file-level classification.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


FUNCTION_RE = re.compile(
    r"(?:^|\s)(?:local\s+)?(?:function\s+([\w.:]+)|([\w.]+)\s*=\s*function)"
)
SURFACE_RE = re.compile(
    r"timer\.(?:Create|Simple|Adjust|Remove)|"
    r"(?:ACE\.)?Scheduler\.RegisterAdapter\s*\(|"
    r"\b(?:NextThink|SetNextThink)\s*\(|"
    r"hook\.Add\s*\(\s*[\"'](?:Think|Tick)[\"']|"
    r"function\s+(?:ENT|SWEP):Think\s*\("
)

MIGRATED_RANGES = {
    "lua/acf/server/sv_pointshandling.lua": [(438, 500, "ACE.PointFlush")],
    "lua/acf/server/sv_contraption.lua": [(324, 360, "ACE.PeriodicCleanup")],
    "lua/acf/server/sv_acfpermission.lua": [(514, 570, "ACE.PermissionModeThink")],
    "lua/autorun/acf_globals.lua": [(672, 710, "ACE.Wind")],
    "lua/acf/server/sv_ace_renderqueue.lua": [(94, 94, "ACE.RenderPropDamage")],
}

BLOCKED_PARTS = (
    "/rounds/", "/fuses/", "/armor/", "sv_acfballistics.lua", "sv_acfdamage.lua",
    "/entities/ace_missile/", "/entities/acf_ammo/", "/entities/acf_engine/",
    "/entities/acf_gun/", "/entities/acf_gearbox/", "/entities/acf_rack/",
    "/entities/acf_fueltank/", "/entities/acf_explosive/",
)


def disposition(relative: str, line: int, primitive: str) -> tuple[str, str]:
    for start, end, key in MIGRATED_RANGES.get(relative, []):
        if start <= line <= end:
            return "migrated", key

    if "/client/" in relative or "/weapons/" in relative:
        return "engine-bound", "realm/input/presentation contract"
    if any(part in relative for part in BLOCKED_PARTS):
        return "blocked", "physics/fuse/entity-state contract"
    if "/entities/" in relative:
        if primitive.startswith("function ENT:Think") or primitive.startswith("NextThink"):
            return "engine-bound", "entity Think/lifecycle/Wire ordering contract"
        return "blocked", "entity validity and delayed-callback contract"
    if relative.startswith("lua/acf/shared/") or relative.startswith("lua/acf/server/"):
        return "engine-bound", "load-order/compatibility or server callback contract"
    if relative.startswith("lua/autorun/"):
        return "engine-bound", "initialization/realm contract"
    if primitive.startswith("hook.Add") or primitive in {"NextThink", "SetNextThink"}:
        return "engine-bound", "engine callback/order/lifecycle contract"
    return "pending", "focused ownership and parity audit required"


def nearest_symbol(lines: list[str], index: int) -> str:
    for previous in range(index, max(-1, index - 80), -1):
        match = FUNCTION_RE.search(lines[previous])
        if match:
            return match.group(1) or match.group(2) or "<anonymous>"
    return "<top-level>"


def scan(root: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for path in sorted((root / "lua").rglob("*.lua")):
        relative = path.relative_to(root).as_posix()
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for index, line in enumerate(lines):
            if line.lstrip().startswith("--"):
                continue
            match = SURFACE_RE.search(line)
            if not match:
                continue
            primitive = match.group(0).strip()
            status, reason = disposition(relative, index + 1, primitive)
            rows.append({
                "source": relative,
                "line": index + 1,
                "primitive": primitive,
                "symbol": nearest_symbol(lines, index),
                "status": status,
                "reason": reason,
            })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--strict", action="store_true", help="fail if any row remains pending")
    args = parser.parse_args()

    rows = scan(args.repo.resolve())
    payload = {
        "schema": 1,
        "repo": str(args.repo.resolve()),
        "rows": rows,
        "counts": {status: sum(row["status"] == status for row in rows)
                   for status in ("migrated", "engine-bound", "blocked", "pending")},
    }
    if args.strict and payload["counts"]["pending"]:
        print(f"pending scheduling rows: {payload['counts']['pending']}", file=sys.stderr)
        return 1
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
