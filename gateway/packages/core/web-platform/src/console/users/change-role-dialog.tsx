// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Change role: a person's role, chosen from the three. A change that would
 * leave the gateway with no owner is refused here before it is sent, in the
 * words the gateway uses when it refuses one; a refusal the gateway sends
 * anyway (someone else changed the list meanwhile) shows in the same place.
 */
import { useState, type ReactElement } from 'react'
import { Alert, Button, Group, Input, SegmentedControl, Stack } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import type { Person } from '../../shared/api/generated/types.gen'

import { useChangeRole } from './users.api'
import { refusalWords, type Refusal } from './refusal'
import { lastOwnerAlert, ROLE_LABEL, ROLE_ORDER, roleChangeLeavesNoOwner, type PersonRole } from './users.rules'
import { UsersDialog } from './users-dialog'

interface ChangeRoleDialogProps {
  readonly person: Person
  readonly people: readonly Person[]
  readonly onClose: () => void
}

export function ChangeRoleDialog({ person, people, onClose }: ChangeRoleDialogProps): ReactElement {
  const [role, setRole] = useState<PersonRole>(person.role)
  const [refused, setRefused] = useState<Refusal | null>(null)
  const change = useChangeRole()
  const blocked = roleChangeLeavesNoOwner(people, person.username, role)
  const alert = blocked ? lastOwnerAlert(person) : refused

  const save = (): void => {
    setRefused(null)
    change.mutate(
      { person, role },
      {
        onSuccess: onClose,
        onError: error => setRefused(refusalWords(error)),
      }
    )
  }

  return (
    <UsersDialog onClose={onClose} title={`Change role for ${person.displayName}`}>
      <Stack gap="md">
        <Input.Wrapper label="Role" id="change-role" labelProps={{ id: 'change-role-label', style: { marginBottom: 'calc(var(--mantine-spacing-xs) / 2)' } }}>
          <SegmentedControl
            fullWidth
            aria-labelledby="change-role-label"
            value={role}
            onChange={value => {
              setRole(value as PersonRole)
              setRefused(null)
            }}
            data={ROLE_ORDER.map(r => ({ value: r, label: ROLE_LABEL[r] }))}
          />
        </Input.Wrapper>
        {alert && (
          <Alert variant="light" color="red" icon={<IconAlertTriangle size={18} aria-hidden="true" />} title={alert.title}>
            {alert.body}
          </Alert>
        )}
        <Group justify="flex-end" gap="sm" mt="xs" wrap="nowrap">
          <Button variant="subtle" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} disabled={blocked || role === person.role} loading={change.isPending}>
            Save
          </Button>
        </Group>
      </Stack>
    </UsersDialog>
  )
}
