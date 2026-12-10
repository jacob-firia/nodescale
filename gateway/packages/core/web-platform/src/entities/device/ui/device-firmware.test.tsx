// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A node's firmware versions, named by the gateway's served target list: a
 * made-up board whose one chip is `mainchip` shows "Main chip" and its
 * version, and no other board's chips.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { cleanup, renderWithProviders, screen } from '../../../shared/test-utils'
import type { NodeDetail } from '../../../shared/api'
import { DeviceDetailFirmwareSection } from './device-detail/firmware-section'
import { DeviceInfoCard } from './device-info-card'

vi.mock('../../../shared/lib/api-client', () => ({
  fetchResource: vi.fn(async (path: string) => {
    if (path !== '/firmware/targets') throw new Error(`no answer for GET ${path}`)
    return {
      targets: [
        {
          id: 'mainchip',
          label: 'Main chip',
          description: 'The board’s only chip.',
          kind: 'image',
          apply: 'self',
          applyOrder: 0,
          multicast: true,
          properties: null,
        },
        {
          id: 'app',
          label: 'App',
          description: 'The program the node runs on its core.',
          kind: 'bundle',
          apply: 'bundle',
          applyOrder: 1,
          multicast: true,
          properties: null,
        },
      ],
    }
  }),
}))

afterEach(() => cleanup())

describe('a board with other chips', () => {
  it('the side sheet names its chip and gives its version', async () => {
    renderWithProviders(<DeviceDetailFirmwareSection versions={{ mainchip: 1.5 }} />)
    expect(await screen.findByText(/Main chip:/)).toBeInTheDocument()
    expect(screen.getByText('1.5')).toBeInTheDocument()
    expect(screen.queryByText(/Main SoC|Coprocessor/)).toBeNull()
  })

  it('the device info card names its chip and gives its version', async () => {
    const device = {
      id: 'n1',
      name: 'Board 1',
      macAddress: '00:11:22:33:44:55',
      ipAddress: 'fd00::1',
      lat: null,
      lng: null,
      status: null,
      firmwareVersions: { mainchip: 2.5 },
    } as unknown as NodeDetail
    renderWithProviders(<DeviceInfoCard device={device} />)
    expect(await screen.findByText('Main chip')).toBeInTheDocument()
    expect(screen.getByText('2.5')).toBeInTheDocument()
    expect(screen.queryByText(/Main SoC|Coprocessor/)).toBeNull()
  })
})
