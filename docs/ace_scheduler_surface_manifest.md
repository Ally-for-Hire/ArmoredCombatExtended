# ACE Scheduler Surface Manifest

Status: working inventory from upstream `master` at `9e799062`.

This manifest is intentionally source-derived. It records where ACE schedules work, then separates
work that can eventually be represented by an ACE-owned due-time heap from callbacks whose timing or
ownership belongs to Garry's Mod, physics, entity lifecycle, weapons, or presentation. A `pending`
entry is not approved for migration; it means the call site needs a focused parity audit.

## Inventory counts

The first scan found 127 `hook.Add`/`hook.Run` references, 83 timer references, 38
`NextThink`/`SetNextThink` references, and 66 `:Think` references across Lua. These counts include
non-scheduling event hooks and compatibility aliases, so they are discovery counts, not migration
targets. The scan found 79 files with at least one timer, Think/NextThink, or Think/Tick hook.

## Classification rules

| Status | Meaning |
| --- | --- |
| `pending` | Scheduling surface found; exact ownership, cadence, and parity contract still need review. |
| `candidate` | ACE-owned due-time or coalescing work that is a plausible first migration target. |
| `engine-bound` | Keep on the engine callback until a separately measured adapter proves equivalent ordering. |
| `blocked` | Do not route through the shared heap without a new contract or experiment. |
| `migrated` | Routed through the heap and covered by parity, teardown, and performance gates. |

## High-confidence surfaces

| Surface | Source | Initial status | Reason / next evidence |
| --- | --- | --- | --- |
| Point invalidation flush | `lua/acf/server/sv_pointshandling.lua:438` | `migrated (opt-in)` | Existing coalescing queue now has a heap adapter; native load/enable/disable/teardown plus single-prop, two-prop, and cross-contraption CFW parity fixtures passed. A 32-prop removal fixture also preserved point parity; its direct-vs-scheduled flush timings are preliminary dispatch samples, not server-lag measurements. Linked-ammo parity remains a follow-up gate. |
| Contraption periodic cleanup | `lua/acf/server/sv_contraption.lua:324` | `migrated (opt-in)` | Recurring heap node with explicit +3 s reschedule; native load/enable/disable/teardown round-trip passed. Active-contraption scaling remains a performance gate. |
| Permission-mode cadence | `lua/acf/server/sv_acfpermission.lua:520` | `migrated (opt-in)` | ACE-owned self-scheduling mode-think loop now has a heap adapter with explicit next-delay rescheduling and timer restoration on disable. Native registration/activation/teardown passed; measured reschedule interval was `0.009999999999999787` s (approximately 10 ms). |
| Safe-zone transition detector | `lua/acf/server/sv_acfpermission.lua:159` | `candidate` | Due-time polling, but permission semantics require unchanged transition timing. |
| ACE internal clock | `lua/autorun/acf_globals.lua:606` | `engine-bound` | Clock source feeds unrelated consumers; do not replace with scheduler time. |
| Wind reset timer | `lua/autorun/acf_globals.lua:672` | `migrated (opt-in)` | Recurring heap node with explicit +60 s reschedule; native load/enable/disable/teardown round-trip passed. Wind broadcast/state parity and long-run cadence remain performance/behavior gates. |
| ACE scheduler dispatch | `lua/acf/server/sv_ace_scheduler.lua:256` | `migrated` | Prototype adapter only; no gameplay callback is attached yet. |
| Bullet flight Tick | `lua/acf/server/sv_acfballistics.lua:335` | `blocked` | Physics, collision, damage, and authoritative event ordering. |
| Point/damage hook dispatch | `lua/acf/server/sv_acfbase.lua:144-170` | `blocked` | Hook return values are synchronous control flow. |
| Radar/IRST/sonar Think | `lua/entities/ace_searchradar/init.lua:267`, `ace_trackingradar/init.lua:475`, `ace_irst/init.lua:417`, `ace_sonar/init.lua:994` | `pending` | Plausible cadence candidates, but sensor targeting parity and scan cost must be measured first. |
| Missile and ammunition Think | `lua/entities/ace_missile/init.lua:114`, `lua/entities/acf_ammo/init.lua:786` | `blocked` | Guidance, flight, firing, and physics-sensitive state transitions. |
| Engine/gun/gearbox/rack Think | `lua/entities/acf_engine/init.lua:503`, `acf_gun/init.lua:745`, `acf_gearbox/init.lua:424`, `acf_rack/init.lua:327` | `blocked` | Physics and Wire ordering; retain engine callbacks pending proof. |
| Entity lifecycle hooks | `lua/acf/server/sv_contraption.lua:107-163`, `lua/acf/shared/sh_ace_functions.lua:982` | `engine-bound` | Creation/removal ordering and validity guarantees belong to engine hooks. |
| Client render/effect Think | `lua/acf/client/cl_acfballistics.lua:14`, `lua/acf/client/cl_soundbase.lua:698`, `lua/acf/client/cl_acfsetpermission.lua:263` | `engine-bound` | Client presentation is outside the first server scheduler. |

## File-level discovery ledger

The following files were found by the source scan. Group status is deliberately conservative; each
file must be reduced to individual call-site status before the manifest can be considered complete.

### Pending / candidate ACE-owned scheduling

`lua/acf/server/sv_pointshandling.lua`, `lua/acf/server/sv_contraption.lua`,
`lua/acf/server/sv_acfpermission.lua`, `lua/acf/server/sv_contraptionlegality.lua`,
`lua/acf/server/sv_crewseat_base.lua`, `lua/acf/shared/sh_ace_functions.lua`,
`lua/autorun/acf_globals.lua`, `lua/autorun/server/sv_acf_missiles.lua`,
`lua/entities/ace_scalability/init.lua`, `lua/entities/ace_debris.lua`,
`lua/entities/ace_flare/init.lua`, `lua/entities/ace_explosive/init.lua`,
`lua/entities/ace_explosive_prebuilt/init.lua`, `lua/entities/ace_mine/init.lua`,
`lua/entities/ace_slammine/init.lua`, `lua/entities/ace_smokegrenade/init.lua`,
`lua/acf/shared/rounds/roundclusterap.lua`, `lua/acf/shared/rounds/roundclusterhe.lua`,
`lua/acf/shared/rounds/roundclusterheat.lua`, `lua/acf/shared/fuses/e_plunging.lua`.

### Sensor cadence pending parity audit

`lua/entities/ace_ecm/init.lua`, `lua/entities/ace_irst/init.lua`,
`lua/entities/ace_rwr_dir/init.lua`, `lua/entities/ace_rwr_sphere/init.lua`,
`lua/entities/ace_searchradar/init.lua`, `lua/entities/ace_sonar/init.lua`,
`lua/entities/ace_trackingradar/init.lua`, `lua/entities/ace_vheat_source/init.lua`,
`lua/entities/ace_wind_sensor/init.lua`, `lua/entities/acf_missileradar/init.lua`,
`lua/entities/ace_gforce_meter/init.lua`, `lua/entities/acf_opticalcomputer/init.lua`.

### Engine-bound or blocked simulation / lifecycle

`lua/acf/server/sv_acfballistics.lua`, `lua/acf/server/sv_acfbase.lua`,
`lua/acf/server/sv_acfdamage.lua`, `lua/entities/ace_missile/init.lua`,
`lua/entities/acf_ammo/init.lua`, `lua/entities/acf_engine/init.lua`,
`lua/entities/acf_gun/init.lua`, `lua/entities/acf_gearbox/init.lua`,
`lua/entities/acf_rack/init.lua`, `lua/entities/acf_fueltank/init.lua`,
`lua/entities/acf_explosive/init.lua`, `lua/entities/acf_missile_to_rack/init.lua`,
`lua/entities/ace_crewseat_driver/init.lua`, `lua/entities/ace_crewseat_gunner/init.lua`,
`lua/entities/ace_crewseat_loader/init.lua`, `lua/entities/ace_wind_sensor/init.lua`.

### Client, tools, weapons, compatibility, and initialization pending separate contracts

`lua/acf/client/cl_acemenu_gui.lua`, `lua/acf/client/cl_acfballistics.lua`,
`lua/acf/client/cl_soundbase.lua`, `lua/autorun/client/cl_acfm_menuinject.lua`,
`lua/autorun/client/cl_ace_vignette.lua`, `lua/acf/shared/sh_acfm_roundinject.lua`,
`lua/acf/shared/sh_ace_sound_loader.lua`, `lua/acf/shared/compatibility/cppiCompatibility.lua`,
`lua/acf/shared/armor/du.lua`, `lua/acf/shared/armor/era.lua`,
`lua/weapons/gmod_tool/stools/acearmorprop.lua`, `lua/weapons/gmod_tool/stools/acechaircam.lua`,
`lua/weapons/weapon_ace_base/init.lua`, `lua/weapons/weapon_ace_base/shared.lua`,
`lua/weapons/weapon_ace_antipersonmine/shared.lua`, `lua/weapons/weapon_ace_antitankmine/shared.lua`,
`lua/weapons/weapon_ace_boundingmine/shared.lua`, `lua/weapons/weapon_ace_flaregun/shared.lua`,
`lua/weapons/weapon_ace_grenade/shared.lua`, `lua/weapons/weapon_ace_javelin/shared.lua`,
`lua/weapons/weapon_ace_minedetector/init.lua`, `lua/weapons/weapon_ace_minedetector/shared.lua`,
`lua/weapons/weapon_ace_portablemortar/shared.lua`, `lua/weapons/weapon_ace_slam/shared.lua`,
`lua/weapons/weapon_ace_smokegrenade/shared.lua`, `lua/weapons/weapon_ace_stinger/shared.lua`,
`lua/weapons/weapon_ace_torch/shared.lua`, `lua/weapons/weapon_szcreator/shared.lua`,
`lua/entities/acf_gun/cl_init.lua`, `lua/entities/ace_slammine/cl_init.lua`.

The discovery set also includes these event-only or compatibility files; they are intentionally
listed even though their matches are not all due-time work: `lua/cfw/extensions/ace_sv.lua`,
`lua/acf/client/cl_acfpermission.lua`, `lua/acf/client/gui/cl_acfsetpermission.lua`,
`lua/acf/client/cl_acfrender.lua`, `lua/autorun/ace_legacy_vehicles.lua`,
`lua/autorun/ace_legacy_tools.lua`, `lua/autorun/ace_legacy_convars.lua`,
`lua/autorun/server/sv_ace_primitive_compat.lua`, `lua/acf/server/permissionmodes/acf_pmode_battle.lua`,
`lua/acf/shared/compatibility/cppiCompatibility.lua`, and the ACE test hook fixtures under
`lua/tests/ace/`. These remain `engine-bound` or `pending` until their hook return/lifecycle
contracts are independently audited; they are not implicit heap migration targets.

## Completion gates

This ledger is complete only when every discovered call site has an individual status and evidence
link. A migration batch must pass the LuaJIT contract/stress tests, `test.py`, the regression guard,
and a focused parity/teardown benchmark. A server gate is one bounded launch for the batch; no client
launch is implied. Any changed public-repository head receives a fresh read-only review before push.
