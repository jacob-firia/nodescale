// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Dashboard tile slot mechanism — the twin of `settings-section-slots`.
 *
 * The dashboard's grids are generic (KPIs, context summaries, system detail);
 * which tiles fill them is a product question. `shared/ui` keeps only the
 * registry, so `pages/dashboard` renders a pack's tiles without importing the
 * pack, and a no-pack app gets the core tiles alone.
 *
 * Tiles join a named region rather than creating one — a pack adds to a grid,
 * it does not restructure the page.
 *
 * Registration happens at app boot, before the dashboard route can render.
 */
import type { DashboardTile } from '../../device-registry/contract'

const tiles: DashboardTile[] = []

/**
 * Register a pack-contributed dashboard tile.
 *
 * Idempotent by `id` — re-registering replaces the previous entry in place
 * rather than duplicating it, so the eager and lazy composition paths can both
 * run without the dashboard rendering a tile twice.
 */
export function registerDashboardTile(tile: DashboardTile): void {
  const existing = tiles.findIndex(t => t.id === tile.id)
  if (existing === -1) tiles.push(tile)
  else tiles[existing] = tile
}

/** Registered tiles for a region, in `order` then registration order. */
export function getDashboardTiles(region?: string): readonly DashboardTile[] {
  return tiles
    .filter(t => t.region === region)
    .sort((a, b) => (a.order ?? 0) - (b.order ?? 0))
}

/** Test seam — drops every registration. */
export function clearDashboardTiles(): void {
  tiles.length = 0
}
