// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { lazy, Suspense, type ReactElement } from 'react'
import { Skeleton } from '@mantine/core'
import { useLocation } from 'react-router-dom'
import { FullBleedLayout } from '@iot/ui/layouts'
import { PageHeading } from '../../shared/ui/page-heading'
import { usePageTitle } from '../../shared/hooks'
import { AssetsContainer } from '../../widgets/asset-list'
import { PageBleed } from '../ui/page-bleed'

const DeviceMap = lazy(() => import('./device-map'))

/**
 * The fleet, in two pages: the Site List (`/devices`) and the Site Map
 * (`/devices/map`), each its own page with its own item in the rail.
 *
 * The Site List is the platform's device list, the one every product's console
 * mounts: search, status, connection and type filters, sortable columns, each
 * device's primary value from its kind (a sensor's air temperature, say),
 * its battery and mesh signal, Identify, and uptime; cards below
 * the `sm` breakpoint. A row opens the device's summary in the side panel and
 * its name opens the device's page.
 */
export function DevicesPage(): ReactElement {
  const { pathname } = useLocation()
  const onMap = pathname.startsWith('/devices/map')
  usePageTitle(onMap ? 'Site Map' : 'Site List')
  if (onMap) {
    return (
      <PageBleed>
        <PageHeading title="Site Map" />
        <Suspense fallback={<Skeleton style={{ flex: 1 }} radius={0} />}>
          <DeviceMap />
        </Suspense>
      </PageBleed>
    )
  }
  return (
    <PageBleed>
      <PageHeading title="Site List" />
      <FullBleedLayout>
        <AssetsContainer hideBatteryWhenNoneReported showSetupStatus />
      </FullBleedLayout>
    </PageBleed>
  )
}
