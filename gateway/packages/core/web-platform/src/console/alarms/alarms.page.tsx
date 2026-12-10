// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The console's Alarms page: every alarm the gateway holds, from compiled
 * feature sets and from apps' alarm blocks alike, with acknowledgement where
 * the signed-in role allows it (the table gates its own controls). The table
 * sets its own inset, as the Site List's does, so the page runs to the edges
 * of the content area.
 */
import { useMemo, type ReactElement } from 'react'
import { AlarmsTable } from '../../widgets/alarm-table'
import { buildNavContext } from '../../shared/lib'
import { PageHeading } from '../../shared/ui/page-heading'
import { usePageTitle } from '../../shared/hooks'

import { PageBleed } from '../ui/page-bleed'

export function AlarmsPage(): ReactElement {
  usePageTitle('Alarms')
  const navContext = useMemo(
    () => buildNavContext('/alarms', [{ label: 'Alarms', to: '/alarms' }]),
    []
  )
  return (
    <PageBleed>
      <PageHeading title="Alarms" />
      <AlarmsTable navContext={navContext} />
    </PageBleed>
  )
}
