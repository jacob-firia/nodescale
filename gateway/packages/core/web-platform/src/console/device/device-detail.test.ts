// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { Timestamp } from '@iot/ui/shared/lib/timestamp'

import { genericDevice } from '../test-utils/device-fixtures'
import { toDeviceContact, toDeviceSummaryViewModel } from './device-detail.vm'

describe('toDeviceSummaryViewModel', () => {
  it('summarises a generic device: identity, connection, signal, battery, last seen', () => {
    const vm = toDeviceSummaryViewModel(genericDevice(), null)
    expect(vm.name).toBe('Loading Dock')
    expect(vm.deviceId).toBe('00:1b:22:00:00:09')
    expect(vm.kindLabel).toBeNull()
    expect(vm.statusLabel).toBe('Online')
    expect(vm.statusTone).toBe('normal')
    expect(vm.rows).toEqual([
      { label: 'Connection', value: 'Online' },
      { label: 'Signal', value: '58% (-71 dBm)' },
      { label: 'Battery', value: '91%' },
      // The date and time it was last heard, in the viewer's own zone.
      {
        label: 'Last seen',
        value: expect.stringMatching(
          /^Sep 2[12], 2026, \d{1,2}:\d{2}:\d{2} [AP]M$/
        ),
      },
      { label: 'Device ID', value: '00:1b:22:00:00:09', mono: true },
    ])
  })

  it('reports an offline device and em-dashes what it never reported', () => {
    const vm = toDeviceSummaryViewModel(
      genericDevice({
        isOnline: false,
        primaryStateLabel: 'Offline',
        primaryStateTone: 'neutral',
        rssiPercent: null,
        meshRssi: null,
        batterySoc: null,
        lastSeen: null,
      }),
      null
    )
    expect(vm.statusLabel).toBe('Offline')
    expect(vm.statusTone).toBe('neutral')
    const byLabel = Object.fromEntries(vm.rows.map(r => [r.label, r.value]))
    expect(byLabel).toMatchObject({
      Connection: 'Offline',
      Signal: '—',
      Battery: '—',
      'Last seen': '—',
    })
  })

  it('carries the kind label and lets an alarm trump the connection state', () => {
    const vm = toDeviceSummaryViewModel(
      genericDevice({ activeAlarmCount: 1, hasUnacknowledged: true }),
      'Acme Sensor'
    )
    expect(vm.kindLabel).toBe('Acme Sensor')
    expect(vm.statusLabel).toBe('Alarm')
    expect(vm.statusTone).toBe('critical')
  })

  it('says whether the gateway has stopped sending the node its settings', () => {
    expect(toDeviceSummaryViewModel(genericDevice(), null).isDetached).toBe(false)
    expect(
      toDeviceSummaryViewModel(genericDevice({ isDetached: true }), null).isDetached
    ).toBe(true)
  })
})

describe('toDeviceContact', () => {
  it("carries the gateway's poll-loop facts, with its stamps as Timestamps", () => {
    const contact = toDeviceContact(
      genericDevice({
        lastSeen: new Timestamp('2026-09-22T12:00:00Z'),
        nextPollAt: new Timestamp('2026-09-22T12:00:15Z'),
        failedPolls: 1,
        maxFailedPolls: 3,
        pollIntervalSec: 15,
      })
    )
    expect(contact.online).toBe(true)
    expect(contact.lastSeen?.valueOf()).toBe(Date.parse('2026-09-22T12:00:00Z'))
    expect(contact.nextPollAt?.valueOf()).toBe(
      Date.parse('2026-09-22T12:00:15Z')
    )
    expect(contact).toMatchObject({
      failedPolls: 1,
      maxFailedPolls: 3,
      pollIntervalSec: 15,
    })
  })

  it('keeps a never-heard device null rather than inventing a time', () => {
    const contact = toDeviceContact(
      genericDevice({ isOnline: false, lastSeen: null, nextPollAt: null })
    )
    expect(contact.lastSeen).toBeNull()
    expect(contact.nextPollAt).toBeNull()
    expect(contact.online).toBe(false)
  })
})
