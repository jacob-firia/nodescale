// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device page, mounted on its route against a stubbed gateway API (jsdom).
 *
 * Proves the page end to end from the wire: a device with no registered kind
 * renders the generic summary, and loading / not-found /
 * unreachable each get their own state rather than a blank or a crash. The
 * header carries the mesh-contact dot, and each tab renders on its own route.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cleanup,
  screen,
  waitFor,
  within,
} from '../../shared/test-utils/render'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router-dom'

import type {
  ChecklistItem,
  NodeChecklistResponse,
} from '../../shared/api/generated/types.gen'
import { envelope, stubApi } from '../test-utils/api-stub'
import {
  advancedSchema,
  advancedValues,
  genericDevice,
} from '../test-utils/device-fixtures'
import { renderWithApp } from '../test-utils/render'
import { registerAppName } from '../../shared/hooks'
import {
  signInAs,
  signOut,
} from '../../shared/test-utils/sign-in-as'
import { DeviceDetailPage, DeviceTabContent } from './device-detail.page'

afterEach(cleanup)

function renderAt(path: string): void {
  renderWithApp(
    <Routes>
      <Route path="/devices/:id" element={<DeviceDetailPage />}>
        <Route index element={<DeviceTabContent />} />
        <Route path=":tab" element={<DeviceTabContent />} />
      </Route>
      <Route path="/devices" element={<p>Device list</p>} />
    </Routes>,
    { route: path.startsWith('/') ? path : `/devices/${path}` }
  )
}

// The Properties and Terminal tabs are developer surfaces; each test picks
// the kind of build it renders, and the rest run as a dev build.
const build = vi.hoisted(() => ({ isDev: true }))
vi.mock('../../shared/config', async importOriginal => ({
  ...(await importOriginal<object>()),
  get isDevBuild() {
    return build.isDev
  },
}))

afterEach(() => {
  vi.unstubAllGlobals()
  signOut()
  build.isDev = true
})

// A test that waits on the page's lazy tabs needs room beyond findBy's wait
// for the render after it, on a loaded machine.
const LAZY_TEST = { timeout: 15_000 }

describe('device page — generic device', () => {
  it('shows a plain summary and no sensor cards', async () => {
    stubApi({
      '/v1/devices/N-9/view-model': {
        status: 200,
        body: envelope(genericDevice()),
      },
    })
    renderAt('N-9')

    expect(
      await screen.findByRole('heading', { name: 'Loading Dock', level: 2 })
    ).toBeInTheDocument()
    const summary = screen.getByRole('region', { name: 'Device' })
    expect(within(summary).getByText('Connection')).toBeInTheDocument()
    expect(within(summary).getByText('58% (-71 dBm)')).toBeInTheDocument()
    // Last seen is the gateway's own timestamp, in the viewer's time zone.
    expect(within(summary).getByText(/^Sep 2[12], 2026, /)).toBeInTheDocument()
    expect(
      screen.queryByRole('region', { name: 'Readings' })
    ).not.toBeInTheDocument()
  })
})

/** A checklist with the sample interval and service still to do, or all done. */
function checklist(complete: boolean): NodeChecklistResponse {
  const state = complete ? 'done' : 'missing'
  const item = (
    kind: ChecklistItem['kind'],
    label: string,
    itemState: ChecklistItem['state']
  ): ChecklistItem => ({
    kind,
    label,
    state: itemState,
    featureSet: null,
    propertyName: null,
    action: null,
  })
  return {
    nodeId: 'N-9',
    complete,
    items: [
      item('name', 'Name', 'done'),
      item('setting', 'Sample interval', state),
      item('in_service', 'In service', state),
    ],
  }
}

const CHECKLIST = '/v1/commissioning/N-9/checklist'

describe('device page: the setup strip', () => {
  it('shows what is left on an unfinished node, linking to Settings', async () => {
    const user = userEvent.setup()
    stubApi({
      ...GENERIC_VM,
      [CHECKLIST]: { status: 200, body: envelope(checklist(false)) },
    })
    renderAt('N-9')

    const strip = await screen.findByRole('region', { name: 'Setup' })
    expect(within(strip).getByText('Not in service yet')).toBeInTheDocument()
    expect(
      within(strip).getByText('2 of 3 left: Sample interval · In service')
    ).toBeInTheDocument()
    const link = within(strip).getByRole('link', { name: 'Finish in Settings' })
    expect(link).toHaveAttribute('href', '/devices/N-9/settings')

    await user.click(link)
    expect(
      await screen.findByRole('tab', { name: /settings/i, selected: true })
    ).toBeInTheDocument()
  })

  it('shows no strip, and no commissioning card, once the node is set up', async () => {
    const fetchMock = stubApi({
      ...GENERIC_VM,
      [CHECKLIST]: { status: 200, body: envelope(checklist(true)) },
    })
    renderAt('N-9')

    await screen.findByRole('region', { name: 'Mesh Neighbors' })
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([url]) => String(url).endsWith('/checklist'))
      ).toBe(true)
    )
    expect(screen.queryByRole('region', { name: 'Setup' })).toBeNull()
    expect(screen.queryByText('Commissioning')).toBeNull()
    expect(screen.queryByRole('switch', { name: 'In service' })).toBeNull()
  })

  // Mantine keeps a tab's right section, and its margin, for any element it is
  // given, so an empty badge would push the later tabs 8 px to the right.
  it('draws no section after the Settings label on a set-up node', async () => {
    const fetchMock = stubApi({
      ...GENERIC_VM,
      [CHECKLIST]: { status: 200, body: envelope(checklist(true)) },
    })
    renderAt('N-9')

    const settings = await screen.findByRole('tab', { name: /^Settings/ })
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([url]) => String(url).endsWith('/checklist'))
      ).toBe(true)
    )
    expect(settings.querySelector('[data-position="right"]')).toBeNull()
  })

  it('draws the Settings tab badge in its section while items are left', async () => {
    stubApi({
      ...GENERIC_VM,
      [CHECKLIST]: { status: 200, body: envelope(checklist(false)) },
    })
    renderAt('N-9')

    const badge = await screen.findByLabelText('2 left to set up')
    expect(badge.closest('[data-position="right"]')).not.toBeNull()
  })

  // The checklist is re-read every 5 s while anything is left, so a node
  // finished from anywhere (the Settings tab, another console, an agent)
  // loses its strip and its tab badge at the next read.
  it('drops the strip and the badge once the gateway reports the node set up', LAZY_TEST, async () => {
    let complete = false
    stubApi({
      ...GENERIC_VM,
      [CHECKLIST]: () => ({ status: 200, body: envelope(checklist(complete)) }),
    })
    renderAt('N-9')

    await screen.findByRole('region', { name: 'Setup' })
    expect(screen.getByLabelText('2 left to set up')).toBeInTheDocument()

    complete = true
    await waitFor(
      () => expect(screen.queryByRole('region', { name: 'Setup' })).toBeNull(),
      { timeout: 8000 }
    )
    expect(screen.queryByLabelText(/left to set up/)).toBeNull()
  })

  it('shows no strip when the gateway has no checklist for the node', async () => {
    const fetchMock = stubApi({ ...GENERIC_VM })
    renderAt('N-9')

    await screen.findByRole('region', { name: 'Mesh Neighbors' })
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([url]) => String(url).endsWith('/checklist'))
      ).toBe(true)
    )
    expect(screen.queryByRole('region', { name: 'Setup' })).toBeNull()
  })

  it('still shows the strip while the node is offline', async () => {
    stubApi({
      '/v1/devices/N-9/view-model': {
        status: 200,
        body: envelope(
          genericDevice({
            isOnline: false,
            primaryStateLabel: 'Offline',
            primaryStateTone: 'neutral',
            failedPolls: 3,
          })
        ),
      },
      [CHECKLIST]: { status: 200, body: envelope(checklist(false)) },
    })
    renderAt('N-9')

    expect(
      await screen.findByRole('region', { name: 'Setup' })
    ).toBeInTheDocument()
  })

  it('keeps the strip and its link in a production build', async () => {
    build.isDev = false
    const user = userEvent.setup()
    stubApi({
      ...GENERIC_VM,
      [CHECKLIST]: { status: 200, body: envelope(checklist(false)) },
    })
    renderAt('N-9')

    const strip = await screen.findByRole('region', { name: 'Setup' })
    await user.click(
      within(strip).getByRole('link', { name: 'Finish in Settings' })
    )
    expect(
      await screen.findByRole('tab', { name: /settings/i, selected: true })
    ).toBeInTheDocument()
  })
})

describe('device page: its browser tab', () => {
  const APP = 'Acme Console'

  it("names the device once it loads", async () => {
    registerAppName(APP)
    stubApi({
      '/v1/devices/N-9/view-model': {
        status: 200,
        body: envelope(genericDevice()),
      },
    })
    renderAt('N-9')
    await waitFor(() => expect(document.title).toBe(`Loading Dock | ${APP}`))
  })

  it('reads "Device" when there is no device to name', async () => {
    registerAppName(APP)
    stubApi({})
    renderAt('nope')
    await screen.findByRole('heading', { level: 1, name: 'Device not found' })
    expect(document.title).toBe(`Device | ${APP}`)
  })
})

describe('device page — failure states', () => {
  it('says the device was not found on a 404', async () => {
    stubApi({})
    renderAt('nope')
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Device not found' })
    ).toBeInTheDocument()
    expect(screen.getByText('nope')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Go back' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Site List' })).toHaveAttribute(
      'href',
      '/devices'
    )
    // The header names the page without a way back: the block below has two.
    expect(
      screen.queryByRole('link', { name: /all devices/i })
    ).not.toBeInTheDocument()
  })

  it('says the gateway could not be reached on any other failure', async () => {
    stubApi({ '/v1/devices/N-1/view-model': { status: 500 } })
    renderAt('N-1')
    expect(
      await screen.findByText(/could not be reached/i, undefined, {
        timeout: 4000,
      })
    ).toBeInTheDocument()
  })
})

/** A host-network answer, for the hostname the terminal names. */
const HOST_NETWORK = {
  hostname: 'gateway-01',
  defaultGateway: null,
  dns: { nameservers: [], searchDomains: [] },
  interfaces: [],
  timeSync: {
    configuredServers: [],
    fallbackServers: [],
    ntpServiceActive: true,
    offsetSeconds: null,
    packetCount: null,
    pollIntervalSeconds: null,
    rootDistanceSeconds: null,
    rtcDevice: null,
    rtcOffsetSeconds: null,
    rtcPresent: false,
    rtcTime: null,
    serverAddress: null,
    serverName: null,
    stratum: null,
    synchronized: true,
    timezone: null,
  },
}

const GENERIC_VM = {
  '/v1/devices/N-9/view-model': {
    status: 200,
    body: envelope(genericDevice()),
  },
}

describe('device page: header and tabs', () => {
  it("shows the mesh-contact dot with the device's contact state", async () => {
    stubApi(GENERIC_VM)
    renderAt('N-9')
    expect(
      await screen.findByRole('button', {
        name: 'Live: Mesh: device responding',
      })
    ).toBeInTheDocument()
    // The online/offline badge stays beside it.
    expect(screen.getAllByText('Online').length).toBeGreaterThan(0)
  })

  it('says when the gateway calls the device offline', async () => {
    stubApi({
      '/v1/devices/N-9/view-model': {
        status: 200,
        body: envelope(
          genericDevice({
            isOnline: false,
            primaryStateLabel: 'Offline',
            primaryStateTone: 'neutral',
            failedPolls: 3,
          })
        ),
      },
    })
    renderAt('N-9')
    expect(
      await screen.findByRole('button', { name: 'Mesh: device offline' })
    ).toBeInTheDocument()
  })

  it('opens on the overview tab, with the mesh-neighbors card', async () => {
    stubApi(GENERIC_VM)
    renderAt('N-9')
    expect(
      await screen.findByRole('tab', { name: /overview/i, selected: true })
    ).toBeInTheDocument()
    expect(
      screen.getByRole('region', { name: 'Mesh Neighbors' })
    ).toBeInTheDocument()
  })

  it('renders the properties tab on its route', async () => {
    stubApi({
      ...GENERIC_VM,
      '/v1/nodes/N-9/advanced/schema': {
        status: 200,
        body: envelope(advancedSchema()),
      },
      '/v1/nodes/N-9/advanced/values': {
        status: 200,
        body: envelope(advancedValues()),
      },
    })
    renderAt('/devices/N-9/properties')
    expect(
      await screen.findByRole('tab', { name: /properties/i, selected: true })
    ).toBeInTheDocument()
    expect(
      await screen.findByRole('region', { name: 'Feature set envsns' })
    ).toBeInTheDocument()
    expect(screen.getByText('22.46')).toBeInTheDocument()
  })

  it('renders the terminal tab on its route', async () => {
    stubApi(GENERIC_VM)
    renderAt('/devices/N-9/terminal')
    expect(
      await screen.findByRole('tab', { name: /terminal/i, selected: true })
    ).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Command' })).toBeEnabled()
    expect(screen.getByText('· Loading Dock @ 00:1b:22:00:00:09')).toBeInTheDocument()
  })

  it("names the gateway's hostname in the terminal's opening line", async () => {
    stubApi({
      ...GENERIC_VM,
      '/v1/system/network': {
        status: 200,
        body: envelope(HOST_NETWORK),
      },
    })
    renderAt('/devices/N-9/terminal')
    expect(
      await screen.findByText('gateway-01.', undefined, { timeout: 4000 })
    ).toBeInTheDocument()
  })

  it.each(['viewer'] as const)(
    'gives a %s the one restriction notice instead of the terminal',
    async role => {
      signInAs(role)
      stubApi(GENERIC_VM)
      renderAt('/devices/N-9/terminal')
      expect(
        await screen.findByRole('tab', { name: /terminal/i, selected: true })
      ).toBeInTheDocument()
      expect(screen.getByText('Operators only')).toBeInTheDocument()
      expect(
        screen.getByText(
          'The device terminal sends commands straight to a node.'
        )
      ).toBeInTheDocument()
      expect(
        screen.getByText(
          `You are signed in as ${role}, so you can't use this. Ask an operator or owner of this gateway.`
        )
      ).toBeInTheDocument()
      expect(
        screen.queryByRole('textbox', { name: 'Command' })
      ).not.toBeInTheDocument()
      expect(
        screen.queryByRole('group', { name: 'Quick commands' })
      ).not.toBeInTheDocument()
    }
  )

  it('moves between tabs by their routes', async () => {
    stubApi({
      ...GENERIC_VM,
      '/v1/nodes/N-9/advanced/schema': {
        status: 200,
        body: envelope(advancedSchema()),
      },
      '/v1/nodes/N-9/advanced/values': {
        status: 200,
        body: envelope(advancedValues()),
      },
    })
    renderAt('N-9')
    await userEvent.click(await screen.findByRole('tab', { name: /terminal/i }))
    expect(
      await screen.findByRole('textbox', { name: 'Command' })
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('region', { name: 'Mesh Neighbors' })
    ).not.toBeInTheDocument()
  })

  it('says so for a tab that does not exist', async () => {
    stubApi(GENERIC_VM)
    renderAt('/devices/N-9/history')
    expect(
      await screen.findByText('The device page has no such tab.')
    ).toBeInTheDocument()
  })
})

describe('device page: a production build', () => {
  it('offers Overview and Settings only', async () => {
    build.isDev = false
    stubApi(GENERIC_VM)
    renderAt('N-9')
    expect(
      await screen.findByRole('tab', { name: /overview/i, selected: true })
    ).toBeInTheDocument()
    expect(screen.getAllByRole('tab').map(t => t.textContent)).toEqual([
      'Overview',
      'Settings',
    ])
    expect(
      screen.queryByRole('tab', { name: /properties/i })
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole('tab', { name: /terminal/i })
    ).not.toBeInTheDocument()
  })

  it.each(['properties', 'terminal'])(
    'treats the %s path as a tab that does not exist',
    async tab => {
      build.isDev = false
      stubApi(GENERIC_VM)
      renderAt(`/devices/N-9/${tab}`)
      expect(
        await screen.findByText('The device page has no such tab.')
      ).toBeInTheDocument()
      expect(
        screen.queryByRole('textbox', { name: 'Command' })
      ).not.toBeInTheDocument()
    }
  )
})

describe('device page: a dev build', () => {
  it('offers Overview, Settings, Properties and Terminal', async () => {
    build.isDev = true
    stubApi(GENERIC_VM)
    renderAt('N-9')
    await screen.findByRole('tab', { name: /overview/i, selected: true })
    expect(screen.getAllByRole('tab').map(t => t.textContent)).toEqual([
      'Overview',
      'Settings',
      'Properties',
      'Terminal',
    ])
  })
})
