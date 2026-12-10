// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect, afterEach } from 'vitest'

import {
  installActiveDeviceRegistry,
  resetActiveDeviceRegistry,
} from '../../../device-registry'
import type { DeviceKindDefinition } from '../../../device-registry'
import type { NodeSummary } from '../../../shared/api'
import {
  toDeviceCardVm,
  deviceCardPrimaryLabel,
} from './asset-list-assets-device-card.presenter'

function makeDevice(overrides: Partial<NodeSummary> = {}): NodeSummary {
  return {
    id: 'wp-1',
    name: 'NF-Sensor-014',
    online: true,
    activeAlarmCount: 0,
    hasUnacknowledged: false,
    roles: { env_sensor: true },
    ...overrides,
  } as NodeSummary
}

describe('toDeviceCardVm', () => {
  test('healthy device has no footer and normal freshness', () => {
    const vm = toDeviceCardVm(makeDevice())
    expect(vm.footer.show).toBe(false)
    expect(vm.freshnessTone).toBe('normal')
  })

  test('active alarms surface the footer with count and unacked flag', () => {
    const vm = toDeviceCardVm(
      makeDevice({ activeAlarmCount: 2, hasUnacknowledged: true })
    )
    expect(vm.footer.show).toBe(true)
    expect(vm.footer.alarmCount).toBe(2)
    expect(vm.footer.unacked).toBe(true)
  })

  test('a field of a pack\'s own on the row flags nothing without the pack', () => {
    const device = { ...makeDevice(), valveOpen: true } as NodeSummary
    const vm = toDeviceCardVm(device)
    expect(vm.footer.flags).toEqual([])
    expect(vm.footer.show).toBe(false)
  })

  test('offline device escalates freshness to stale', () => {
    const vm = toDeviceCardVm(makeDevice({ online: false }))
    expect(vm.freshnessTone).toBe('stale')
  })

  test('an unconverged write does not surface the footer', () => {
    // A roster card cannot show the two values that make an unlanded write
    // mean something, so it says nothing about one and leaves the question to
    // the device's own page. The server still sends the field.
    const vm = toDeviceCardVm(makeDevice({ syncSummary: 'error' }))
    expect(vm.footer.show).toBe(false)
  })

  test('a healthy device shows no footer at all', () => {
    const vm = toDeviceCardVm(makeDevice())
    expect(vm.footer.show).toBe(false)
  })
})

describe('deviceCardPrimaryLabel', () => {
  // Core asserts the MECHANISM, not the labels. A kind's concrete metric names
  // belong to the pack that contributes the cells they name, and are pinned by
  // that pack's own tests; asserting them here would put product metrics into
  // core's expectations.
  afterEach(() => resetActiveDeviceRegistry())

  function installKind(definition: Partial<DeviceKindDefinition>): void {
    installActiveDeviceRegistry({
      resolveDefinition: () => definition as DeviceKindDefinition,
      deviceKind: () => undefined,
      deviceKinds: () => [],
      viewModelUnion: () => ({}) as never,
    })
  }

  test("uses the resolved kind's declared metric label", () => {
    installKind({ primaryValueLabel: 'Humidity' })
    expect(deviceCardPrimaryLabel(makeDevice())).toBe('Humidity')
  })

  test('falls back when the kind declares no metric', () => {
    installKind({})
    expect(deviceCardPrimaryLabel(makeDevice())).toBe('Value')
  })

  test('falls back when no registry is installed', () => {
    expect(deviceCardPrimaryLabel(makeDevice())).toBe('Value')
  })
})
