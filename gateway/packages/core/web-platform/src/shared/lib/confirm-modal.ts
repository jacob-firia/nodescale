// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Confirm Modal Utility
 *
 * Thin wrapper around @mantine/modals for consistent confirmation dialogs.
 * Gives every confirmation one declarative API.
 */

import type { ReactNode } from 'react'
import { modals } from '@mantine/modals'

export interface ConfirmModalOptions {
  title: string
  /** A sentence, or richer content — a warning block above the sentence, say. */
  message: ReactNode
  confirmLabel?: string
  cancelLabel?: string
  variant?: 'danger' | 'warning' | 'info'
  onConfirm: () => void | Promise<void>
  onCancel?: () => void
  /**
   * Called on ALL dismiss paths: confirm, cancel button, Escape, click-outside.
   *
   * Mantine's `onCancel` only fires from the Cancel button. The modals reducer
   * calls `modal.props.onClose?.()` on every CLOSE action, so this is the
   * reliable way to run cleanup regardless of how the modal is dismissed.
   */
  onClose?: () => void
}

/**
 * Opens a confirmation modal dialog.
 *
 * @example
 * openConfirmModal({
 *   title: 'Delete Overlay',
 *   message: 'Delete this overlay? This cannot be undone.',
 *   variant: 'danger',
 *   confirmLabel: 'Delete',
 *   onConfirm: () => deleteOverlay(),
 * })
 */
export function openConfirmModal({
  title,
  message,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  variant = 'info',
  onConfirm,
  onCancel,
  onClose,
}: ConfirmModalOptions): void {
  const confirmColor =
    variant === 'danger' ? 'red' : variant === 'warning' ? 'yellow' : undefined

  modals.openConfirmModal({
    title,
    children: message,
    labels: { confirm: confirmLabel, cancel: cancelLabel },
    confirmProps: { color: confirmColor },
    onConfirm,
    onCancel,
    onClose,
    centered: true,
  })
}
