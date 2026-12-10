// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The parent route a device-detail TAB test needs, and nothing else.
 *
 * A tab reads its device from `useOutletContext<DeviceContext>()`, so it cannot
 * render without a parent that supplies one. In the app that parent is
 * `DeviceDetailLayout` — but a test that mounts it also mounts the page header,
 * breadcrumbs, the tab strip and the freshness dot, none of which the tab's
 * assertions touch, and all of which the tab's own package may not be able to
 * import. That import is a coupling to the app's chrome, not to the contract
 * the tab actually depends on.
 *
 * This provides the contract alone: fetch the node named by `:id`, hand it
 * down as `{ device }`. It renders nothing until the fetch resolves, which is
 * what the layout does too — a tab that mounted with no device would crash on
 * the destructure rather than show a loading state.
 *
 * Use it as the parent `<Route element={…}>` when the subject is one tab:
 *
 *   harness.renderRoute(`/assets/devices/${deviceId}/installation`, (
 *     <Route path="/assets/devices/:id" element={<DeviceContextRoute />}>
 *       <Route path="installation" element={<InstallationTab />} />
 *     </Route>
 *   ))
 *
 * A test whose subject IS the layout — its tab gating, its header, its
 * breadcrumbs — should mount the real one instead.
 */

import { Outlet, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

// Relative, not `@/…`: consumers typecheck this package's source against their
// own `paths`, and this module is published API for them. Same reason as
// `app/compose-web-pack.ts`, and the rest of the package follows it.
import { fetchResource } from '../../lib/api-client'
import { zServedNodeDetail } from '../../api/served-schemas'
import { nodeKeys } from '../../../entities/node/api/node.keys'

export function DeviceContextRoute() {
  const { id } = useParams<{ id: string }>()
  const safeId = id ?? ''

  const { data: device } = useQuery({
    queryKey: nodeKeys.detail(safeId),
    queryFn: () => fetchResource(`/nodes/${safeId}`, zServedNodeDetail),
    enabled: safeId.length > 0,
  })

  if (!device) return null

  return <Outlet context={{ device }} />
}
