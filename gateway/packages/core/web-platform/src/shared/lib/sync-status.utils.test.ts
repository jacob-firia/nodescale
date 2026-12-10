// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { derivePageSegment, propertyKey } from './sync-status.utils'

describe('derivePageSegment', () => {
  it('returns "Control" for a path ending in /control', () => {
    expect(derivePageSegment('/control')).toBe('Control')
  })

  it('returns "Installation" for a path ending in /installation', () => {
    expect(derivePageSegment('/installation')).toBe('Installation')
  })

  it('returns "Commissioning" for a path ending in /commissioning', () => {
    expect(derivePageSegment('/commissioning')).toBe('Commissioning')
  })

  it('returns "Properties" for a path ending in /properties', () => {
    expect(derivePageSegment('/properties')).toBe('Properties')
  })

  it('returns "Hardware" for a path ending in /hardware', () => {
    expect(derivePageSegment('/hardware')).toBe('Hardware')
  })

  it('returns "Overview" for a path ending in /overview', () => {
    expect(derivePageSegment('/overview')).toBe('Overview')
  })

  it('returns "Alarms" for a path ending in /alarms', () => {
    expect(derivePageSegment('/alarms')).toBe('Alarms')
  })

  it('returns "Control" for a nested path /assets/devices/123/control', () => {
    expect(derivePageSegment('/assets/devices/123/control')).toBe('Control')
  })

  it('returns "Hardware" for a nested path /assets/devices/123/hardware', () => {
    expect(derivePageSegment('/assets/devices/123/hardware')).toBe('Hardware')
  })

  it('scans right-to-left and returns first match for /alarms/control', () => {
    // right-to-left: 'control' matches first
    expect(derivePageSegment('/alarms/control')).toBe('Control')
  })

  it('scans right-to-left and returns first match for /control/alarms', () => {
    // right-to-left: 'alarms' matches first
    expect(derivePageSegment('/control/alarms')).toBe('Alarms')
  })

  it('returns "Dashboard" for root path /', () => {
    expect(derivePageSegment('/')).toBe('Dashboard')
  })

  it('returns "Dashboard" for empty string', () => {
    expect(derivePageSegment('')).toBe('Dashboard')
  })

  it('returns "Dashboard" for an unknown segment', () => {
    expect(derivePageSegment('/unknown-page')).toBe('Dashboard')
  })

  it('returns "Dashboard" for a path with no matching segments', () => {
    expect(derivePageSegment('/assets/devices/123')).toBe('Dashboard')
  })

  it('returns "Dashboard" for a path with only numeric segments', () => {
    expect(derivePageSegment('/42/99')).toBe('Dashboard')
  })
})

describe('propertyKey', () => {
  it('concatenates featureSet and property with a dot', () => {
    expect(propertyKey('envsns', 'air_temp')).toBe('envsns.air_temp')
  })

  it('handles empty featureSet', () => {
    expect(propertyKey('', 'level')).toBe('.level')
  })

  it('handles empty property', () => {
    expect(propertyKey('envsns', '')).toBe('envsns.')
  })

  it('handles both empty strings', () => {
    expect(propertyKey('', '')).toBe('.')
  })

  it('handles feature sets and properties with dots already in them', () => {
    expect(propertyKey('a.b', 'c.d')).toBe('a.b.c.d')
  })
})
