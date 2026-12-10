// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * ConfirmDialog — shared confirmation modal for destructive or important actions.
 *
 * Centered modal with configurable variant, confirm/cancel buttons, and loading state.
 * Goes fullscreen on mobile for better usability.
 *
 * `typedConfirmation` asks the user to type a value before the confirm
 * button is enabled — for an action that touches everything at once, such
 * as renaming the network. The match is exact (case, spaces and all): the
 * value is often a name where case matters, and typing it is how the user
 * checks it.
 */

import { useEffect, useState, type ReactNode } from 'react'
import { Modal, Button, Group, Text, TextInput } from '@mantine/core'
// A media query, not responsive props: fullScreen has no CSS equivalent; behavior change (conditional portal rendering)
import { useMediaQuery } from '@mantine/hooks'

export interface ConfirmDialogProps {
  readonly opened: boolean
  readonly onClose: () => void
  readonly onConfirm: () => void
  readonly title: string
  readonly children: ReactNode
  readonly confirmLabel?: string
  readonly cancelLabel?: string
  readonly variant?: 'primary' | 'success' | 'danger' | 'warning'
  readonly loading?: boolean
  /** Text the user must type, exactly, before the confirm button is enabled. */
  readonly typedConfirmation?: string
}

const VARIANT_COLORS: Record<string, string | undefined> = {
  primary: undefined,
  success: 'green',
  danger: 'red',
  warning: 'yellow',
}

const MONOSPACE = {
  input: { fontFamily: 'var(--mantine-font-family-monospace)' },
}

export function ConfirmDialog({
  opened,
  onClose,
  onConfirm,
  title,
  children,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  variant = 'primary',
  loading = false,
  typedConfirmation,
}: ConfirmDialogProps): ReactNode {
  const isMobile = useMediaQuery('(max-width: 48em)')
  const [typed, setTyped] = useState('')

  // Every opening starts from an empty field, so a match typed for an
  // earlier opening never confirms this one.
  useEffect(() => {
    if (opened) setTyped('')
  }, [opened])

  const confirmable =
    typedConfirmation === undefined || typed === typedConfirmation

  const handleConfirm = () => {
    if (!loading && confirmable) {
      onConfirm()
    }
  }

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={title}
      centered
      fullScreen={isMobile}
      closeButtonProps={{ 'aria-label': 'Close' }}
    >
      <Text mb="md" component="div">
        {children}
      </Text>
      {typedConfirmation !== undefined && (
        <TextInput
          mb="md"
          label={
            <>
              Type{' '}
              <Text span ff="monospace" inherit>
                {typedConfirmation}
              </Text>{' '}
              to confirm
            </>
          }
          value={typed}
          onChange={event => setTyped(event.currentTarget.value)}
          autoComplete="off"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          styles={MONOSPACE}
        />
      )}
      <Group justify="flex-end" gap="sm">
        <Button
          type="button"
          variant="default"
          onClick={onClose}
          disabled={loading}
        >
          {cancelLabel}
        </Button>
        <Button
          type="button"
          variant="filled"
          color={VARIANT_COLORS[variant]}
          onClick={handleConfirm}
          loading={loading}
          disabled={!confirmable}
        >
          {confirmLabel}
        </Button>
      </Group>
    </Modal>
  )
}
