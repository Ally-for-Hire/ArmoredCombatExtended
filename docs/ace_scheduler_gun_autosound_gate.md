# ACE Gun Auto-Sound Scheduler Gate

Date: 2026-08-23

Scope: `ACE.GunAutoSound` and its `acf_gun` `MuzzleEffect` integration. This is an offline
behavioral gate; it does not claim native sound-delivery or server-lag results.

## Commands and results

| Gate | Command | Result |
| --- | --- | --- |
| Manifest unit tests | `python -m unittest discover -s tests/python -p 'test_scheduler_manifest.py' -q` | 4 tests passed |
| Strict source inventory | `python tools/ace_scheduler_manifest.py --strict` | 213 rows; 67 migrated, 87 engine-bound, 59 blocked, 0 pending |
| Functional LuaJIT suite | nine `tests/lua/*_scheduler_luajit_selftest.lua` fixtures, including `ace_gun_autosound_scheduler_luajit_selftest.lua` | all passed |
| Heap stress | `luajit tests/lua/ace_scheduler_luajit_stress_selftest.lua . 10000 100` | passed |
| Regression guard | `python C:/Users/dabes/Documents/GMod-LLM-Wiki/tools/gmod_regression_guard.py --repo .` | PASS (6 files) |
| Diff check | `git diff --check` | passed; only line-ending warnings |

The focused fixture covers disabled timer fallback, two independent shots on one gun, sound
argument preservation, invalid-gun rejection, invalidation followed by module reload cleanup,
post-reload scheduling, and disable restoration. No srcds launch was used for this gate.
