// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Navigation Context
 *
 * Provides utilities for passing navigation context via React Router's
 * location.state. This enables dynamic breadcrumb trails and sidebar
 * section highlighting based on where the user navigated from.
 *
 * Usage:
 * - Pass context when navigating: `navigate('/path', { state: buildNavContext(...) })`
 * - Read context in target page: `const { breadcrumbs, fromSection } = useNavigationContext()`
 */

import { useLocation } from 'react-router-dom'

/** A single breadcrumb entry with a display label and route path. */
export interface BreadcrumbItem {
  label: string
  to: string
}

/** Navigation context passed via location.state for breadcrumbs and sidebar highlighting. */
export interface NavigationContext {
  breadcrumbs: BreadcrumbItem[]
  fromSection: string
}

/**
 * Default context when no navigation state is present.
 *
 * Exported so a link component with no context of its own can still stamp the
 * list's URL state onto *something* — a generic "Site List" crumb that returns
 * to the right query string beats a correct label that discards the operator's
 * filters.
 */
export const DEFAULT_CONTEXT: NavigationContext = {
  breadcrumbs: [{ label: 'Site List', to: '/assets' }],
  fromSection: '/assets',
}

/**
 * Type guard to validate that a value conforms to the NavigationContext shape.
 */
function isNavigationContext(value: unknown): value is NavigationContext {
  if (typeof value !== 'object' || value === null) return false

  const obj = value as Record<string, unknown>

  if (typeof obj.fromSection !== 'string') return false
  if (!Array.isArray(obj.breadcrumbs)) return false

  return obj.breadcrumbs.every(
    (item: unknown) =>
      typeof item === 'object' &&
      item !== null &&
      typeof (item as Record<string, unknown>).label === 'string' &&
      typeof (item as Record<string, unknown>).to === 'string'
  )
}

/**
 * Read navigation context from React Router's location.state.
 *
 * Returns the NavigationContext if present and valid in location.state,
 * otherwise falls back to DEFAULT_CONTEXT.
 *
 * @returns The current navigation context for breadcrumbs and sidebar highlighting
 */
export function useNavigationContext(): NavigationContext {
  const location = useLocation()
  const state: unknown = location.state

  if (isNavigationContext(state)) {
    return state
  }

  return DEFAULT_CONTEXT
}

/**
 * Build a NavigationContext object for passing via React Router's navigate state.
 *
 * @param fromSection - The sidebar section path the user is navigating from
 * @param breadcrumbs - The breadcrumb trail to display on the target page
 * @returns A NavigationContext ready to pass as location.state
 */
export function buildNavContext(
  fromSection: string,
  breadcrumbs: BreadcrumbItem[]
): NavigationContext {
  return { breadcrumbs, fromSection }
}

/**
 * Return a copy of `context` whose deepest breadcrumb carries `search` — the
 * query string of the list page being left. The list keeps its filter / sort /
 * search / page state in the URL, so appending it makes the detail page's Back
 * button (and the deepest breadcrumb) restore the list exactly as the user
 * left it rather than resetting to the default view. Only the
 * deepest crumb gets it — ancestor crumbs are other pages whose params these
 * are not.
 *
 * Call this at the point of leaving the list (link render / navigate click),
 * where `useLocation().search` still reflects the list's state. No-ops on an
 * empty search string or a crumb that already carries a query string.
 */
export function withListState(
  context: NavigationContext,
  search: string
): NavigationContext {
  if (!search || search === '?') return context
  const crumbs = context.breadcrumbs
  const deepest = crumbs[crumbs.length - 1]
  if (!deepest || deepest.to.includes('?')) return context
  return {
    ...context,
    breadcrumbs: [
      ...crumbs.slice(0, -1),
      { ...deepest, to: `${deepest.to}${search}` },
    ],
  }
}

/**
 * Derive the "Back" target from a breadcrumb trail.
 *
 * "Back" returns to the page the user came from — the immediate parent, which is
 * the LAST breadcrumb (the deepest ancestor). The current device name is rendered
 * separately and is not part of this array. A single-element trail (e.g. Site Map,
 * Site List) is unaffected because its last element is its only element; a
 * multi-level trail (e.g. [Firmware, Rollouts]) returns the subtab the user was
 * on (/firmware/rollouts) rather than the section root (/firmware).
 *
 * Falls back to the Site List root for an empty trail (defensive —
 * useNavigationContext always supplies a non-empty DEFAULT_CONTEXT trail).
 */
export function deriveBackTarget(breadcrumbs: BreadcrumbItem[]): string {
  return breadcrumbs[breadcrumbs.length - 1]?.to ?? '/assets'
}
