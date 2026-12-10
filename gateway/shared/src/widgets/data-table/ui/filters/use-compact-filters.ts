// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useMediaQuery } from '@mantine/hooks'

/**
 * Up to a tablet's width the table's filters fold into one Filters button
 * (search, pager and the button); wider, each filter is a select of its own.
 * Copy that tells someone where a filter is reads this, so it names the
 * control that is actually on screen.
 */
export const COMPACT_FILTERS_QUERY = '(max-width: 48em)'

export function useCompactFilters(): boolean {
  return useMediaQuery(COMPACT_FILTERS_QUERY) ?? false
}
