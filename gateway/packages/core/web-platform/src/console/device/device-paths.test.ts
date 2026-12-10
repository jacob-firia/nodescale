// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { consoleDevicePaths } from './device-paths'

const build = vi.hoisted(() => ({ isDev: true }))
vi.mock('../../shared/config', async importOriginal => ({
  ...(await importOriginal<object>()),
  get isDevBuild() {
    return build.isDev
  },
}))

afterEach(() => {
  build.isDev = true
})

describe('consoleDevicePaths', () => {
  it("leads a device's shared links to this console's device page", () => {
    expect(consoleDevicePaths.page('Cold Storage A')).toBe(
      '/devices/Cold%20Storage%20A'
    )
    expect(consoleDevicePaths.page('wp-1', 'overview')).toBe('/devices/wp-1')
    expect(consoleDevicePaths.page('wp-1', 'terminal')).toBe(
      '/devices/wp-1/terminal'
    )
  })

  it('opens the page itself for a tab this console does not have', () => {
    expect(consoleDevicePaths.page('wp-1', 'installation')).toBe('/devices/wp-1')
  })

  it('opens the page itself for a developer tab in a production build', () => {
    build.isDev = false
    expect(consoleDevicePaths.page('wp-1', 'properties')).toBe('/devices/wp-1')
    expect(consoleDevicePaths.page('wp-1', 'terminal')).toBe('/devices/wp-1')
    expect(consoleDevicePaths.page('wp-1', 'overview')).toBe('/devices/wp-1')
  })
})
