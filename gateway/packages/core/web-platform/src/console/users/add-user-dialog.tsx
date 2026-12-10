// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Add user: a name, a username and a role. The person sets their own password
 * later with the one-time code the gateway answers with, so no password is
 * asked for here. A username someone already signs in with is marked on its
 * field; any other refusal shows above the buttons in the gateway's words.
 */
import { useState, type FormEvent, type ReactElement } from 'react'
import { Alert, Button, Group, Radio, Stack, TextInput } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import type { IssuedCodeResponse } from '../../shared/api/generated/types.gen'
import { ApiError } from '../../shared/lib'

import { useAddPerson } from './users.api'
import { refusalWords, type Refusal } from './refusal'
import { ROLE_HELP, ROLE_LABEL, ROLE_ORDER, type PersonRole } from './users.rules'
import { UsersDialog } from './users-dialog'

/** The problem type the gateway answers with when the username is taken. */
const USERNAME_TAKEN = 'urn:problem-type:person-exists'

interface AddUserDialogProps {
  readonly onAdded: (issued: IssuedCodeResponse) => void
  readonly onClose: () => void
}

export function AddUserDialog({ onAdded, onClose }: AddUserDialogProps): ReactElement {
  const [displayName, setDisplayName] = useState('')
  const [username, setUsername] = useState('')
  const [role, setRole] = useState<PersonRole>('viewer')
  const [usernameError, setUsernameError] = useState<string | undefined>(undefined)
  const [refused, setRefused] = useState<Refusal | null>(null)
  const add = useAddPerson()

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault()
    setRefused(null)
    add.mutate(
      { displayName: displayName.trim(), username: username.trim(), role },
      {
        onSuccess: onAdded,
        onError: error => {
          if (error instanceof ApiError && error.type === USERNAME_TAKEN) setUsernameError(error.detail)
          else setRefused(refusalWords(error))
        },
      }
    )
  }

  return (
    <UsersDialog onClose={onClose} title="Add user">
      <form onSubmit={submit} aria-label="Add user">
        <Stack gap="md">
          <TextInput
            label="Name"
            placeholder="Maria Lopez"
            value={displayName}
            onChange={event => setDisplayName(event.currentTarget.value)}
            required
            data-autofocus
          />
          <TextInput
            label="Username"
            description="Used to sign in. Letters, digits, dots and dashes."
            autoComplete="off"
            value={username}
            error={usernameError}
            onChange={event => {
              setUsername(event.currentTarget.value)
              setUsernameError(undefined)
            }}
            required
          />
          <Radio.Group label="Role" value={role} onChange={value => setRole(value as PersonRole)}>
            <Stack gap="xs" mt="xs">
              {ROLE_ORDER.map(r => (
                <Radio key={r} value={r} label={ROLE_LABEL[r]} description={ROLE_HELP[r]} />
              ))}
            </Stack>
          </Radio.Group>
          {refused && (
            <Alert variant="light" color="red" icon={<IconAlertTriangle size={18} aria-hidden="true" />} title={refused.title}>
              {refused.body}
            </Alert>
          )}
          <Group justify="flex-end" gap="sm" mt="xs" wrap="nowrap">
            <Button variant="subtle" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" loading={add.isPending}>
              Add user
            </Button>
          </Group>
        </Stack>
      </form>
    </UsersDialog>
  )
}
