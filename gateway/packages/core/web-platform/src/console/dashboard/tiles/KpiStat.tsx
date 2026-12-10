// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Anchor } from '@mantine/core'
import type { Icon } from '@tabler/icons-react'
import { Link } from 'react-router-dom'
import { StatCard } from '@iot/ui/atoms'
import { TONE_COLOR } from '../../ui/tones'
import type { KpiVm } from './fleet-kpis.vm'

export interface KpiStatProps {
  readonly vm: KpiVm
  readonly icon: Icon
  readonly loading?: boolean
}

/**
 * Presentational Tier-1 KPI tile: a shared `StatCard` driven by a `KpiVm`. The
 * tone colours both the icon tile and the hero value (colour + icon + label,
 * ISA-101), so a tile reads as what it reports: red while something is wrong,
 * green when all is well, a quiet grey tile when there is nothing to report.
 * VM-only, so every KPI (alarms, devices, tags, rollouts) renders through this
 * one tile, and its tones can be exercised from props alone with no backend.
 */
export function KpiStat({ vm, icon, loading }: KpiStatProps): ReactElement {
  const toneColor = TONE_COLOR[vm.tone]
  // A sub-line with a destination is a link to the devices it counts.
  const description =
    vm.description && vm.descriptionTo ? (
      <Anchor
        component={Link}
        to={vm.descriptionTo}
        size="xs"
        underline="always"
      >
        {vm.description}
      </Anchor>
    ) : (
      vm.description
    )
  return (
    <StatCard
      value={vm.value}
      label={vm.label}
      icon={icon}
      loading={loading ?? false}
      {...(toneColor
        ? { iconColor: toneColor, valueColor: toneColor }
        : { iconColor: 'gray', iconVariant: 'light' as const })}
      {...(description ? { description } : {})}
    />
  )
}
