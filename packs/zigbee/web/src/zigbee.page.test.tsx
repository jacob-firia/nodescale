// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Zigbee page against a stub API: the device list, a device's detail, the
 * network panel, and the actions, drawn only for a role that may take them.
 */
import { describe, expect, it, vi } from 'vitest'
import type { ReactElement } from 'react'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'

import { ZigbeeApiError, type ZigbeeApi, type ZigbeeDevice } from './api'
import { ZigbeePage } from './zigbee.page'

const SENSOR: ZigbeeDevice = {
  ieeeAddress: '0x0011223344556602',
  friendlyName: 'motion_hall',
  type: 'EndDevice',
  model: 'EX-PIR1',
  vendor: 'Example Devices',
  description: 'Motion sensor',
  supported: true,
  powerSource: 'Battery',
  battery: 87,
  linkQuality: 120,
  lastSeen: '2026-01-02T15:40:00Z',
  availability: 'online',
  interviewState: 'SUCCESSFUL',
  disabled: false,
}

function stubApi(overrides: Partial<ZigbeeApi> = {}): ZigbeeApi {
  const ok = { message: 'Done.' }
  return {
    devices: vi.fn(async () => [SENSOR]),
    device: vi.fn(async () => ({
      ...SENSOR,
      state: { occupancy: true, battery: 87 },
      exposes: [{ type: 'binary', name: 'occupancy' }],
    })),
    network: vi.fn(async () => ({
      online: true,
      version: '2.0.0',
      commit: null,
      coordinatorType: 'EmberZNet',
      coordinatorIeeeAddress: '0x0011223344556601',
      coordinatorFirmware: '8.0.2 [GA]',
      coordinatorMeta: {},
      channel: 25,
      panId: 6754,
      extendedPanId: null,
      permitJoin: false,
      permitJoinEndsAt: null,
    })),
    permitJoin: vi.fn(async () => ({
      seconds: 120,
      endsAt: new Date(Date.now() + 120_000).toISOString(),
    })),
    rename: vi.fn(async () => ok),
    remove: vi.fn(async () => ok),
    interview: vi.fn(async () => ok),
    reconfigure: vi.fn(async () => ok),
    ...overrides,
  }
}

function mount(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MantineProvider env="test">
        <MemoryRouter>{ui}</MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>
  )
}

describe('ZigbeePage', () => {
  it('lists the devices and the network', async () => {
    mount(<ZigbeePage api={stubApi()} userRole="viewer" />)
    const row = (await screen.findByText('motion_hall')).closest('tr')
    expect(row).not.toBeNull()
    const cells = within(row as HTMLElement)
    expect(cells.getByText('0x0011223344556602')).toBeInTheDocument()
    expect(cells.getByText('EX-PIR1')).toBeInTheDocument()
    expect(cells.getByText('Battery (87%)')).toBeInTheDocument()
    expect(cells.getByText('120')).toBeInTheDocument()
    expect(cells.getByText('online')).toBeInTheDocument()
    expect(await screen.findByText('0x1a62')).toBeInTheDocument()
    expect(screen.getByText('8.0.2 [GA]')).toBeInTheDocument()
    expect(screen.getByText('Online')).toBeInTheDocument()
  })

  it('opens a device with its raw state and exposes', async () => {
    const api = stubApi()
    mount(<ZigbeePage api={api} userRole="viewer" />)
    await userEvent.click(
      await screen.findByRole('button', { name: 'motion_hall' })
    )
    expect(await screen.findByText(/"occupancy": true/)).toBeInTheDocument()
    expect(screen.getByText(/"name": "occupancy"/)).toBeInTheDocument()
    expect(api.device).toHaveBeenCalledWith('0x0011223344556602')
  })

  it('draws no actions for a viewer', async () => {
    mount(<ZigbeePage api={stubApi()} userRole="viewer" />)
    await userEvent.click(
      await screen.findByRole('button', { name: 'motion_hall' })
    )
    await screen.findByText(/"occupancy": true/)
    expect(screen.queryByRole('button', { name: /permit join/i })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Rename' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Remove' })).toBeNull()
  })

  it('lets an operator do every device action and permit joins', async () => {
    mount(<ZigbeePage api={stubApi()} userRole="operator" />)
    expect(
      await screen.findByRole('button', { name: /permit join/i })
    ).toBeInTheDocument()
    await userEvent.click(
      await screen.findByRole('button', { name: 'motion_hall' })
    )
    expect(
      await screen.findByRole('button', { name: 'Rename' })
    ).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Re-interview' })
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove' })).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Force remove' })
    ).toBeInTheDocument()
  })

  it('permits join for 120 s and counts down', async () => {
    const api = stubApi()
    mount(<ZigbeePage api={api} userRole="owner" />)
    await userEvent.click(
      await screen.findByRole('button', { name: 'Permit join (120 s)' })
    )
    expect(api.permitJoin).toHaveBeenCalledOnce()
    expect(
      await screen.findByRole('button', { name: /Joining open: 1[12]\d s/ })
    ).toBeDisabled()
  })

  it('renames, re-interviews, reconfigures and force removes a device', async () => {
    const api = stubApi()
    mount(<ZigbeePage api={api} userRole="owner" />)
    await userEvent.click(
      await screen.findByRole('button', { name: 'motion_hall' })
    )
    const name = await screen.findByLabelText('Name')
    await userEvent.clear(name)
    await userEvent.type(name, 'motion_porch')
    await userEvent.click(screen.getByRole('button', { name: 'Rename' }))
    await waitFor(() =>
      expect(api.rename).toHaveBeenCalledWith(
        '0x0011223344556602',
        'motion_porch'
      )
    )
    await userEvent.click(screen.getByRole('button', { name: 'Re-interview' }))
    await userEvent.click(screen.getByRole('button', { name: 'Reconfigure' }))
    await waitFor(() => expect(api.reconfigure).toHaveBeenCalledOnce())
    expect(api.interview).toHaveBeenCalledOnce()

    await userEvent.click(screen.getByRole('button', { name: 'Force remove' }))
    expect(api.remove).not.toHaveBeenCalled()
    await userEvent.click(
      screen.getByRole('button', { name: 'Force remove motion_hall' })
    )
    await waitFor(() =>
      expect(api.remove).toHaveBeenCalledWith('0x0011223344556602', true)
    )
  })

  it('says why when Zigbee is unavailable', async () => {
    const unavailable = new ZigbeeApiError(
      503,
      'No Zigbee broker is configured (ZIGBEE_MQTT_URL is not set).'
    )
    mount(
      <ZigbeePage
        api={stubApi({
          devices: vi.fn(async () => Promise.reject(unavailable)),
          network: vi.fn(async () => Promise.reject(unavailable)),
        })}
        userRole="owner"
      />
    )
    expect(await screen.findByText('Zigbee is unavailable')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /permit join/i })).toBeNull()
  })
})
