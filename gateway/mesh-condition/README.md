<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# @iot/mesh-condition

The one definition of how good a mesh is: the cut-offs, the grade a share of devices earns,
the verdict words, and the gateway's full verdict rule. Every surface that grades or names a mesh
condition reads it from here, so a site that reads Fair on the gateway in front of an operator
cannot read Degraded on a remote dashboard one screen away.

**Import from here. Never type `0.9`, `0.6`, `90`, `60` or `3` next to a mesh number, and never
spell out Healthy / Fair / Degraded / Unstable / Down / Unknown for a mesh state.** A restated
copy drifts: nothing fails when one copy moves and the others do not.

## The rule

One set of inputs grades one mesh. A gateway with a mesh on each of two radios sends a set per
radio and each is graded by itself; nothing here combines two meshes into one verdict.

The share is **active devices answering**, where active = registered − expected down (devices inside a
gateway-initiated reboot or firmware-install window are planned silence and leave the
denominator). Both share lines are strict: exactly 90% is Fair, exactly 60% is Degraded. Grade the
raw ratio, never a rounded one — 89.8% prints as 90% and is still Fair.

| Verdict key | Label    | Tone                  | When                                                                                                                                                               |
| ----------- | -------- | --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `unknown`   | Unknown  | `unknown` (grey)      | 0 devices registered                                                                                                                                                  |
| `down`      | Down     | `down` (red)          | the gateway has no route to the mesh; or the border router's transmitter is wedged; or the poller is `down`; or 0 devices answering while the poller is not `unknown` |
| `unstable`  | Unstable | `unstable` (orange)   | a transport reset is in flight; or 3 or more resets in 24 h                                                                                                        |
| `ok`        | Healthy  | `healthy` (green)     | share above 90%                                                                                                                                                    |
| `fair`      | Fair     | `fair` (amber/yellow) | share above 60%, up to 90%                                                                                                                                         |
| `degraded`  | Degraded | `degraded` (red)      | share 60% or below                                                                                                                                                 |

The rows are in precedence order: the first that applies wins. Zero devices answering while the
poller is still `unknown` is the first cycle after a restart, not an outage, so it falls through to
the share grade.

## What it exports

| Export                                                                          | Use                                                                                                                                                                                  |
| ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `MESH_HEALTHY_ABOVE_SHARE`, `MESH_FAIR_ABOVE_SHARE`, `MESH_RESETS_UNSTABLE_24H` | the cut-offs, read from `src/mesh-condition.json`                                                                                                                                    |
| `MESH_STALL_RESET_CYCLES`                                                       | all-timeout poll cycles after which a remote service reads a gateway that sends no mesh inputs as Down |
| `gradeShare(share)`                                                             | `'healthy' \| 'fair' \| 'degraded'` for a share 0-1                                                                                                                                  |
| `isResetUnstable(count)`                                                        | true at 3 or more resets in 24 h                                                                                                                                                     |
| `MeshVerdict`, `MESH_VERDICT_LABEL`, `MESH_VERDICT_TONE`                        | the six verdict keys, their badge words, and a semantic tone per key                                                                                                                 |
| `deriveMeshVerdict(inputs, { deviceNoun? })`                                    | `{ verdict, headline, detail, action }` — the gateway's own verdict and sentences; `deviceNoun` is the product's plural for its devices (default `devices`), as its gateway names it |
| `MeshHealthInputs`, `MeshHealthWireInputs`, `fromWireInputs(wire)`              | the inputs, camelCase in code and snake_case on the wire                                                                                                                             |

Colours are not here. A tone is a semantic key; each app maps it to its own palette, because colour
is a rendering concern of the app that draws it.

`deriveMeshVerdict` mirrors the gateway server's `build_mesh_health`
(`gateway-server/src/core/gateway/rules/build_mesh_health.py`) step for step, headline, detail and
action strings included, and rounds halves to even as Python does so rates and downtimes print the
same number. It does not port the itemised `issues` list, which only the gateway's own mesh card
shows.

### The wire inputs

The gateway route and the heartbeat carry one set per mesh (each entry's `inputs` in `meshes`),
and `scenarios.json` one set per scenario, with these snake*case keys. This is a contract between
processes: **do not rename a key.**

| Wire key                | Type                        | Meaning                                                                                                                                                                                                           |
| ----------------------- | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `registered`            | int                         | devices the gateway knows about                                                                                                                                                                                      |
| `online`                | int                         | devices currently answering                                                                                                                                                                                          |
| `expected_down`         | int                         | devices in a planned reboot or firmware-install window                                                                                                                                                               |
| `poll_success_pct`      | number \| null              | fleet poll success, 0-100 (carried, not graded)                                                                                                                                                                   |
| `poller_health`         | `ok` \| `down` \| `unknown` | the mesh's poller verdict                                                                                                                                                                                         |
| `no_route_to_mesh`      | bool, may be absent         | the gateway has lost its route to the mesh; absent reads as `false`                                                                                                                                               |
| `tx_wedge_active`       | bool                        | the border router's transmitter is stalled                                                                                                                                                                        |
| `reset_in_progress`     | bool                        | a CoAP context reset is mid-flight                                                                                                                                                                                |
| `reset_count_24h`       | int                         | completed resets in the rolling 24 h                                                                                                                                                                              |
| `reset_downtime_ms_24h` | int                         | measured polling time those resets cost                                                                                                                                                                           |
| `last_reset_trigger`    | string \| null              | trigger of the last reset (`recvq_stall` or `recvq_growth`; other triggers may appear); one this package has no wording for reads as an unrecorded reason, as it does on the gateway |

A gateway whose mesh service never started has no CoAP context. That is equivalent to
`tx_wedge_active: false`, `reset_in_progress: false`, `reset_count_24h: 0`,
`reset_downtime_ms_24h: 0`, `last_reset_trigger: null`, and the Python parity test proves it.

## How the Python copy is kept in sync

The gateway image does not ship this package, so `build_mesh_health.py` keeps its own constants
(`REACHABLE_GREEN_ABOVE_PCT`, `REACHABLE_YELLOW_ABOVE_PCT`, `RESET_COUNT_UNSTABLE`) and its own
rule. Two tests hold the copies together, one on each side, so a drift fails whichever CI step
runs:

- `gateway-server/tests/unit/core/gateway/test_mesh_condition_parity.py` compares the Python
  constants with `mesh-condition.json`, and runs every scenario in `src/scenarios.json` through the
  real `build_mesh_health`, asserting verdict, headline, detail and action.
- `src/index.test.ts` runs the same scenarios through `deriveMeshVerdict`, and reads the three
  constants out of `build_mesh_health.py` to compare them with the JSON.

The `expected` blocks in `scenarios.json` are generated from Python, never typed by hand.

## Changing a cut-off or a sentence

1. Change the number in `src/mesh-condition.json` **and** the matching constant in
   `gateway-server/src/core/gateway/rules/build_mesh_health.py`. A sentence change goes in
   `build_mesh_health.py` and `src/index.ts`.
2. Regenerate the expected verdicts from Python:
   ```bash
   cd gateway-server
   UPDATE_SNAPSHOTS=1 uv run pytest tests/unit/core/gateway/test_mesh_condition_parity.py
   ```
   Add a scenario at the new boundary (inputs only; the run fills in `expected`).
3. Run both sides: `uv run pytest tests/unit/core/gateway/test_mesh_condition_parity.py` in
   `gateway-server/`, and `pnpm --filter @iot/mesh-condition test` from `gateway/`.

Moving a cut-off is a judgement call — the numbers were chosen by hand, not measured — so the
change needs the maintainers' approval on the pull request, not just green tests.

## Who uses it

| Consumer                                                           | What it reads                                                                                                                             |
| ------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- |
| web-platform `shared/lib/freshness/freshness.rules.ts`             | `gradeShare` — the fleet poll dot, the mesh card's bars, the per-device mesh bars                                                         |
| web-platform `entities/device/model/device.rules.ts`               | `MESH_VERDICT_LABEL` — the Mesh Network badge word                                                                                        |
| any service that grades a gateway's mesh, such as a cloud dashboard | the cut-offs, `gradeShare` and `MESH_VERDICT_LABEL`, so it grades a mesh in the gateway's words (an `online` there is the gateway's `ok`) |
| gateway-server                                                     | nothing at runtime; its parity test reads `mesh-condition.json` and `scenarios.json`                                                      |

## How it resolves: source for bundlers, dist for Node

`package.json` has one export with three conditions, in this order:

| Condition     | Target         | Who takes it                                                                     |
| ------------- | -------------- | -------------------------------------------------------------------------------- |
| `development` | `src/index.ts` | vitest (every consumer), the Vite dev servers, and a Node server's `tsx` scripts |
| `node`        | `dist/`        | plain Node — a Node server's runtime and its `NodeNext` `tsc`                    |
| `default`     | `src/index.ts` | Vite production builds and `tsc` in bundler mode (the consoles)                  |

So the dashboards and every test run use the TypeScript source and need no build step, while
a Node server compiled by `tsc` for Node gets compiled JavaScript and its `.d.ts`.

The `development` entry is there because of vitest, and it has to come first. vitest resolves
with the server conditions minus `module` — `node` plus `development` — so with `node` → dist
alone, every consumer's tests would load `dist/` and fail with "Failed to resolve entry" on any
checkout where the package is not built. Plain Node never sets `development`, so the
runtime still gets `dist/`.

`tsx` resolves as plain Node, so a Node server's `tsx` scripts (its dev server, seeders and the
like) pass `--conditions=development`. Without it they import `dist/`, and on a checkout where the
package has not been built the dev server exits at start with `ERR_MODULE_NOT_FOUND`. A new `tsx`
script that imports the package, directly or through the server's code, needs the same flag.

Because a Node server reads `dist/`, the package must be built before that server is type-checked,
tested with turbo, built or deployed. turbo's `dependsOn: ["^build"]` does that for
`pnpm build` / `lint` / `typecheck` / `test` from `gateway/`; a server image builds it before
its own `tsc` and copies its `dist/` into the runner. Type-checking such a server on a fresh
checkout without turbo needs `pnpm --filter @iot/mesh-condition build` first.

The JSON is imported with `with { type: 'json' }`, which Node 20 and Vite both
accept without a warning.

## Commands

From `gateway/`:

```bash
pnpm --filter @iot/mesh-condition test       # scenarios, boundaries, Python constants
pnpm --filter @iot/mesh-condition typecheck
pnpm --filter @iot/mesh-condition lint
pnpm --filter @iot/mesh-condition build      # dist/ for Node consumers
```
