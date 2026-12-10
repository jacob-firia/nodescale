// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import type { Icon } from '@tabler/icons-react'
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconDevices,
  IconDownload,
  IconTag,
} from '@tabler/icons-react'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import { useAlarmCounts } from '../../../entities/alarm'
import { useAssetTagList } from '../../../entities/asset-tag'
import { useDeviceViewModels } from '../../../entities/device'
import { useRollouts } from '../../../widgets/firmware-updates'
import { KpiStat } from './KpiStat'
import type { KpiVm } from './fleet-kpis.vm'
import {
  toActiveRolloutsKpi,
  toAlarmsKpi,
  toDevicesOnlineKpi,
  toTagsPresentKpi,
} from './fleet-kpis.vm'
import { DASHBOARD_TAGS } from './tag-presence.container'

/** Neutral placeholder shown while a KPI's source errors (settled, no data). */
function fallback(label: string): KpiVm {
  return { value: '—', label, description: 'Unavailable', tone: 'neutral' }
}

/** Nothing in alarm: a check, not a warning sign on a green tile. */
export function alarmsKpiIcon(vm: KpiVm): Icon {
  return vm.tone === 'normal' ? IconCircleCheck : IconAlertTriangle
}

export function AlarmsKpi(): ReactElement {
  const query = useAlarmCounts()
  return matchQueryStatus(query, {
    pending: () => (
      <KpiStat
        vm={fallback('Active Alarms')}
        icon={IconAlertTriangle}
        loading
      />
    ),
    error: () => (
      <KpiStat vm={fallback('Active Alarms')} icon={IconAlertTriangle} />
    ),
    success: counts => {
      const vm = toAlarmsKpi(counts)
      return <KpiStat vm={vm} icon={alarmsKpiIcon(vm)} />
    },
  })
}

export function DevicesOnlineKpi(): ReactElement {
  const query = useDeviceViewModels()
  return matchQueryStatus(query, {
    pending: () => (
      <KpiStat vm={fallback('Devices Online')} icon={IconDevices} loading />
    ),
    error: () => <KpiStat vm={fallback('Devices Online')} icon={IconDevices} />,
    success: devices => (
      <KpiStat vm={toDevicesOnlineKpi(devices)} icon={IconDevices} />
    ),
  })
}

export function TagsPresentKpi(): ReactElement {
  const query = useAssetTagList(DASHBOARD_TAGS)
  return matchQueryStatus(query, {
    pending: () => (
      <KpiStat vm={fallback('Asset Tags Present')} icon={IconTag} loading />
    ),
    error: () => <KpiStat vm={fallback('Asset Tags Present')} icon={IconTag} />,
    success: page => (
      <KpiStat vm={toTagsPresentKpi(page.items)} icon={IconTag} />
    ),
  })
}

export function ActiveRolloutsKpi(): ReactElement {
  const query = useRollouts()
  return matchQueryStatus(query, {
    pending: () => (
      <KpiStat vm={fallback('Active Rollouts')} icon={IconDownload} loading />
    ),
    error: () => (
      <KpiStat vm={fallback('Active Rollouts')} icon={IconDownload} />
    ),
    success: rollouts => (
      <KpiStat vm={toActiveRolloutsKpi(rollouts)} icon={IconDownload} />
    ),
  })
}
