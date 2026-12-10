// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { ActionIcon, Group, Tooltip } from '@mantine/core'
import { IconCheck, IconPencil, IconX } from '@tabler/icons-react'

export interface InlineEditActionsProps {
  readonly editing: boolean
  readonly isSaving: boolean
  readonly canEdit: boolean
  readonly disabledReason?: string
  /**
   * Tooltip text shown in read-mode when `canEdit=true` but the caller wants
   * to flag a caveat (e.g. "Device offline — change will apply on reconnect"
   * for an offline queue-eligible property). Falls back to `Edit ${entityName}`.
   */
  readonly enabledReason?: string
  readonly entityName: string
  readonly onStart: () => void
  readonly onSave: () => void
  readonly onCancel: () => void
}

/**
 * Pencil / Save+Cancel icon cluster for click-pencil inline-row editing.
 *
 * Pairs with `useInlineRowEdit` — wire `editing` / `isSaving` straight
 * through, and set `canEdit=false` + `disabledReason` when another row is
 * currently editing (one-row-editing-at-a-time coordination is the
 * caller's responsibility). For enabled-but-caveated states (e.g. offline
 * writes that queue for reconnect), pass `enabledReason` to override the
 * default pencil tooltip without disabling the button.
 *
 * `entityName` is interpolated into every aria-label (Edit / Save /
 * Cancel). Pass something row-unique (e.g. "Alarm Threshold for Cold Room A"
 * rather than bare "Alarm Threshold") when more than one of these can appear
 * on a page, otherwise screen-reader users will hear duplicate labels.
 */
export function InlineEditActions({
  editing,
  isSaving,
  canEdit,
  disabledReason,
  enabledReason,
  entityName,
  onStart,
  onSave,
  onCancel,
}: InlineEditActionsProps) {
  if (editing) {
    return (
      <Group gap={4}>
        <Tooltip label={`Save ${entityName}`}>
          <ActionIcon
            size="sm"
            color="green"
            loading={isSaving}
            onClick={onSave}
            aria-label={`Save ${entityName}`}
          >
            <IconCheck size={16} />
          </ActionIcon>
        </Tooltip>
        <Tooltip label="Cancel">
          <ActionIcon
            size="sm"
            variant="subtle"
            onClick={onCancel}
            aria-label={`Cancel ${entityName} edit`}
          >
            <IconX size={16} />
          </ActionIcon>
        </Tooltip>
      </Group>
    )
  }

  const tooltip = canEdit
    ? (enabledReason ?? `Edit ${entityName}`)
    : (disabledReason ?? `Edit ${entityName}`)

  return (
    <Tooltip label={tooltip}>
      <ActionIcon
        size="sm"
        variant="subtle"
        disabled={!canEdit}
        onClick={onStart}
        aria-label={`Edit ${entityName}`}
      >
        <IconPencil size={16} />
      </ActionIcon>
    </Tooltip>
  )
}
