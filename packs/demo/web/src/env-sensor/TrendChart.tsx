// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { CSSProperties, ReactElement } from 'react'
import { Group, Skeleton, Stack, Text } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { formatChartTick } from '@iot/ui/shared/lib/timestamp'

import type { EnvMetricVm } from '@/env-sensor/trend-card/env-trend.vm'
import {
  hoursAgoLabels,
  timeAxis,
  timeTickLabels,
  trendHeadline,
  valueScale,
} from './trend-scale'

const HOUR_MS = 3_600_000
const PLOT_HEIGHT = 104
/** The value labels' column, wide enough for "-10.0 °F" in the xs size. */
const AXIS_WIDTH = 52
/** The space between the value labels and the plot. */
const AXIS_GAP = 8
/** The plot's frame and gridlines: the panel border, so the chart reads as part of its card. */
const RULE = 'var(--ct-color-border-panel)'
/** The time labels' row: a 4 px gap under the plot, then one xs line. */
const TIME_ROW_TOP = 4
const TIME_ROW_HEIGHT = `calc(${TIME_ROW_TOP}px + var(--mantine-font-size-xs) * var(--mantine-line-height))`
/** The chart's grid: the value labels, a gap, then the plot; the time labels below the plot. */
const chartGrid: CSSProperties = {
  display: 'grid',
  gridTemplateColumns: `${AXIS_WIDTH}px minmax(0, 1fr)`,
  columnGap: AXIS_GAP,
  // The top value label is centred on the top gridline, so half of it
  // stands above the plot; this keeps it clear of the line above.
  paddingTop: 10,
}
const VIEW_W = 1000
/**
 * Time labels across the chart: up to seven on a wider card, three on a
 * phone's. Ten minutes of readings that start just after an even minute span
 * seven two-minute ticks; seven still leave a wide card room between labels,
 * where a cap of six would drop the axis to five-minute steps.
 */
const MAX_TICKS = 7
const MAX_TICKS_PHONE = 3

const axisText: CSSProperties = {
  position: 'absolute',
  fontSize: 'var(--mantine-font-size-xs)',
  lineHeight: 1,
  color: 'var(--mantine-color-dimmed)',
  whiteSpace: 'nowrap',
  fontVariantNumeric: 'tabular-nums',
}

/**
 * One metric's chart: the readings as a line on a round-numbered scale, the
 * clock along the bottom, and each alarm threshold that falls inside the scale
 * as a labelled dashed line. The line above it gives the latest reading and
 * names any threshold the scale leaves out.
 *
 * The plot is an SVG stretched to the card's width; every label is HTML laid
 * over it, so the text keeps its size at any width.
 */
export function TrendChart({
  label,
  metric,
  newestAt,
  color,
}: {
  readonly label: string
  readonly metric: EnvMetricVm
  /** When the newest reading was taken; null places readings in hours before now. */
  readonly newestAt: number | null
  readonly color: string
}): ReactElement {
  const phone = useMediaQuery('(max-width: 47.99em)') ?? false
  const decimals = metric.unit === '%RH' ? 0 : 1
  const header = (
    <Group justify="space-between" gap="xs" wrap="wrap">
      <ChartLabel label={label} />
      {metric.hasSeries && (
        <Text size="xs" c="dimmed">
          {trendHeadline(metric, scaleOf(metric), decimals)}
        </Text>
      )}
    </Group>
  )
  if (!metric.hasSeries) {
    return (
      <Stack gap={4}>
        {header}
        <Text size="xs" c="dimmed">
          No history
        </Text>
      </Stack>
    )
  }

  const scale = scaleOf(metric)
  const newest = newestAt ?? 0
  const times = metric.series.map(p => newest - p.hoursAgo * HOUR_MS)
  const axis = timeAxis(
    Math.min(...times),
    Math.max(...times),
    phone ? MAX_TICKS_PHONE : MAX_TICKS
  )
  const tickLabels =
    newestAt === null
      ? hoursAgoLabels(axis.ticks, newest)
      : timeTickLabels(axis.ticks, t => formatChartTick(t, 'time'))

  const xPct = (t: number) => ((t - axis.start) / (axis.end - axis.start)) * 100
  const yPct = (v: number) => (1 - (v - scale.lo) / (scale.hi - scale.lo)) * 100
  const path = metric.series
    .map((p, i) => `${(xPct(times[i]!) / 100) * VIEW_W},${yPct(p.value)}`)
    .join(' ')
  const lines = [
    { name: 'High alarm', value: metric.high },
    { name: 'Low alarm', value: metric.low },
  ].filter(
    (l): l is { name: string; value: number } =>
      l.value !== null && l.value >= scale.lo && l.value <= scale.hi
  )

  return (
    <Stack gap={4}>
      {header}
      <div
        role="img"
        aria-label={`${label} trend, latest ${metric.currentLabel}`}
        style={chartGrid}
      >
        <div style={{ position: 'relative', height: PLOT_HEIGHT }} aria-hidden>
          {scale.ticks.map(v => (
            <span
              key={v}
              style={{
                ...axisText,
                right: 0,
                top: `${yPct(v)}%`,
                transform: 'translateY(-50%)',
              }}
            >
              {`${v} ${metric.unit}`}
            </span>
          ))}
        </div>
        <div
          style={{
            position: 'relative',
            height: PLOT_HEIGHT,
            // The axes are CSS borders, on whole pixels, so they draw crisp
            // where a stretched SVG line would blur across two.
            borderLeft: `1px solid ${RULE}`,
            borderBottom: `1px solid ${RULE}`,
          }}
          aria-hidden
        >
          <svg
            viewBox={`0 0 ${VIEW_W} 100`}
            preserveAspectRatio="none"
            style={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              overflow: 'visible',
            }}
          >
            {scale.ticks.map(v => (
              <line
                key={v}
                x1={0}
                x2={VIEW_W}
                y1={yPct(v)}
                y2={yPct(v)}
                stroke={RULE}
                strokeWidth={1}
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {lines.map(l => (
              <line
                key={l.name}
                x1={0}
                x2={VIEW_W}
                y1={yPct(l.value)}
                y2={yPct(l.value)}
                stroke="var(--mantine-color-red-6)"
                strokeWidth={1}
                strokeDasharray="4 3"
                vectorEffect="non-scaling-stroke"
              />
            ))}
            <polyline
              points={path}
              fill="none"
              stroke={`var(--mantine-color-${color}-6)`}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
          {lines.map(l => (
            <span
              key={l.name}
              style={{
                ...axisText,
                left: 4,
                // Below its line, on the panel's colour, so the series never
                // runs through the words; in the readable red text shade.
                top: `calc(${yPct(l.value)}% + 3px)`,
                lineHeight: 1.2,
                paddingInline: 2,
                background: 'var(--ct-color-surface-panel)',
                color: 'var(--mantine-color-red-text)',
              }}
            >
              {`${l.name} ${l.value.toFixed(decimals)}\u00a0${metric.unit}`}
            </span>
          ))}
        </div>
        <div />
        <div
          style={{ position: 'relative', height: TIME_ROW_HEIGHT }}
          aria-hidden
        >
          {axis.ticks.map((t, i) => {
            const at = xPct(t)
            const edge = i === 0 ? 'left' : at > 90 ? 'right' : 'middle'
            return (
              <span
                key={t}
                style={{
                  ...axisText,
                  top: TIME_ROW_TOP,
                  lineHeight: 'var(--mantine-line-height)',
                  ...(edge === 'right'
                    ? { right: 0 }
                    : {
                        left: `${at}%`,
                        transform:
                          edge === 'middle' ? 'translateX(-50%)' : undefined,
                      }),
                }}
              >
                {tickLabels[i]}
              </span>
            )
          })}
        </div>
      </div>
    </Stack>
  )
}

/** The value scale: from the readings, in steps no finer than the readings' precision. */
function scaleOf(metric: EnvMetricVm) {
  return valueScale(
    metric.min ?? 0,
    metric.max ?? 0,
    metric.unit === '%RH' ? 5 : 1
  )
}

function ChartLabel({ label }: { readonly label: string }): ReactElement {
  return (
    <Text
      size="xs"
      c="dimmed"
      tt="uppercase"
      style={{ letterSpacing: '0.05em' }}
    >
      {label}
    </Text>
  )
}

/**
 * A chart's loading shape: its label line, then the plot and the time-label
 * rows at the chart's own heights, so the card keeps its height when the
 * readings arrive and nothing below it moves.
 */
export function TrendChartSkeleton({
  label,
}: {
  readonly label: string
}): ReactElement {
  return (
    <Stack gap={4}>
      <ChartLabel label={label} />
      <div aria-hidden style={chartGrid}>
        <div />
        <Skeleton h={PLOT_HEIGHT} />
        <div />
        <div style={{ height: TIME_ROW_HEIGHT }} />
      </div>
    </Stack>
  )
}
