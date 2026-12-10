// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Button, Group, Modal, Stack, Text, useMatches } from '@mantine/core'

import { failureWords } from '../model/failure-words'

export interface ConfirmKeyChangeProps {
  readonly opened: boolean
  readonly title: string
  readonly body: string
  readonly confirmLabel: string
  /** A change that only takes away (turning the key off) is drawn in the danger colour. */
  readonly danger?: boolean
  readonly pending: boolean
  /** Why the last try failed; shown in the dialog, which stays open. */
  readonly error: unknown
  readonly fallback: string
  readonly onConfirm: () => void
  readonly onClose: () => void
}

/**
 * Asks before a change to the person's own key that stops the old one. A
 * failed call is shown here and the dialog stays open, so the page keeps
 * the key it had until the gateway says the change is made.
 */
export function ConfirmKeyChange({
  opened,
  title,
  body,
  confirmLabel,
  danger = false,
  pending,
  error,
  fallback,
  onConfirm,
  onClose,
}: ConfirmKeyChangeProps): ReactElement {
  // A phone stacks the buttons full width, the change first.
  const phone = useMatches({ base: true, sm: false })
  const confirm = (
    <Button
      onClick={onConfirm}
      loading={pending}
      color={danger ? 'red' : undefined}
      fullWidth={phone}
    >
      {confirmLabel}
    </Button>
  )
  const cancel = (
    <Button variant="subtle" onClick={onClose} disabled={pending} fullWidth={phone}>
      Cancel
    </Button>
  )
  return (
    <Modal
      opened={opened}
      onClose={pending ? () => undefined : onClose}
      title={title}
      centered
      closeButtonProps={{ 'aria-label': 'Close' }}
    >
      <Stack gap="lg">
        <Text size="sm">{body}</Text>
        {error != null && (
          <Text size="sm" c="red" role="alert">
            {failureWords(error, fallback)}
          </Text>
        )}
        {phone ? (
          <Stack gap="sm">
            {confirm}
            {cancel}
          </Stack>
        ) : (
          <Group justify="flex-end" gap="md">
            {cancel}
            {confirm}
          </Group>
        )}
      </Stack>
    </Modal>
  )
}
