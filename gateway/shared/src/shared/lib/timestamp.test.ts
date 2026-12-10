// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  fromSiteWallClock,
  siteMidnightToday,
  formatSiteCalendarDate,
  calendarDayToInputDate,
  inputDateToCalendarDay,
  setCurrentTimezone,
  Timestamp,
  relativeFromEpochMs,
} from './timestamp'

// ── fromSiteWallClock ────────────────────────────────────────────────────────

describe('fromSiteWallClock', () => {
  it('non-transition day, DST zone — 2026-07-15 14:30 America/Los_Angeles → 21:30Z (PDT −7)', () => {
    // Common-path regression guard. PDT = UTC−7.  No DST transition nearby.
    // Two-pass offset samples must both agree: offset1 === offset2 === −7h.
    const result = fromSiteWallClock(
      { year: 2026, month: 7, day: 15, hour: 14, minute: 30 },
      'America/Los_Angeles'
    )
    expect(result.valueOf()).toBe(new Date('2026-07-15T21:30:00Z').getTime())
  })

  it('fall-back transition day, after the switch — 2026-11-01 04:00 America/Los_Angeles → 12:00Z (PST −8)', () => {
    // The key case: a single pass gives 11:00Z (wrong); two passes give 12:00Z.
    //
    // Trace:
    //   guessUtc = 2026-11-01T04:00:00Z  (still PDT at 04:00Z; switch is at 09:00Z)
    //   offset1  = −7h  (PDT sampled at guessUtc)
    //   candidate = 04:00Z − (−7h) = 11:00Z  (now past the 09:00Z fall-back → PST)
    //   offset2  = −8h  (PST sampled at candidate)
    //   result   = 04:00Z − (−8h) = 12:00Z  ✓
    const result = fromSiteWallClock(
      { year: 2026, month: 11, day: 1, hour: 4, minute: 0 },
      'America/Los_Angeles'
    )
    expect(result.valueOf()).toBe(new Date('2026-11-01T12:00:00Z').getTime())
  })

  it('fall-back transition day, before the switch — 2026-11-01 00:30 America/Los_Angeles → 07:30Z (PDT −7)', () => {
    // 00:30 local is before the PDT→PST fall-back (clocks fall back at 02:00 PDT = 09:00Z).
    // Both offset samples land on the PDT side; result = 00:30 + 7h = 07:30Z.
    const result = fromSiteWallClock(
      { year: 2026, month: 11, day: 1, hour: 0, minute: 30 },
      'America/Los_Angeles'
    )
    expect(result.valueOf()).toBe(new Date('2026-11-01T07:30:00Z').getTime())
  })

  it('spring-forward transition day, after 03:00 — 2026-03-08 04:00 America/Los_Angeles → 11:00Z (PDT −7)', () => {
    // Single-pass produced 12:00Z (one hour late). Two-pass must give 11:00Z.
    //
    // Trace:
    //   guessUtc = 2026-03-08T04:00:00Z  (still PST at 04:00Z; spring-forward at 10:00Z)
    //   offset1  = −8h  (PST sampled at guessUtc)
    //   candidate = 04:00Z − (−8h) = 12:00Z  (now past the 10:00Z spring-forward → PDT)
    //   offset2  = −7h  (PDT sampled at candidate)
    //   result   = 04:00Z − (−7h) = 11:00Z  ✓
    const result = fromSiteWallClock(
      { year: 2026, month: 3, day: 8, hour: 4, minute: 0 },
      'America/Los_Angeles'
    )
    expect(result.valueOf()).toBe(new Date('2026-03-08T11:00:00Z').getTime())
  })

  it('spring-forward gap hour — 2026-03-08 02:30 America/Los_Angeles: does not throw; returns a deterministic Timestamp', () => {
    // 02:30 on a spring-forward day does not exist (clocks jump 02:00 → 03:00).
    // The two-pass math maps it deterministically into an adjacent valid window.
    // There is no "correct" UTC answer for a nonexistent wall-clock instant;
    // we assert only that the function is stable and non-throwing.
    expect(() =>
      fromSiteWallClock(
        { year: 2026, month: 3, day: 8, hour: 2, minute: 30 },
        'America/Los_Angeles'
      )
    ).not.toThrow()
  })

  it('non-DST zone — 2026-11-01 04:00 America/Phoenix → 11:00Z (MST −7, no DST)', () => {
    // Phoenix does not observe DST; offset is always −7h.
    // The two-pass change must be inert: offset1 === offset2 === −7h.
    const result = fromSiteWallClock(
      { year: 2026, month: 11, day: 1, hour: 4, minute: 0 },
      'America/Phoenix'
    )
    expect(result.valueOf()).toBe(new Date('2026-11-01T11:00:00Z').getTime())
  })

  it('UTC zone — 2026-11-01 04:00 UTC → 04:00Z', () => {
    // Offset is always 0 in UTC; trivial round-trip.
    const result = fromSiteWallClock(
      { year: 2026, month: 11, day: 1, hour: 4, minute: 0 },
      'UTC'
    )
    expect(result.valueOf()).toBe(new Date('2026-11-01T04:00:00Z').getTime())
  })
})

// ── siteMidnightToday ────────────────────────────────────────────────────────

describe('siteMidnightToday', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('returns midnight of the site-zone calendar day for America/Los_Angeles (fall-back day, PST active)', () => {
    // Freeze wall clock to 2026-11-01T15:00:00Z (07:00 PST on Nov 1 — fall-back already happened).
    // The site-zone calendar date is Nov 1.
    // Midnight Nov 1 in LA is 00:00 PDT (before the 02:00 PDT / 09:00Z fall-back) = 07:00Z.
    vi.useFakeTimers({ now: new Date('2026-11-01T15:00:00Z').getTime() })
    const result = siteMidnightToday('America/Los_Angeles')
    expect(result.valueOf()).toBe(new Date('2026-11-01T07:00:00Z').getTime())
  })

  it('returns midnight of the site-zone calendar day for America/Phoenix (no DST)', () => {
    // Same frozen instant. Phoenix (MST = UTC−7) reads it as 08:00 MST on Nov 1.
    // Midnight Nov 1 in Phoenix = 00:00 MST = 07:00Z.
    vi.useFakeTimers({ now: new Date('2026-11-01T15:00:00Z').getTime() })
    const result = siteMidnightToday('America/Phoenix')
    expect(result.valueOf()).toBe(new Date('2026-11-01T07:00:00Z').getTime())
  })

  it('date is taken in the site zone, not UTC — late-evening local instant is "today" in the site zone but "tomorrow" in UTC', () => {
    // Freeze to 2026-07-15T05:00:00Z.
    // In UTC, this is July 15. In America/Los_Angeles (PDT = UTC−7), 05:00Z − 7h = −2h,
    // which wraps to July 14 22:00 PDT.  So "today" in LA is July 14, not July 15.
    // Midnight July 14 in LA = 00:00 PDT = 07:00Z.
    vi.useFakeTimers({ now: new Date('2026-07-15T05:00:00Z').getTime() })
    const result = siteMidnightToday('America/Los_Angeles')
    expect(result.valueOf()).toBe(new Date('2026-07-14T07:00:00Z').getTime())
  })
})

// ── formatSiteCalendarDate ───────────────────────────────────────────────────

describe('formatSiteCalendarDate', () => {
  afterEach(() => {
    setCurrentTimezone('UTC')
  })

  it('UTC zone — epoch at 2026-05-18T12:00:00Z → "2026-05-18"', () => {
    setCurrentTimezone('UTC')
    expect(
      formatSiteCalendarDate(new Date('2026-05-18T12:00:00Z').getTime())
    ).toBe('2026-05-18')
  })

  it('America/Los_Angeles — instant at UTC midnight is previous site-calendar day', () => {
    // 2026-05-19T00:00:00Z = 2026-05-18T17:00:00 PDT → site day is May 18
    setCurrentTimezone('America/Los_Angeles')
    expect(
      formatSiteCalendarDate(new Date('2026-05-19T00:00:00Z').getTime())
    ).toBe('2026-05-18')
  })

  it('America/Los_Angeles — late-evening site instant is same site day, not next', () => {
    // 2026-05-18T23:00:00 PDT = 2026-05-19T06:00:00Z → site day is still May 18
    setCurrentTimezone('America/Los_Angeles')
    expect(
      formatSiteCalendarDate(new Date('2026-05-19T06:00:00Z').getTime())
    ).toBe('2026-05-18')
  })

  it('America/New_York — early-morning UTC instant is same site day', () => {
    // 2026-05-18T01:00:00 EDT (UTC−4) = 2026-05-18T05:00:00Z → site day May 18
    setCurrentTimezone('America/New_York')
    expect(
      formatSiteCalendarDate(new Date('2026-05-18T05:00:00Z').getTime())
    ).toBe('2026-05-18')
  })

  it('accepts a Timestamp instance', () => {
    setCurrentTimezone('UTC')
    const ts = new Timestamp(new Date('2026-05-18T00:00:00Z').getTime())
    expect(formatSiteCalendarDate(ts)).toBe('2026-05-18')
  })

  it('accepts a Date instance', () => {
    setCurrentTimezone('UTC')
    expect(formatSiteCalendarDate(new Date('2026-05-18T00:00:00Z'))).toBe(
      '2026-05-18'
    )
  })
})

// ── calendarDayToInputDate ───────────────────────────────────────────────────

describe('calendarDayToInputDate', () => {
  it('returns a Date with local midnight components matching the input', () => {
    const d = calendarDayToInputDate('2026-05-18')
    expect(d).not.toBeNull()
    // The Date's local year/month/day must match — regardless of what the
    // runner's timezone is, new Date(year, monthIndex, day) constructs
    // browser-local midnight, so getFullYear/Month/Date read them back cleanly.
    expect(d!.getFullYear()).toBe(2026)
    expect(d!.getMonth()).toBe(4) // 0-based: May = 4
    expect(d!.getDate()).toBe(18)
  })

  it('returns null for a string without dashes', () => {
    expect(calendarDayToInputDate('20260518')).toBeNull()
  })

  it('returns null for an empty string', () => {
    expect(calendarDayToInputDate('')).toBeNull()
  })

  it('returns null for an invalid month (13)', () => {
    expect(calendarDayToInputDate('2026-13-01')).toBeNull()
  })

  it('returns null for day 00', () => {
    expect(calendarDayToInputDate('2026-05-00')).toBeNull()
  })

  it('returns null for month 00', () => {
    expect(calendarDayToInputDate('2026-00-01')).toBeNull()
  })
})

// ── inputDateToCalendarDay / carrier round-trip ──────────────────────────────

describe('inputDateToCalendarDay — carrier round-trip', () => {
  // These round-trip tests guard one convention for both directions.
  //
  // Parsing inbound with new Date("YYYY-MM-DD") gives UTC midnight, while
  // reading .getFullYear()/.getMonth()/.getDate() gives browser-local. Mixing
  // the two disagrees for any browser west of UTC, shifting the day by one on
  // re-display.
  //
  // So both directions use browser-local. calendarDayToInputDate uses
  // new Date(year, month, day) (local midnight); inputDateToCalendarDay reads
  // .getFullYear()/.getMonth()/.getDate() (local). They are exact inverses.
  //
  // The runner's OS timezone is irrelevant: the test passes in any zone
  // because the same local convention is applied on both sides. The test is
  // nonetheless a strong regression guard — any accidental reintroduction of
  // the UTC parsing path would break it in any zone west of UTC where the
  // CI runner happens to run.

  it('round-trips "2026-05-18"', () => {
    const d = calendarDayToInputDate('2026-05-18')
    expect(d).not.toBeNull()
    expect(inputDateToCalendarDay(d!)).toBe('2026-05-18')
  })

  it('round-trips "2026-01-01" (first day of year)', () => {
    const d = calendarDayToInputDate('2026-01-01')
    expect(d).not.toBeNull()
    expect(inputDateToCalendarDay(d!)).toBe('2026-01-01')
  })

  it('round-trips "2026-12-31" (last day of year)', () => {
    const d = calendarDayToInputDate('2026-12-31')
    expect(d).not.toBeNull()
    expect(inputDateToCalendarDay(d!)).toBe('2026-12-31')
  })

  it('round-trips "2026-02-28" (non-leap year Feb)', () => {
    const d = calendarDayToInputDate('2026-02-28')
    expect(d).not.toBeNull()
    expect(inputDateToCalendarDay(d!)).toBe('2026-02-28')
  })

  it('inputDateToCalendarDay formats year with zero-padding for month and day', () => {
    // Ensures padStart(2,'0') is applied — single-digit month/day must be padded.
    const d = new Date(2026, 0, 5) // Jan 5 browser-local
    expect(inputDateToCalendarDay(d)).toBe('2026-01-05')
  })
})

// ── Timestamp.relative ───────────────────────────────────────────────────────

describe('Timestamp.relative', () => {
  it('< 5 s → "just now"', () => {
    const now = Date.now()
    const ts = new Timestamp(now - 3_000)
    expect(ts.relative(now)).toBe('just now')
  })

  it('5 s – 59 s → "Xs ago"', () => {
    const now = Date.now()
    const ts = new Timestamp(now - 30_000)
    expect(ts.relative(now)).toBe('30s ago')
  })

  it('1 m – 59 m → "Xm ago"', () => {
    const now = Date.now()
    const ts = new Timestamp(now - 5 * 60_000)
    expect(ts.relative(now)).toBe('5m ago')
  })

  it('1 h – 23 h → "Xh ago"', () => {
    const now = Date.now()
    const ts = new Timestamp(now - 3 * 3_600_000)
    expect(ts.relative(now)).toBe('3h ago')
  })

  it('1 d – 6 d → "Xd ago"', () => {
    const now = Date.now()
    const ts = new Timestamp(now - 2 * 86_400_000)
    expect(ts.relative(now)).toBe('2d ago')
  })

  it('≥ 7 d → absolute datetime string (falls back to format("datetime"))', () => {
    // 8 days ago — past the 7d cliff, so null is returned and format('datetime') is used.
    // We only assert that the result contains a 4-digit year (locale-safe).
    const now = Date.now()
    const ts = new Timestamp(now - 8 * 86_400_000)
    expect(ts.relative(now)).toMatch(/\d{4}/)
  })

  it('future timestamp (negative diff) → "just now" via < 5 s branch', () => {
    const now = Date.now()
    const ts = new Timestamp(now + 10_000)
    expect(ts.relative(now)).toBe('just now')
  })
})

// ── relativeFromEpochMs ───────────────────────────────────────────────────────

describe('relativeFromEpochMs', () => {
  it('epoch 30 s ago → "30s ago"', () => {
    const now = Date.now()
    expect(relativeFromEpochMs(now - 30_000, now)).toBe('30s ago')
  })

  it('epoch 2 d ago → "2d ago"', () => {
    const now = Date.now()
    expect(relativeFromEpochMs(now - 2 * 86_400_000, now)).toBe('2d ago')
  })

  it('epoch 8 d ago → absolute datetime string', () => {
    const now = Date.now()
    expect(relativeFromEpochMs(now - 8 * 86_400_000, now)).toMatch(/\d{4}/)
  })

  it('epoch in the future → "just now"', () => {
    const now = Date.now()
    expect(relativeFromEpochMs(now + 10_000, now)).toBe('just now')
  })
})

// ── Timestamp.format('absolute') ─────────────────────────────────────────────

describe("Timestamp.format('absolute')", () => {
  afterEach(() => {
    setCurrentTimezone('UTC')
  })

  it('renders 24-hour time then an all-numeric date', () => {
    setCurrentTimezone('UTC')
    const ts = new Timestamp('2026-08-21T04:23:46Z')
    expect(ts.format('absolute')).toBe('04:23:46 08/21/2026')
  })

  it('carries no milliseconds, unlike the log format', () => {
    setCurrentTimezone('UTC')
    const ts = new Timestamp('2026-08-21T04:23:46.512Z')
    expect(ts.format('absolute')).toBe('04:23:46 08/21/2026')
    expect(ts.format('log')).toBe('04:23:46.512')
  })

  it('renders in the site timezone, not the browser one', () => {
    setCurrentTimezone('America/Chicago')
    // 04:23:46Z on 2026-08-21 is 23:23:46 the previous day in CDT (UTC−5).
    const ts = new Timestamp('2026-08-21T04:23:46Z')
    expect(ts.format('absolute')).toBe('23:23:46 08/20/2026')
  })

  it('renders midnight as 00, never 24', () => {
    // hour12:false alone lets ICU choose h24 on some builds.
    setCurrentTimezone('UTC')
    const ts = new Timestamp('2026-08-21T00:15:30Z')
    expect(ts.format('absolute')).toBe('00:15:30 08/21/2026')
    expect(ts.format('log')).toBe('00:15:30.000')
  })

  it('pads a single-digit hour rather than dropping the zero', () => {
    setCurrentTimezone('UTC')
    const ts = new Timestamp('2026-01-05T07:02:09Z')
    expect(ts.format('absolute')).toBe('07:02:09 01/05/2026')
  })
})

describe("Timestamp.format('short')", () => {
  afterEach(() => {
    setCurrentTimezone('UTC')
  })

  it('keeps the day and the minute, and drops the year and seconds', () => {
    setCurrentTimezone('UTC')
    const ts = new Timestamp('2026-11-16T10:34:12Z')
    expect(ts.format('short')).toBe('Nov 16, 10:34 AM')
  })

  it('renders in the site timezone', () => {
    setCurrentTimezone('America/Chicago')
    const ts = new Timestamp('2026-11-16T03:05:00Z')
    expect(ts.format('short')).toBe('Nov 15, 9:05 PM')
  })
})
