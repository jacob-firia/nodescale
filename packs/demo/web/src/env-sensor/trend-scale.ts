// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The trend chart's scales, pure so they are testable without rendering.
 *
 * The value axis is drawn from the readings alone, in round steps, with at
 * least three intervals so a flat line still sits inside a readable band. An
 * alarm threshold does not stretch it: a threshold far from the readings
 * would flatten the line it is there to judge, so one outside the scale is
 * named in words instead.
 */

const MINUTE_MS = 60_000
const HOUR_MS = 60 * MINUTE_MS

export interface ValueScale {
  readonly lo: number
  readonly hi: number
  /** From `lo` to `hi`, one per step. */
  readonly ticks: readonly number[]
}

/** The smallest of 1, 2 and 5 times a power of ten at or above `raw`. */
function niceStep(raw: number, minStep: number): number {
  if (!(raw > minStep)) return minStep
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map(m => m * power).find(s => s >= raw)!
  return Math.max(step, minStep)
}

function round(value: number): number {
  return Number(value.toFixed(6))
}

/**
 * A scale that holds `min` to `max` in round steps of at least `minStep`,
 * widened a step at a time (below first, then above) to three intervals.
 */
export function valueScale(
  min: number,
  max: number,
  minStep: number
): ValueScale {
  const step = niceStep((max - min) / 3, minStep)
  let lo = round(Math.floor(min / step) * step)
  let hi = round(Math.ceil(max / step) * step)
  for (let below = true; (hi - lo) / step < 3 - 1e-9; below = !below) {
    if (below) lo = round(lo - step)
    else hi = round(hi + step)
  }
  const ticks: number[] = []
  for (let v = lo; v <= hi + 1e-9; v = round(v + step)) ticks.push(v)
  return { lo, hi, ticks }
}

const TIME_STEPS_MS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440].map(
  minutes => minutes * MINUTE_MS
)

export interface TimeAxis {
  /** The left edge: the first tick, at or before the oldest reading. */
  readonly start: number
  /** The right edge: the newest reading. */
  readonly end: number
  readonly ticks: readonly number[]
}

/**
 * The time axis: the smallest round step that gives at most `maxTicks` ticks,
 * starting on the tick at or before the oldest reading so the axis opens on a
 * label. The ticks are counted from that opening tick, not from the oldest
 * reading: a window that starts just after a round time spans one tick more
 * than its length alone suggests.
 */
export function timeAxis(
  oldest: number,
  newest: number,
  maxTicks = 6
): TimeAxis {
  const ticksAt = (s: number) =>
    Math.floor(newest / s) - Math.floor(oldest / s) + 1
  const step =
    TIME_STEPS_MS.find(s => ticksAt(s) <= maxTicks) ??
    TIME_STEPS_MS[TIME_STEPS_MS.length - 1]!
  const start = Math.floor(oldest / step) * step
  const ticks: number[] = []
  for (let t = start; t <= newest; t += step) ticks.push(t)
  return { start, end: Math.max(newest, start + step), ticks }
}

/**
 * A time axis's labels: the clock time at each tick, the last one with its
 * AM or PM, as a chart axis reads ("10:24 … 10:34 AM").
 */
export function timeTickLabels(
  ticks: readonly number[],
  format: (epochMs: number) => string
): string[] {
  return ticks.map((t, i) => {
    const text = format(t)
    return i === ticks.length - 1 ? text : text.replace(/\s?[AP]M$/, '')
  })
}

/**
 * The same, for hourly averages that carry no clock time: hours before the
 * newest, which is "Now".
 */
export function hoursAgoLabels(
  ticks: readonly number[],
  newest: number
): string[] {
  return ticks.map(t => {
    const hours = Math.round((newest - t) / HOUR_MS)
    return hours === 0 ? 'Now' : `${hours} h ago`
  })
}

export interface ThresholdInput {
  readonly currentLabel: string
  readonly high: number | null
  readonly low: number | null
  readonly unit: string
}

/**
 * The line above a chart: the latest reading, and any alarm threshold that
 * falls outside the scale, so it is not mistaken for one with no line drawn.
 */
export function trendHeadline(
  metric: ThresholdInput,
  scale: Pick<ValueScale, 'lo' | 'hi'>,
  decimals: number
): string {
  const now = `Now ${metric.currentLabel}`
  const outside = (v: number | null): v is number =>
    v !== null && (v < scale.lo || v > scale.hi)
  const text = (v: number) => v.toFixed(decimals)
  const highOut = outside(metric.high)
  const lowOut = outside(metric.low)
  if (highOut && lowOut) {
    return `${now} · alarms at ${text(metric.low!)} and ${text(metric.high!)} ${metric.unit} are outside this scale`
  }
  if (highOut) {
    const where = metric.high! > scale.hi ? 'above' : 'below'
    return `${now} · high alarm ${text(metric.high!)} ${metric.unit} is ${where} this scale`
  }
  if (lowOut) {
    const where = metric.low! < scale.lo ? 'below' : 'above'
    return `${now} · low alarm ${text(metric.low!)} ${metric.unit} is ${where} this scale`
  }
  return now
}
