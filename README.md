# ACE/ACF profiling bridge

This is a server-side bridge mounted as `addons/ACE-ACF-Profiling`. It reuses one running GMod
server and injects commands through a small JSON control file under `garrysmod/data`; no server
restart is needed between trials. It integrates with the installed GProfiler v2.1.0 checkout and
also provides console commands for headless/server-console use.

The bridge records fixed-cadence server samples, frame-time percentiles, entity counts, and
source-backed combat/contraption hook event counts. It does not claim to replace GProfiler's
Hooks/Functions/Timers profilers. Enable those through GProfiler for attribution, then use this
bridge to label the same scenario and write a comparable JSON artifact.

Example control commands:

```powershell
python tools/profile_control.py start ace tank_duel_ap --duration 30
python tools/profile_control.py mark fire --amount 1
python tools/profile_control.py stop --reason complete
```

The start acknowledgement is written to `garrysmod/data/ace_acf_profile_ack.json` with the control
nonce. The server rejects a requested backend unless its loaded markers agree
(`ACE_PerformHitResolution` for ACE or `ACF.Ballistics` for ACF), so the backend label is not trusted
metadata.

The controller defaults to the retained server data directory on this machine. Set
`ACE_ACF_PROFILE_DATA_DIR` or pass `--data-dir` when using another server; do not point the control
file at the client data directory.

`autoresearch_profile.py` applies fixed-duration repeated trials and keep/discard decisions using
every-tick wall-clock delta p95 after a warm-up window. It requires a candidate ID and reports
record-only for the first replicate; it follows autoresearch's experiment discipline, but does not
import its single-GPU training code or mutate the GMod addon under test.

The `--gprofiler` names are recorded as requested attribution only. Start/stop of GProfiler's Hooks,
Functions, or Timers profilers must be done from the GProfiler UI by a real authorized player; the
bridge deliberately never passes `Entity(0)` to GProfiler's player-networking callbacks.

## Connected-client gate

The optional client autorun `lua/autorun/client/ace_acf_profile_client.lua` ACKs each controlled
`NetBurst` and reports `FrameTime()`/`RealFrameTime()` samples. The server stores client count,
receipt/ACK counts, unmatched messages, round-trip samples, and frame-sample means in the artifact.
Use `--require-connected-client` with `autoresearch_profile.py` to reject server-only artifacts:

```powershell
python tools/autoresearch_profile.py acf networking --trials 5 --duration 30 `
  --candidate-id acf-client-net-v1 --require-connected-client
```

This gate measures connected-client receipt and ACK/frame telemetry; it still does not by itself
prove visual impact acknowledgement, socket loss/bandwidth, or multi-observer replication.

The client ACK also reports lightweight ACE/ACF namespace markers. A connected-client run is
rejected when the client reports the wrong backend or both backend markers, preventing a local ACE
addon and a server-mounted ACF3 addon from silently contaminating one another's namespace.

Once both backends have accepted client artifacts, `tools/compare_profile_artifacts.py` refuses
server-only or mismatched-client workloads and reports median server tick p95, client frame-sample
means, and ACK RTT deltas.

For server-only real-use-case rows, `tools/compare_server_artifacts.py` is the separate gate. It
requires declared source revisions, matching trial/workload signatures, complete driving/tracking
counters, and zero tracked/backend bullets plus zero cleanup errors for ballistic scenarios. Its
output is a server microbenchmark comparison and must not be presented as player-felt performance.

## Source hook comparison

`tools/compare_backend_hooks.py` compares an ACE tree with a current ACF-3 `dev` checkout. It
reports hook/timer/network surfaces, ballistics symbols, source revisions, and `KillTime` evidence;
source counts are evidence for review targets, not runtime cost measurements. The JSON/Markdown
output also includes keyword-ranked source files and explicit `optimization_opportunities` (for example
termination parity, active-set traversal, and network-surface review). Each opportunity includes
the source evidence that triggered it and must be validated with a balanced runtime fixture.

```powershell
python tools/compare_backend_hooks.py `
  --ace C:\path\to\ArmoredCombatExtended `
  --acf C:\path\to\ACF-3-dev `
  --acf-ref origin/dev `
  --json reports\ace-acf-hooks.json `
  --markdown reports\ace-acf-hooks.md
```

The comparison must use the intended upstream `dev` commit, not a legacy ACF snapshot. Runtime
ballistics timing remains inadmissible until the fixture proves backend-neutral termination and zero
active test bullets before measurement.

Run the read-only isolation preflight before connecting a client or starting a paired trial:

```powershell
python tools/check_backend_isolation.py `
  --server-addons C:\path\to\server\garrysmod\addons `
  --client-addons C:\path\to\garrysmod\addons `
  --expected acf
```

It checks the known direct addon names (`ACF-3` and `ArmoredCombatExtended`) and requires a
recognized addon shape (`lua/` or `addon.json`). It fails if either side exposes both known
backends or if the server and client backends differ. Renamed/Workshop-only mounts are outside this
filesystem heuristic; the profiler's runtime marker gate remains authoritative for accepted trials.
