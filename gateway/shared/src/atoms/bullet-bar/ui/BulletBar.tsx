// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * BulletBar
 *
 * A range-bar / bullet-graph atom for showing a 0–100 value alongside its
 * threshold zones. Used by HealthBar (CPU/Memory/Disk) but generalises to any
 * single-metric KPI where threshold context matters more than absolute value.
 *
 * Design — Stephen Few's bullet graph, simplified:
 *   • Background: low-alpha bands per zone (visualises thresholds)
 *   • Foreground: filled segment from 0 to value, in the active zone's tone
 *   • Tick marks at zone boundaries (anchors the eye)
 *   • Precision marker at value tip (exact-read indicator)
 *
 * No SVG — pure CSS for crisp rendering at any width and clean theming via
 * `light-dark()` and Mantine's color tokens.
 */

import { useMemo } from 'react'
import { clsx } from 'clsx'
import classes from './BulletBar.module.css'

export type BulletZoneTone = 'normal' | 'warning' | 'critical'

export interface BulletZone {
  /**
   * Upper bound of this zone (exclusive). The next zone starts here.
   * The final zone is automatically extended to 100, so callers may
   * supply any value for its `upTo` (typically 100).
   */
  readonly upTo: number
  readonly tone: BulletZoneTone
}

export interface BulletBarProps {
  /** Current value in 0–100. `null` renders an empty/no-data treatment. */
  readonly value: number | null
  /** Threshold zones, low to high. */
  readonly zones: ReadonlyArray<BulletZone>
  /** Accessible label for screen readers (e.g. "CPU usage: 42%"). */
  readonly ariaLabel: string
  /** Optional bar thickness in pixels. Default 8. */
  readonly height?: number
  /** Hide thin vertical lines at zone boundaries. */
  readonly hideTicks?: boolean
  /** Hide the precision marker at the value tip. */
  readonly hideMarker?: boolean
}

const DEFAULT_HEIGHT = 8

interface ResolvedSegment {
  start: number
  end: number
  tone: BulletZoneTone
}

interface ResolvedZones {
  segments: ResolvedSegment[]
  activeTone: BulletZoneTone
  tickPositions: number[]
}

function resolveZones(
  zones: ReadonlyArray<BulletZone>,
  value: number | null
): ResolvedZones {
  const segments: ResolvedSegment[] = []
  let cursor = 0
  zones.forEach((zone, i) => {
    const end = i === zones.length - 1 ? Math.max(zone.upTo, 100) : zone.upTo
    segments.push({ start: cursor, end, tone: zone.tone })
    cursor = end
  })

  let activeTone: BulletZoneTone = segments[0]?.tone ?? 'normal'
  if (value !== null) {
    const hit = segments.find(s => value < s.end) ?? segments.at(-1)
    activeTone = hit?.tone ?? activeTone
  }

  const tickPositions = segments.slice(0, -1).map(s => s.end)
  return { segments, activeTone, tickPositions }
}

export function BulletBar({
  value,
  zones,
  ariaLabel,
  height = DEFAULT_HEIGHT,
  hideTicks = false,
  hideMarker = false,
}: BulletBarProps): React.ReactElement {
  const clamped = value === null ? null : Math.max(0, Math.min(100, value))
  const { segments, activeTone, tickPositions } = useMemo(
    () => resolveZones(zones, clamped),
    [zones, clamped]
  )

  return (
    <div
      className={clsx(classes['root'], clamped === null && classes['empty'])}
      role="meter"
      aria-valuemin={0}
      aria-valuemax={100}
      {...(clamped !== null ? { 'aria-valuenow': clamped } : {})}
      aria-label={ariaLabel}
      style={{ '--bb-height': `${height}px` } as React.CSSProperties}
    >
      <div className={classes['track']} aria-hidden="true">
        {segments.map(seg => (
          <span
            key={seg.start}
            className={clsx(classes['band'], classes[`band-${seg.tone}`])}
            style={{
              left: `${seg.start}%`,
              width: `${seg.end - seg.start}%`,
            }}
          />
        ))}
      </div>

      {clamped !== null && (
        <span
          className={clsx(classes['fill'], classes[`fill-${activeTone}`])}
          style={{ width: `${clamped}%` }}
          aria-hidden="true"
        />
      )}

      {!hideTicks &&
        tickPositions.map(pos => (
          <span
            key={pos}
            className={classes['tick']}
            style={{ left: `${pos}%` }}
            aria-hidden="true"
          />
        ))}

      {!hideMarker && clamped !== null && (
        <span
          className={clsx(classes['marker'], classes[`marker-${activeTone}`])}
          style={{ left: `${clamped}%` }}
          aria-hidden="true"
        />
      )}
    </div>
  )
}
