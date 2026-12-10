// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The map's base layer: a setting each product's web app supplies, and none by default.
 *
 * With no base layer the site map draws its nodes on a plain grid and asks no
 * host but the gateway for anything, which is what a site with no internet
 * needs. A public tile service also sets terms for who may use it and how
 * (OpenStreetMap's tile policy, for one, forbids bulk and offline use), and
 * only the operator of a deployment can agree to them. So the framework names
 * no tile server: a product that has one wraps its app in
 * `MapTileLayersProvider` with its layers, and the map, its layer controls
 * and every other map in the console use them.
 *
 * A browser does not let a page set a request's User-Agent, so a tile request
 * names the console by its Referer instead: the layers are drawn with
 * `TILE_REFERRER_POLICY`, which sends the console's origin and nothing more.
 */

import { createContext, useContext, type ReactNode } from 'react'

/** One base layer. */
export interface TileConfig {
  readonly url: string
  readonly attribution: string
  /** The deepest zoom this provider has tiles for, when short of the default. */
  readonly maxNativeZoom?: number
  /** Place names drawn over the base tiles, for a base that has none. */
  readonly labelsUrl?: string
}

/** A product's base layers: a street map for each color scheme, and imagery if it has one. */
export interface MapTileLayers {
  readonly street: { readonly light: TileConfig; readonly dark: TileConfig }
  /** Without it the map offers no Street/Satellite choice. */
  readonly satellite?: TileConfig
}

/** The Referer a tile request carries: the console's origin, never its path. */
export const TILE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

const MapTileLayersContext = createContext<MapTileLayers | null>(null)

export function MapTileLayersProvider({
  layers,
  children,
}: {
  readonly layers: MapTileLayers
  readonly children: ReactNode
}): ReactNode {
  return (
    <MapTileLayersContext.Provider value={layers}>
      {children}
    </MapTileLayersContext.Provider>
  )
}

/** The product's base layers, or null when it supplies none (the default). */
export function useMapTileLayers(): MapTileLayers | null {
  return useContext(MapTileLayersContext)
}
