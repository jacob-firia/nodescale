// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What a viewer or operator sees at /users. It is the platform's restriction
 * notice in form (grey, a lock, "Owners only", `data-restriction-notice`),
 * drawn here because its second line differs: the page tells them to ask an
 * owner without naming one, since only an owner may read who the owners are.
 */
import type { ReactElement } from 'react'
import { Alert, Text } from '@mantine/core'
import { IconLock } from '@tabler/icons-react'
import type { Role } from '../../shared/api/generated/types.gen'
import { ROLE_LABELS } from '../../shared/lib/roles'

export const RESTRICTED_INTRO =
  'The Users page lists who can sign in and lets an owner add people, change roles and reset passwords.'

/** "You are signed in as an operator. Ask an owner if you need a change." */
export function askLine(held: Role | null): string {
  if (!held) return 'Ask an owner of this gateway if you need a change.'
  const word = ROLE_LABELS[held].toLowerCase()
  return `You are signed in as ${/^[aeiou]/.test(word) ? 'an' : 'a'} ${word}. Ask an owner if you need a change.`
}

export function UsersRestricted({ held }: { readonly held: Role | null }): ReactElement {
  return (
    <Alert
      variant="light"
      color="gray"
      icon={<IconLock size={18} aria-hidden="true" />}
      title="Owners only"
      data-restriction-notice=""
    >
      <Text size="sm" mb={4}>
        {RESTRICTED_INTRO}
      </Text>
      <Text size="sm">{askLine(held)}</Text>
    </Alert>
  )
}
