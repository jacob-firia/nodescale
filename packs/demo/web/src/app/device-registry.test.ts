// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Demo shell device registry — composition invariants (node).
 *
 * The demo composes exactly one device kind of its own, the environmental
 * sensor, on top of the core web platform (`@iot/web-platform`), and nothing
 * from a product pack. These tests pin that: one registered kind, a VM union of
 * that kind plus the terminal generic variant, both variants validating a real
 * payload, and an unregistered wire kind (a pack kind the demo never registers)
 * rejected at the discriminant.
 */
import { describe, expect, test } from 'vitest'

import {
  ENV_SENSOR_KIND,
  demoDeviceKindLabel,
  demoDeviceRegistry,
  environmentWebPack,
  zDemoDeviceViewModelUnion,
} from './device-registry'
import { asWire, genericDevice } from '@iot/web-platform/console/test-utils'
import { envSensorDevice } from '@/env-sensor/env-fixtures'

describe('demo device registry', () => {
  test('registers one pack contributing exactly the environmental-sensor kind', () => {
    expect(demoDeviceRegistry.packs).toHaveLength(1)
    expect(demoDeviceRegistry.deviceKinds().map(k => k.kind)).toEqual([
      ENV_SENSOR_KIND,
    ])
    expect(ENV_SENSOR_KIND).toBe('env_sensor')
    expect(demoDeviceRegistry.packViewModelSchemas()).toHaveLength(1)
  })

  test("the pack adds the trend tile to the dashboard's Applications tab", () => {
    expect(demoDeviceRegistry.packs).toEqual([environmentWebPack])
    expect(
      environmentWebPack.dashboardTiles?.map(({ id, region }) => ({ id, region }))
    ).toEqual([{ id: 'env-trend', region: 'applications' }])
  })

  test('the environmental-sensor kind carries its product label', () => {
    expect(demoDeviceRegistry.deviceKind(ENV_SENSOR_KIND)?.label).toBe(
      'Environmental Sensor'
    )
    expect(demoDeviceKindLabel('env_sensor')).toBe('Environmental Sensor')
    expect(demoDeviceKindLabel('unknown')).toBeNull()
    expect(demoDeviceKindLabel('pump')).toBeNull()
  })

  test('the environmental-sensor kind draws its thermometer on the site map', () => {
    const marker = demoDeviceRegistry.deviceKind(ENV_SENSOR_KIND)?.mapMarker
    expect(marker?.shape).toBe('circle')
    // Tabler's `temperature`: the bulb and stem, then the tick.
    expect(marker?.glyphPaths).toContain('M10 13.5a4 4 0 1 0 4 0v-8.5')
  })

  test('the VM union is the sensor variant plus the generic one, generic kept terminal', () => {
    expect(zDemoDeviceViewModelUnion.discriminator).toBe('kind')
    expect(zDemoDeviceViewModelUnion.options).toHaveLength(2)
    expect(zDemoDeviceViewModelUnion.optionsMap.has('env_sensor')).toBe(true)
    expect(zDemoDeviceViewModelUnion.optionsMap.has('unknown')).toBe(true)
  })

  test('both variants validate a real payload and keep their kind', () => {
    const sensor = zDemoDeviceViewModelUnion.parse(asWire(envSensorDevice()))
    expect(sensor.kind).toBe('env_sensor')
    expect(sensor['envSensor']).toMatchObject({ airTemp: 22.5, humidity: 44 })

    const generic = zDemoDeviceViewModelUnion.parse(asWire(genericDevice()))
    expect(generic.kind).toBe('unknown')
    expect(generic['envSensor']).toBeUndefined()
  })

  test('a sensor payload missing its sensor block is rejected, not downgraded', () => {
    const payload = asWire(envSensorDevice()) as Record<string, unknown>
    delete payload['envSensor']
    expect(zDemoDeviceViewModelUnion.safeParse(payload).success).toBe(false)
  })

  test('an unregistered wire kind is rejected at the discriminant', () => {
    const bogus = zDemoDeviceViewModelUnion.safeParse({ kind: 'pump' })
    expect(bogus.success).toBe(false)
    if (!bogus.success) {
      expect(
        bogus.error.issues.some(i => i.code === 'invalid_union_discriminator')
      ).toBe(true)
    }
  })
})
