// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  DEVICE_TABS,
  deviceDetailPath,
  deviceTabPath,
  toDeviceTab,
  visibleDeviceTabs,
} from './device-routes'

describe('device routes', () => {
  it('reads the bare page as the overview and each tab segment as its tab', () => {
    expect(toDeviceTab(undefined)).toBe('overview')
    expect(toDeviceTab('')).toBe('overview')
    expect(toDeviceTab('settings')).toBe('settings')
    expect(toDeviceTab('properties')).toBe('properties')
    expect(toDeviceTab('terminal')).toBe('terminal')
  })

  it('answers null for a segment that names no tab', () => {
    expect(toDeviceTab('history')).toBeNull()
    // The overview's address is the bare page, so it has exactly one.
    expect(toDeviceTab('overview')).toBeNull()
  })

  it('builds each tab path, encoding the id', () => {
    expect(deviceDetailPath('WP 1')).toBe('/devices/WP%201')
    expect(deviceTabPath('N-1', 'overview')).toBe('/devices/N-1')
    expect(deviceTabPath('N-1', 'settings')).toBe('/devices/N-1/settings')
    expect(deviceTabPath('N-1', 'properties')).toBe('/devices/N-1/properties')
    expect(deviceTabPath('N-1', 'terminal')).toBe('/devices/N-1/terminal')
  })

  it('round-trips every tab through its path', () => {
    for (const tab of DEVICE_TABS) {
      const segment = deviceTabPath('X', tab).split('/')[3]
      expect(toDeviceTab(segment)).toBe(tab)
    }
  })
})

describe('developer tabs', () => {
  it('a dev build offers Settings, Properties and Terminal', () => {
    expect(visibleDeviceTabs(true)).toEqual([
      'overview',
      'settings',
      'properties',
      'terminal',
    ])
    expect(toDeviceTab('properties', true)).toBe('properties')
  })

  it('a production build offers the Overview and Settings, and the developer paths name no tab', () => {
    expect(visibleDeviceTabs(false)).toEqual(['overview', 'settings'])
    expect(toDeviceTab('settings', false)).toBe('settings')
    expect(toDeviceTab('properties', false)).toBeNull()
    expect(toDeviceTab('terminal', false)).toBeNull()
    expect(toDeviceTab(undefined, false)).toBe('overview')
  })
})
