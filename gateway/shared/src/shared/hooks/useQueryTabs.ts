// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'

/** Minimal structural tab — `PageHeaderTab` (and richer tab configs) satisfy it. */
export interface QueryTab {
  value: string
}

export interface UseQueryTabsOptions {
  /** Query-string key. Defaults to `tab` (→ `?tab=operations`). */
  param?: string
}

/**
 * Query-param sibling of {@link useUrlTabs}: bridges `?tab=`-based tab routing to
 * PageHeader's controlled tab API. Where `useUrlTabs` reads/writes a URL PATH
 * segment (`/on-guard/settings`), this reads/writes a SEARCH param
 * (`/g/ridgeline-b?tab=settings`) — the addressing the console's flat detail
 * URLs use, which keeps tabs inside the `/g/:slug` and `/sites/:id` shapes
 * rather than extending them with path sub-segments.
 *
 * - The active tab is validated against `tabs`; an unknown/absent value falls
 *   back to the first tab (the default), so a hand-typed `?tab=bogus` renders
 *   the overview rather than a blank panel.
 * - The default tab is written as the ABSENCE of the param (the query is
 *   dropped), so the canonical URL for the landing tab stays clean (`/g/x`, not
 *   `/g/x?tab=overview`).
 * - Tab changes `replace` history (a tab switch is not a new back-stack entry),
 *   matching `useUrlTabs`' navigation semantics and the two detail containers'
 *   prior `navigate(..., { replace: true })` behaviour.
 *
 * @example
 * const { activeTab, onTabChange } = useQueryTabs(PAGE_TABS)
 * <PageLayout header={{ tabs, activeTab, onTabChange, ... }}>
 */
export function useQueryTabs<T extends QueryTab>(
  tabs: readonly T[],
  options: UseQueryTabsOptions = {}
): { activeTab: string; onTabChange: (value: string) => void } {
  const param = options.param ?? 'tab'
  const [searchParams, setSearchParams] = useSearchParams()

  const defaultTab = tabs[0]?.value ?? ''
  const raw = searchParams.get(param)
  const activeTab =
    raw !== null && tabs.some(t => t.value === raw) ? raw : defaultTab

  const onTabChange = useCallback(
    (value: string) => {
      setSearchParams(
        prev => {
          const next = new URLSearchParams(prev)
          if (value === defaultTab) next.delete(param)
          else next.set(param, value)
          return next
        },
        { replace: true }
      )
    },
    [setSearchParams, param, defaultTab]
  )

  return { activeTab, onTabChange }
}
