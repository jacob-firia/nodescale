// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { ZIGBEE_PATH, zigbeeRunning, zigbeeWebPack } from './index'

const pack = zigbeeWebPack({ apiBase: () => '/api', useRole: () => null })

describe('zigbeeWebPack', () => {
  it('adds one route and one rail entry, both /zigbee', () => {
    expect(pack.routes?.map(r => r.path)).toEqual([ZIGBEE_PATH])
    const items = pack.navSections?.flatMap(s => s.items) ?? []
    expect(items.map(i => [i.path, i.label])).toEqual([[ZIGBEE_PATH, 'Zigbee']])
  })

  it('shows the page only while the 2.4 GHz radio runs Zigbee', () => {
    const on = (radio: string, protocol: string) =>
      zigbeeRunning({ radios: [{ radio, protocol }], isAdmin: false })
    expect(on('2p4ghz', 'zigbee')).toBe(true)
    expect(on('2p4ghz', 'thread')).toBe(false)
    expect(on('2p4ghz', 'off')).toBe(false)
    expect(on('subghz', 'zigbee')).toBe(false)
    expect(zigbeeRunning({ radios: [], isAdmin: true })).toBe(false)
  })
})
