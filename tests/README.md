# ACE tests

The goal of these tests is simple: make sure ACE still works for normal players and
does not fail outside its intended scope. A test should describe a useful player-facing
thing, not preserve an implementation detail just because it is easy to assert.

## Where tests run

Use the smallest runner that can prove the behavior:

| Layer | Use it for | Do not use it for |
| --- | --- | --- |
| Python | file layout, definitions, manifests, and static safety checks | pretending to run GMod |
| LuaJIT | pure calculations, serializers, and deterministic state transitions | physics, hooks, timers, or entities |
| Native GLuaTest | entities, registries, hooks, links, dupes, timers, and GMod APIs | testing a formula that needs no server |
| Headless | player-like combat and contraption scenarios | a small unit check that can run offline |

The runner is part of the contract. A passing test must not merely load a file: it must
reach its useful check, fail on a Lua error, and clean up anything it creates.

## Naming a scenario

Every new or migrated scenario gets a stable ID in
`tests/fixtures/scenario_catalog.json`:

`ace.<layer>.<area>.<result>`

Use a short plain-English title, then write the reason in one sentence. A reader should
be able to answer “what player-facing problem does this protect?” without reading Lua.
The expected outcome states what a passing run must visibly prove.
The catalog also records the runner, dependencies, timeout, and whether the scenario is
implemented or only planned. Planned entries are allowed so the long-term coverage is
visible, but they do not count as passing tests.

## Adding or changing a test

1. Start with the player action or failure you want to prevent.
2. Choose the smallest truthful runner from the table above.
3. Add a catalog entry with a stable ID, title, reason, and expected outcome.
4. Keep the test setup obvious; use a named step such as “create round” or “remove entity”.
5. On failure, report the scenario ID, failed step, expected result, and observed result.
6. Run the offline checks, the relevant LuaJIT/native/headless runner, and `git diff --check`.

The catalog is the framework’s first migration step. Existing broad tests remain in place
until they can be rewritten around a useful scenario without losing safety coverage.
