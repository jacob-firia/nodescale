// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { Timestamp } from '@iot/ui/shared/lib/timestamp'

import { toDeviceLinkRows, type DeviceLink } from './links.vm'

const DEVICE = '00:00:5E:EF:10:00:00:0B'
const COPROCESSOR = '00:00:5E:EF:10:00:00:08'

const moved: DeviceLink[] = [
  {
    mesh: 'subghz',
    linkMac: DEVICE,
    address: 'fd12:3456::200:5eef:1000:b',
    active: true,
    lastHeard: new Timestamp('2026-10-08T20:10:00Z'),
  },
  {
    mesh: '2p4ghz',
    linkMac: COPROCESSOR,
    address: 'fdde:ad00:beef::9',
    active: false,
    lastHeard: null,
  },
]

describe('toDeviceLinkRows', () => {
  it('names each mesh by its protocol and marks the link the device left', () => {
    const rows = toDeviceLinkRows(
      moved,
      new Map([
        ['subghz', 'wisun'],
        ['2p4ghz', 'thread'],
      ]),
      { formatTime: at => `at ${at.toJSON()}` }
    )
    expect(rows.map(r => [r.mesh, r.linkMac, r.state, r.lastHeard])).toEqual([
      ['Wi-SUN', DEVICE, 'Active', 'at 2026-10-08T20:10:00.000Z'],
      ['Thread', COPROCESSOR, 'Left', '—'],
    ])
  })

  it("shows a dash for the MAC that is the device's own node ID", () => {
    const rows = toDeviceLinkRows(moved, new Map(), { deviceId: DEVICE })
    expect(rows.map(r => r.linkMac)).toEqual(['—', COPROCESSOR])
  })

  it('names a mesh whose protocol is unknown by its radio', () => {
    const rows = toDeviceLinkRows(moved, new Map())
    expect(rows.map(r => r.mesh)).toEqual(['Sub-GHz radio', '2.4 GHz radio'])
  })
})
