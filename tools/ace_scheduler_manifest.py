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

def reviewed(*lines: int) -> frozenset[int]:
    return frozenset(lines)


# Every discovered row must appear here. This is deliberately line-specific: broad path or
# realm defaults would make --strict look green while silently classifying a new callback.
REVIEWED_ROWS = {
    "lua/acf/client/cl_acemenu_gui.lua": [(reviewed(469, 790), "engine-bound", "realm/input/presentation contract")],
    "lua/acf/client/cl_acfballistics.lua": [(reviewed(14), "engine-bound", "realm/input/presentation contract")],
    "lua/acf/client/cl_soundbase.lua": [(reviewed(698), "engine-bound", "realm/input/presentation contract")],
    "lua/acf/server/sv_ace_renderqueue.lua": [
        (reviewed(85, 101), "engine-bound", "load-order/compatibility or server callback contract"),
        (reviewed(94), "migrated", "ACE.RenderPropDamage"),
    ],
    "lua/acf/server/sv_ace_scheduler.lua": [(reviewed(175, 275), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/server/sv_acfballistics.lua": [(reviewed(335), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/server/sv_acfdamage.lua": [(reviewed(319, 1681), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/server/sv_acfpermission.lua": [
        (reviewed(111, 159), "engine-bound", "load-order/compatibility or server callback contract"),
        (reviewed(525, 561, 567), "migrated", "ACE.PermissionModeThink"),
    ],
    "lua/acf/server/sv_contraption.lua": [
        (reviewed(108), "engine-bound", "load-order/compatibility or server callback contract"),
        (reviewed(324, 329, 338, 347), "migrated", "ACE.PeriodicCleanup"),
    ],
    "lua/acf/server/sv_contraptionlegality.lua": [(reviewed(76), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/server/sv_crewseat_base.lua": [(reviewed(105), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/server/sv_pointshandling.lua": [(reviewed(465, 468, 470), "migrated", "ACE.PointFlush")],
    "lua/acf/shared/armor/du.lua": [(reviewed(67, 96), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/shared/armor/era.lua": [(reviewed(106, 124), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/shared/compatibility/cppiCompatibility.lua": [(reviewed(1), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/shared/fuses/e_plunging.lua": [(reviewed(73), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/shared/rounds/roundclusterap.lua": [(reviewed(209), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/shared/rounds/roundclusterhe.lua": [(reviewed(230), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/shared/rounds/roundclusterheat.lua": [(reviewed(301), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/shared/sh_ace_functions.lua": [(reviewed(479, 491), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/shared/sh_ace_sound_loader.lua": [(reviewed(80), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/shared/sh_acfm_roundinject.lua": [(reviewed(182, 183, 184), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/autorun/acf_globals.lua": [
        (reviewed(599, 606), "engine-bound", "initialization/realm contract"),
        (reviewed(681, 685, 694, 699), "migrated", "ACE.Wind"),
    ],
    "lua/autorun/client/cl_ace_vignette.lua": [(reviewed(9), "engine-bound", "realm/input/presentation contract")],
    "lua/autorun/client/cl_acfm_menuinject.lua": [(reviewed(299, 308, 372, 379), "engine-bound", "realm/input/presentation contract")],
    "lua/autorun/server/sv_acf_missiles.lua": [(reviewed(242, 251), "engine-bound", "initialization/realm contract")],
    "lua/entities/ace_crewseat_driver/init.lua": [
        (reviewed(69), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
        (reviewed(200), "blocked", "entity validity and delayed-callback contract"),
    ],
    "lua/entities/ace_crewseat_gunner/init.lua": [
        (reviewed(86), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
        (reviewed(190), "blocked", "entity validity and delayed-callback contract"),
    ],
    "lua/entities/ace_crewseat_loader/init.lua": [(reviewed(128), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_debris.lua": [(reviewed(29), "blocked", "entity validity and delayed-callback contract")],
    "lua/entities/ace_ecm/init.lua": [(reviewed(73, 89, 92), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_explosive/init.lua": [(reviewed(167), "blocked", "entity validity and delayed-callback contract")],
    "lua/entities/ace_explosive_prebuilt/init.lua": [(reviewed(153), "blocked", "entity validity and delayed-callback contract")],
    "lua/entities/ace_flare/init.lua": [
        (reviewed(34), "blocked", "entity validity and delayed-callback contract"),
        (reviewed(52, 68), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
    ],
    "lua/entities/ace_gforce_meter/init.lua": [(reviewed(159, 166), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_grenade/init.lua": [(reviewed(34), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_irst/init.lua": [(reviewed(417, 446), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_mine/init.lua": [
        (reviewed(40, 79), "blocked", "entity validity and delayed-callback contract"),
        (reviewed(93), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
    ],
    "lua/entities/ace_missile/init.lua": [(reviewed(114, 121, 657), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/ace_rwr_dir/init.lua": [(reviewed(86, 89), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_rwr_sphere/init.lua": [(reviewed(84, 87), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_scalability/init.lua": [(reviewed(147), "blocked", "entity validity and delayed-callback contract")],
    "lua/entities/ace_searchradar/init.lua": [(reviewed(146, 267, 273), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_slammine/cl_init.lua": [(reviewed(30), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_slammine/init.lua": [
        (reviewed(71), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
        (reviewed(103), "blocked", "entity validity and delayed-callback contract"),
    ],
    "lua/entities/ace_smokegrenade/init.lua": [(reviewed(43), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_sonar/init.lua": [
        (reviewed(232, 994, 1035), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
        (reviewed(446, 554, 565, 582, 588, 711), "blocked", "entity validity and delayed-callback contract"),
    ],
    "lua/entities/ace_trackingradar/init.lua": [(reviewed(149, 159, 475, 477), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_vheat_source/init.lua": [(reviewed(132, 134), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_wind_sensor/init.lua": [(reviewed(106, 112), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/acf_ammo/init.lua": [(reviewed(786, 837, 870, 876, 882, 933, 962, 990), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_engine/init.lua": [(reviewed(503, 561, 1132), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_explosive/init.lua": [(reviewed(171, 173, 200), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_fueltank/init.lua": [(reviewed(136, 143, 430, 447, 452, 457), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_gearbox/init.lua": [(reviewed(424, 440, 880), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_gun/cl_init.lua": [(reviewed(38), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_gun/init.lua": [(reviewed(327, 540, 601, 745, 846, 1035, 1173), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_missile_to_rack/init.lua": [(reviewed(20), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/acf_missileradar/init.lua": [(reviewed(222, 231), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/acf_opticalcomputer/init.lua": [(reviewed(36), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/acf_rack/init.lua": [(reviewed(327, 330), "blocked", "physics/fuse/entity-state contract")],
    "lua/weapons/gmod_tool/stools/acechaircam.lua": [(reviewed(30), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_antipersonmine/shared.lua": [(reviewed(105), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_antitankmine/shared.lua": [(reviewed(105), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_base/init.lua": [(reviewed(133), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_base/shared.lua": [(reviewed(109, 444), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_boundingmine/shared.lua": [(reviewed(105), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_flaregun/shared.lua": [(reviewed(49), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_grenade/shared.lua": [(reviewed(54, 56, 134), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_javelin/shared.lua": [(reviewed(472), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_minedetector/init.lua": [(reviewed(199, 275, 291, 295, 406, 585), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_minedetector/shared.lua": [(reviewed(270), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_portablemortar/shared.lua": [(reviewed(589), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_slam/shared.lua": [(reviewed(230), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_smokegrenade/shared.lua": [(reviewed(54, 56, 133), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_stinger/shared.lua": [(reviewed(426), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_ace_torch/shared.lua": [(reviewed(58, 78), "engine-bound", "realm/input/presentation contract")],
    "lua/weapons/weapon_szcreator/shared.lua": [(reviewed(147), "engine-bound", "realm/input/presentation contract")],
}

MIGRATED_EVIDENCE = {
    "ACE.PointFlush": ("partial", "native direct/scheduled point parity and teardown; dispatch timing sample only; dynamic mutation sensitivity open"),
    "ACE.PeriodicCleanup": ("partial", "native activation/disable/teardown; active-contraption scaling open"),
    "ACE.PermissionModeThink": ("passing", "native activation/teardown and approximately 10 ms cadence"),
    "ACE.Wind": ("partial", "native activation/disable/teardown; full reset broadcast/cadence parity open"),
    "ACE.RenderPropDamage": ("partial", "LuaJIT coalescing/cadence/reload/teardown; native packet parity open"),
}


def disposition(relative: str, line: int, primitive: str) -> tuple[str, str]:
    for lines, status, reason in REVIEWED_ROWS.get(relative, []):
        if line in lines:
            return status, reason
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
            row = {
                "source": relative,
                "line": index + 1,
                "primitive": primitive,
                "context_symbol": nearest_symbol(lines, index),
                "context_symbol_basis": "nearest preceding function declaration; not ownership proof",
                "status": status,
                "reason": reason,
            }
            if status == "migrated":
                row["evidence_state"], row["evidence"] = MIGRATED_EVIDENCE[reason]
            rows.append(row)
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
