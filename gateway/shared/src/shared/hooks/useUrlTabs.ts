// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import type { PageHeaderTab } from '../../atoms/page-header'

/**
 * Bridges URL-based tab routing to PageHeader's controlled tab API.
 *
 * Reads the active tab from the URL path segment after basePath,
 * and navigates on tab change.
 *
 * @example
 * const { activeTab, onTabChange } = useUrlTabs('/on-guard', ON_GUARD_TABS)
 * <PageLayout header={{ tabs, activeTab, onTabChange, ... }}>
 */
export function useUrlTabs(basePath: string, tabs: readonly PageHeaderTab[]) {
  const location = useLocation()
  const navigate = useNavigate()

  // Extract current tab from URL path
  const pathSegments = location.pathname
    .replace(basePath, '')
    .split('/')
    .filter(Boolean)
  const activeTab = pathSegments[0] || tabs[0]?.value || ''

  const onTabChange = useCallback(
    (value: string) => {
      navigate(`${basePath}/${value}`, { state: location.state })
    },
    [basePath, navigate, location.state]
  )

  return { activeTab, onTabChange }
}
