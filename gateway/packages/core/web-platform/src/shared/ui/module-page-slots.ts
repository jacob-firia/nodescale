// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Module page slot mechanism: the routes and left-rail entries packs add.
 *
 * The twin of `settings-section-slots`: `shared/ui` keeps only the registry, so
 * each gateway web app can mount a pack's pages and list them in its rail
 * without importing the pack. `composeWebPack` fills it from `WebPack.routes`
 * and `WebPack.navSections`; an app with no pack that contributes a page gets
 * empty lists, and its router and rail are exactly its own.
 *
 * A nav item whose path the app already shows in its own rail is not a page:
 * it is the pack decorating that entry (a badge, through `nav-badge-slots`),
 * so the app passes its own paths and those items are left out here.
 *
 * Registration happens at app boot, before the router is built and before the
 * rail first renders.
 */
import type { RouteObject } from 'react-router-dom'

import type {
  NavContext,
  NavSection,
  NavSectionItem,
} from '../../device-registry/contract'

const routesByPack = new Map<string, readonly RouteObject[]>()
const sections: NavSection[] = []

/**
 * Register a pack's routes. Idempotent by pack id: registering again replaces
 * the pack's previous routes rather than mounting them twice.
 */
export function registerModuleRoutes(
  packId: string,
  routes: readonly RouteObject[]
): void {
  if (routes.length === 0) routesByPack.delete(packId)
  else routesByPack.set(packId, routes)
}

/**
 * Every registered pack route, in registration order, for an app router to
 * mount inside its signed-in layout.
 */
export function getModuleRoutes(): RouteObject[] {
  return [...routesByPack.values()].flat()
}

/**
 * Register a pack-contributed nav section. Idempotent by `id`, as settings
 * sections are.
 */
export function registerModuleNavSection(section: NavSection): void {
  const existing = sections.findIndex(s => s.id === section.id)
  if (existing === -1) sections.push(section)
  else sections[existing] = section
}

/**
 * Whether any registered item has a `visibleWhen`. The rail reads the mesh
 * configuration only then, so an app with no such item asks the gateway
 * nothing new.
 */
export function hasConditionalModuleNavItems(): boolean {
  return sections.some(s => s.items.some(i => i.visibleWhen !== undefined))
}

/** What decides whether a module item shows, besides gateway state. */
export interface ModuleNavFilter {
  /** Paths the app's own rail shows; module items on these paths are left out. */
  readonly ownPaths: readonly string[]
  /** Whether this is a development build, which `devOnly` items need. */
  readonly isDev: boolean
}

/**
 * The module sections to draw for this gateway, in `order` then registration
 * order, each holding only its visible items. A section with none is dropped.
 */
export function visibleModuleNavSections(
  context: NavContext,
  filter: ModuleNavFilter
): readonly NavSection[] {
  const own = new Set(filter.ownPaths)
  const shows = (item: NavSectionItem): boolean =>
    !own.has(item.path) &&
    (filter.isDev || !item.devOnly) &&
    (item.visibleWhen?.(context) ?? true)
  return sections
    .map((section, index) => ({ section, index }))
    .sort(
      (a, b) =>
        (a.section.order ?? 0) - (b.section.order ?? 0) || a.index - b.index
    )
    .map(({ section }) => ({ ...section, items: section.items.filter(shows) }))
    .filter(section => section.items.length > 0)
}

/** Test seam: drops every registration. */
export function clearModulePages(): void {
  routesByPack.clear()
  sections.length = 0
}
