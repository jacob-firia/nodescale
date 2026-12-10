// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Suspense, type ReactElement } from 'react'
import { SimpleGrid, Stack } from '@mantine/core'
import { IconApps, IconLayoutDashboard } from '@tabler/icons-react'
import { useSearchParams } from 'react-router-dom'
import { PageHeading } from '../../shared/ui/page-heading'
import { usePageTitle } from '../../shared/hooks'
import { PageTabs } from '../../shared/ui/page-tabs'
import { getDashboardTiles } from '../../shared/ui/dashboard-tile-slots'
import { InfoCard } from '@iot/ui/atoms'
import {
  ActiveRolloutsKpi,
  AlarmsKpi,
  DevicesOnlineKpi,
  FirmwareRolloutCardContainer,
  GatewayInfoCardContainer,
  NetworkStatusCardContainer,
  SystemHealthCardContainer,
  TagPresenceCardContainer,
  TagsPresentKpi,
} from './tiles'
import classes from './dashboard.page.module.css'

/**
 * The dashboard: the gateway's own tiles, and the tiles the composed packs
 * add (`WebPack.dashboardTiles`). Progressive disclosure (ISA-101): glance
 * KPIs, then context, then detail. Every core tile reads a core API surface.
 *
 * Two tabs: General, the platform's own (the gateway, its meshes and network,
 * asset tags, firmware), and Applications, what the devices' applications
 * report. A pack's tile joins General's `kpi`, `context` or `detail` row, or
 * the `applications` tab, after the core's tiles; the Applications tab shows
 * only while some pack adds to it. The tab is in the URL
 * (`?tab=applications`), so a link or a reload keeps it.
 */
const GENERAL_TAB = {
  value: 'general',
  label: 'General',
  icon: IconLayoutDashboard,
} as const
const APPLICATIONS_TAB = {
  value: 'applications',
  label: 'Applications',
  icon: IconApps,
} as const

/** The tiles packs add to one region, after the core's own. */
function PackTiles({ region }: { readonly region: string }): ReactElement {
  return (
    <>
      {getDashboardTiles(region).map(({ id, component: Tile }) => (
        <Suspense key={id} fallback={<InfoCard loading />}>
          <Tile />
        </Suspense>
      ))}
    </>
  )
}

export function DashboardPage(): ReactElement {
  const [params, setParams] = useSearchParams()
  const hasApplications = getDashboardTiles('applications').length > 0
  const tab =
    hasApplications && params.get('tab') === 'applications'
      ? 'applications'
      : 'general'
  usePageTitle('Dashboard')

  return (
    <Stack gap="lg">
      <PageHeading title="Dashboard" />
      <PageTabs
        tabs={
          hasApplications ? [GENERAL_TAB, APPLICATIONS_TAB] : [GENERAL_TAB]
        }
        value={tab}
        onChange={next =>
          setParams(next === 'applications' ? { tab: next } : {}, {
            replace: true,
          })
        }
      >
        {tab === 'general' ? <GeneralTab /> : <ApplicationsTab />}
      </PageTabs>
    </Stack>
  )
}

function GeneralTab(): ReactElement {
  return (
    <Stack gap="lg">
      {/* Tier 1 — glance KPIs (top-left = F-pattern prime zone), two by two
          on a phone so all four show above the fold. */}
      <SimpleGrid
        cols={{ base: 2, lg: 4 }}
        spacing={{ base: 'md', xs: 'lg' }}
        verticalSpacing={{ base: 'md', xs: 'lg' }}
      >
        <AlarmsKpi />
        <DevicesOnlineKpi />
        <TagsPresentKpi />
        <ActiveRolloutsKpi />
        <PackTiles region="kpi" />
      </SimpleGrid>

      {/* Tier 2 — the gateway: its identity, its meshes, its network. */}
      <SimpleGrid cols={{ base: 1, md: 3 }} spacing="lg">
        <GatewayInfoCardContainer />
        <SystemHealthCardContainer />
        <NetworkStatusCardContainer />
        <PackTiles region="context" />
      </SimpleGrid>

      {/* Tier 3 — what it tracks and delivers: asset tags (two columns wide,
          its list runs in two), firmware rollouts. Each card as tall as its
          content, so a short one does not stretch to the tall one's height. */}
      <SimpleGrid
        cols={{ base: 1, md: 3 }}
        spacing="lg"
        style={{ alignItems: 'start' }}
      >
        <div className={classes['wide']}>
          <TagPresenceCardContainer />
        </div>
        {/* Wrapped: a card fills its grid cell (height 100%), and in a grid
            that resolves against the row, not the content. */}
        <div>
          <FirmwareRolloutCardContainer />
        </div>
        <PackTiles region="detail" />
      </SimpleGrid>
    </Stack>
  )
}

function ApplicationsTab(): ReactElement {
  return (
    <SimpleGrid cols={{ base: 1, md: 3 }} spacing="lg">
      <PackTiles region="applications" />
    </SimpleGrid>
  )
}
