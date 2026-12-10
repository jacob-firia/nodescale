// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Properties tab, end to end, for a set the gateway learned from an
 * uploaded application bundle.
 *
 * The `learned_app` fleet's tst_node-1 runs `climate` 0.1.0, an application
 * from outside this repository with its own pack and its own `climate` set,
 * which no product compiles in. Before the bundle is uploaded the node runs no
 * application and the tab has no such set. Uploading it (built by the gateway's
 * own test fixture, as an outside developer's bundle would arrive) teaches the
 * gateway the set; the node, which runs the bundle from the gateway's library,
 * starts reporting it; and the tab shows it under the bundle's labels, units
 * and decimals, and names the application it came from, with no gateway
 * release.
 *
 * A compiled set is shown the same way, from the hints its data-model
 * fragment's spec file gives: tst_node-3's envsns temperature reads with its
 * unit.
 */

import { execFileSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, test, expect, beforeAll } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { Route } from 'react-router-dom'
import {
  E2E_TIMEOUT,
  FrontendE2EHarness,
} from '@iot/web-platform/shared/test-utils/e2e'

import { PropertiesContainer } from '@iot/web-platform/console'

const GATEWAY_URL = (globalThis as unknown as { __GATEWAY_URL__: string })
  .__GATEWAY_URL__
// src/app → src → the app → the demo pack → packs → the repository root, whose
// gateway/ holds the gateway-server.
const GATEWAY_SERVER = resolve(
  dirname(fileURLToPath(import.meta.url)),
  '../../../../../gateway/gateway-server'
)
const NODE = 'node-tst_node-1'
const ENV_SENSOR = 'node-tst_node-3'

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

describe('PropertiesContainer with a learned set (e2e)', () => {
  const harness = new FrontendE2EHarness(GATEWAY_URL)

  function renderTab(deviceId = NODE) {
    return harness.renderRoute(
      `/devices/${deviceId}/properties`,
      <Route
        path="/devices/:id/properties"
        element={<PropertiesContainer deviceId={deviceId} />}
      />
    )
  }

  beforeAll(async () => {
    await harness.advertise()
    await harness.poll()
  })

  test('the set appears with its labels, units and origin once its bundle is uploaded', async () => {
    const before = renderTab()
    await waitFor(() => expect(screen.getByText('Node')).toBeInTheDocument(), {
      timeout: E2E_TIMEOUT,
    })
    expect(screen.queryByText('Climate')).toBeNull()
    before.unmount()

    expect(uploadClimateBundle()).toBe(200)
    await harness.poll()
    await harness.poll()
    await harness.refetch()

    renderTab()
    const section = await screen.findByRole(
      'region',
      { name: 'Feature set climate' },
      { timeout: E2E_TIMEOUT }
    )
    const climate = within(section)
    expect(climate.getByText('Climate')).toBeInTheDocument()
    expect(climate.getByText('climate 0.1.0')).toBeInTheDocument()

    await waitFor(
      () => {
        expect(climate.getByText('Air temperature')).toBeInTheDocument()
        // The mock starts mid-range of the spec's -40..125 °C (42.5) and drifts
        // by 0.3 at most; the spec gives one decimal.
        expect(climate.getAllByText(/^42\.\d °C$/).length).toBeGreaterThan(0)
        expect(climate.getByText('Humidity')).toBeInTheDocument()
        expect(climate.getAllByText('50 %RH').length).toBeGreaterThan(0)
        expect(climate.getByText('Sample interval')).toBeInTheDocument()
      },
      { timeout: E2E_TIMEOUT }
    )
    // A compiled set beside it shows its fragment's label, and no origin.
    expect(screen.getByText('Node')).toBeInTheDocument()
    // An upload and two polls of the whole fleet: more than one E2E_TIMEOUT.
  }, 4 * E2E_TIMEOUT)

  test("a compiled set's reading shows the unit its fragment's spec gives", async () => {
    renderTab(ENV_SENSOR)
    const section = await screen.findByRole(
      'region',
      { name: 'Feature set envsns' },
      { timeout: E2E_TIMEOUT }
    )
    const envsns = within(section)
    expect(envsns.getByText('Environment')).toBeInTheDocument()
    await waitFor(
      () => {
        expect(envsns.getByText('Air temperature')).toBeInTheDocument()
        expect(envsns.getAllByText('21.3 °C').length).toBeGreaterThan(0)
      },
      { timeout: E2E_TIMEOUT }
    )
  })
})
