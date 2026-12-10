// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import { useHostNetwork } from '../../../widgets/site-settings'
import { NetworkStatusCard } from './NetworkStatusCard'
import { toLanRows } from './network-status.vm'

/** Network card: the host's LAN from `/system/network`. */
export function NetworkStatusCardContainer(): ReactElement {
  const query = useHostNetwork()
  return matchQueryStatus(query, {
    pending: () => <NetworkStatusCard lan={[]} loading />,
    error: () => <NetworkStatusCard lan={[]} />,
    success: host => <NetworkStatusCard lan={toLanRows(host)} />,
  })
}
