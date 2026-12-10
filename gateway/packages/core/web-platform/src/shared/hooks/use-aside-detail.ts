// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Manages aside detail panel lifecycle: open on row click, cleanup on unmount.
 *
 * Composes with useAsideStore to handle the common pattern of:
 * 1. Track selected item ID
 * 2. Open aside with content on row click
 * 3. Automatically reset aside on unmount
 */

import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useAsideStore } from '../../app/stores/aside-store'

interface UseAsideDetailOptions<TItem> {
  /** Extract a unique ID from the item (used for selectedId tracking). */
  readonly getId: (item: TItem) => string
  /** Extract a title from the item (displayed in the aside header). */
  readonly getTitle: (item: TItem) => string
  /** Render the aside panel content for a given item. Wrap in useCallback for stability. */
  readonly renderContent: (item: TItem) => ReactNode
  /** Aside panel width in pixels. Default: 384 */
  readonly width?: number
  /** Extra cleanup to run on unmount (e.g. clear a Zustand store). Must be stable (useCallback). */
  readonly onCleanup?: () => void
}

interface UseAsideDetailResult<TItem> {
  /** ID of the currently selected item, or null. */
  readonly selectedId: string | null
  /** Pass as the row click handler — opens aside with the item's detail panel. */
  readonly handleRowClick: (item: TItem) => void
}

export function useAsideDetail<TItem>(
  options: UseAsideDetailOptions<TItem>
): UseAsideDetailResult<TItem> {
  const { getId, getTitle, renderContent, width = 384, onCleanup } = options
  const openAside = useAsideStore(s => s.openAside)
  const resetAside = useAsideStore(s => s.reset)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  useEffect(() => {
    return () => {
      resetAside()
      onCleanup?.()
    }
  }, [resetAside, onCleanup])

  const handleRowClick = useCallback(
    (item: TItem) => {
      const id = getId(item)
      setSelectedId(id)
      openAside({
        title: getTitle(item),
        content: renderContent(item),
        width,
      })
    },
    [getId, getTitle, renderContent, width, openAside]
  )

  return { selectedId, handleRowClick }
}
