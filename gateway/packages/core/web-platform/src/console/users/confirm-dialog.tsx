// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Alert, Button, Group, Stack, Text } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'

import type { Refusal } from './refusal'
import type { ConfirmWords } from './users.rules'
import { UsersDialog } from './users-dialog'

interface ConfirmDialogProps {
  readonly words: ConfirmWords
  readonly onConfirm: () => void
  readonly onClose: () => void
  readonly busy: boolean
  /** Why the action cannot go ahead: the page's own rule, or the gateway's refusal. */
  readonly refusal: Refusal | null
  /** The page's rule refuses the action before it is sent; confirming is then off. */
  readonly blocked?: boolean
}

/** A row action's confirm, in the Users page's dialog form, with room for a refusal. */
export function ConfirmDialog({ words, onConfirm, onClose, busy, refusal, blocked = false }: ConfirmDialogProps): ReactElement {
  return (
    <UsersDialog onClose={onClose} title={words.title}>
      <Stack gap="md">
        <Text size="sm">{words.body}</Text>
        {refusal && (
          <Alert variant="light" color="red" icon={<IconAlertTriangle size={18} aria-hidden="true" />} title={refusal.title}>
            {refusal.body}
          </Alert>
        )}
        <Group justify="flex-end" gap="sm" mt="xs" wrap="nowrap">
          <Button variant="subtle" onClick={onClose}>
            Cancel
          </Button>
          <Button color="red" onClick={onConfirm} disabled={blocked} loading={busy}>
            {words.confirm}
          </Button>
        </Group>
      </Stack>
    </UsersDialog>
  )
}
