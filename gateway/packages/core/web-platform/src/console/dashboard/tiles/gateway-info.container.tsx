// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import {
  useGatewaySettings,
  useSystemVersion,
} from '../../../entities/settings'
import { useGatewayStatus } from '../../../shared/lib'
import { GatewayInfoCard } from './GatewayInfoCard'
import { toGatewayInfoViewModel } from './gateway-info.vm'

const EMPTY = toGatewayInfoViewModel(undefined, undefined)

/**
 * Gateway identity card. Status drives the card; the version is opportunistic
 * (rendered when present, silently omitted if its own request fails) so a
 * version hiccup never blanks the identity.
 */
export function GatewayInfoCardContainer(): ReactElement {
  const statusQuery = useGatewayStatus()
  const versionQuery = useSystemVersion()
  const notes = useGatewaySettings().data?.siteNotes

  return matchQueryStatus(statusQuery, {
    pending: () => <GatewayInfoCard vm={EMPTY} loading />,
    error: () => (
      <GatewayInfoCard
        vm={toGatewayInfoViewModel(undefined, versionQuery.data, notes)}
      />
    ),
    success: status => (
      <GatewayInfoCard
        vm={toGatewayInfoViewModel(status, versionQuery.data, notes)}
      />
    ),
  })
}
