// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One band system for signal strength.
 *
 * Banding raw dBm in the backend and the percent curve in the frontend would
 * disagree at the boundary that decides whether a link looks like a problem:
 * one link could read "medium" server-side and green on the map. Both band the
 * percent curve at 60 / 35 — the recorded formula, and the one the product
 * displays.
 *
 * The dBm boundaries below are duplicated verbatim in the gateway-server suite
 * (`tests/unit/core/devices/test_signal_bands.py`). That is deliberate: the
 * two implementations cannot import each other, so the only thing that can
 * catch them drifting apart again is both sides asserting the same numbers.
 */

import { describe, it, expect } from 'vitest'

import {
  signalBand,
  rssiToPercent,
  SIGNAL_BAND_PCT,
  NO_READING_RSSI,
} from './device.rules'

describe('signalBand', () => {
  it.each([-40, -50, -60, -65, -70])(
    'calls %i dBm good (down to the -70 boundary)',
    rssi => {
      expect(signalBand(rssi)).toBe('good')
    }
  )

  it.each([-71, -75, -80, -86])('calls %i dBm fair', rssi => {
    expect(signalBand(rssi)).toBe('fair')
  })

  it.each([-87, -90, -95, -120])('calls %i dBm weak', rssi => {
    expect(signalBand(rssi)).toBe('weak')
  })

  it('has no band for a missing reading', () => {
    expect(signalBand(null)).toBe('none')
    expect(signalBand(undefined)).toBe('none')
  })

  it('treats the -255 sentinel as no reading rather than the weakest signal', () => {
    expect(signalBand(NO_READING_RSSI)).toBe('none')
    expect(rssiToPercent(NO_READING_RSSI)).toBeNull()
  })

  it('follows the percentage rather than a second dBm ladder', () => {
    for (let rssi = -95; rssi <= -40; rssi += 5) {
      const pct = rssiToPercent(rssi)!
      const expected =
        pct >= SIGNAL_BAND_PCT.good
          ? 'good'
          : pct >= SIGNAL_BAND_PCT.fair
            ? 'fair'
            : 'weak'
      expect(signalBand(rssi)).toBe(expected)
    }
  })

  it('uses the agreed thresholds — the numbers a legend has to print', () => {
    expect(SIGNAL_BAND_PCT).toEqual({ good: 60, fair: 35 })
  })
})
