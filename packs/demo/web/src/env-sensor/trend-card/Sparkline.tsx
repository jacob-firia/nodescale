// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { useMantineTheme } from '@mantine/core'
import type { EnvSeriesPoint } from './env-trend.vm'

interface SparklineProps {
  readonly points: readonly EnvSeriesPoint[]
  /** Mantine color name (e.g. 'blue', 'red') for the trend stroke. */
  readonly color: string
  /** Optional alarm threshold — drawn as a dashed reference line. */
  readonly threshold?: number | null
  readonly ariaLabel: string
  readonly height?: number
}

const VIEW_W = 240
const PAD = 4

/** Resolve a Mantine color name to a CSS value from the theme's shade ramp. */
function useColor(name: string): string {
  const theme = useMantineTheme()
  const ramp = theme.colors[name]
  return ramp?.[6] ?? `var(--mantine-color-${name}-6, currentColor)`
}

/**
 * Dependency-free trend sparkline. An inline SVG polyline over the smoothed
 * series with an optional dashed threshold reference line — enough to read the
 * shape and the proximity-to-alarm at a glance, without pulling a charting
 * library into the demo shell.
 */
export function Sparkline({
  points,
  color,
  threshold,
  ariaLabel,
  height = 44,
}: SparklineProps): ReactElement | null {
  const stroke = useColor(color)
  if (points.length < 2) return null

  const values = points.map(p => p.value)
  const hasThreshold = threshold != null && Number.isFinite(threshold)
  const lo = Math.min(...values, ...(hasThreshold ? [threshold] : []))
  const hi = Math.max(...values, ...(hasThreshold ? [threshold] : []))
  const span = hi - lo || 1
  const plotH = height - PAD * 2

  const x = (i: number): number =>
    PAD + (i / (points.length - 1)) * (VIEW_W - PAD * 2)
  const y = (v: number): number => PAD + (1 - (v - lo) / span) * plotH

  const path = points.map((p, i) => `${x(i)},${y(p.value)}`).join(' ')
  const thresholdY = hasThreshold ? y(threshold) : null

  return (
    <svg
      role="img"
      aria-label={ariaLabel}
      viewBox={`0 0 ${VIEW_W} ${height}`}
      preserveAspectRatio="none"
      style={{ width: '100%', height }}
    >
      {thresholdY !== null && (
        <line
          x1={PAD}
          x2={VIEW_W - PAD}
          y1={thresholdY}
          y2={thresholdY}
          stroke="var(--mantine-color-red-6)"
          strokeWidth={1}
          strokeDasharray="4 3"
          opacity={0.7}
        />
      )}
      <polyline
        points={path}
        fill="none"
        stroke={stroke}
        strokeWidth={2}
        strokeLinejoin="round"
        strokeLinecap="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  )
}
