// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Firmware, as tabs: Status (`/firmware`, what is updating and what did),
 * Library (what can be sent), Update (send it) and Config (the tuning every
 * update starts with). Each tab has its own URL; an app mounts this page at
 * `/firmware/:tab?`.
 *
 * The Update tab's draft is held here, so a look at another tab (Config, to
 * change the tuning) does not lose it. A finished multicast update's
 * send-again arrives with its targets and nodes in the navigation's state,
 * and the draft starts from them.
 *
 * The page reads the gateway's target list once and hands it to every tab:
 * the kinds the Update tab offers, and the words and order every tab names
 * them by. The tabs wait for it; when the gateway cannot give it, the page
 * says so and the tabs name each kind by its id.
 */

import type { ReactElement } from 'react'
import { Skeleton, Stack } from '@mantine/core'
import {
  IconActivity,
  IconAdjustments,
  IconPackage,
  IconUpload,
  type Icon,
} from '@tabler/icons-react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'

import { PageHeading } from '../../../shared/ui/page-heading'
import { PageTabs } from '../../../shared/ui/page-tabs'
import { errorWords } from '../api/firmware-api'
import { useServedTargets } from '../api/firmware-updates.queries'
import { ConfigTab } from './config-tab'
import { ErrorNote, firmwarePaths } from './firmware-parts'
import { LibraryTab } from './library-tab'
import { StatusTab } from './status-tab'
import type { SendAgain } from '../model/update-view'
import { EMPTY_DRAFT, UpdateTab, draftFor, useUpdateDraft } from './update-tab'

type TabValue = 'status' | 'library' | 'update' | 'config'

const TABS: readonly {
  readonly value: TabValue
  readonly label: string
  readonly icon: Icon
  readonly path: string
}[] = [
  {
    value: 'status',
    label: 'Status',
    icon: IconActivity,
    path: firmwarePaths.overview,
  },
  {
    value: 'library',
    label: 'Library',
    icon: IconPackage,
    path: firmwarePaths.library,
  },
  {
    value: 'update',
    label: 'Update',
    icon: IconUpload,
    path: firmwarePaths.newUpdate,
  },
  {
    value: 'config',
    label: 'Config',
    icon: IconAdjustments,
    path: firmwarePaths.config,
  },
]

export function FirmwarePage(): ReactElement {
  const { tab = 'status' } = useParams()
  const navigate = useNavigate()
  const again = (useLocation().state as { sendAgain?: SendAgain } | null)
    ?.sendAgain
  const draft = useUpdateDraft(again ? draftFor(again) : EMPTY_DRAFT)
  const servedQuery = useServedTargets()
  const served = servedQuery.data ?? []
  const current = TABS.find(t => t.value === tab)
  if (!current) return <Navigate to={firmwarePaths.overview} replace />

  return (
    <Stack gap="md">
      <PageHeading title="Firmware" />
      <PageTabs
        tabs={TABS}
        value={current.value}
        onChange={next => {
          const target = TABS.find(t => t.value === next)
          if (target) navigate(target.path)
        }}
        gap={0}
        iconsOnPhone={false}
      >
        {servedQuery.error && current.value !== 'config' && (
          <ErrorNote title="The gateway could not list what its nodes take firmware for">
            {errorWords(servedQuery.error)}
          </ErrorNote>
        )}
        {servedQuery.isPending && current.value !== 'config' ? (
          <Skeleton h={120} radius="sm" mt="md" />
        ) : (
          <>
            {current.value === 'status' && <StatusTab served={served} />}
            {current.value === 'library' && <LibraryTab served={served} />}
            {current.value === 'update' && (
              <UpdateTab draft={draft} served={served} />
            )}
          </>
        )}
        {current.value === 'config' && <ConfigTab />}
      </PageTabs>
    </Stack>
  )
}
