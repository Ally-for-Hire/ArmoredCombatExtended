# Scenario: `ace.<layer>.<area>.<result>`

Title: [plain-English description]

Why it matters: [what a player is trying to do and why a failure is out of scope]

Layer: [offline | native | headless]
Runner: [python | luajit | gluatest | headless]
Dependencies: [none or named mounts]
Timeout: [seconds]

## Given

- [small, visible setup]

## When

- [one named player-facing action per step]

## Then

- [the useful result]
- [no runtime error, hang, or leaked entity]

Failure output should name the scenario, the failed step, the expected result, and the observed result.
