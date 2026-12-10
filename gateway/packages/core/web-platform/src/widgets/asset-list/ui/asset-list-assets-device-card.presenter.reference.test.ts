// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A pack's device card flags (`WebPack.deviceCardFlags`), which a product
 * composes so its devices' own conditions show from the list. Without one a
 * card's footer holds its alarms only (`…presenter.test.ts`); with one, each
 * condition the pack reads off the row opens the footer.
 */
import { afterEach, describe, expect, test } from 'vitest'

import type { NodeSummary } from '../../../shared/api'
import {
  clearDeviceCardFlags,
  registerDeviceCardFlags,
} from '../../../shared/ui/device-card-flag-slots'
import { toDeviceCardVm } from './asset-list-assets-device-card.presenter'

const ValveIcon = () => null

function makeDevice(overrides: Record<string, unknown> = {}): NodeSummary {
  return {
    id: 'wp-1',
    name: 'NF-Sensor-014',
    online: true,
    activeAlarmCount: 0,
    hasUnacknowledged: false,
    roles: { env_sensor: true },
    ...overrides,
  } as unknown as NodeSummary
}

afterEach(clearDeviceCardFlags)

describe('toDeviceCardVm — with a pack', () => {
  test("a condition the pack reads off the row opens the footer", () => {
    registerDeviceCardFlags('valves', device =>
      device.valveOpen === true ? [{ label: 'Valve open', icon: ValveIcon }] : []
    )

    const open = toDeviceCardVm(makeDevice({ valveOpen: true }))
    expect(open.footer.show).toBe(true)
    expect(open.footer.flags.map(f => f.label)).toEqual(['Valve open'])

    const shut = toDeviceCardVm(makeDevice({ valveOpen: false }))
    expect(shut.footer.show).toBe(false)
    expect(shut.footer.flags).toEqual([])
  })

  test('every pack adds its own, in registration order', () => {
    registerDeviceCardFlags('valves', () => [{ label: 'Valve open', icon: ValveIcon }])
    registerDeviceCardFlags('guards', () => [{ label: 'Guard off', icon: ValveIcon }])

    const vm = toDeviceCardVm(makeDevice())
    expect(vm.footer.flags.map(f => f.label)).toEqual(['Valve open', 'Guard off'])
  })
})
