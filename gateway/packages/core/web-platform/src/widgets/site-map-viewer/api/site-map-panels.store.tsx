// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useRef } from 'react'
import { useAsideStore } from '../../../app/stores/aside-store'
import { useSiteMapStore } from './site-map.store'
import type { NodeSummaryDomainEntry } from '../../../entities/node/model/node-summary.types'

/**
 * Keeps the selected device's panel, or the gateway's, and the app-shell aside
 * store in step.
 *
 * Those two are the only panels the aside carries, one at a time: filtering
 * and the overlay image open inside the map's layers drawer instead (see
 * `site-map-viewer-site-map-controls`).
 */
export function useSiteMapPanels(
  nodes: ReadonlyArray<NodeSummaryDomainEntry>,
  DevicePanelContent: React.ComponentType<{
    node: NodeSummaryDomainEntry
  }>,
  GatewayPanelContent: React.ComponentType
) {
  const { openAside, closeAside, reset: resetAside } = useAsideStore()

  const devicePanelOpen = useSiteMapStore(s => s.devicePanelOpen)
  const selectedNodeId = useSiteMapStore(s => s.selectedNodeId)
  const setDevicePanelOpen = useSiteMapStore(s => s.setDevicePanelOpen)
  const gatewayPanelOpen = useSiteMapStore(s => s.gatewayPanelOpen)
  const setGatewayPanelOpen = useSiteMapStore(s => s.setGatewayPanelOpen)

  // Clean up aside panel when leaving the page
  useEffect(() => {
    return () => {
      resetAside()
    }
  }, [resetAside])

  // Sync aside store close back to siteMapStore
  const asideOpen = useAsideStore(s => s.open)
  const prevAsideOpen = useRef(asideOpen)
  useEffect(() => {
    if (prevAsideOpen.current && !asideOpen) {
      if (devicePanelOpen) setDevicePanelOpen(false)
      if (gatewayPanelOpen) setGatewayPanelOpen(false)
    }
    prevAsideOpen.current = asideOpen
  }, [
    asideOpen,
    devicePanelOpen,
    setDevicePanelOpen,
    gatewayPanelOpen,
    setGatewayPanelOpen,
  ])

  // Get selected node for panel
  const selectedNode = selectedNodeId
    ? nodes.find(w => w.id === selectedNodeId)
    : undefined

  // Handle selected node disappearing
  useEffect(() => {
    if (selectedNodeId && nodes.length > 0 && !selectedNode) {
      setDevicePanelOpen(false)
    }
  }, [
    selectedNodeId,
    selectedNode,
    nodes.length,
    setDevicePanelOpen,
  ])

  // Sync the device or gateway panel state with aside store
  useEffect(() => {
    if (devicePanelOpen) {
      if (selectedNode) {
        openAside({
          title: selectedNode.name ?? 'Device Details',
          content: <DevicePanelContent node={selectedNode} />,
          width: 320,
        })
      }
    } else if (gatewayPanelOpen) {
      openAside({
        title: 'Gateway',
        content: <GatewayPanelContent />,
        width: 320,
      })
    } else {
      closeAside()
    }
  }, [
    devicePanelOpen,
    selectedNode,
    gatewayPanelOpen,
    openAside,
    closeAside,
    DevicePanelContent,
    GatewayPanelContent,
  ])

  return { devicePanelOpen, gatewayPanelOpen }
}
