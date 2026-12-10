// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import {
  deviceIdFromPath,
  devicePath,
  resetDevicePaths,
  setDevicePaths,
} from './device-path'

afterEach(resetDevicePaths)

describe('device path', () => {
  it('leads to /assets/devices when the console sets nothing', () => {
    expect(devicePath('wp-1')).toBe('/assets/devices/wp-1')
    expect(devicePath('wp-1', 'overview')).toBe('/assets/devices/wp-1/overview')
    expect(deviceIdFromPath('/assets/devices/wp-1/overview')).toBe('wp-1')
  })

  it("leads where the console mounts its device page, in the console's words", () => {
    setDevicePaths({
      base: '/devices/',
      page: (id, tab) =>
        tab && tab !== 'overview'
          ? `/devices/${encodeURIComponent(id)}/${tab}`
          : `/devices/${encodeURIComponent(id)}`,
    })
    expect(devicePath('wp 1')).toBe('/devices/wp%201')
    expect(devicePath('wp-1', 'overview')).toBe('/devices/wp-1')
    expect(deviceIdFromPath('/devices/wp%201/terminal')).toBe('wp 1')
    expect(deviceIdFromPath('/devices/')).toBeNull()
    expect(deviceIdFromPath('/assets/devices/wp-1')).toBeNull()
  })
})
