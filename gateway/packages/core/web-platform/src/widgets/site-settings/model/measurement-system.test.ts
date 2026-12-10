// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { type DisplayUnits, DEFAULT_UNITS } from '@iot/web-platform/app/stores'
import {
  MEASUREMENT_SYSTEM_PRESETS,
  detectMeasurementSystem,
} from './measurement-system'

describe('measurement-system presets', () => {
  it('Metric is °C · m', () => {
    expect(MEASUREMENT_SYSTEM_PRESETS.metric).toEqual({
      temperatureUnit: 'C',
      lengthUnit: 'm',
    })
  })

  it('Imperial is °F · ft', () => {
    expect(MEASUREMENT_SYSTEM_PRESETS.imperial).toEqual({
      temperatureUnit: 'F',
      lengthUnit: 'ft',
    })
  })
})

describe('detectMeasurementSystem', () => {
  it('resolves a clean metric pair to "metric"', () => {
    expect(detectMeasurementSystem(MEASUREMENT_SYSTEM_PRESETS.metric)).toBe(
      'metric'
    )
  })

  it('resolves a clean imperial pair to "imperial"', () => {
    expect(detectMeasurementSystem(MEASUREMENT_SYSTEM_PRESETS.imperial)).toBe(
      'imperial'
    )
  })

  it('resolves the shipped default {C, m} to "metric"', () => {
    expect(DEFAULT_UNITS).toEqual({ temperatureUnit: 'C', lengthUnit: 'm' })
    expect(detectMeasurementSystem(DEFAULT_UNITS)).toBe('metric')
  })

  it.each<DisplayUnits>([
    { temperatureUnit: 'C', lengthUnit: 'ft' },
    { temperatureUnit: 'F', lengthUnit: 'm' },
  ])('treats mixed combination %o as "custom"', units => {
    expect(detectMeasurementSystem(units)).toBe('custom')
  })
})
