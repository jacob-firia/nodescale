// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Group, Stack, Text } from '@mantine/core'
import { IconDroplet, IconTemperature } from '@tabler/icons-react'
import { InfoCard, StatRow } from '@iot/ui/atoms'
import type { StatRowProps } from '@iot/ui/atoms'
import { Sparkline } from './Sparkline'
import type { EnvMetricVm, EnvStatus, EnvTrendViewModel } from './env-trend.vm'

// `@iot/ui/atoms` exports `StatRowProps` but not the row-item type; derive it.
type StatRowItem = StatRowProps['items'][number]

export interface EnvTrendCardProps {
  readonly vm: EnvTrendViewModel
  readonly title?: string
  readonly subtitle?: string
  readonly loading?: boolean
}

/** Map an env status to a Mantine color token (color + label + no bare color). */
const STATUS_COLOR: Record<EnvStatus, string | undefined> = {
  normal: 'green',
  high: 'red',
  low: 'blue',
  unknown: undefined,
}

function statItem(label: string, m: EnvMetricVm): StatRowItem {
  const color = STATUS_COLOR[m.status]
  return {
    label,
    value: m.currentLabel,
    emphasis: true,
    ...(color ? { color } : {}),
  }
}

interface MetricTrendProps {
  readonly label: string
  readonly metric: EnvMetricVm
  readonly color: string
}

/** One metric's sparkline row with a threshold caption. Null when no series. */
function MetricTrend({
  label,
  metric,
  color,
}: MetricTrendProps): ReactElement | null {
  if (!metric.hasSeries) return null
  const thresholdCaption =
    metric.high !== null
      ? `High ${metric.high.toFixed(metric.unit.startsWith('°') ? 1 : 0)} ${metric.unit}`
      : null
  return (
    <Stack gap={2}>
      <Group justify="space-between" gap="xs">
        <Text
          size="xs"
          c="dimmed"
          tt="uppercase"
          style={{ letterSpacing: '0.05em' }}
        >
          {label}
        </Text>
        <Text size="xs" c="dimmed">
          {metric.rangeLabel}
        </Text>
      </Group>
      <Sparkline
        points={metric.series}
        color={color}
        threshold={metric.high}
        ariaLabel={`${label} trend, current ${metric.currentLabel}`}
      />
      {thresholdCaption && (
        <Text size="xs" c="red.6" ta="right">
          {thresholdCaption}
        </Text>
      )}
    </Stack>
  )
}

/**
 * Environmental-monitoring tile: current temperature + relative humidity with
 * alarm-threshold annotations, plus a deadband-smoothed trend sparkline for
 * whichever metric has enough history. Presentational + VM-driven — the
 * container feeds it a view model built from envsns twin properties.
 */
export function EnvTrendCard({
  vm,
  title = 'Environment',
  subtitle,
  loading,
}: EnvTrendCardProps): ReactElement {
  if (loading) {
    return <InfoCard title={title} icon={IconTemperature} loading />
  }

  const items: StatRowItem[] = [
    statItem('Temperature', vm.temperature),
    statItem('Humidity', vm.humidity),
  ]

  return (
    <InfoCard
      title={title}
      icon={IconTemperature}
      {...(subtitle !== undefined ? { subtitle } : {})}
    >
      {vm.isEmpty ? (
        <Group gap="sm" py="sm">
          <IconDroplet size={18} color="var(--mantine-color-dimmed)" />
          <Text size="sm" c="dimmed">
            No environmental sensor reporting
          </Text>
        </Group>
      ) : (
        <Stack gap="md">
          <StatRow items={items} />
          <MetricTrend
            label="Temperature"
            metric={vm.temperature}
            color="orange"
          />
          <MetricTrend label="Humidity" metric={vm.humidity} color="blue" />
          {vm.periodLabel && (
            <Text size="xs" c="dimmed" ta="right">
              {vm.periodLabel}
            </Text>
          )}
        </Stack>
      )}
    </InfoCard>
  )
}
