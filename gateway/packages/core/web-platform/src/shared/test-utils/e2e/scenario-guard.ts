// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Scenario isolation for the shared-server e2e tier.
 *
 * The tier boots ONE gateway-server for every test file (`global-setup.ts`) and
 * runs the files serially, so the server's MockNet scenario is shared state. A
 * file that switches scenarios does not merely add nodes: two scenarios can
 * bind the same ids (`tst_node-1/2/3`) to different device kinds, one of them
 * with `tag_scanning: false`. After the switch `node-tst_node-2` *is* the
 * other kind, and every later file's failures look like product bugs — an
 * assertion about one kind finding another, a `set_tag_rssi_thresh` 400ing with
 * "node has no tag scanner".
 *
 * WHY THIS GUARD ASSERTS INSTEAD OF REPAIRING. Restoring the scenario is not
 * enough, and measurement says so: after `POST /dev/mocknet/reset` reloads
 * the boot scenario, the gateway still tracks the other scenario's devices
 * (`node-tst_node-1` … `-4`) on that kind's telemetry channel, and a pack's
 * scheduler still issues that kind's writes to `tst_node-2`. The gateway
 * accumulates the union of every scenario it has seen and treats device
 * identity as sticky; `/dev/mocknet/reset` decommissions `node-*` rows but
 * never deletes them. No client-side call sequence can undo a switch, so a
 * guard that tried would hand later files a half-restored fleet — strictly
 * worse than a clear failure.
 *
 * A suite that needs a different fleet therefore needs a different server: its
 * own vitest project with its own `globalSetup` booting that scenario. This
 * guard exists to make the rule enforceable rather than remembered — the leak
 * that motivated it was a helper whose own JSDoc claimed it restored the
 * scenario and did not, which cost roughly a third of the tier's red.
 */

import { afterAll, beforeAll } from 'vitest'

/**
 * The scenario key `global-setup.ts` boots by default: the reference
 * application's own fleet. A product's suites name theirs (`scenario`), which
 * must exist in that product's gateway-server.
 */
export const E2E_BOOT_SCENARIO = 'demo_default'

/**
 * The scenario the server currently holds, or null if it cannot be read.
 *
 * This is the scenario's **display name** (`Demo Default`), not the file key
 * (`demo_default`) — which is why the guard snapshots and compares rather than
 * matching against a configured key. Comparing observations also means the
 * guard needs no mapping table to maintain, and catches a switch to any
 * scenario, including one added later.
 */
async function currentScenario(baseUrl: string): Promise<string | null> {
  try {
    const res = await fetch(`${baseUrl}/api/v1/dev/mocknet/status`)
    if (!res.ok) return null
    const json = await res.json()
    return (json?.data?.scenario ?? null) as string | null
  } catch {
    // The server is already gone (teardown raced us). Nothing to check.
    return null
  }
}

/**
 * Register the per-file hooks that enforce the invariant. Call once from a
 * package's e2e setup file — setup files run per test file, so this arms one
 * pair per file rather than one for the whole tier.
 *
 * @param projectHint named in the failure message so the reader knows which
 *   project's server was corrupted
 */
export function installScenarioGuard(projectHint = 'e2e'): void {
  let atStart: string | null = null

  beforeAll(async () => {
    const baseUrl = (globalThis as { __GATEWAY_URL__?: string }).__GATEWAY_URL__
    if (!baseUrl) return
    atStart = await currentScenario(baseUrl)
  })

  afterAll(async () => {
    const baseUrl = (globalThis as { __GATEWAY_URL__?: string }).__GATEWAY_URL__
    if (!baseUrl || atStart === null) return
    const atEnd = await currentScenario(baseUrl)
    if (atEnd === null || atEnd === atStart) return
    throw new Error(
      `E2E scenario leak in the '${projectHint}' project: this file left its ` +
        `gateway-server on '${atEnd}' instead of the '${atStart}' it started ` +
        `on. The switch cannot be undone — the gateway keeps every scenario's ` +
        `devices and treats their type as sticky — so it would corrupt every ` +
        `file that runs after this one. A suite that needs a different fleet ` +
        `needs its own vitest project with its own globalSetup booting that ` +
        `scenario (a pack's own e2e project shows the pattern).`
    )
  })
}
