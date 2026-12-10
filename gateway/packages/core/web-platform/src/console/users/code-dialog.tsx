// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The one-time code for a person: after Add user, or after a reset. The
 * gateway shows it in this response only, so the dialog says so; the welcome
 * address is this page's own origin, the address the owner already reached
 * the gateway at.
 */
import type { ReactElement } from 'react'
import { Button, Code, Group, Stack, Text } from '@mantine/core'
import { SecretOnce } from '../../shared/ui/secret-once'

import { UsersDialog } from './users-dialog'

interface CodeDialogProps {
  readonly name: string
  readonly code: string
  /** A reset: the person's old password has stopped working. */
  readonly reset?: boolean
  readonly onClose: () => void
}

export function welcomeAddress(origin: string = window.location.origin): string {
  return `${origin}/welcome`
}

export function CodeDialog({ name, code, reset = false, onClose }: CodeDialogProps): ReactElement {
  return (
    <UsersDialog onClose={onClose} title={`Give ${name} this code`}>
      <Stack gap="md">
        {reset && <Text size="sm">Their old password no longer works.</Text>}
        <SecretOnce variant="code" label="code" value={code} />
        <Text size="sm">
          Send them to{' '}
          <Code fz="sm" lh="inherit" bg="transparent" p={0}>
            {welcomeAddress()}
          </Code>{' '}
          (or the sign-in page’s “I have a code” link). They enter the code and choose a password.
        </Text>
        <Text size="sm" c="dimmed">
          It works once and stops working in 7 days. It is shown only now.
        </Text>
        <Group justify="flex-end" mt="xs">
          <Button onClick={onClose}>Done</Button>
        </Group>
      </Stack>
    </UsersDialog>
  )
}
