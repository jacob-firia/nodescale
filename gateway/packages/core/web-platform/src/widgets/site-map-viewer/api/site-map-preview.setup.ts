// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Setup hook for embedding a non-interactive site-map preview elsewhere
 * (e.g. the Asset Tags Overview's Tier-2 preview tile, or a pack's overview
 * page map tile).
 *
 * Composes two side-effects required for `<MapContainer interactive={false}>`
 * to render meaningfully outside the live `/site-map` page:
 *
 *   1. `useSiteMapGatewaySync` — pulls gateway settings and seeds the
 *      site-map store's `gatewayReady` flag + map view center. Without
 *      this, MapContainer renders the loading skeleton forever.
 *
 *   2. A claim on the asset-tag layer — the preview's whole purpose is to
 *      show asset-tag positions, so the operator's toggle is irrelevant here.
 *
 * The claim is a counter (`assetTagsForceCount`), not a write to the
 * operator's `assetTagsVisible` preference. That preference is persisted to
 * localStorage, so writing it here would save a setting the operator never
 * chose — and there would be no way for them to tell it apart from one they
 * did. Saving and restoring the preference on unmount cannot avoid this: the
 * forced value hits storage the moment the preview mounts, and closing the tab
 * on a preview page skips the restore entirely.
 *
 * The site-map store is a module-level singleton, but the counter means any
 * number of previews may hold a claim at once, in any mount order.
 */

import { useEffect } from 'react'

import { useSiteMapStore } from './site-map.store'
import { useSiteMapGatewaySync } from './site-map-gateway.queries'
import type { NodeSummaryDomainEntry } from '../../../entities/node/model/node-summary.types'

export function useSiteMapPreviewSetup(
  nodes: ReadonlyArray<NodeSummaryDomainEntry>
): void {
  useSiteMapGatewaySync(nodes)

  const acquire = useSiteMapStore(s => s.acquireAssetTagsForce)
  const release = useSiteMapStore(s => s.releaseAssetTagsForce)

  useEffect(() => {
    acquire()
    return release
  }, [acquire, release])
}
