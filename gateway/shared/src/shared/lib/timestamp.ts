// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Timestamp — wrapper around an epoch millis value that formats via a
 * module-level site timezone. Rendered in JSX via toString(); serialized
 * back to ISO via toJSON(); numeric-coerced via valueOf().
 *
 * Lives in @iot/ui so both the apps (the codegen post-process target) and
 * the UI kits' components can reference the same class identity.
 * Without a single identity, the API-generated `Timestamp | null` type and
 * the @iot/ui-internal type mismatch even though they're structurally the
 * same — TypeScript brands classes by source location.
 */

let currentTimezone = 'UTC'

export function setCurrentTimezone(tz: string): void {
  currentTimezone = tz
  cachedFormatters = null
}

export function getCurrentTimezone(): string {
  return currentTimezone
}

/**
 * Returns the browser's detected IANA timezone (e.g. 'America/Phoenix').
 *
 * Use this from view code that anchors a wall-clock-relative concept
 * ("midnight today", "Now", a calendar-day chart's X-axis) when the gateway
 * is genuinely unconfigured — i.e. when `useTimezoneIsConfigured()` returns
 * false. When the gateway has an explicit timezone configured (including
 * 'UTC'), use that instead. Living in timestamp.ts keeps every
 * `Intl.DateTimeFormat` in this one file, so no consumer builds its own.
 *
 * Falls back to 'UTC' on locked-down browsers whose Intl runtime
 * doesn't expose `resolvedOptions().timeZone`.
 */
export function getBrowserTimezone(): string {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone ?? 'UTC'
}

type CachedFormatters = {
  tz: string
  datetime: Intl.DateTimeFormat
  short: Intl.DateTimeFormat
  time: Intl.DateTimeFormat
  date: Intl.DateTimeFormat
  log: Intl.DateTimeFormat
  calendarDay: Intl.DateTimeFormat
}

let cachedFormatters: CachedFormatters | null = null

function formatters(): CachedFormatters {
  if (cachedFormatters && cachedFormatters.tz === currentTimezone) {
    return cachedFormatters
  }
  cachedFormatters = {
    tz: currentTimezone,
    datetime: new Intl.DateTimeFormat('en-US', {
      timeZone: currentTimezone,
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      second: '2-digit',
      hour12: true,
    }),
    short: new Intl.DateTimeFormat('en-US', {
      timeZone: currentTimezone,
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    }),
    time: new Intl.DateTimeFormat('en-US', {
      timeZone: currentTimezone,
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    }),
    date: new Intl.DateTimeFormat('en-US', {
      timeZone: currentTimezone,
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    }),
    log: new Intl.DateTimeFormat('en-US', {
      timeZone: currentTimezone,
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
      // hour12:false alone leaves the cycle to ICU, and some builds pick h24 —
      // which renders midnight as "24:15:30". Pin h23 so the clock reads
      // 00:00:00-23:59:59 on every runtime.
      hourCycle: 'h23',
    }),
    calendarDay: new Intl.DateTimeFormat('en-US', {
      timeZone: currentTimezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }),
  }
  return cachedFormatters
}

function formatRelativeTimeFromMs(diffMs: number): string | null {
  const diffSec = Math.floor(diffMs / 1000)
  if (diffSec < 5) return 'just now' // < 5 s
  if (diffSec < 60) return `${diffSec}s ago` // 5 s – 59 s
  const diffMins = Math.floor(diffMs / 60_000)
  if (diffMins < 60) return `${diffMins}m ago` // 1 m – 59 m
  if (diffMins < 1440) return `${Math.floor(diffMins / 60)}h ago` // 1 h – 23 h
  const diffDays = Math.floor(diffMins / 1440)
  if (diffDays < 7) return `${diffDays}d ago` // 1 d – 6 d
  return null // ≥ 7 d → absolute fallback
}

export type TimestampFormat =
  | 'datetime'
  /**
   * `Nov 16, 10:34 AM` — the datetime without its year and seconds, for a
   * column that has to fit a narrower table and still say which day.
   */
  | 'short'
  | 'time'
  | 'date'
  | 'log'
  /**
   * `04:23:46 08/21/2026` — 24-hour clock time then an all-numeric date, in
   * the site timezone. For readouts that answer "at exactly what moment",
   * where a relative age ("4s ago") is the wrong answer because the reader is
   * comparing against a device clock or a log line.
   */
  | 'absolute'

export class Timestamp {
  private readonly _epoch: number

  constructor(input: string | number | Date) {
    const epoch =
      input instanceof Date
        ? input.getTime()
        : typeof input === 'number'
          ? input
          : new Date(input).getTime()
    if (Number.isNaN(epoch)) {
      throw new Error(`Invalid timestamp: ${String(input)}`)
    }
    this._epoch = epoch
  }

  toString(): string {
    return formatters().datetime.format(this._epoch)
  }

  toJSON(): string {
    return new Date(this._epoch).toISOString()
  }

  valueOf(): number {
    return this._epoch
  }

  format(kind: TimestampFormat): string {
    if (kind === 'log') {
      const ms = (this._epoch % 1000).toString().padStart(3, '0')
      return `${formatters().log.format(this._epoch)}.${ms}`
    }
    if (kind === 'absolute') {
      const f = formatters()
      return `${f.log.format(this._epoch)} ${f.calendarDay.format(this._epoch)}`
    }
    return formatters()[kind].format(this._epoch)
  }

  relative(now: number = Date.now()): string {
    const diff = now - this._epoch
    const relative = formatRelativeTimeFromMs(diff)
    if (relative !== null) return relative
    return this.format('datetime')
  }
}

/**
 * Format a raw epoch-milliseconds number as a relative-time string.
 *
 * Runs the same 6-bucket formatter as `Timestamp.relative()` and falls back
 * to an absolute `datetime` string for elapsed times ≥ 7 days.
 *
 * Use this only when a genuine raw epoch number is held (e.g. an age-ms value
 * computed outside a Timestamp). For `Timestamp`-typed values, call
 * `.relative()` directly; in JSX with live-ticking, prefer `<RelativeTime>`.
 *
 * The internal `new Timestamp(epochMs)` is fine here: this helper IS the
 * sanctioned bridge from a raw epoch to a Timestamp.
 */
export function relativeFromEpochMs(
  epochMs: number,
  now: number = Date.now()
): string {
  return (
    formatRelativeTimeFromMs(now - epochMs) ??
    new Timestamp(epochMs).format('datetime')
  )
}

/**
 * Returns the YYYY-MM-DD calendar day that the given instant falls on
 * **in the current site timezone** (`getCurrentTimezone()`).
 *
 * Use this to bucket a row's `Timestamp` to its site-calendar day so
 * that a `DateRangeValue` filter (whose `start`/`end` are site-calendar-day
 * strings) can do a correct lexical comparison:
 *   `start <= formatSiteCalendarDate(rowInstant) <= end`
 *
 * Accepts a `Timestamp`, raw epoch `number`, or `Date`.
 */
export function formatSiteCalendarDate(
  value: Timestamp | number | Date
): string {
  const epochMs: number = typeof value === 'number' ? value : value.valueOf()
  const parts = formatters().calendarDay.formatToParts(new Date(epochMs))
  const lookup = (type: string): string =>
    parts.find(p => p.type === type)?.value ?? '01'
  return `${lookup('year')}-${lookup('month')}-${lookup('day')}`
}

/**
 * Parses a `YYYY-MM-DD` calendar-day string and returns a `Date` at
 * **browser-local midnight** of those calendar components, suitable to
 * hand to a Mantine `DatePickerInput` so the matching cell is highlighted.
 *
 * The browser-local zone is a pure *carrier* here — it cancels out across
 * the lossless round-trip with `inputDateToCalendarDay`. The `YYYY-MM-DD`
 * values themselves carry site-timezone meaning at the data-model level;
 * this conversion is only for Mantine's rendering surface.
 *
 * Returns `null` for any input that is not a well-formed `YYYY-MM-DD`
 * string (defensive guard — filter state should never hold a malformed
 * value, so `null` is unexpected in practice).
 */
export function calendarDayToInputDate(isoDate: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate)
  if (!match) return null
  const year = parseInt(match[1]!, 10)
  const monthIndex = parseInt(match[2]!, 10) - 1 // 0-based for Date constructor
  const day = parseInt(match[3]!, 10)
  // Reject structurally invalid month/day values before constructing.
  if (monthIndex < 0 || monthIndex > 11 || day < 1 || day > 31) return null
  return new Date(year, monthIndex, day)
}

/**
 * Reads the **browser-local** calendar components of a `Date` returned by
 * a Mantine date picker and formats them as `YYYY-MM-DD`.
 *
 * Exact inverse of `calendarDayToInputDate`: Mantine emits a `Date` at
 * browser-local midnight of the cell the operator clicked; this function
 * extracts those calendar components back into the `YYYY-MM-DD` form that
 * `DateRangeValue` stores. Because both functions use the browser-local
 * convention, the round-trip is lossless regardless of the operator's
 * timezone.
 *
 * This is the *only* place in the codebase that legitimately reads
 * `.getFullYear()` / `.getMonth()` / `.getDate()` from a `Date` — it is
 * the sanctioned Mantine carrier bridge, located here so that
 * `DateRangeFilter.tsx` (and any future consumer) contains no raw
 * Date-component access.
 */
export function inputDateToCalendarDay(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

/**
 * Format an epoch number (from Recharts after .valueOf() coercion) for
 * display on a chart tick or tooltip label. `kind` controls granularity.
 *
 * Recharts 3.7's makeNumber rejects custom class instances, so charts must
 * carry epoch numbers on the data objects rather than Timestamp instances.
 * This helper re-renders the value through the site-tz Timestamp formatter.
 *
 * Pass `explicitTz` to format in a specific IANA timezone instead of the
 * module-level site timezone. Used by calendar-day views that need to
 * anchor labels to the viewer's wall clock when the gateway TZ would
 * produce misleading labels (e.g. fleet-wide default 'UTC').
 */
export function formatChartTick(
  epochMs: number,
  kind: 'time' | 'datetime' = 'time',
  explicitTz?: string
): string {
  if (explicitTz === undefined) {
    return new Timestamp(epochMs).format(kind)
  }
  return chartTickFormatter(explicitTz, kind).format(new Date(epochMs))
}

const chartTickFormatters = new Map<string, Intl.DateTimeFormat>()

function chartTickFormatter(
  tz: string,
  kind: 'time' | 'datetime'
): Intl.DateTimeFormat {
  const key = `${tz}|${kind}`
  const cached = chartTickFormatters.get(key)
  if (cached) return cached
  const options: Intl.DateTimeFormatOptions =
    kind === 'time'
      ? { timeZone: tz, hour: 'numeric', minute: '2-digit', hour12: true }
      : {
          timeZone: tz,
          year: 'numeric',
          month: 'short',
          day: 'numeric',
          hour: 'numeric',
          minute: '2-digit',
          hour12: true,
        }
  const fmt = new Intl.DateTimeFormat('en-US', options)
  chartTickFormatters.set(key, fmt)
  return fmt
}

/**
 * Returns midnight of the current calendar day in the given site timezone,
 * as a UTC-instant Timestamp. Used by calendar-day charts that need to
 * anchor their X-axis domain to "today 00:00 → tomorrow 00:00" in the
 * site's wall-clock time regardless of the browser's local zone. Wraps
 * ``Intl.DateTimeFormat`` here, so no call site builds its own.
 */
export function siteMidnightToday(siteTz: string): Timestamp {
  const now = new Date()
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: siteTz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(now)
  const lookup = (type: string): number => {
    const part = parts.find(p => p.type === type)
    return part ? parseInt(part.value, 10) : 0
  }
  return fromSiteWallClock(
    {
      year: lookup('year'),
      month: lookup('month'),
      day: lookup('day'),
      hour: 0,
      minute: 0,
    },
    siteTz
  )
}

// Internal, module-private.
// Returns the UTC offset (in milliseconds) in effect at `instantMs` in `siteTz`.
// Equivalent to: (wall-clock epoch for that instant) − instantMs.
function siteZoneOffsetMs(instantMs: number, siteTz: string): number {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: siteTz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(new Date(instantMs))
  const lookup = (type: string): number => {
    const part = parts.find(p => p.type === type)
    return part ? parseInt(part.value, 10) : 0
  }
  const asSiteLocal = Date.UTC(
    lookup('year'),
    lookup('month') - 1,
    lookup('day'),
    lookup('hour') % 24,
    lookup('minute')
  )
  return asSiteLocal - instantMs
}

/**
 * Converts site-timezone wall-clock components into a UTC-instant Timestamp.
 * Used by the OTA scheduler to interpret user input in site tz correctly
 * across DST transitions. Uses Intl to compute the zone offset for the
 * candidate instant rather than an external library.
 *
 * DST correctness is achieved via two-pass offset resolution: the offset is
 * sampled once at the naive UTC guess, then re-sampled at the corrected
 * candidate. The two results are bit-identical on non-transition days and in
 * non-DST zones (where both offset samples agree), so there is no regression
 * surface for the common path.
 */
export function fromSiteWallClock(
  components: {
    year: number
    month: number
    day: number
    hour: number
    minute: number
  },
  siteTz: string
): Timestamp {
  const { year, month, day, hour, minute } = components
  const guessUtc = Date.UTC(year, month - 1, day, hour, minute)
  // Two-pass offset resolution: sample the offset once at guessUtc (pass 1),
  // then re-sample at the corrected candidate (pass 2).  This handles the case
  // where guessUtc lands on the wrong DST side of the target wall-clock instant
  // — a single pass would read the wrong offset and produce an hour-off result.
  const offset1 = siteZoneOffsetMs(guessUtc, siteTz)
  const offset2 = siteZoneOffsetMs(guessUtc - offset1, siteTz)
  return new Timestamp(guessUtc - offset2)
}
