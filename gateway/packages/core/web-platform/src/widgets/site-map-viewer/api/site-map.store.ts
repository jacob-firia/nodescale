// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Site Map Store
 *
 * Zustand store for managing site map state.
 *
 * The view toggles the operator sets from the map's layers drawer are persisted to
 * localStorage (see `partialize` at the bottom of this file); everything else
 * here is per-visit and deliberately not saved.
 */

import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { LatLngBounds } from 'leaflet'

import { MAP_DEFAULTS, TIMING } from '../model/site-map.constants'
import { DEFAULT_MAP_FILTERS, type MapFilters } from '../model/site-map.types'
import { toggleMeshLayer } from '../model/site-map.mesh-layers.rules'

// ============================================================================
// Types
// ============================================================================

type MapMode = 'view' | 'repositioning' | 'overlay-positioning'

interface MapView {
  center: { lat: number; lng: number }
  zoom: number
  bounds: [[number, number], [number, number]] | null
  animate: boolean
}

interface OverlayData {
  id?: string
  url: string
  bounds: [[number, number], [number, number]]
  opacity: number
}

interface Repositioning {
  isActive: boolean
  /** What is being dragged: a device (`nodeId`) or the gateway. */
  target: 'node' | 'gateway' | null
  nodeId: string | null
  currentDragPosition: { lat: number; lng: number } | null
}

const NOT_REPOSITIONING: Repositioning = {
  isActive: false,
  target: null,
  nodeId: null,
  currentDragPosition: null,
}

interface ViewportBounds {
  north: number
  south: number
  east: number
  west: number
}

interface SiteMapState {
  mapView: MapView
  viewportBounds: ViewportBounds | null
  gateway: { lat: number; lng: number } | null
  gatewayReady: boolean
  selectedNodeId: string | null
  highlightedNodeId: string | null
  highlightTimer: ReturnType<typeof setTimeout> | null
  repositioning: Repositioning
  overlay: OverlayData | null
  originalOverlayBounds: [[number, number], [number, number]] | null
  mapType: 'street' | 'satellite'
  /**
   * Dot mode: every device drawn as a small uniform dot. Deliberately
   * a state of its own rather than a zoom threshold — at a hundred nodes the
   * operator wants the whole field readable at whatever zoom they are already
   * at, and a threshold would take the choice away from them.
   */
  dotModeEnabled: boolean
  meshOverlayVisible: boolean
  /**
   * On a gateway running two meshes, the radios whose links are switched off
   * while the overlay is on: the overlay draws Wi-SUN, Thread, or both (see
   * `model/site-map.mesh-layers.rules`). Persisted with the overlay switch; a
   * radio that is not running is simply never drawn.
   */
  hiddenMeshes: readonly string[]
  /**
   * The operator's own choice for the asset-tag layer, and the only thing the
   * toolbar button writes or persistence stores. Embedded previews that need
   * the layer raise `assetTagsForceCount` instead — see below.
   */
  assetTagsVisible: boolean
  /**
   * How many embedded, non-interactive map previews currently require the
   * asset-tag layer. Ephemeral, and deliberately outside `partialize`: a
   * preview's need is a fact about what is on screen right now, never about
   * what the operator chose, so it must not reach localStorage.
   *
   * A count rather than a boolean, because a boolean cannot answer "is anyone
   * still using this?" — with two previews mounted, the first to unmount would
   * switch the layer off underneath the second, and the second would then
   * restore an "on" the operator never asked for. The count also survives
   * StrictMode's mount/unmount/mount effect cycle without special-casing.
   *
   * Read `selectAssetTagsRendered` rather than this field directly.
   */
  assetTagsForceCount: number
  /**
   * The operator's latest GPS fix, fed by an always-on geolocation watch
   * while the map is open (null until a fix arrives, or when permission is
   * denied / the origin is insecure). The My location button greys out on null
   * and centers the map on the fix otherwise.
   */
  userLocation: { lat: number; lng: number; accuracy: number } | null
  devicePanelOpen: boolean
  /** The gateway's panel; open only while no device's is. */
  gatewayPanelOpen: boolean
  filters: MapFilters
}

interface SiteMapActions {
  setMapView: (
    center: { lat: number; lng: number },
    zoom: number,
    animate?: boolean
  ) => void
  fitBounds: (
    bounds: [[number, number], [number, number]],
    animate?: boolean
  ) => void
  updateViewportBounds: (bounds: ViewportBounds) => void
  setGateway: (gateway: { lat: number; lng: number }) => void
  /**
   * Open the map at a site with no stored location: no gateway marker, and
   * the view on `center` (the devices) or, when nothing has a position, the
   * whole world. There is no stand-in gateway point.
   */
  setNoGateway: (center: { lat: number; lng: number } | null) => void
  /**
   * The gateway's stored position changed (someone dragged it on the map): move the
   * marker without moving the view, which `setGateway` re-centres.
   */
  moveGateway: (gateway: { lat: number; lng: number }) => void
  setGatewayReady: (ready: boolean) => void
  centerOnGateway: () => void
  selectNode: (id: string | null) => void
  /** Open the gateway's panel, closing any device's. */
  selectGateway: () => void
  setGatewayPanelOpen: (open: boolean) => void
  centerOnNode: (lat: number, lng: number, animate?: boolean) => void
  setHighlightedNode: (nodeId: string) => void
  clearHighlightedNode: () => void
  startRepositioning: (
    nodeId: string,
    initialPosition: { lat: number; lng: number }
  ) => void
  /** Make the gateway's marker draggable, to move the site's location. */
  startGatewayRepositioning: (initialPosition: {
    lat: number
    lng: number
  }) => void
  cancelRepositioning: () => void
  updateDragPosition: (lat: number, lng: number) => void
  confirmRepositioning: () => {
    nodeId: string
    lat: number
    lng: number
  } | null
  setOverlay: (
    url: string,
    bounds: [[number, number], [number, number]],
    opacity?: number,
    id?: string
  ) => void
  removeOverlay: () => void
  updateOverlayOpacity: (opacity: number) => void
  updateOverlayBounds: (
    bounds: [[number, number], [number, number]] | LatLngBounds
  ) => void
  startOverlayPositioning: () => void
  cancelOverlayPositioning: () => void
  saveOverlayPositioning: () => void
  setMapType: (type: 'street' | 'satellite') => void
  toggleMapType: () => void
  toggleDotMode: () => void
  setDevicePanelOpen: (open: boolean) => void
  toggleMeshOverlay: () => void
  /**
   * Turn one mesh's links on or off; `radios` is the gateway's running meshes
   * (null on a one-mesh gateway, whose single tile passes radio null).
   */
  toggleMeshLayer: (
    radio: string | null,
    radios: readonly string[] | null
  ) => void
  toggleAssetTags: () => void
  setAssetTagsVisible: (visible: boolean) => void
  /** Claim the asset-tag layer for an embedded preview. Pair with release. */
  acquireAssetTagsForce: () => void
  /** Give up one preview's claim on the asset-tag layer. */
  releaseAssetTagsForce: () => void
  setUserLocation: (
    fix: { lat: number; lng: number; accuracy: number } | null
  ) => void
  setFilters: (filters: Partial<MapFilters>) => void
  /** Every filter back to showing every device. */
  resetFilters: () => void
  getMapMode: () => MapMode
  reset: () => void
}

type SiteMapStore = SiteMapState & SiteMapActions

const initialState: SiteMapState = {
  mapView: {
    center: { lat: 0, lng: 0 },
    zoom: MAP_DEFAULTS.INITIAL_ZOOM,
    bounds: null,
    animate: false,
  },
  viewportBounds: null,
  gateway: null,
  gatewayReady: false,
  selectedNodeId: null,
  highlightedNodeId: null,
  highlightTimer: null,
  repositioning: NOT_REPOSITIONING,
  overlay: null,
  originalOverlayBounds: null,
  mapType: 'street',
  dotModeEnabled: false,
  meshOverlayVisible: false,
  hiddenMeshes: [],
  assetTagsVisible: false,
  assetTagsForceCount: 0,
  userLocation: null,
  devicePanelOpen: false,
  gatewayPanelOpen: false,
  filters: DEFAULT_MAP_FILTERS,
}

/** The middle of the inhabited world, for a map with nothing to open on. */
const WORLD_CENTER = { lat: 20, lng: 0 } as const

function boundsToArray(
  bounds: [[number, number], [number, number]] | LatLngBounds
): [[number, number], [number, number]] {
  if (Array.isArray(bounds)) return bounds
  return [
    [bounds.getSouth(), bounds.getWest()],
    [bounds.getNorth(), bounds.getEast()],
  ]
}

export const useSiteMapStore = create<SiteMapStore>()(
  persist(
    (set, get) => ({
      ...initialState,

      setMapView: (center, zoom, animate = true) => {
        set({ mapView: { center, zoom, bounds: null, animate } })
      },

      fitBounds: (bounds, animate = true) => {
        set(s => ({ mapView: { ...s.mapView, bounds, animate } }))
      },

      updateViewportBounds: bounds => set({ viewportBounds: bounds }),

      setGateway: gateway => {
        set(s => ({
          gateway,
          mapView: { ...s.mapView, center: gateway, animate: true },
          gatewayReady: true,
        }))
      },

      setNoGateway: center => {
        set({
          gateway: null,
          gatewayReady: true,
          mapView: center
            ? {
                center,
                zoom: MAP_DEFAULTS.GATEWAY_ZOOM,
                bounds: null,
                animate: false,
              }
            : {
                center: WORLD_CENTER,
                zoom: MAP_DEFAULTS.MIN_ZOOM,
                bounds: null,
                animate: false,
              },
        })
      },

      moveGateway: gateway => set({ gateway }),

      setGatewayReady: ready => set({ gatewayReady: ready }),

      centerOnGateway: () => {
        const { gateway } = get()
        if (gateway) {
          set({
            mapView: {
              center: gateway,
              zoom: MAP_DEFAULTS.GATEWAY_ZOOM,
              bounds: null,
              animate: true,
            },
          })
        }
      },

      selectNode: id => {
        set({
          selectedNodeId: id,
          devicePanelOpen: id !== null,
          gatewayPanelOpen: false,
        })
      },

      selectGateway: () => {
        set({
          gatewayPanelOpen: true,
          devicePanelOpen: false,
          selectedNodeId: null,
        })
      },

      setGatewayPanelOpen: open => set({ gatewayPanelOpen: open }),

      centerOnNode: (lat, lng, animate = true) => {
        set({
          mapView: {
            center: { lat, lng },
            zoom: MAP_DEFAULTS.DETAIL_ZOOM,
            bounds: null,
            animate,
          },
        })
      },

      setHighlightedNode: nodeId => {
        const { highlightTimer } = get()
        if (highlightTimer) clearTimeout(highlightTimer)
        const timer = setTimeout(
          () => get().clearHighlightedNode(),
          TIMING.HIGHLIGHT_DURATION_MS
        )
        set({ highlightedNodeId: nodeId, highlightTimer: timer })
      },

      clearHighlightedNode: () => {
        const { highlightTimer } = get()
        if (highlightTimer) clearTimeout(highlightTimer)
        set({ highlightedNodeId: null, highlightTimer: null })
      },

      startRepositioning: (nodeId, initialPosition) => {
        set({
          repositioning: {
            isActive: true,
            target: 'node',
            nodeId,
            currentDragPosition: initialPosition,
          },
          devicePanelOpen: false,
          gatewayPanelOpen: false,
          selectedNodeId: null,
        })
      },

      startGatewayRepositioning: initialPosition => {
        set({
          repositioning: {
            isActive: true,
            target: 'gateway',
            nodeId: null,
            currentDragPosition: initialPosition,
          },
          devicePanelOpen: false,
          gatewayPanelOpen: false,
          selectedNodeId: null,
        })
      },

      cancelRepositioning: () => {
        set({ repositioning: NOT_REPOSITIONING })
      },

      updateDragPosition: (lat, lng) => {
        set(s => ({
          repositioning: {
            ...s.repositioning,
            currentDragPosition: { lat, lng },
          },
        }))
      },

      confirmRepositioning: () => {
        const { repositioning } = get()
        if (
          !repositioning.isActive ||
          !repositioning.nodeId ||
          !repositioning.currentDragPosition
        ) {
          return null
        }
        const result = {
          nodeId: repositioning.nodeId,
          lat: repositioning.currentDragPosition.lat,
          lng: repositioning.currentDragPosition.lng,
        }
        set({ repositioning: NOT_REPOSITIONING })
        return result
      },

      setOverlay: (url, bounds, opacity = 70, id) => {
        const overlayData: OverlayData = { url, bounds, opacity }
        if (id !== undefined) overlayData.id = id
        set({ overlay: overlayData })
      },

      removeOverlay: () => set({ overlay: null, originalOverlayBounds: null }),

      updateOverlayOpacity: opacity => {
        set(s => ({ overlay: s.overlay ? { ...s.overlay, opacity } : null }))
      },

      updateOverlayBounds: bounds => {
        const arrayBounds = boundsToArray(bounds)
        set(s => ({
          overlay: s.overlay ? { ...s.overlay, bounds: arrayBounds } : null,
        }))
      },

      startOverlayPositioning: () => {
        const { overlay } = get()
        if (overlay) {
          set({ originalOverlayBounds: overlay.bounds })
        }
      },

      cancelOverlayPositioning: () => {
        const { overlay, originalOverlayBounds } = get()
        if (overlay && originalOverlayBounds) {
          set({
            overlay: { ...overlay, bounds: originalOverlayBounds },
            originalOverlayBounds: null,
          })
        } else {
          set({ originalOverlayBounds: null })
        }
      },

      saveOverlayPositioning: () => set({ originalOverlayBounds: null }),

      toggleMeshOverlay: () =>
        set(s => ({ meshOverlayVisible: !s.meshOverlayVisible })),
      toggleMeshLayer: (radio, radios) =>
        set(s => toggleMeshLayer(s, radio, radios)),

      toggleAssetTags: () =>
        set(s => ({ assetTagsVisible: !s.assetTagsVisible })),
      setAssetTagsVisible: visible => set({ assetTagsVisible: visible }),

      acquireAssetTagsForce: () =>
        set(s => ({ assetTagsForceCount: s.assetTagsForceCount + 1 })),
      // Clamped at zero so an extra release — a double-invoked cleanup, a
      // release with no matching acquire — cannot drive the count negative and
      // leave a later acquire unable to reach 1.
      releaseAssetTagsForce: () =>
        set(s => ({
          assetTagsForceCount: Math.max(0, s.assetTagsForceCount - 1),
        })),

      setUserLocation: fix => set({ userLocation: fix }),

      setMapType: type => set({ mapType: type }),
      toggleMapType: () =>
        set(s => ({
          mapType: s.mapType === 'street' ? 'satellite' : 'street',
        })),

      toggleDotMode: () => set(s => ({ dotModeEnabled: !s.dotModeEnabled })),

      setDevicePanelOpen: open => {
        set({ devicePanelOpen: open })
        if (!open) set({ selectedNodeId: null })
      },

      setFilters: filters =>
        set(s => ({ filters: { ...s.filters, ...filters } })),
      resetFilters: () => set({ filters: DEFAULT_MAP_FILTERS }),

      getMapMode: () => {
        const { repositioning, originalOverlayBounds } = get()
        if (repositioning.isActive) return 'repositioning'
        if (originalOverlayBounds !== null) return 'overlay-positioning'
        return 'view'
      },

      reset: () => {
        const { highlightTimer } = get()
        if (highlightTimer) clearTimeout(highlightTimer)
        set(initialState)
      },
    }),
    {
      name: 'iot-site-map-preferences',
      /**
       * Stamped so a later shape change has something to migrate from. Without
       * a version, a payload written by an older build is indistinguishable
       * from a current one, so a renamed field or a retired `mapType` value
       * would rehydrate and stick with no way to correct it. Bump this and add
       * a `migrate` when the shape below changes.
       *
       * Adding it is non-destructive: the middleware only treats a stored
       * version as mismatched when it is a number, and payloads written before
       * this line carry none, so they load unchanged and are re-stamped on the
       * next write.
       */
      version: 1,
      /**
       * Only the operator's view toggles are saved. Everything else in
       * this store describes the current visit, not a preference: `mapView`
       * and `viewportBounds` would restore a viewport from a different
       * session, `highlightTimer` is a live setTimeout handle that means
       * nothing once the page is gone, and the panel/selection/repositioning
       * fields would reopen UI the operator already dismissed.
       */
      partialize: s => ({
        dotModeEnabled: s.dotModeEnabled,
        mapType: s.mapType,
        meshOverlayVisible: s.meshOverlayVisible,
        hiddenMeshes: s.hiddenMeshes,
        assetTagsVisible: s.assetTagsVisible,
      }),
    }
  )
)

/**
 * Whether the asset-tag marker layer should be drawn right now: either the
 * operator turned it on, or an embedded preview currently requires it.
 *
 * Every renderer of the layer reads this. The toolbar button deliberately does
 * not — a toggle button reports the state it owns, so that it always describes
 * what pressing it will do.
 */
export const selectAssetTagsRendered = (s: SiteMapStore): boolean =>
  s.assetTagsVisible || s.assetTagsForceCount > 0
