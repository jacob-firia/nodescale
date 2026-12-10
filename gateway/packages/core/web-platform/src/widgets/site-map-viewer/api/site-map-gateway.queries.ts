// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useMemo, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useGatewaySettings } from '../../../entities/settings/api/settings.queries'
import { useSiteMapStore } from './site-map.store'
import { toFleetFrameViewModel } from '../model/site-map.presenters'
import type { NodeSummaryDomainEntry } from '../../../entities/node/model/node-summary.types'

/**
 * Syncs gateway position from settings and handles node URL parameter.
 *
 * A site whose location was never set has no gateway position, and gets
 * none: a filled-in point would draw the gateway at another site. The map
 * then opens on the devices that have positions, or on the whole world.
 */
/**
 * Where the map opens at a located site: on the gateway, at the gateway's
 * zoom, or framed to fit the gateway and every device with a position.
 */
export type SiteMapOpening = 'gateway' | 'fleet'

export function useSiteMapGatewaySync(
  nodes: ReadonlyArray<NodeSummaryDomainEntry>,
  openOn: SiteMapOpening = 'gateway'
) {
  const [searchParams] = useSearchParams()
  const { data: gatewaySettings, isError: settingsFailed } =
    useGatewaySettings()

  const gatewayReady = useSiteMapStore(s => s.gatewayReady)
  const gateway = useSiteMapStore(s => s.gateway)
  const setGateway = useSiteMapStore(s => s.setGateway)
  const setNoGateway = useSiteMapStore(s => s.setNoGateway)
  const fitBounds = useSiteMapStore(s => s.fitBounds)
  const centerOnNode = useSiteMapStore(s => s.centerOnNode)
  const setHighlightedNode = useSiteMapStore(s => s.setHighlightedNode)
  const selectNode = useSiteMapStore(s => s.selectNode)

  const fleetBounds = useMemo(
    () => toFleetFrameViewModel(nodes).bounds,
    [nodes]
  )
  // Whether an unlocated site's view has been put on its devices yet.
  const framedFleet = useRef(false)
  // Whether a located site opening on its fleet has been framed yet.
  const framedSite = useRef(false)

  const lat = gatewaySettings?.gatewayLat
  const lng = gatewaySettings?.gatewayLng
  const located = lat != null && lng != null
  const settled = gatewaySettings !== undefined || settingsFailed

  // Sync gateway position from settings. The first position opens the map on
  // the gateway; a later one (the gateway moved on the map) only moves the
  // marker, so the view the operator is looking at stays put.
  useEffect(() => {
    if (lat == null || lng == null) return
    const { gateway: shown, moveGateway } = useSiteMapStore.getState()
    if (shown === null) setGateway({ lat, lng })
    else moveGateway({ lat, lng })
  }, [lat, lng, setGateway])

  // An unlocated site opens once its settings are known, on its devices.
  useEffect(() => {
    if (located || !settled || gatewayReady) return
    framedFleet.current = fleetBounds !== null
    setNoGateway(
      fleetBounds && {
        lat: (fleetBounds[0][0] + fleetBounds[1][0]) / 2,
        lng: (fleetBounds[0][1] + fleetBounds[1][1]) / 2,
      }
    )
  }, [located, settled, gatewayReady, fleetBounds, setNoGateway])

  // Devices whose positions arrive after an unlocated site's map opened on
  // the world: frame them once, as soon as they are known.
  useEffect(() => {
    if (!gatewayReady || gateway !== null) return
    if (framedFleet.current || fleetBounds === null) return
    framedFleet.current = true
    fitBounds(
      [
        [fleetBounds[0][0], fleetBounds[0][1]],
        [fleetBounds[1][0], fleetBounds[1][1]],
      ],
      false
    )
  }, [gatewayReady, gateway, fleetBounds, fitBounds])

  // A located site that opens on its fleet: once the gateway and the devices'
  // positions are known, frame them all, without animating (the view is the
  // page's first). Once only, so that the operator's view stays theirs; a
  // link to one device (?node=) opens on that device instead.
  useEffect(() => {
    if (openOn !== 'fleet' || framedSite.current) return
    if (gateway === null || fleetBounds === null) return
    framedSite.current = true
    if (searchParams.get('node')) return
    fitBounds(
      [
        [
          Math.min(fleetBounds[0][0], gateway.lat),
          Math.min(fleetBounds[0][1], gateway.lng),
        ],
        [
          Math.max(fleetBounds[1][0], gateway.lat),
          Math.max(fleetBounds[1][1], gateway.lng),
        ],
      ],
      false
    )
  }, [openOn, gateway, fleetBounds, searchParams, fitBounds])

  // Cleanup highlight timer on unmount
  useEffect(() => {
    return () => {
      useSiteMapStore.getState().clearHighlightedNode()
    }
  }, [])

  // Handle node query parameter: center on the device, pulse its
  // highlight, and open its detail panel. One-shot per param value — the
  // nodes array refreshes every poll and would otherwise re-center the
  // map and re-open a panel the operator has since closed.
  const handledNodeRef = useRef<string | null>(null)
  useEffect(() => {
    const nodeId = searchParams.get('node')
    if (nodeId && gatewayReady && nodes.length > 0) {
      if (handledNodeRef.current === nodeId) return
      const node = nodes.find(w => w.id === nodeId)
      if (!node) return
      if (node.lat === null || node.lng === null) return

      handledNodeRef.current = nodeId
      centerOnNode(node.lat, node.lng, false)
      setHighlightedNode(nodeId)
      selectNode(nodeId)
    }
  }, [
    searchParams,
    gatewayReady,
    nodes,
    centerOnNode,
    setHighlightedNode,
    selectNode,
  ])
}
