"""Generate a source-derived ACE scheduling-surface inventory.

The output is deliberately an inventory, not an approval mechanism: rows that do not match a
known disposition are emitted as ``pending`` so a future migration cannot hide an unreviewed
callback behind a broad file-level classification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


FUNCTION_RE = re.compile(
    r"(?:^|\s)(?:local\s+)?(?:function\s+([\w.:]+)|([\w.]+)\s*=\s*function)"
)
SURFACE_RE = re.compile(
    r"timer\.(?:Create|Simple|Adjust|Remove|Exists|RepsLeft)|"
    r"ACE\.ScheduleSafezoneVisualization\s*\(|"
    r"ACE\.ScheduleLegalCheckReset\s*\(|"
    r"(?:ACE\.)?Scheduler\.RegisterAdapter\s*\(|"
    r"\b(?:NextThink|SetNextThink)\s*\(|"
    r"hook\.Add\s*\(\s*[\"'](?:Think|Tick)[\"']|"
    r"function\s+(?:ENT|SWEP):Think\s*\("
)

def reviewed(*lines: int) -> frozenset[tuple[int, int]]:
    return frozenset((line, 1) for line in lines)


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
    "lua/acf/server/sv_ace_safezone.lua": [
        (reviewed(49, 56, 67, 78), "migrated", "ACE.SafezoneVisualization"),
        (reviewed(120, 129, 136), "migrated", "ACE.SafezoneTransition"),
    ],
    "lua/acf/server/sv_ace_legalcheck.lua": [
        (reviewed(54, 63, 78, 85), "migrated", "ACE.ContraptionLegalCheck"),
    ],
    "lua/acf/server/sv_ace_scheduler.lua": [(reviewed(220, 326), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/server/sv_acfballistics.lua": [(reviewed(335), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/server/sv_acfdamage.lua": [(reviewed(319), "blocked", "physics/fuse/entity-state contract"), (reviewed(1682), "migrated", "ACE.DamageDetonationEffect")],
    "lua/acf/server/sv_acfpermission.lua": [
        (reviewed(111), "migrated", "ACE.SafezoneVisualization"),
        (reviewed(509, 545, 551), "migrated", "ACE.PermissionModeThink"),
    ],
    "lua/acf/server/sv_contraption.lua": [
        (reviewed(108), "engine-bound", "load-order/compatibility or server callback contract"),
        (reviewed(324, 329, 338, 347), "migrated", "ACE.PeriodicCleanup"),
    ],
    "lua/acf/server/sv_contraptionlegality.lua": [(reviewed(77), "migrated", "ACE.ContraptionLegalCheck")],
    "lua/acf/server/sv_crewseat_base.lua": [(reviewed(105), "engine-bound", "load-order/compatibility or server callback contract")],
    "lua/acf/server/sv_pointshandling.lua": [(reviewed(465, 468, 470), "migrated", "ACE.PointFlush")],
    "lua/acf/shared/armor/du.lua": [(reviewed(67, 96), "blocked", "physics/fuse/entity-state contract")],
    "lua/acf/shared/armor/era.lua": [(reviewed(105, 106, 124), "blocked", "physics/fuse/entity-state contract")],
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
    "lua/entities/ace_debris.lua": [(reviewed(30), "migrated", "ACE.EntityRemoval")],
    "lua/entities/ace_ecm/init.lua": [(reviewed(73, 89, 92), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_explosive/init.lua": [(reviewed(167), "blocked", "entity validity and delayed-callback contract")],
    "lua/entities/ace_explosive_prebuilt/init.lua": [(reviewed(153), "blocked", "entity validity and delayed-callback contract")],
    "lua/entities/ace_flare/init.lua": [
        (reviewed(35), "migrated", "ACE.EntityRemoval"),
        (reviewed(57, 75), "migrated", "ACE.FlareThink"),
    ],
    "lua/entities/ace_gforce_meter/init.lua": [(reviewed(161, 165, 178), "migrated", "ACE.GForceMeterThink")],
    "lua/entities/ace_grenade/init.lua": [(reviewed(34), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_irst/init.lua": [(reviewed(417, 446), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_mine/init.lua": [
        (reviewed(40, 79), "blocked", "entity validity and delayed-callback contract"),
        (reviewed(93), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
    ],
    "lua/entities/ace_missile/init.lua": [(reviewed(114, 121, 657), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/ace_rwr_dir/init.lua": [(reviewed(86, 89), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_rwr_sphere/init.lua": [(reviewed(84, 87), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_scalability/init.lua": [(reviewed(146, 147), "migrated", "ACE.ScalableResync")],
    "lua/entities/ace_searchradar/init.lua": [(reviewed(146, 267, 273), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_slammine/cl_init.lua": [(reviewed(30), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_slammine/init.lua": [
        (reviewed(71), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
        (reviewed(103), "blocked", "entity validity and delayed-callback contract"),
    ],
    "lua/entities/ace_smokegrenade/init.lua": [(reviewed(43), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_sonar/init.lua": [
        (reviewed(232, 1000, 1041), "engine-bound", "entity Think/lifecycle/Wire ordering contract"),
        (reviewed(446, 594, 717), "blocked", "entity validity and delayed-callback contract"),
        (reviewed(555, 587), "migrated", "ACE.SonarTravelSound"),
        (reviewed(568), "migrated", "ACE.SonarPingExpiry"),
    ],
    "lua/entities/ace_trackingradar/init.lua": [(reviewed(149, 159, 475, 477), "engine-bound", "entity Think/lifecycle/Wire ordering contract")],
    "lua/entities/ace_vheat_source/init.lua": [(reviewed(140, 143, 157), "migrated", "ACE.VHeatSourceThink")],
    "lua/acf/server/sv_ace_wind_sensor_scheduler.lua": [(reviewed(49, 74, 121), "migrated", "ACE.WindSensorThink")],
    "lua/acf/server/sv_ace_scalability_scheduler.lua": [(reviewed(23, 51, 59, 77, 89, 127, 140), "migrated", "ACE.ScalableResync")],
    "lua/acf/server/sv_ace_vheat_source_scheduler.lua": [(reviewed(49, 74, 122), "migrated", "ACE.VHeatSourceThink")],
    "lua/acf/server/sv_ace_gforce_meter_scheduler.lua": [(reviewed(46, 71, 119), "migrated", "ACE.GForceMeterThink")],
    "lua/acf/server/sv_ace_debris_scheduler.lua": [(reviewed(25, 38, 44, 66, 132), "migrated", "ACE.EntityRemoval")],
    "lua/acf/server/sv_ace_gun_autosound_scheduler.lua": [(reviewed(24, 32, 42, 69, 121), "migrated", "ACE.GunAutoSound")],
    "lua/acf/server/sv_ace_ammo_cookoff_scheduler.lua": [(reviewed(24, 37, 51, 73, 127), "migrated", "ACE.AmmoCookoffFlash")],
    "lua/acf/server/sv_ace_damage_effect_scheduler.lua": [(reviewed(24, 32, 44, 70, 118), "migrated", "ACE.DamageDetonationEffect")],
    "lua/acf/server/sv_ace_flare_scheduler.lua": [(reviewed(31, 131, 167, 173), "migrated", "ACE.FlareThink")],
    "lua/acf/server/sv_ace_sonar_scheduler.lua": [
        (reviewed(34, 47, 57, 79), "migrated", "ACE.SonarTravelSound"),
        (reviewed(107, 126, 140, 166), "migrated", "ACE.SonarPingExpiry"),
        (reviewed(283), "migrated", "ACE.SonarTravelSound"),
        (reviewed(284), "migrated", "ACE.SonarPingExpiry"),
    ],
    "lua/entities/ace_wind_sensor/init.lua": [(reviewed(110, 113, 123), "migrated", "ACE.WindSensorThink")],
    "lua/entities/acf_ammo/init.lua": [(reviewed(786, 837, 870, 876, 882, 933, 992), "blocked", "physics/fuse/entity-state contract"), (reviewed(963), "migrated", "ACE.AmmoCookoffFlash")],
    "lua/entities/acf_engine/init.lua": [(reviewed(503, 561, 1132), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_explosive/init.lua": [(reviewed(171, 173, 200), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_fueltank/init.lua": [(reviewed(136, 143, 430, 447, 452, 457), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_gearbox/init.lua": [(reviewed(424, 440, 880), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_gun/cl_init.lua": [(reviewed(38), "blocked", "physics/fuse/entity-state contract")],
    "lua/entities/acf_gun/init.lua": [(reviewed(327, 540, 601, 745, 846, 1035), "blocked", "physics/fuse/entity-state contract"), (reviewed(1174), "migrated", "ACE.GunAutoSound")],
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

REVIEWED_FILE_HASHES = {
    'lua/acf/client/cl_acemenu_gui.lua': '394cfa6c93c0a770fdb07d7a183053a8a927ca9c6251a413dd721e66249350c3',
    'lua/acf/client/cl_acfballistics.lua': '8c606008e7bbfde6a470a43e455e624f15289c20b4cdf6b1b96bea8aba4efa88',
    'lua/acf/client/cl_soundbase.lua': 'e77e615403cb608916e43f34af8abcaf700871d69e6f2325e5f4cecce8c55ea3',
    'lua/acf/server/sv_ace_renderqueue.lua': '24dda5e333d7e8f1349611304dc9e85e40650c1cf9e1551766eeb1598270757e',
    'lua/acf/server/sv_ace_safezone.lua': '8c64609374b32a40da3496db25cc4fadc554e2731700c67152809b6a7003da62',
    'lua/acf/server/sv_ace_legalcheck.lua': '9dcf14326af1a07cdf639d7c94609d87db46e87982af03ff91fcac88f8118152',
    'lua/acf/server/sv_ace_scheduler.lua': '6581cf59353ac1cc6661eab93bffa3125368e34b868652990a67c99fd49c5955',
    'lua/acf/server/sv_ace_wind_sensor_scheduler.lua': '9ae7e2986c50c3f37cee071d7494a94f565b6499beb76183d5407f71c0340329',
    'lua/acf/server/sv_ace_scalability_scheduler.lua': '0d61986e31d9ff6eca91507161e320d0ecb07d9b36a18c139ad7bc59509e8e54',
    'lua/acf/server/sv_acfballistics.lua': 'c416c4e00d297423a9c12358e395b37bc40f9aacfd2fd518750e6e7fb2bd3a99',
    'lua/acf/server/sv_acfdamage.lua': 'd5725ef8f4b6967ffc83b18dcbf40eac67799e7e45e23dc156c16104951e999e',
    'lua/acf/server/sv_acfpermission.lua': '31bc3973e4d41f5f71b3ba831a2de00c102c3d5a0fb9a1f9261d3a19c4b9e655',
    'lua/acf/server/sv_contraption.lua': '962d7f283b25b2548b3d6aecfdf2f317801c602da4b72b024266f8af0611ad23',
    'lua/acf/server/sv_contraptionlegality.lua': 'f0dca5ea5681b0082ce0371d63ac986064b3d998efe2edee0e2fe5df9103248c',
    'lua/acf/server/sv_crewseat_base.lua': '84a3f83ab9356b1178790178de8374d1ebe536b3736187e8a1da72cd1fb04e84',
    'lua/acf/server/sv_pointshandling.lua': '6ccf34121ef2a6eddb741bec01b13b6fa648852f76c8383ce897268bf58b9201',
    'lua/acf/shared/armor/du.lua': '1765176d0994feb23a47532448590288da667d5795509ce014fe4296e7afe3d7',
    'lua/acf/shared/armor/era.lua': '9ef9e02538381172eda45996141c0ef967c0c05faa9a7f6c7aafe7347fed0467',
    'lua/acf/shared/compatibility/cppiCompatibility.lua': 'cf1a4c10df2549a819cb4eebcde4a780cb2315506f7edfcc3667b20b65928679',
    'lua/acf/shared/fuses/e_plunging.lua': '73f2e041c01b7a589a5c45ffecc32c4f61ea361fb0b72143689b67414ebabae9',
    'lua/acf/shared/rounds/roundclusterap.lua': '1a4a96c5b9a9f25abfd91c49f59be5ef1fa7681455bb38d183ef18b3594b9181',
    'lua/acf/shared/rounds/roundclusterhe.lua': '091753ea633aa45916683ef1715005c816a75862333ef071513749b687a64b5b',
    'lua/acf/shared/rounds/roundclusterheat.lua': 'a87355a92f3e1c454d715e5fe0a57d59a1140db20aaa496456926bb20d4326cc',
    'lua/acf/shared/sh_ace_functions.lua': '8fd9af9406bd438341a20a78f24ae0c5f61b92b0c2da007f6723e98d873b6ce9',
    'lua/acf/shared/sh_ace_sound_loader.lua': 'e6b87edb025492f8eda9f1aab7d3fa616b426ba65d3ca2454515054951ae21ea',
    'lua/acf/shared/sh_acfm_roundinject.lua': '2e5ebb302cd5d11f4a8674c18584d877a768f2ae435f54835d406eb3e78639c3',
    'lua/autorun/acf_globals.lua': 'ed65eced8c74ce65be0c274aed8b287fa38a17bfb8376ccfbfc9b4b9ea678ab6',
    'lua/autorun/client/cl_ace_vignette.lua': '923adabba7e039d4a6dc4d40b199e96b1182c8a1ebb6a7fe675b37a96dedbe9c',
    'lua/autorun/client/cl_acfm_menuinject.lua': 'b11c0fc068a1bff325b53f2e8873d72e984c3b2bd874874db869af3fc4f6c136',
    'lua/autorun/server/sv_acf_missiles.lua': '08b5d94cd45c433b0b2ad56bdbe439072e93814d18f363e959ab99ce426ce404',
    'lua/entities/ace_crewseat_driver/init.lua': '57b8beb7a4ca082c4d89fe49577633337c60d6ddc45d2a84650b7b457123602f',
    'lua/entities/ace_crewseat_gunner/init.lua': '654d64401fcd6ea89b6b1ffbd2177936a357d30203758bec0a6ff6e421992ce8',
    'lua/entities/ace_crewseat_loader/init.lua': 'a23b1170d3178e57e2576b696f6c9933b5032c4defecf40c578d663fd0832d07',
    'lua/entities/ace_debris.lua': '0126bae6039d4a7bed4f4606834ef968dc3a2b2119459c3185ef582930886fe8',
    'lua/entities/ace_ecm/init.lua': 'ee0dac09f89f4b9fd8e877b343b0fac4282e59246288abbd5b972c1051aa1097',
    'lua/entities/ace_explosive/init.lua': '4433b504580fa2a0142be3bcbd1e78cae7b775a5239ccb17b6d1274f6f490c58',
    'lua/entities/ace_explosive_prebuilt/init.lua': 'f3b41a5d9e53e5167a8141e54cf25463c01966413cf84f30fa8341feb74a3994',
    'lua/entities/ace_flare/init.lua': 'd342bd1739001803443ddd206404ead3720578278314ab287679b35978cc86e6',
    'lua/entities/ace_gforce_meter/init.lua': 'bde438fadfd068d41cc6dd7bc35879f050746a5c8b8f7e42af1b94aa2c2cfe33',
    'lua/acf/server/sv_ace_gforce_meter_scheduler.lua': '72f34d9b26b747bb097aed025dbd7e13bab8e96fefb43c3e416a0dc6a2ff4be9',
    'lua/acf/server/sv_ace_debris_scheduler.lua': '4ced35a03edbf543a0b46e31ffb3627e1cac51ef487b298d77dbbb2553bec4d8',
    'lua/acf/server/sv_ace_gun_autosound_scheduler.lua': '7c29be7b7bd1892d9647b64f1b8032bc10a04d97baebf031d9c6ac01505e434e',
    'lua/acf/server/sv_ace_ammo_cookoff_scheduler.lua': '9b209ac32d95d7c769f3f29e3c897d3e4e47efeb935904b7136940aa1618cd7d',
    'lua/acf/server/sv_ace_damage_effect_scheduler.lua': '38ed788825d1437eddced18ee1762e6ce1540b6ea6827d2466c242bb83040939',
    'lua/acf/server/sv_ace_flare_scheduler.lua': 'b8ee6454b88d87260dcf57d717fe88a81dc6cb4ba7e082d956a05a618b3bd2c2',
    'lua/entities/ace_wind_sensor/init.lua': 'b49276a98f4824d6010131505db631f31e23b81421c3e1575fc12934bd4b6e5e',
    'lua/entities/ace_grenade/init.lua': '416eb0dcd5b384e7e1127f66eae9b5d1a7d6031d2aaa1c0bd0892f0a571c980b',
    'lua/entities/ace_irst/init.lua': '59f203bb2d3ff1ecdfbc6986856dc6f971fbb3b9d211b8a491395af41baff4a3',
    'lua/entities/ace_mine/init.lua': '683358dde69dd6c96d32eaf8b0f3513108765d72dd5f6107ea83f47d5a3b22c6',
    'lua/entities/ace_missile/init.lua': '77b0b6d9edff7d59d5f1581fecc8a6e5319f5684bd4ba4a7c2dc7d0186c22f90',
    'lua/entities/ace_rwr_dir/init.lua': 'ac3b32705072f845fb1223887aebafd630e911833770b34409323a0727d6ecc4',
    'lua/entities/ace_rwr_sphere/init.lua': '79aa4a58bec4b845cb7227f47d4c447d52977239a40862b4cb3e768f887695c4',
    'lua/entities/ace_scalability/init.lua': 'd5bd0298636d2d6169ea306c884f5aeee71498b6bce3d9b71516c052410e50a8',
    'lua/entities/ace_searchradar/init.lua': 'bc4045c48b85f71eda52d7ed47c1debcc0214483f9cd8cf3e6aedfa168924f21',
    'lua/entities/ace_slammine/cl_init.lua': 'd1a37c94c25b3d7f31d2597c3cec5e5773150697f389997d3a5bf33064fe3e61',
    'lua/entities/ace_slammine/init.lua': 'ac71681068dcc2139c0995b420b6cd414214c977bfc88336b8c1e6d414133410',
    'lua/entities/ace_smokegrenade/init.lua': 'f06ab445e6c6e133ecfcd5498b3510bd5541bc85d568f6bdda0f6f1111900275',
    'lua/entities/ace_sonar/init.lua': '8cf20524aaac35158e1b01a76fccf20933c4a6f040cc8be772103bf154d09f30',
    'lua/acf/server/sv_ace_sonar_scheduler.lua': '67d4c9b6f236d55cd507122c0d08476e77eab396d5f5a472b6c4dde5f5097942',
    'lua/entities/ace_trackingradar/init.lua': '9c04e9839f76e8d4c6362278c1b07189b86fc0a87ce237c38ffe0c05ec7b7547',
    'lua/entities/ace_vheat_source/init.lua': '4256b6710b749adacc18beec7b991d83a6ff913903c478175641e74bd4001e39',
    'lua/acf/server/sv_ace_vheat_source_scheduler.lua': '876a06816d9a1374e69c6f19b28ac4ae99a89cc8342c8c2422b4272f02815c96',
    'lua/entities/acf_ammo/init.lua': 'cf6e9ccc83d0985f63ec42459c623aa8987375554e144bf584e4f460e03495ea',
    'lua/entities/acf_engine/init.lua': '7fbccbf3fe01c49a99c8453da1bddf1b22cc608f58ce249b12ec18221eea8e4e',
    'lua/entities/acf_explosive/init.lua': '2c7c2bcc8cec9d3ddf219e8f83611f6b02d9dfcdecfedc55a48d34bb1f6422fc',
    'lua/entities/acf_fueltank/init.lua': 'a0050a391f320ad39f0a9f85ec503759ba381eb2dc01c494d3129719c6b4a386',
    'lua/entities/acf_gearbox/init.lua': 'dc22067d963bc763a4c73586bb0e7446c372de1f2f8a41319dcb43698d8ab4e7',
    'lua/entities/acf_gun/cl_init.lua': '681b4aefb037bb45884f18fd496411aa988403f6c65fd824203c41f2e4a0df8d',
    'lua/entities/acf_gun/init.lua': '52bc0e10222cabee3dc386510bbc865228a6f00d60439c885575be7a9702538c',
    'lua/entities/acf_missile_to_rack/init.lua': '423665244c18a7df0031f6073882857e77c5419cb9523d654be8b5f6f06f5083',
    'lua/entities/acf_missileradar/init.lua': '7d601a99adbcf8672a87cb7193fe794a9b83e2867d6380bee5c293c4be43975e',
    'lua/entities/acf_opticalcomputer/init.lua': 'ac39509d2a6a9d49b5c2653e64f3ac36c6e62b93d3aeb0e6d03e6bbd76ecaa84',
    'lua/entities/acf_rack/init.lua': 'f1b6cc37aca54300b6c69150192887d00b1fb79320f3153d547f879b390f3b4d',
    'lua/weapons/gmod_tool/stools/acechaircam.lua': '003dbd8139e7d3eb2579691ab2fbb008f790b323a78f496315acbb7f48be90cd',
    'lua/weapons/weapon_ace_antipersonmine/shared.lua': '2d8222d37f4592fe84251b48213e5644c1bb747a5b1e54b901a17af0d4d55b48',
    'lua/weapons/weapon_ace_antitankmine/shared.lua': 'c9b971f5aa372eda530e566f7468da84be947cb458d42932394c1947af411c91',
    'lua/weapons/weapon_ace_base/init.lua': '74888f6932059599ec605c54416a15b8a912f25ba09e285ccaf49e5c471d79cb',
    'lua/weapons/weapon_ace_base/shared.lua': '3ebf92004e4e4af423a21da3ecc7873c60c71bfbf4362b98bd2dfeeeea703302',
    'lua/weapons/weapon_ace_boundingmine/shared.lua': '43a422570b4504bb7d326f043711950dc38a427c0e0a04cc3afe9079cfc98920',
    'lua/weapons/weapon_ace_flaregun/shared.lua': 'b6aefa04ae675f71481af811ed0a243c6eede764835dd5a8816d270576162ea8',
    'lua/weapons/weapon_ace_grenade/shared.lua': '6ae3f1135452426ef6b6d9b302e5d171743cc5f8980583696b457f436c675033',
    'lua/weapons/weapon_ace_javelin/shared.lua': '57183d55fd548b5fea1ea5a732a1994184bcec334e04b6b2d1627190d5e64b36',
    'lua/weapons/weapon_ace_minedetector/init.lua': 'd65a856e2aded276b7526d61abf8a4dcdb24fe285f6f04f5dd0d0708e2ce562f',
    'lua/weapons/weapon_ace_minedetector/shared.lua': 'f9cc89bde01765fd02889507277c8a0cfe4298bdc30dc8b6d43c259b00391de1',
    'lua/weapons/weapon_ace_portablemortar/shared.lua': 'd1b28320c7fce573315d7f92474d0dd06fca73faee46262fb934d2ab4366bd2f',
    'lua/weapons/weapon_ace_slam/shared.lua': '1c9444549c5b0338487352d0405659541e8b05e3ceffaad1c9222fef1982e3a5',
    'lua/weapons/weapon_ace_smokegrenade/shared.lua': '2ccec226e32f23a49a3a7be597523c7f74ed5e7371b0f906c878fe72a7fe7eb5',
    'lua/weapons/weapon_ace_stinger/shared.lua': '871731175451c990f36cc7223c6a9d7344582f89215e93cba4ce61e15cc4eee3',
    'lua/weapons/weapon_ace_torch/shared.lua': '9e626c28a28792e7658dac75222894d5bb9ebd91a5abb8d9329da591bcafda6c',
    'lua/weapons/weapon_szcreator/shared.lua': 'fe5003f3d1ce2e42887e5e989ece39e1dd4cba92c09128677ad316358554d8aa',
}

MIGRATED_EVIDENCE = {
    "ACE.PointFlush": ("partial", "native direct/scheduled point parity and teardown; dispatch timing sample only; dynamic mutation sensitivity open"),
    "ACE.PeriodicCleanup": ("partial", "native activation/disable/teardown; active-contraption scaling open"),
    "ACE.PermissionModeThink": ("passing", "native activation/teardown and approximately 10 ms cadence"),
    "ACE.SafezoneTransition": ("partial", "native activation, approximately 15.15 ms cadence, entry/exit delivery, and teardown passed; relative hook-order parity remains open"),
    "ACE.SafezoneVisualization": ("partial", "LuaJIT delayed-callback parity, fallback invalidation, reload, and teardown; native visualization packet ordering open"),
    "ACE.ContraptionLegalCheck": ("partial", "LuaJIT per-entity cooldown parity, validity guard, reload, and fallback teardown; native warning-scan parity open"),
    "ACE.Wind": ("partial", "native activation/disable/teardown; full reset broadcast/cadence parity open"),
    "ACE.RenderPropDamage": ("partial", "LuaJIT coalescing/cadence/reload/teardown; native packet parity open"),
    "ACE.WindSensorThink": ("partial", "LuaJIT cadence, fallback, removal, reload, and key-ownership coverage; native v34 two-sensor cadence, one additional fallback update each, resume, output-snapshot parity, isolation, and deferred teardown pass; connected Wire packet ordering and larger-scale load scaling open"),
    "ACE.ScalableResync": ("partial", "LuaJIT reverse-order live-table parity, one-per-tick pacing, replacement, disconnect cancellation, reload, and enable/disable fallback coverage; native v36 real-bot recipient/order/toggle/teardown gate passed with 14.971-15.379 ms scheduled spacing and 15.009-30.029 ms fallback spacing; direct net receiver and disconnect cancellation remain open"),
    "ACE.VHeatSourceThink": ("partial", "LuaJIT fixed-step heat/clamp, Wire/overlay ordering, two-entity independence, phase-preserving fallback, removal, and enabled reload coverage; native v46 first-step parity for the first scheduled source, real-entity cadence/removal, and clean scheduler disable/enable teardown path passed with 106.613 ms first spacing and 105.530-107.074 ms survivor spacing; post-enable recurrence, connected Wire packet, and larger-scale load scaling remain open"),
    "ACE.GForceMeterThink": ("partial", "LuaJIT fixed-step CalculateGForce/output/overlay ordering, independent entities, fallback phase, removal, and enabled reload coverage; native v51 real-entity stationary first-step parity at GForce=1, 59.486-61.438 ms survivor cadence, removal isolation, and clean disable/enable teardown passed; dynamic physics parity, connected Wire packet, and larger-scale load scaling remain open"),
    "ACE.EntityRemoval": ("partial", "LuaJIT one-shot heap/fallback parity for debris and flare lifetimes, replacement, cancellation, invalid-entity guard, and disable restoration pass; native v2 explicitly observed fallback timer versus heap path selection, disable/re-enable lifecycle, deferred cancellation record/node removal, and post-cleanup quiescence; see docs/ace_scheduler_debris_native_v2.json; larger-scale timer/dispatch cost remains open"),
    "ACE.GunAutoSound": ("partial", "LuaJIT heap/fallback parity for independent delayed gun sounds, argument preservation, invalid-gun guard, invalidation-before-delivery, reload, and disable restoration pass; native sound delivery and larger-scale dispatch cost remain open"),
    "ACE.AmmoCookoffFlash": ("partial", "LuaJIT heap/fallback parity for independent delayed flashes, dynamic position capture, invalid-ammo guard, invalidation-before-reload cleanup, and disable restoration pass; native effect delivery and larger-scale dispatch cost remain open"),
    "ACE.DamageDetonationEffect": ("partial", "LuaJIT heap/fallback parity for independent delayed detonation effects, argument preservation, reload, and disable restoration pass; native effect delivery and larger-scale dispatch cost remain open"),
    "ACE.FlareThink": ("partial", "LuaJIT fixed-step signature parity, native fallback phase, underwater stop/frozen radar signature, disable, unregister, and enabled-reload coverage pass; native v2 real-entity cadence, disable-to-zero, re-enable fallback, and removal quiescence pass (docs/ace_scheduler_flare_native_v2.json); native underwater behavior and larger-scale cadence cost remain open"),
    "ACE.SonarTravelSound": ("partial", "LuaJIT behavioral parity plus native v1 real-entity adapter evidence for heap/timer selection, disable/re-enable fallback, due-time delivery, invalid-base cleanup, and post-cleanup quiescence; audible delivery and larger-scale dispatch cost remain open; see docs/ace_scheduler_sonar_native_v1.json"),
    "ACE.SonarPingExpiry": ("partial", "LuaJIT and native v6 heap/fallback parity for stale-cache expiry, per-contraption/ping coalescing, invalid-base rejection including same-frame deletion, replacement, due cleanup, and teardown pass; native scale v1 drained 1,000/5,000/10,000 records in 3.485/12.874/25.142 ms dispatch time; whole-server lag attribution remains open; see docs/ace_scheduler_sonar_ping_native_scale_v1.json"),
}

EXPECTED_MIGRATED_PRIMITIVES = {
    ("lua/acf/server/sv_ace_renderqueue.lua", 94, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_safezone.lua", 49, 1): "timer.Simple",
    ("lua/acf/server/sv_ace_safezone.lua", 56, 1): "ACE.ScheduleSafezoneVisualization(",
    ("lua/acf/server/sv_ace_safezone.lua", 67, 1): "timer.Simple",
    ("lua/acf/server/sv_ace_safezone.lua", 78, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_safezone.lua", 120, 1): "hook.Add(\"Think\"",
    ("lua/acf/server/sv_ace_safezone.lua", 129, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_safezone.lua", 136, 1): "hook.Add(\"Think\"",
    ("lua/acf/server/sv_ace_legalcheck.lua", 54, 1): "timer.Simple",
    ("lua/acf/server/sv_ace_legalcheck.lua", 63, 1): "ACE.ScheduleLegalCheckReset(",
    ("lua/acf/server/sv_ace_legalcheck.lua", 78, 1): "timer.Simple",
    ("lua/acf/server/sv_ace_legalcheck.lua", 85, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_contraptionlegality.lua", 77, 1): "ACE.ScheduleLegalCheckReset(",
    ("lua/acf/server/sv_acfpermission.lua", 111, 1): "ACE.ScheduleSafezoneVisualization(",
    ("lua/acf/server/sv_acfpermission.lua", 509, 1): "timer.Simple",
    ("lua/acf/server/sv_acfpermission.lua", 545, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_acfpermission.lua", 551, 1): "timer.Simple",
    ("lua/acf/server/sv_contraption.lua", 324, 1): "timer.Create",
    ("lua/acf/server/sv_contraption.lua", 329, 1): "timer.Remove",
    ("lua/acf/server/sv_contraption.lua", 338, 1): "timer.Create",
    ("lua/acf/server/sv_contraption.lua", 347, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_pointshandling.lua", 465, 1): "hook.Add(\"Think\"",
    ("lua/acf/server/sv_pointshandling.lua", 468, 1): "hook.Add(\"Think\"",
    ("lua/acf/server/sv_pointshandling.lua", 470, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/autorun/acf_globals.lua", 681, 1): "timer.Create",
    ("lua/autorun/acf_globals.lua", 685, 1): "timer.Remove",
    ("lua/autorun/acf_globals.lua", 694, 1): "timer.Create",
    ("lua/autorun/acf_globals.lua", 699, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_wind_sensor_scheduler.lua", 49, 1): "NextThink(",
    ("lua/acf/server/sv_ace_wind_sensor_scheduler.lua", 74, 1): "NextThink(",
    ("lua/acf/server/sv_ace_wind_sensor_scheduler.lua", 121, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/entities/ace_wind_sensor/init.lua", 110, 1): "function ENT:Think(",
    ("lua/entities/ace_wind_sensor/init.lua", 113, 1): "NextThink(",
    ("lua/entities/ace_wind_sensor/init.lua", 123, 1): "NextThink(",
    ("lua/acf/server/sv_ace_scalability_scheduler.lua", 23, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_scalability_scheduler.lua", 51, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_scalability_scheduler.lua", 59, 1): "timer.Create",
    ("lua/acf/server/sv_ace_scalability_scheduler.lua", 77, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_scalability_scheduler.lua", 89, 1): "timer.Create",
    ("lua/acf/server/sv_ace_scalability_scheduler.lua", 127, 1): "timer.Create",
    ("lua/acf/server/sv_ace_scalability_scheduler.lua", 140, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_vheat_source_scheduler.lua", 49, 1): "NextThink(",
    ("lua/acf/server/sv_ace_vheat_source_scheduler.lua", 74, 1): "NextThink(",
    ("lua/acf/server/sv_ace_vheat_source_scheduler.lua", 122, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_gforce_meter_scheduler.lua", 119, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_gforce_meter_scheduler.lua", 46, 1): "NextThink(",
    ("lua/acf/server/sv_ace_gforce_meter_scheduler.lua", 71, 1): "NextThink(",
    ("lua/entities/ace_gforce_meter/init.lua", 161, 1): "function ENT:Think(",
    ("lua/entities/ace_gforce_meter/init.lua", 165, 1): "NextThink(",
    ("lua/entities/ace_gforce_meter/init.lua", 178, 1): "NextThink(",
    ("lua/entities/ace_vheat_source/init.lua", 140, 1): "function ENT:Think(",
    ("lua/entities/ace_vheat_source/init.lua", 143, 1): "NextThink(",
    ("lua/entities/ace_vheat_source/init.lua", 157, 1): "NextThink(",
    ("lua/acf/server/sv_ace_debris_scheduler.lua", 25, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_debris_scheduler.lua", 38, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_debris_scheduler.lua", 44, 1): "timer.Create",
    ("lua/acf/server/sv_ace_debris_scheduler.lua", 66, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_debris_scheduler.lua", 132, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_gun_autosound_scheduler.lua", 24, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_gun_autosound_scheduler.lua", 32, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_gun_autosound_scheduler.lua", 42, 1): "timer.Create",
    ("lua/acf/server/sv_ace_gun_autosound_scheduler.lua", 69, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_gun_autosound_scheduler.lua", 121, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_ammo_cookoff_scheduler.lua", 24, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_ammo_cookoff_scheduler.lua", 37, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_ammo_cookoff_scheduler.lua", 51, 1): "timer.Create",
    ("lua/acf/server/sv_ace_ammo_cookoff_scheduler.lua", 73, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_ammo_cookoff_scheduler.lua", 127, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_damage_effect_scheduler.lua", 118, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_damage_effect_scheduler.lua", 24, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_damage_effect_scheduler.lua", 32, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_damage_effect_scheduler.lua", 44, 1): "timer.Create",
    ("lua/acf/server/sv_ace_damage_effect_scheduler.lua", 70, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_flare_scheduler.lua", 31, 1): "NextThink(",
    ("lua/acf/server/sv_ace_flare_scheduler.lua", 131, 1): "NextThink(",
    ("lua/acf/server/sv_ace_flare_scheduler.lua", 167, 1): "NextThink(",
    ("lua/acf/server/sv_ace_flare_scheduler.lua", 173, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/entities/ace_sonar/init.lua", 555, 1): "timer.Simple",
    ("lua/entities/ace_sonar/init.lua", 568, 1): "timer.Simple",
    ("lua/entities/ace_sonar/init.lua", 587, 1): "timer.Simple",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 34, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 47, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 57, 1): "timer.Create",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 79, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 107, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 126, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 140, 1): "timer.Create",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 166, 1): "timer.Remove",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 283, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_ace_sonar_scheduler.lua", 284, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_acfdamage.lua", 1682, 1): "timer.Simple",
    ("lua/entities/acf_ammo/init.lua", 963, 1): "timer.Simple",
    ("lua/entities/acf_gun/init.lua", 1174, 1): "timer.Simple",
    ("lua/entities/ace_debris.lua", 30, 1): "timer.Simple",
    ("lua/entities/ace_flare/init.lua", 35, 1): "timer.Simple",
    ("lua/entities/ace_flare/init.lua", 57, 1): "function ENT:Think(",
    ("lua/entities/ace_flare/init.lua", 75, 1): "NextThink(",
    ("lua/entities/ace_scalability/init.lua", 146, 1): "timer.Create",
    ("lua/entities/ace_scalability/init.lua", 147, 1): "timer.RepsLeft",
}


def disposition(relative: str, line: int, occurrence: int, primitive: str) -> tuple[str, str]:
    for lines, status, reason in REVIEWED_ROWS.get(relative, []):
        if (line, occurrence) in lines:
            expected = EXPECTED_MIGRATED_PRIMITIVES.get((relative, line, occurrence))
            if expected and primitive != expected:
                return "pending", "reviewed primitive changed; re-audit this row"
            return status, reason
    return "pending", "focused ownership and parity audit required"


def nearest_symbol(lines: list[str], index: int) -> str:
    for previous in range(index, max(-1, index - 80), -1):
        match = FUNCTION_RE.search(lines[previous])
        if match:
            return match.group(1) or match.group(2) or "<anonymous>"
    return "<top-level>"


def scan(root: Path) -> list[dict[str, object]]:
    root = root.resolve()
    rows: list[dict[str, object]] = []
    for path in sorted((root / "lua").rglob("*.lua")):
        path = path.resolve()
        relative = path.relative_to(root).as_posix()
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        # Hash normalized LF bytes so the reviewed ledger is stable across Git
        # checkout settings and platform line endings.
        file_hash = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        hash_reviewed = REVIEWED_FILE_HASHES.get(relative) == file_hash
        for index, line in enumerate(lines):
            if line.lstrip().startswith("--"):
                continue
            for occurrence, match in enumerate(SURFACE_RE.finditer(line), 1):
                primitive = match.group(0).strip()
                if hash_reviewed:
                    status, reason = disposition(relative, index + 1, occurrence, primitive)
                else:
                    status, reason = "pending", "reviewed source hash changed; re-audit every row"
                row = {
                    "source": relative,
                    "line": index + 1,
                    "occurrence": occurrence,
                    "primitive": primitive,
                    "preceding_declaration_hint": nearest_symbol(lines, index),
                    "preceding_declaration_hint_basis": "preceding declaration search; navigation aid, not ownership proof",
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
