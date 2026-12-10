// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Sidebar nav-badge slot mechanism.
 *
 * The core, entity-free half of the sidebar badges: `shared/ui` keeps ONLY this
 * registry and imports no pack's entity. A pack contributes its badges here at
 * composition (e.g. a pack registers a status badge on its own section and a
 * data-source badge on another); a rail reads them back by nav path.
 *
 * Two slots per pack-owned nav item:
 *   - an EXPANDED badge component (self-contained — it fetches its own
 *     BE-computed view model), rendered as the NavLink `rightSection`;
 *   - a COLLAPSED-mode tooltip suffix, supplied by a single pack hook so the
 *     narrow icon-only sidebar can append e.g. "Pumps (2 faulted)".
 *
 * One slot belongs to the app rather than a nav item: the HEADER, a block drawn
 * above the rail's first link (an app's way back to a page that frames the
 * console, for example).
 *
 * Registration happens at app boot (before the sidebar first renders), so a
 * lookup is always populated by the time the rail renders. A no-pack
 * app simply gets no badges (empty registry, no-op suffix hook) and no header.
 */
import type { ComponentType } from 'react'

/** Collapsed-mode tooltip suffixes keyed by nav path (`null` = no suffix). */
export type NavCollapsedSuffixes = Readonly<Record<string, string | null>>

// Expanded-mode badge pill components, keyed by nav path.
const badges = new Map<string, ComponentType>()

/** Register the expanded-mode badge pill for a nav path (last registration wins). */
export function registerNavBadge(path: string, Badge: ComponentType): void {
  badges.set(path, Badge)
}

/** The expanded-mode badge component for a nav path, or `undefined` if none. */
export function getNavBadge(path: string): ComponentType | undefined {
  return badges.get(path)
}

// The collapsed-suffix source — a no-op until a pack registers one. Swapped once
// at composition (before first render), so the hook order stays stable.
let collapsedSuffixSource: () => NavCollapsedSuffixes = () => ({})

/** Register the hook that supplies collapsed-mode tooltip suffixes. */
export function registerNavCollapsedSuffixHook(
  hook: () => NavCollapsedSuffixes
): void {
  collapsedSuffixSource = hook
}

/**
 * Read the collapsed-mode tooltip suffixes for the current render. Delegates to
 * the registered pack hook (which reads a live view model); the default returns
 * an empty map, so an unregistered sidebar shows bare section labels.
 */
export function useNavCollapsedSuffixes(): NavCollapsedSuffixes {
  return collapsedSuffixSource()
}

/** What the sidebar header is told: whether the rail is in its icon-only form. */
export interface NavHeaderProps {
  collapsed: boolean
}

// The block above the rail's first link; none until an app registers one.
let navHeader: ComponentType<NavHeaderProps> | undefined

/**
 * Register the block drawn above the rail's first link (last registration
 * wins). It draws its own divider, and renders nothing when it has nothing to
 * show.
 */
export function registerNavHeader(Header: ComponentType<NavHeaderProps>): void {
  navHeader = Header
}

/** The registered sidebar header, or `undefined` if none. */
export function getNavHeader(): ComponentType<NavHeaderProps> | undefined {
  return navHeader
}
