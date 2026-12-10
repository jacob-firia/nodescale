// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useRowSelection Hook
 *
 * Manages row selection state for DataTable.
 */

import { useCallback, useMemo, useState } from 'react'

interface UseRowSelectionOptions<T> {
  /** Data items to select from */
  data: T[]
  /** Function to get unique row ID */
  getRowId: (row: T) => string
  /** Selection mode: 'single' for radio buttons, 'multi' for checkboxes */
  mode?: 'single' | 'multi' | undefined
  /** Controlled selected IDs (multi-select) */
  selectedIds?: Set<string> | undefined
  /** Callback when selection changes (multi-select) */
  onSelectionChange?: ((ids: Set<string>) => void) | undefined
  /** Currently selected row ID (single-select) */
  selectedId?: string | null | undefined
  /** Callback when selected row changes (single-select) */
  onSelectedIdChange?: ((id: string | null) => void) | undefined
}

interface UseRowSelectionResult {
  /** Currently selected row IDs */
  selectedIds: Set<string>
  /** Whether all visible rows are selected */
  isAllSelected: boolean
  /** Whether some (but not all) visible rows are selected */
  isPartiallySelected: boolean
  /** Toggle selection for a single row */
  toggleRow: (rowId: string) => void
  /** Toggle selection for all visible rows */
  toggleAll: () => void
  /** Clear all selections */
  clearSelection: () => void
  /** Select specific rows */
  selectRows: (rowIds: string[]) => void
  /** Check if a specific row is selected */
  isSelected: (rowId: string) => boolean
}

/**
 * Hook for managing row selection state.
 *
 * Supports both controlled and uncontrolled modes.
 */
export function useRowSelection<T>({
  data,
  getRowId,
  mode,
  selectedIds: controlledSelectedIds,
  onSelectionChange,
  selectedId,
  onSelectedIdChange,
}: UseRowSelectionOptions<T>): UseRowSelectionResult {
  // Internal state for uncontrolled mode
  const [internalSelectedIds, setInternalSelectedIds] = useState<Set<string>>(new Set())

  // Use controlled state if provided, otherwise use internal state
  const selectedIds = controlledSelectedIds ?? internalSelectedIds

  // Update function that handles both controlled and uncontrolled modes
  const updateSelection = useCallback(
    (newIds: Set<string>) => {
      if (onSelectionChange) {
        onSelectionChange(newIds)
      }
      if (controlledSelectedIds === undefined) {
        setInternalSelectedIds(newIds)
      }
    },
    [onSelectionChange, controlledSelectedIds]
  )

  // Derive current selected ID for single-select mode
  const currentSelectedId = useMemo(() => {
    if (selectedId !== undefined) return selectedId
    // Fallback: first item of selectedIds
    const first = selectedIds.values().next()
    return first.done ? null : first.value
  }, [selectedId, selectedIds])

  // Get all row IDs from current data
  const allRowIds = useMemo(() => data.map(getRowId), [data, getRowId])

  // Check if all visible rows are selected (always false for single-select)
  const isAllSelected = useMemo(() => {
    if (mode === 'single') return false
    if (allRowIds.length === 0) return false
    return allRowIds.every((id) => selectedIds.has(id))
  }, [mode, allRowIds, selectedIds])

  // Check if some rows are selected (always false for single-select)
  const isPartiallySelected = useMemo(() => {
    if (mode === 'single') return false
    if (allRowIds.length === 0) return false
    const selectedCount = allRowIds.filter((id) => selectedIds.has(id)).length
    return selectedCount > 0 && selectedCount < allRowIds.length
  }, [mode, allRowIds, selectedIds])

  const toggleRow = useCallback(
    (rowId: string) => {
      if (mode === 'single') {
        // Single-select: toggle the row (select or deselect)
        const isCurrentlySelected = currentSelectedId === rowId
        const newId = isCurrentlySelected ? null : rowId
        onSelectedIdChange?.(newId)
        // Also update internal Set for isSelected consistency
        updateSelection(newId ? new Set([newId]) : new Set())
      } else {
        // Multi-select: existing toggle behavior
        const newIds = new Set(selectedIds)
        if (newIds.has(rowId)) {
          newIds.delete(rowId)
        } else {
          newIds.add(rowId)
        }
        updateSelection(newIds)
      }
    },
    [mode, currentSelectedId, onSelectedIdChange, selectedIds, updateSelection]
  )

  const toggleAll = useCallback(() => {
    // No-op for single-select mode
    if (mode === 'single') return

    if (isAllSelected) {
      // Deselect all visible rows
      const newIds = new Set(selectedIds)
      allRowIds.forEach((id) => newIds.delete(id))
      updateSelection(newIds)
    } else {
      // Select all visible rows
      const newIds = new Set(selectedIds)
      allRowIds.forEach((id) => newIds.add(id))
      updateSelection(newIds)
    }
  }, [mode, isAllSelected, selectedIds, allRowIds, updateSelection])

  const clearSelection = useCallback(() => {
    if (mode === 'single') {
      onSelectedIdChange?.(null)
    }
    updateSelection(new Set())
  }, [mode, onSelectedIdChange, updateSelection])

  const selectRows = useCallback(
    (rowIds: string[]) => {
      if (mode === 'single') {
        // Single-select: only select the first item
        const firstId = rowIds[0] ?? null
        onSelectedIdChange?.(firstId)
        updateSelection(firstId ? new Set([firstId]) : new Set())
      } else {
        const newIds = new Set(selectedIds)
        rowIds.forEach((id) => newIds.add(id))
        updateSelection(newIds)
      }
    },
    [mode, onSelectedIdChange, selectedIds, updateSelection]
  )

  const isSelected = useCallback(
    (rowId: string) => {
      if (mode === 'single') {
        return currentSelectedId === rowId
      }
      return selectedIds.has(rowId)
    },
    [mode, currentSelectedId, selectedIds]
  )

  return {
    selectedIds,
    isAllSelected,
    isPartiallySelected,
    toggleRow,
    toggleAll,
    clearSelection,
    selectRows,
    isSelected,
  }
}
