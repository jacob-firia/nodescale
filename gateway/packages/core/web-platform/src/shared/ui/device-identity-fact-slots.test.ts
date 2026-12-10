// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect, beforeEach } from 'vitest'

import {
  registerDeviceIdentityFacts,
  getDeviceIdentityFacts,
  clearDeviceIdentityFacts,
} from './device-identity-fact-slots'

const First = () => null
const Second = () => null
const Third = () => null

beforeEach(clearDeviceIdentityFacts)

describe('device identity fact slots', () => {
  test('no pack registered means no facts', () => {
    expect(getDeviceIdentityFacts()).toEqual([])
  })

  test('returns facts in pack order, then each pack’s own order', () => {
    registerDeviceIdentityFacts('a', [First, Second])
    registerDeviceIdentityFacts('b', [Third])
    expect(getDeviceIdentityFacts()).toEqual([First, Second, Third])
  })

  test('registering a pack twice replaces its facts rather than repeating them', () => {
    registerDeviceIdentityFacts('a', [First])
    registerDeviceIdentityFacts('a', [Second])
    expect(getDeviceIdentityFacts()).toEqual([Second])
  })
})
