// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * EnvTrendCard view-model — the deadband-aware transform behind the demo's
 * environmental-monitoring tile.
 *
 * Source shape: envsns twin properties (air_temp / humidity) plus the four
 * alarm thresholds (temp_high / temp_low / hum_high / hum_low), all read from
 * the generic node properties API — no pack entity, no new backend
 * surface. This module is pure: the container feeds it readings
 * + thresholds, it returns a render-ready shape. All display derivation
 * (smoothing, units, min/max, threshold status) lives here so the card only
 * renders and the logic stays unit-testable.
 *
 * Conventions:
 *  - deadband-aware smoothing: a hold filter suppresses sub-deadband jitter, the
 *    same spirit as the firmware's DEADBAND change-detect on these readings, so
 *    the sparkline shows real movement rather than sensor noise.
 *  - sensible canonical units: temperature in °C, relative humidity in %RH. The
 *    demo shell has no per-site unit store, so canonical is what renders.
 */

/** One environmental sample. `hoursAgo` 0 == now; larger == older. */
export interface EnvReading {
  readonly hoursAgo: number
  readonly tempC: number | null
  readonly humidityPct: number | null
}

/** Alarm thresholds (envsns RW_NV twin props). Any bound may be absent. */
export interface EnvThresholds {
  readonly tempHighC: number | null
  readonly tempLowC: number | null
  readonly humidityHighPct: number | null
  readonly humidityLowPct: number | null
}

export interface EnvTrendInput {
  readonly readings: readonly EnvReading[]
  readonly thresholds?: EnvThresholds
  /** Temperature smoothing deadband (°C). Default 0.2. */
  readonly tempDeadbandC?: number
  /** Humidity smoothing deadband (%RH). Default 0.5. */
  readonly humidityDeadbandPct?: number
  /** Span the readings cover, in hours (drives the "last Nh" caption). */
  readonly periodHours?: number
  /**
   * The site's temperature unit. Readings, thresholds and the deadband come
   * in °C (the sensor's own unit) and are shown in this one. Default 'C'.
   */
  readonly temperatureUnit?: TemperatureUnit
  /**
   * The live reading a page shows beside the trend, in °C and %RH. When a
   * value is finite, the metric's current value and status take it rather
   * than the newest sample, so the trend's "Now" and the page's reading are
   * one number; the line itself still ends at its newest sample. The live
   * reading and the trend history are fetched separately, so between their
   * refreshes the two can differ.
   */
  readonly latest?: {
    readonly tempC?: number | null
    readonly humidityPct?: number | null
  }
}

/** The site's temperature unit (the gateway's display-units setting). */
export type TemperatureUnit = 'C' | 'F'

/** A °C reading in the site's unit. */
export function toSiteTemperature(
  celsius: number,
  unit: TemperatureUnit
): number {
  return unit === 'F' ? (celsius * 9) / 5 + 32 : celsius
}

/** The label of a temperature unit. */
export function temperatureUnitLabel(unit: TemperatureUnit): string {
  return unit === 'F' ? '°F' : '°C'
}

export type EnvStatus = 'normal' | 'high' | 'low' | 'unknown'

export interface EnvSeriesPoint {
  /** 0 == now, larger == older. Series is ordered oldest → newest. */
  readonly hoursAgo: number
  readonly value: number
}

export interface EnvMetricVm {
  /** Smoothed, non-null series ordered oldest → newest. */
  readonly series: readonly EnvSeriesPoint[]
  readonly current: number | null
  readonly currentLabel: string
  readonly min: number | null
  readonly max: number | null
  readonly rangeLabel: string
  readonly status: EnvStatus
  readonly statusLabel: string
  /** Upper alarm threshold (for the reference line), or null. */
  readonly high: number | null
  /** Lower alarm threshold, or null. */
  readonly low: number | null
  readonly unit: string
  /** True when the series has >= 2 points (worth a sparkline). */
  readonly hasSeries: boolean
  readonly hasValue: boolean
}

export interface EnvTrendViewModel {
  readonly temperature: EnvMetricVm
  readonly humidity: EnvMetricVm
  readonly isEmpty: boolean
  readonly periodLabel: string | null
}

const STATUS_LABELS: Record<EnvStatus, string> = {
  normal: 'Normal',
  high: 'High',
  low: 'Low',
  unknown: 'No data',
}

const HUMIDITY_UNIT = '%RH'

/** Sort ascending by age so the series reads oldest → newest, left → right. */
function chronological(readings: readonly EnvReading[]): EnvReading[] {
  return [...readings].sort((a, b) => b.hoursAgo - a.hoursAgo)
}

/**
 * Deadband hold filter. Walks the samples in order, carrying the last emitted
 * value forward until a sample departs from it by at least `deadband`. Removes
 * sub-deadband jitter without shifting real transitions.
 */
function smooth(
  points: readonly EnvSeriesPoint[],
  deadband: number
): EnvSeriesPoint[] {
  if (points.length === 0) return []
  const out: EnvSeriesPoint[] = []
  let held = points[0]!.value
  for (const p of points) {
    if (Math.abs(p.value - held) >= deadband) {
      held = p.value
    }
    out.push({ hoursAgo: p.hoursAgo, value: held })
  }
  return out
}

/** Format a magnitude with a fixed decimal count, or an em dash when absent. */
function fmt(value: number | null, decimals: number, unit: string): string {
  if (value === null || !Number.isFinite(value)) return '—'
  return `${value.toFixed(decimals)} ${unit}`
}

/** Classify a reading against its thresholds. */
function classify(
  current: number | null,
  high: number | null,
  low: number | null
): EnvStatus {
  if (current === null || !Number.isFinite(current)) return 'unknown'
  if (high !== null && current >= high) return 'high'
  if (low !== null && current <= low) return 'low'
  // No thresholds at all → nothing to classify against, so "normal" would be a
  // false assurance. Report unknown until a bound is configured.
  if (high === null && low === null) return 'unknown'
  return 'normal'
}

function buildMetric(
  chron: readonly EnvReading[],
  select: (r: EnvReading) => number | null,
  deadband: number,
  decimals: number,
  unit: string,
  high: number | null,
  low: number | null,
  latest: number | null = null
): EnvMetricVm {
  const raw: EnvSeriesPoint[] = []
  for (const r of chron) {
    const v = select(r)
    if (v !== null && Number.isFinite(v)) {
      raw.push({ hoursAgo: r.hoursAgo, value: v })
    }
  }
  const series = smooth(raw, deadband)
  // "Current" is the live reading when there is one; otherwise the newest
  // smoothed sample (series is oldest → newest).
  const newest = series.length > 0 ? series[series.length - 1]!.value : null
  const current = latest !== null && Number.isFinite(latest) ? latest : newest
  const values = series.map(p => p.value)
  const min = values.length > 0 ? Math.min(...values) : null
  const max = values.length > 0 ? Math.max(...values) : null
  const status = classify(current, high, low)

  return {
    series,
    current,
    currentLabel: fmt(current, decimals, unit),
    min,
    max,
    rangeLabel:
      min !== null && max !== null
        ? `${min.toFixed(decimals)}–${max.toFixed(decimals)} ${unit}`
        : '—',
    status,
    statusLabel: STATUS_LABELS[status],
    high,
    low,
    unit,
    hasSeries: series.length >= 2,
    hasValue: current !== null,
  }
}

/**
 * Build the environmental-trend view model from raw readings + optional alarm
 * thresholds.
 */
export function toEnvTrendViewModel(input: EnvTrendInput): EnvTrendViewModel {
  const {
    readings,
    thresholds,
    tempDeadbandC = 0.2,
    humidityDeadbandPct = 0.5,
    periodHours,
    temperatureUnit = 'C',
    latest,
  } = input
  const chron = chronological(readings)
  const toUnit = (c: number | null | undefined): number | null =>
    c === null || c === undefined ? null : toSiteTemperature(c, temperatureUnit)

  const temperature = buildMetric(
    chron,
    r => toUnit(r.tempC),
    // A band of temperature, not a temperature: it scales, it does not shift.
    temperatureUnit === 'F' ? (tempDeadbandC * 9) / 5 : tempDeadbandC,
    1,
    temperatureUnitLabel(temperatureUnit),
    toUnit(thresholds?.tempHighC),
    toUnit(thresholds?.tempLowC),
    toUnit(latest?.tempC)
  )
  const humidity = buildMetric(
    chron,
    r => r.humidityPct,
    humidityDeadbandPct,
    0,
    HUMIDITY_UNIT,
    thresholds?.humidityHighPct ?? null,
    thresholds?.humidityLowPct ?? null,
    latest?.humidityPct ?? null
  )

  return {
    temperature,
    humidity,
    isEmpty: !temperature.hasValue && !humidity.hasValue,
    periodLabel: periodLabelOf(periodHours),
  }
}

/** "last 24h"; under an hour, "last 12 min", so a fresh history reads true. */
function periodLabelOf(periodHours: number | undefined): string | null {
  if (!periodHours || periodHours <= 0) return null
  if (periodHours < 1)
    return `last ${Math.max(1, Math.round(periodHours * 60))} min`
  return `last ${Math.round(periodHours)}h`
}
