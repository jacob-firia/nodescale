// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The console's Alarms page, end to end, for an alarm an app's spec declares.
 *
 * The `learned_app` fleet's tst_node-1 runs `climate` 0.1.0, whose spec gives
 * its `climate` set an alarm block (bit 0 "Fan stalled", critical). Once the
 * bundle is uploaded the gateway raises that bit like any compiled board's.
 * The page lists it under its label and node, the detail panel shows its
 * severity, and once it returns to normal it leaves the Active view and stays
 * listed under Unacknowledged until Acknowledge is pressed.
 */

import { execFileSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { beforeAll, describe, expect, test } from 'vitest'
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import {
  E2E_TIMEOUT,
  FrontendE2EHarness,
} from '@iot/web-platform/shared/test-utils/e2e'

import { AppProviders } from './app'
import { appRoutes } from './router'

const GATEWAY_URL = (globalThis as unknown as { __GATEWAY_URL__: string })
  .__GATEWAY_URL__
// src/app → src → the app → the demo pack → packs → the repository root, whose
// gateway/ holds the gateway-server.
const GATEWAY_SERVER = resolve(
  dirname(fileURLToPath(import.meta.url)),
  '../../../../../gateway/gateway-server'
)

/** Build `climate` 0.1.0 with the gateway's fixture and upload it; the response status. */
function uploadClimateBundle(): number {
  const script = [
    'import sys, httpx',
    'from tests.fixtures.app_schemas import climate_bundle',
    'r = httpx.post(sys.argv[1] + "/api/v1/firmware/upload",',
    '    files={"file": ("climate-0.1.0.fpk", climate_bundle(), "application/octet-stream")})',
    'print(r.status_code)',
  ].join('\n')
  const out = execFileSync('uv', ['run', 'python', '-c', script, GATEWAY_URL], {
    cwd: GATEWAY_SERVER,
    encoding: 'utf-8',
  })
  return Number(out.trim().split('\n').at(-1))
}

describe('the Alarms page with an app alarm (e2e)', () => {
  const harness = new FrontendE2EHarness(GATEWAY_URL)

  async function setAlarm(active: boolean): Promise<void> {
    await harness.setNodeState('tst_node-1', 'set_app_alarm', {
      set: 'climate',
      bit: 0,
      active,
    })
    await harness.poll()
    await harness.refetch()
  }

  beforeAll(async () => {
    await harness.advertise()
    await harness.poll()
    expect(uploadClimateBundle()).toBe(200)
    await harness.poll()
    await harness.poll()
  })

  test('lists it, returns it to normal and acknowledges it', async () => {
    const user = userEvent.setup()
    await setAlarm(true)
    const router = createMemoryRouter(appRoutes, {
      initialEntries: ['/alarms'],
    })
    render(
      <AppProviders client={harness.queryClient}>
        <RouterProvider router={router} />
      </AppProviders>
    )

    // Listed under the bit's label and the node's name; the panel says critical.
    const [row] = await screen.findAllByText('Fan stalled', undefined, {
      timeout: E2E_TIMEOUT,
    })
    fireEvent.click(row!)
    const panel = await screen.findByRole(
      'complementary',
      {},
      { timeout: E2E_TIMEOUT }
    )
    // The node's name as the gateway gives it (discovery names it).
    const listed = (await (
      await fetch(`${GATEWAY_URL}/api/v1/alarms?status=active`)
    ).json()) as { data: { items: { nodeName: string }[] } }
    const nodeName = listed.data.items[0]!.nodeName
    // One waitFor for all three: the panel refetches the alarm as it opens,
    // and shows a loader in between.
    await waitFor(
      () => {
        expect(within(panel).getByText('Critical')).toBeInTheDocument()
        expect(within(panel).getByText('Awaiting RTN')).toBeInTheDocument()
        expect(within(panel).getByText(nodeName)).toBeInTheDocument()
      },
      { timeout: E2E_TIMEOUT }
    )

    // Returned to normal: it leaves the Active view (the page opens there),
    // and stays listed under Unacknowledged, waiting for an acknowledgement.
    await setAlarm(false)
    await user.click(screen.getByRole('textbox', { name: 'State' }))
    // The dropdown's options are in the DOM but still mid-transition here.
    fireEvent.click(
      await screen.findByRole('option', { name: /^Unacknowledged/, hidden: true })
    )
    const acknowledge = await within(panel).findByRole(
      'button',
      { name: 'Acknowledge' },
      { timeout: E2E_TIMEOUT }
    )
    expect(screen.getAllByText('Fan stalled').length).toBeGreaterThan(0)

    fireEvent.click(acknowledge)
    await harness.poll()
    await harness.poll()
    await harness.refetch()
    await waitFor(
      () =>
        expect(screen.getAllByText(/^Acknowledged$/).length).toBeGreaterThan(0),
      { timeout: E2E_TIMEOUT }
    )
  })
})
