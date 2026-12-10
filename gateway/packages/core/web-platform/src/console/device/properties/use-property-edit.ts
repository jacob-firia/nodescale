// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useInlineRowEdit } from '@iot/ui/shared/hooks'
import { useCan } from '../../../shared/hooks/use-can'
import { ROLE_REFUSAL } from '../../../shared/lib/roles'
import { ApiError } from '../../../shared/lib'
import { usePropertySaveGuard } from '../../../shared/ui/property-save-guard-slots'

import type {
  PropertySchema,
  PropertyValueInfo,
} from '../../../shared/api/generated/types.gen'
import {
  propertiesKeys,
  useForceRead,
  useSetProperty,
} from './properties.queries'
import {
  derivePropertyAccess,
  editDisabledReason,
  editQueuedReason,
  formatPropertyValue,
  normalizeEditValue,
  toEditInitialValue,
  toSetPropertyOutcome,
  type EditValue,
} from './properties.rules'

/** A failed write in the gateway's own words (a range refusal names the range). */
function failureWords(error: unknown): string | undefined {
  if (error instanceof ApiError) return error.detail
  return error instanceof Error ? error.message : undefined
}

interface UsePropertyEditArgs {
  readonly deviceId: string
  readonly featureSet: string
  readonly property: PropertySchema
  readonly value: PropertyValueInfo | undefined
  readonly isOnline: boolean
  /** Runs after a write the gateway accepted, beside the values' own re-read. */
  readonly onSaved?: () => void
}

/**
 * Everything one property row (or, on a phone, card) needs: its formatted
 * values, whether and why it can be edited, the inline edit state machine, and
 * the force-read of a volatile property. Composed on `useInlineRowEdit` from
 * `@iot/ui`: a save that throws keeps the editor open so the operator can
 * correct it, which is why a refused write throws after its toast.
 *
 * A pack that knows writing a property needs a question first (a confirm, a
 * warning) guards its feature set (`WebPack.propertySaveGuards`): the save
 * runs through the guard's wrapper, from the Properties and Settings tabs
 * alike. The guard never blocks the edit itself.
 */
export function usePropertyEdit({
  deviceId,
  featureSet,
  property,
  value,
  isOnline,
  onSaved,
}: UsePropertyEditArgs) {
  const queryClient = useQueryClient()
  const setProperty = useSetProperty(deviceId, featureSet, property.name)
  const forceRead = useForceRead(deviceId, featureSet, property.name)
  const { isVolatile } = derivePropertyAccess(property.access)
  const canWrite = useCan(
    'PATCH /api/v1/nodes/{node_id}/advanced/properties/{feature_set}/{property_name}'
  )
  const canForceRead = useCan('POST /api/v1/nodes/{node_id}/force-read')

  const refreshValues = useCallback(
    () =>
      void queryClient.invalidateQueries({
        queryKey: propertiesKeys.values(deviceId),
      }),
    [queryClient, deviceId]
  )

  const edit = useInlineRowEdit<EditValue>({
    initialValue: () => toEditInitialValue(value, property.propType),
    onSave: async next => {
      let response
      try {
        response = await setProperty.mutateAsync(
          normalizeEditValue(next, property.propType)
        )
      } catch (error) {
        toast.error(`Failed to set ${property.name}`, {
          description: failureWords(error),
        })
        throw error
      }
      const outcome = toSetPropertyOutcome(
        response,
        property.name,
        property.access
      )
      if (!outcome.ok) {
        toast.error(`Failed to set ${property.name}`, {
          description: outcome.message,
        })
        throw new Error(outcome.message)
      }
      toast.success(outcome.message)
      refreshValues()
      onSaved?.()
    },
  })

  const { handleCancel: cancelEdit } = edit
  const { reset: resetSetProperty } = setProperty
  // Cancel also clears a failed save's inline error.
  const handleCancel = useCallback(() => {
    cancelEdit()
    resetSetProperty()
  }, [cancelEdit, resetSetProperty])

  // useInlineRowEdit rethrows a failed save so the editor stays open; the toast
  // has already told the operator, so the rejection stops here.
  const { handleSave: saveEdit } = edit
  const saveWrapper = usePropertySaveGuard(
    featureSet,
    deviceId,
    property.name,
    value?.reported
  )
  const handleSave = useCallback(() => {
    const save = () => void saveEdit().catch(() => undefined)
    if (saveWrapper === null) save()
    else saveWrapper(save)
  }, [saveEdit, saveWrapper])

  const handleForceRead = useCallback(() => {
    forceRead.mutate(undefined, {
      onSuccess: () => {
        toast.success(`Refreshing ${property.name}, value updates on next poll`)
        refreshValues()
      },
      onError: error =>
        toast.error(`Failed to refresh ${property.name}`, {
          description: error.message,
        }),
    })
  }, [forceRead, property.name, refreshValues])

  return {
    editing: edit.editing,
    editValue: edit.editValue,
    setEditValue: edit.setEditValue,
    isSaving: setProperty.isPending,
    saveError: setProperty.error ? (failureWords(setProperty.error) ?? null) : null,
    handleStartEdit: edit.handleStartEdit,
    handleCancel,
    handleSave,
    isVolatile,
    isForceReading: forceRead.isPending,
    canForceRead,
    handleForceRead,
    /** The reported value as text, or null when there is none. */
    reported: formatPropertyValue(value?.reported, featureSet, property),
    /** The target as text, or null when none was set. */
    desired: formatPropertyValue(value?.desired, featureSet, property),
    canWrite,
    // A read-only property says so whoever looks; a writable one the role
    // cannot write says that.
    disabledReason:
      property.isWritable && !canWrite
        ? ROLE_REFUSAL
        : editDisabledReason(property, isOnline),
    queuedReason: editQueuedReason(property.access, isOnline),
  }
}

export type PropertyEditState = ReturnType<typeof usePropertyEdit>
