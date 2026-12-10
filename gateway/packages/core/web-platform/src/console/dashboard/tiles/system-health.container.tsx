// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import { useGatewayStatus } from '../../../shared/lib'
import { SystemHealthCard } from './SystemHealthCard'
import { toSystemHealthViewModel } from './system-health.vm'
import { toNetworkStatusViewModel } from './network-status.vm'

const EMPTY = toSystemHealthViewModel(undefined)

/**
 * Mesh Network card: aggregate poller/mesh health from `/gateway/status`, and
 * each radio's link from the same answer.
 */
export function SystemHealthCardContainer(): ReactElement {
  const query = useGatewayStatus()
  return matchQueryStatus(query, {
    pending: () => <SystemHealthCard vm={EMPTY} loading />,
    error: () => <SystemHealthCard vm={EMPTY} />,
    success: status => (
      <SystemHealthCard
        vm={toSystemHealthViewModel(status)}
        links={
          toNetworkStatusViewModel(status.networkStatus, status.meshes).services
        }
      />
    ),
  })
}
