// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site list's navigation context.
 *
 * Every route that can navigate to a device detail page hands the destination
 * a breadcrumb trail, and the deepest crumb is what the detail page's Back
 * button returns to. `withListState` stamps the list's query string onto that
 * crumb at the moment of leaving, which is how filter / sort / search / page
 * state survives a drill-in.
 *
 * A module constant rather than a `useMemo` per consumer: the trail is static,
 * and two consumers (the name-link column and the aside panel) need the *same*
 * object so the two ways into a device produce the same Back target.
 */

import { buildNavContext } from '../../../shared/lib/navigation-context'

export const SITE_LIST_NAV_CONTEXT = buildNavContext('/assets', [
  { label: 'Site List', to: '/assets' },
])
