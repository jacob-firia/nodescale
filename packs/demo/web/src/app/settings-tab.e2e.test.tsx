// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device Settings tab, end to end, on the `learned_app` fleet's
 * environment sensor (tst_node-3), against a real gateway and its mock node.
 *
 * Setting the sample interval sends it, its row shows it waiting for the
 * node, then done once the node reports it back. A value outside the spec's
 * range is refused by the gateway with the range named, and the row shows the
 * reason. Putting the node in service, after the confirm, and naming it
 * complete the checklist, and the tab's "N left" badge goes.
 */
import { describe, expect, test, beforeAll } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route } from 'react-router-dom'
import {
  E2E_TIMEOUT,
  FrontendE2EHarness,
} from '@iot/web-platform/shared/test-utils/e2e'

import {
  SettingsLeft,
  SettingsTab,
  type ConsoleDevice,
} from '@iot/web-platform/console'

const GATEWAY_URL = (globalThis as unknown as { __GATEWAY_URL__: string })
  .__GATEWAY_URL__
const ENV_SENSOR = 'node-tst_node-3'
const TAG = /^(Done|Waiting for the node|To do)$/

async function deviceViewModel(): Promise<ConsoleDevice> {
  const res = await fetch(
    `${GATEWAY_URL}/api/v1/devices/${ENV_SENSOR}/view-model`
  )
  return ((await res.json()) as { data: ConsoleDevice }).data
}

/** The checklist tag beside a setting's property name. */
function settingState(property: string): string | null {
  const name = screen.getByText(property, { selector: 'p' })
  return within(name.parentElement!).queryByText(TAG)?.textContent ?? null
}

function serviceState(): string | null {
  const card = screen.getByRole('region', { name: 'Service' })
  return within(card).queryByText(TAG)?.textContent ?? null
}

describe('SettingsTab (e2e)', () => {
  const harness = new FrontendE2EHarness(GATEWAY_URL)

  beforeAll(async () => {
    await harness.advertise()
    await harness.poll()
  })

  test('sets a setting, is refused out of range, and puts the node in service', async () => {
    const user = userEvent.setup()
    const device = await deviceViewModel()
    harness.renderRoute(
      `/devices/${ENV_SENSOR}/settings`,
      <Route
        path="/devices/:id/settings"
        element={
          <>
            <SettingsLeft deviceId={device.id} />
            <SettingsTab device={device} />
          </>
        }
      />
    )

    // A fresh node: the interval is still to do.
    await waitFor(() => expect(settingState('sample_interval')).toBe('To do'), {
      timeout: E2E_TIMEOUT,
    })

    // Out of range: the gateway refuses it and names the range.
    await user.click(
      await screen.findByRole(
        'button',
        { name: 'Change sample_interval' },
        { timeout: E2E_TIMEOUT }
      )
    )
    const input = screen.getByRole('textbox', { name: 'sample_interval' })
    await user.clear(input)
    await user.type(input, '99999{Enter}')
    expect(
      await screen.findByText(/must be between 1 and 3600/, undefined, {
        timeout: E2E_TIMEOUT,
      })
    ).toBeInTheDocument()

    // In range: sent, waiting for the node, then done once it reports it.
    await user.clear(input)
    await user.type(input, '30{Enter}')
    await waitFor(
      () => expect(settingState('sample_interval')).toBe('Waiting for the node'),
      { timeout: E2E_TIMEOUT }
    )
    await harness.poll()
    await harness.poll()
    await harness.refetch()
    await waitFor(() => expect(settingState('sample_interval')).toBe('Done'), {
      timeout: E2E_TIMEOUT,
    })

    // In service, after the confirm: the item is done.
    await user.click(screen.getByRole('switch', { name: 'In service' }))
    await user.click(
      await screen.findByRole('button', { name: 'Put in service' })
    )
    await waitFor(() => expect(serviceState()).toBe('Done'), {
      timeout: E2E_TIMEOUT,
    })

    // Still not complete until it is named; naming it completes it, and the
    // tab's badge goes.
    expect(screen.getByLabelText(/left to set up/)).toBeInTheDocument()
    const name = screen.getByRole('textbox', { name: 'Node name' })
    await user.clear(name)
    await user.type(name, 'Cold room east')
    await user.click(screen.getByRole('button', { name: 'Save name' }))
    await waitFor(
      () => expect(screen.queryByLabelText(/left to set up/)).toBeNull(),
      { timeout: E2E_TIMEOUT }
    )
  })
})
