// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A pack plugs into the console through the `WebPack` contract alone. A
 * made-up pack, composed the way an app composes its packs, adds a dashboard
 * tile, a settings section, an annotation on a feature set, a fact under a
 * device's name and a guard on a feature set's saves; each shows up in the
 * console's own pages, which name no pack.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { useOutletContext } from 'react-router-dom'
import { IconBox } from '@tabler/icons-react'

import { composeWebPack } from '../app/compose-web-pack'
import type { WebPack } from '../device-registry/contract'
import { clearDashboardTiles } from '../shared/ui/dashboard-tile-slots'
import { clearDeviceIdentityFacts } from '../shared/ui/device-identity-fact-slots'
import { clearPropertyAnnotations } from '../shared/ui/property-annotation-slots'
import { clearPropertySaveGuards } from '../shared/ui/property-save-guard-slots'
import { clearSettingsSections } from '../shared/ui/settings-section-slots'
import { cleanup, screen, waitFor, within } from '../shared/test-utils/render'
import type { DeviceOutletContext } from './device/device-detail.page'
import { envelope, stubApi, type StubRoute } from './test-utils/api-stub'
import {
  advancedSchema,
  advancedValues,
  genericDevice,
  setPropertyResponse,
} from './test-utils/device-fixtures'
import { renderConsole } from './test-console'

// The Properties tab is a developer surface; this runs as a dev build.
vi.mock('../shared/config', async importOriginal => ({
  ...(await importOriginal<object>()),
  isDevBuild: true,
}))

const ID = 'N-9'

const SETTINGS = {
  gatewayLat: null,
  gatewayLng: null,
  locationSet: false,
  gatewayTimezone: 'UTC',
  siteName: '',
  siteNotes: null,
  temperatureUnit: 'C',
  lengthUnit: 'm',
  viewModelCacheEnabled: true,
}

/** Signed in as an owner, with one device; every other request is not found. */
function gateway(extra: Record<string, StubRoute> = {}): Record<string, StubRoute> {
  return {
    '/v1/auth/me': {
      status: 200,
      body: envelope({
        username: 'admin',
        displayName: 'Admin',
        isAdmin: true,
        role: 'owner',
        can: [],
      }),
    },
    '/v1/gateway/settings': { status: 200, body: envelope(SETTINGS) },
    [`/v1/devices/${ID}/view-model`]: {
      status: 200,
      body: envelope(genericDevice({ id: ID })),
    },
    [`/v1/nodes/${ID}/advanced/schema`]: {
      status: 200,
      body: envelope(advancedSchema(ID)),
    },
    [`/v1/nodes/${ID}/advanced/values`]: {
      status: 200,
      body: envelope(advancedValues()),
    },
    ...extra,
  }
}

/** The saves the pack's guard was asked about, by property. */
const guarded: string[] = []

function AcmeFact() {
  const { device } = useOutletContext<DeviceOutletContext>()
  return <p>Acme profile of {device.name}</p>
}

const ACME: WebPack = {
  id: 'acme',
  dashboardTiles: [
    {
      id: 'acme-pumps',
      region: 'kpi',
      component: () => <p>Acme pumps running</p>,
    },
  ],
  settingsSections: [
    {
      id: 'acme-defaults',
      label: 'Acme Defaults',
      icon: IconBox,
      group: 'Site',
      component: () => <p>Acme installation defaults</p>,
    },
    {
      id: 'acme-scada',
      label: 'Acme SCADA',
      icon: IconBox,
      group: 'Infrastructure',
      component: () => <p>Acme SCADA link</p>,
    },
  ],
  propertyAnnotations: { envsns: () => <span>Acme broadcast bits</span> },
  deviceIdentityFacts: [AcmeFact],
  propertySaveGuards: {
    envsns: (_nodeId, propertyName) => save => {
      guarded.push(propertyName)
      save()
    },
  },
}

beforeEach(() => composeWebPack(ACME))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  clearDashboardTiles()
  clearSettingsSections()
  clearPropertyAnnotations()
  clearPropertySaveGuards()
  clearDeviceIdentityFacts()
  guarded.length = 0
})

describe("a pack's contributions in the console", () => {
  it('draws its tile on the dashboard, after the core KPIs', async () => {
    stubApi(gateway())
    renderConsole('/')

    const tile = await screen.findByText('Acme pumps running')
    const rollouts = await screen.findByText('Active Rollouts')
    expect(
      rollouts.compareDocumentPosition(tile) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  it('draws its settings section in the group it names, after its own', async () => {
    stubApi(gateway())
    renderConsole('/settings')

    expect(
      await screen.findByText('Acme installation defaults')
    ).toBeInTheDocument()
    const heading = (name: string) =>
      screen.getByRole('heading', { level: 3, name })
    const follows = (a: HTMLElement, b: HTMLElement) =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
    // Site's own sections, then the pack's.
    expect(follows(heading('Measurement Units'), heading('Acme Defaults'))).toBe(true)
    // A group this page does not have is not drawn.
    expect(screen.queryByText('Acme SCADA link')).toBeNull()
  })

  it("annotates its feature set on the device's Properties tab", async () => {
    stubApi(gateway())
    renderConsole(`/devices/${ID}/properties`)

    const set = await screen.findByRole('region', { name: 'Feature set envsns' })
    expect(within(set).getByText('Acme broadcast bits')).toBeInTheDocument()
  })

  it("draws its fact under the device's name, from the device page's outlet", async () => {
    stubApi(
      gateway({
        [`/v1/commissioning/${ID}/checklist`]: {
          status: 200,
          body: envelope({ nodeId: ID, complete: true, items: [] }),
        },
      })
    )
    renderConsole(`/devices/${ID}/settings`)

    expect(
      await screen.findByText('Acme profile of Loading Dock')
    ).toBeInTheDocument()
  })

  it('routes a save in its feature set through its guard', async () => {
    const user = userEvent.setup()
    const patch = vi.fn((_: unknown) => ({
      status: 200,
      body: envelope(setPropertyResponse()),
    }))
    stubApi(
      gateway({
        [`PATCH /v1/nodes/${ID}/advanced/properties/envsns/tempHigh`]:
          body => patch(body),
      })
    )
    renderConsole(`/devices/${ID}/properties`)
    await screen.findByText('tempHigh')

    await user.click(screen.getByRole('button', { name: 'Edit tempHigh' }))
    const input = screen.getByRole('textbox', { name: 'tempHigh' })
    await user.clear(input)
    await user.type(input, '35{Enter}')

    await waitFor(() => expect(patch).toHaveBeenCalledWith({ value: 35 }))
    expect(guarded).toEqual(['tempHigh'])
  })
})
