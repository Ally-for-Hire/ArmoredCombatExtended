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
    r"timer\.(?:Create|Simple|Adjust|Remove)|"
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

REVIEWED_FILE_HASHES = {
    'lua/acf/client/cl_acemenu_gui.lua': 'ab9e84a1e36a8bfcb0b8467ff216d4d24596d79dfa600be4687a8c02eb09c057',
    'lua/acf/client/cl_acfballistics.lua': '1e98d3466f9c057edf60f7fd3b194b9392758cb4342b4e1a91859082268679ea',
    'lua/acf/client/cl_soundbase.lua': 'fa15e9c375d9f5c444993208ce183db360da4b0d98fb7d994b320e1a454432ef',
    'lua/acf/server/sv_ace_renderqueue.lua': '24dda5e333d7e8f1349611304dc9e85e40650c1cf9e1551766eeb1598270757e',
    'lua/acf/server/sv_ace_scheduler.lua': 'cc9f207adbd515a229b346af0cb2391725e173d60cdd47964d82bd600cce8eb1',
    'lua/acf/server/sv_acfballistics.lua': '9e44f1c47811594858bea6f969d8b5917a4819a40641129b25e052110830f163',
    'lua/acf/server/sv_acfdamage.lua': 'c4d0b1139aa22b1253ed3af45d257fefbf98e7d7ae45517416fc2babfddf63ab',
    'lua/acf/server/sv_acfpermission.lua': 'a8eff1ac0dd284033ae23755b03a07a0d09848507993751bac90b6efc66b85ff',
    'lua/acf/server/sv_contraption.lua': 'f3b4b59e6a90039487332f695fdc1d916c381c24b0ebac45cf4811126f2b6c0e',
    'lua/acf/server/sv_contraptionlegality.lua': 'ca2bf6493340574683ec4b53771a40a1aba6f8eabb597c227ca9f12eb9ddf921',
    'lua/acf/server/sv_crewseat_base.lua': '986fc0c350e89e6bbf571564176e85f066d751f1ed6a47ff9d7b6373709d2ede',
    'lua/acf/server/sv_pointshandling.lua': '8767c3a998030baeb0b1ea48d5431f3addcf0173d6573797883f878a7ff284a6',
    'lua/acf/shared/armor/du.lua': 'b10bd5fe8644ae11e6f5c805c7d5f066bf3d36aab8661e60010dd36baa5190ad',
    'lua/acf/shared/armor/era.lua': 'e0fa4b274728411abc9bb45496890b4eb02099fbb41dfb7accefe674338a98ab',
    'lua/acf/shared/compatibility/cppiCompatibility.lua': 'd98cd16f03b55b0bb1299d96a6478511ef685dd66dc5daec99e7c8e0f982f84c',
    'lua/acf/shared/fuses/e_plunging.lua': '872156c33ee5c7d1eca40d57c067e83c4d8f058f35f0eff468a38905c028fbf2',
    'lua/acf/shared/rounds/roundclusterap.lua': '573ca9d88a2a9309079354ec3be2ec28a660a782f3f0e0812c4a0f7c296e9b18',
    'lua/acf/shared/rounds/roundclusterhe.lua': '1f814b5fe2bff5819350d8a00cac552cf9be0b4669883ed4bf391981348a3a6e',
    'lua/acf/shared/rounds/roundclusterheat.lua': 'b9f681425881fcbb7b56d5de7acd9e7854736ae60e44d5494de1a3adb8979171',
    'lua/acf/shared/sh_ace_functions.lua': 'bfa97308d3193abfc9f3b21830a4b17babe6da1e85a551e60d281908193f2860',
    'lua/acf/shared/sh_ace_sound_loader.lua': '6a756e79917ad273e5ede696a02c18ab8e83222c0421c13515729ccb5aca6d9a',
    'lua/acf/shared/sh_acfm_roundinject.lua': 'bdace2d0f0dfc22d6602875af435a815edd83767880c2d0d7af2410433caa07d',
    'lua/autorun/acf_globals.lua': '018fb7593010f368aeed98986a59d3adbc6f77e4b17ce388d0c02572c477ffab',
    'lua/autorun/client/cl_ace_vignette.lua': 'f036ff5607b1f40f165f846b023097efad6c20c232748b1ca446de6df0351b93',
    'lua/autorun/client/cl_acfm_menuinject.lua': '327433c80f2c7dbd27b06325f4566a005b1296f6b11d3a3ac34eae21522438c1',
    'lua/autorun/server/sv_acf_missiles.lua': '719eacfc40afa9e1e69c827542c35d13fa7bbda6c694b31f20581854234f05f6',
    'lua/entities/ace_crewseat_driver/init.lua': 'e9faa79f504404811725eb46dd91887dc64e3b86344389e2dbc89c680cd99370',
    'lua/entities/ace_crewseat_gunner/init.lua': 'aeb0d00fc76ea0d454c8418214b0803df1ecdf924fc3cf8969ee93c15020a7d7',
    'lua/entities/ace_crewseat_loader/init.lua': '17cb362ff00572942460efc421be0909e33832a00aea9613124679ac1bcdfa7a',
    'lua/entities/ace_debris.lua': '92aec4b42bc900e1fbc90aaeaafb9f3ca0bd71afeeb6d3139a093f6b4d718500',
    'lua/entities/ace_ecm/init.lua': '5a9e24ca1c24afb8f8e5a7ac9de0ceb256be0180b0b765a8d4bcfc0b22ccf803',
    'lua/entities/ace_explosive/init.lua': '3ebc87b720fb42b541eb7f60cf6544f447ace5349c7415f84357012c54a6166b',
    'lua/entities/ace_explosive_prebuilt/init.lua': '1e563421a88b52f46416db05c67bdd61f370038ce8d6800a1cb7a48593085677',
    'lua/entities/ace_flare/init.lua': '5e34ee702f71871e0b561f679d269e94f1ed753e356d8b8cb8a0a06b50ef15ef',
    'lua/entities/ace_gforce_meter/init.lua': '63247eabce016ddf806347bd42d8fc7cd7d8e450137776eaf64471aef1f767f9',
    'lua/entities/ace_grenade/init.lua': '426dd60201d9d34818f7800baaa76e0a7f7616e99a5688f8eae7431381b0869b',
    'lua/entities/ace_irst/init.lua': 'fb43a9f220f28bc971e90bfcad9224a355175d10c52e67692c23464980092d98',
    'lua/entities/ace_mine/init.lua': '30be602546f3c263aa227ee1f5f6420629bdafe097e36df9fcfa516adfd29707',
    'lua/entities/ace_missile/init.lua': '37feab39f59e99d44c44457515f467ecbeff78fdee2073402a8bf4f3f33f475c',
    'lua/entities/ace_rwr_dir/init.lua': '573cef3c881df6760a60e2efdb0e5dec85a5f4d7ff5ab81f1e28a828321475c0',
    'lua/entities/ace_rwr_sphere/init.lua': 'aba89ba3649ef263016fa060aa0c649237b4e7852b3ebbafaae04729cf3d9848',
    'lua/entities/ace_scalability/init.lua': 'de0076f61a559faee9ebdc57e6706dcab464b20a4776fabca3f0c1484355e02f',
    'lua/entities/ace_searchradar/init.lua': '1035b2f6d252d5b1fc447a60852d019ac391322be05dbc68b35cfea0046920da',
    'lua/entities/ace_slammine/cl_init.lua': '56fd5d1eed373b6d5e23736e3b9d7f94e325d8f1fb01247cac43a2165cce5aa1',
    'lua/entities/ace_slammine/init.lua': 'e230f39c985afcb8b8c56e65d5ff8f47d30a459cae033ffd5c5e0554ff058dcb',
    'lua/entities/ace_smokegrenade/init.lua': '61245fd7a6d0be8feec7f7d81f2a7754ec2f985fc9f1343fb1338d6165670a19',
    'lua/entities/ace_sonar/init.lua': 'ac3dc32798ec9d79ea5fad0727708be2bf3d1d94f2e11eaa92d57dd5d50c9e06',
    'lua/entities/ace_trackingradar/init.lua': '492a62f0a8eb279ef2f6c5d425898a7d01602b9d1df5f1d00e8ebe581664acab',
    'lua/entities/ace_vheat_source/init.lua': '403c9898c963030362bad6656fef70c40d648da4e6171c89a75a7340fcddffdf',
    'lua/entities/ace_wind_sensor/init.lua': 'ccf4f1900e47aadcf067be0078192d248d06375bf8bf7fa3b8029d2e51a1db87',
    'lua/entities/acf_ammo/init.lua': '834ebdc5f581c2ceae4ef28cb19e57746a59f8e0f2136efc5b2bec7477663d77',
    'lua/entities/acf_engine/init.lua': '9fb675c86aef5dd84b17a179e5f156fa732f59cbe56e28466d2195d17e9e8c83',
    'lua/entities/acf_explosive/init.lua': 'a081ddd328114c043a6d74dd3968b14756bcaae1c18e109ba73c137f34cf22e4',
    'lua/entities/acf_fueltank/init.lua': '28f4fed08b9313bbcf507d32827100800bc4be16782e6977e59daa24f82f100e',
    'lua/entities/acf_gearbox/init.lua': '69207fc0931ea552c40b5cc9a4928bd404b87c93ecd4b9c7f87ad1ee97e0820d',
    'lua/entities/acf_gun/cl_init.lua': '1c15d130a11eafecc9682af829da21ba59053d7a761ad26c3dfd697489082594',
    'lua/entities/acf_gun/init.lua': 'f984413dd484694c1c9af617072545dac02506f8f3bb2d4f40c39cb3d5eac276',
    'lua/entities/acf_missile_to_rack/init.lua': 'b18ec39724b3a454531453ad52a344ac699295589113312a8c6eadc98ad5d1b8',
    'lua/entities/acf_missileradar/init.lua': 'aa67981798ad707f8731a61849ab09014c79dd6a3af580c54b55c4410abaa03a',
    'lua/entities/acf_opticalcomputer/init.lua': '740222670c0df6e1560059ec0128ff82d056df1e0687dd81edb58cbbf7fcaca2',
    'lua/entities/acf_rack/init.lua': '60eaa8c632c8c6cd13f073736ead07e79c561dce023cd06a53d713386e4759d6',
    'lua/weapons/gmod_tool/stools/acechaircam.lua': '67d1e767ee89f17b3fb5301e1c5cc74c26b08a2066ff75ecc85c1a8aaf3efa28',
    'lua/weapons/weapon_ace_antipersonmine/shared.lua': 'e1ee8dbbb9ddda106a3b15f6a99e8f9a071c059eb897c89da79f7311bc05e877',
    'lua/weapons/weapon_ace_antitankmine/shared.lua': '4d0b1f39f1863e3f113df73918a3a3cf3a659dc0774dc3f3fe50f7cbe12d9f12',
    'lua/weapons/weapon_ace_base/init.lua': '8d259699c1e6fde6310c1d1d32858d4e81f7f0f9d6f2a8fda72f1358ff833b99',
    'lua/weapons/weapon_ace_base/shared.lua': '12b31d468f1c9bc8f0d66642ee73296363ca6d2565f437a2837f972cd4b76e53',
    'lua/weapons/weapon_ace_boundingmine/shared.lua': '3eda754d8d81b6d0663f2c4056c6777a98320f7924d4821adaf4b81651eb153a',
    'lua/weapons/weapon_ace_flaregun/shared.lua': '5d9a3449c23a9844f805450f39f8c13b783e5ff96ae0916d5315080fb3950fad',
    'lua/weapons/weapon_ace_grenade/shared.lua': 'ceb7bcfca5a8a5cd68d5ca4c5fa5d2ee6bc09d2a990846e5a49f37a573bf1d66',
    'lua/weapons/weapon_ace_javelin/shared.lua': '92d53322a20b3b5c6516b824bd0ba24833dcdbfe48f9e3b82c72d9ceb6519add',
    'lua/weapons/weapon_ace_minedetector/init.lua': '9deee4982070ed11c38cfc8286fd49b719b02ed5a5aaf87c88bbb93936cfccbc',
    'lua/weapons/weapon_ace_minedetector/shared.lua': 'ec524fff2bd5012c691147679ef200d8ea998d9d326faf41dd6675b4480709a6',
    'lua/weapons/weapon_ace_portablemortar/shared.lua': '8f2a9c4423abcb4c20def4931d4cd1df6fe5a6ade5737f5c827d929648ce9566',
    'lua/weapons/weapon_ace_slam/shared.lua': '9a5d5346a51dae3650256ab2e2c2e3b2f411df7a43d10d6208b049591a68cc25',
    'lua/weapons/weapon_ace_smokegrenade/shared.lua': '84482c105aab05b838a5fedb854a8c7314be7774c0fc98502c4c8a67a52704d3',
    'lua/weapons/weapon_ace_stinger/shared.lua': 'c8af53e8109187481ce13a7bda6eca1bdc9ca7bf653da25e2f1b949780ff2610',
    'lua/weapons/weapon_ace_torch/shared.lua': 'd3bbe4202fbbc02eb81d70da01380b9219badda1ae54ce2e0b44244590a779c9',
    'lua/weapons/weapon_szcreator/shared.lua': 'eaaf981bbf2983babfd5bcd52907fdba7ef83487b6383ba9514970d2d56feafb',
}

MIGRATED_EVIDENCE = {
    "ACE.PointFlush": ("partial", "native direct/scheduled point parity and teardown; dispatch timing sample only; dynamic mutation sensitivity open"),
    "ACE.PeriodicCleanup": ("partial", "native activation/disable/teardown; active-contraption scaling open"),
    "ACE.PermissionModeThink": ("passing", "native activation/teardown and approximately 10 ms cadence"),
    "ACE.Wind": ("partial", "native activation/disable/teardown; full reset broadcast/cadence parity open"),
    "ACE.RenderPropDamage": ("partial", "LuaJIT coalescing/cadence/reload/teardown; native packet parity open"),
}

EXPECTED_MIGRATED_PRIMITIVES = {
    ("lua/acf/server/sv_ace_renderqueue.lua", 94, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_acfpermission.lua", 525, 1): "timer.Simple",
    ("lua/acf/server/sv_acfpermission.lua", 561, 1): "ACE.Scheduler.RegisterAdapter(",
    ("lua/acf/server/sv_acfpermission.lua", 567, 1): "timer.Simple",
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
    rows: list[dict[str, object]] = []
    for path in sorted((root / "lua").rglob("*.lua")):
        relative = path.relative_to(root).as_posix()
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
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
