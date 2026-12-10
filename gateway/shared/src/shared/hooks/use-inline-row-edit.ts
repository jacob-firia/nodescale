// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  useCallback,
  useState,
  type Dispatch,
  type SetStateAction,
} from 'react'

export interface UseInlineRowEditArgs<T> {
  readonly initialValue: T | (() => T)
  readonly onSave: (value: T) => Promise<void> | void
}

export interface UseInlineRowEditReturn<T> {
  readonly editing: boolean
  readonly editValue: T
  readonly setEditValue: Dispatch<SetStateAction<T>>
  readonly isSaving: boolean
  readonly handleStartEdit: () => void
  readonly handleCancel: () => void
  readonly handleSave: () => Promise<void>
}

/**
 * Generic inline-row edit state machine.
 *
 * Idle -> startEdit -> editing -> save -> saving -> idle (on success)
 *                              -> cancel -> idle
 *
 * `initialValue` is re-read on every `handleStartEdit()` call — callers
 * should pass a live prop (e.g. TanStack Query data), not a snapshot, so
 * cancel/restart always reflects the freshest server state.
 *
 * `setEditValue` is the full React `Dispatch<SetStateAction<T>>` — prefer
 * the functional form (`prev => ({ ...prev, foo: bar })`) in consumer
 * callbacks to avoid stale-closure bugs across keystrokes.
 */
export function useInlineRowEdit<T>({
  initialValue,
  onSave,
}: UseInlineRowEditArgs<T>): UseInlineRowEditReturn<T> {
  const resolveInitial = useCallback(
    () =>
      typeof initialValue === 'function'
        ? (initialValue as () => T)()
        : initialValue,
    [initialValue]
  )
  const [editing, setEditing] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [editValue, setEditValue] = useState<T>(resolveInitial)

  const handleStartEdit = useCallback(() => {
    setEditValue(resolveInitial())
    setEditing(true)
  }, [resolveInitial])

  const handleCancel = useCallback(() => {
    setEditing(false)
  }, [])

  const handleSave = useCallback(async () => {
    setIsSaving(true)
    try {
      await onSave(editValue)
      setEditing(false)
    } finally {
      setIsSaving(false)
    }
  }, [editValue, onSave])

  return {
    editing,
    editValue,
    setEditValue,
    isSaving,
    handleStartEdit,
    handleCancel,
    handleSave,
  }
}
