// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Users: the people who can sign in to this gateway, for its owners. Each
 * row's actions open a dialog; every change carries the version of the
 * person the list showed, so a change to someone another owner changed
 * meanwhile is refused and the list is fetched again. Anyone else who
 * opens the address is told whom to ask.
 */
import { useState, type ReactElement } from 'react'
import { Button, Group, Loader, Text, Title, useMantineTheme } from '@mantine/core'
import { IconPlus, IconUsers } from '@tabler/icons-react'
import { useNavigate } from 'react-router-dom'
import { InfoCard } from '@iot/ui/atoms'
import { selectRole, useAuthStore } from '../../app/stores'
import { usePageTitle } from '../../shared/hooks'
import type { Person } from '../../shared/api/generated/types.gen'
import { roleMayDo } from '../../shared/lib/roles'
import { PageHeading } from '../../shared/ui/page-heading'
import type { RowAction } from '../../shared/ui/row-actions'

import { logout } from '../session/session'
import { FormColumn } from '../../shared/ui/form-column'

import { AddUserDialog } from './add-user-dialog'
import { CodeDialog } from './code-dialog'
import { ConfirmDialog } from './confirm-dialog'
import { ChangeRoleDialog } from './change-role-dialog'
import { PeopleList } from './people-list'
import { UsersRestricted } from './users-restricted'
import { refusalWords, type Refusal } from './refusal'
import { usePeople, useRemovePerson, useResetPassword, useTurnOffKey } from './users.api'
import {
  isOnlyOwner,
  lastOwnerAlert,
  removeWords,
  resetWords,
  ROW_ACTION_LABEL,
  rowActions,
  turnOffKeyWords,
  type RowActionId,
} from './users.rules'
import { USERS_OPERATION } from './users-nav-item'


const INTRO = 'People who can sign in to this gateway. People who reach it through a cloud do not appear here.'
const FOOTNOTE = 'Removing an account turns off its agent key. A role change reaches its agent key at the next request.'

type Open =
  | { readonly kind: 'change-role' | 'reset-password' | 'turn-off-key' | 'remove'; readonly person: Person }
  | { readonly kind: 'add' }
  | { readonly kind: 'code'; readonly name: string; readonly code: string; readonly reset: boolean }
  | null

export function UsersPage(): ReactElement {
  usePageTitle('Users')
  const role = useAuthStore(selectRole)
  const allowed = roleMayDo(role, USERS_OPERATION)
  return (
    <FormColumn>
      <PageHeading title="Users" />
      {allowed ? (
        <People />
      ) : (
        <UsersRestricted held={role} />
      )}
    </FormColumn>
  )
}

function People(): ReactElement {
  const me = useAuthStore(s => s.user?.username ?? null)
  const people = usePeople()
  const [open, setOpen] = useState<Open>(null)
  const [refusal, setRefusal] = useState<Refusal | null>(null)
  const remove = useRemovePerson()
  const reset = useResetPassword()
  const turnOff = useTurnOffKey()
  const navigate = useNavigate()
  const theme = useMantineTheme()
  const list = people.data ?? []

  const close = (): void => {
    setOpen(null)
    setRefusal(null)
  }
  const refuse = (error: unknown): void => setRefusal(refusalWords(error))

  const actionsFor = (person: Person): readonly RowAction[] =>
    rowActions(person, me).map((id: RowActionId) => ({
      label: ROW_ACTION_LABEL[id],
      danger: id === 'remove' || id === 'turn-off-key',
      onClick: () => {
        setRefusal(null)
        setOpen({ kind: id, person })
      },
    }))

  const confirm = (): void => {
    if (!open || open.kind === 'add' || open.kind === 'code' || open.kind === 'change-role') return
    const { person } = open
    setRefusal(null)
    if (open.kind === 'remove') {
      remove.mutate(person, {
        onSuccess: result => {
          close()
          // The session ended with the account; signing out clears what the console holds of it.
          if (result.signedOut) void logout().catch(() => undefined).then(() => navigate('/login', { replace: true }))
        },
        onError: refuse,
      })
    } else if (open.kind === 'reset-password') {
      reset.mutate(person, {
        onSuccess: issued => setOpen({ kind: 'code', name: person.displayName, code: issued.code, reset: true }),
        onError: refuse,
      })
    } else {
      turnOff.mutate(person, { onSuccess: close, onError: refuse })
    }
  }

  return (
    <>
      <Text size="sm" c="dimmed">
        {INTRO}
      </Text>
      <InfoCard component="section">
        {/* The heading is centred on Add user, which is taller than it; InfoCard's own header
            aligns its two sides to the top, as the console's other cards keep it. */}
        <Group justify="space-between" align="center" gap="xs" mb="sm">
          <Group gap="xs" align="center" wrap="nowrap">
            <IconUsers size={20} aria-hidden="true" style={{ color: `var(--mantine-color-${theme.primaryColor}-text)`, flexShrink: 0 }} />
            <Title order={4}>Accounts</Title>
          </Group>
          <Button size="xs" leftSection={<IconPlus size={16} />} onClick={() => setOpen({ kind: 'add' })}>
            Add user
          </Button>
        </Group>
        {people.isLoading ? (
          <Loader size="sm" aria-label="Loading people" />
        ) : people.isError ? (
          <Text size="sm" c="red" role="alert">
            {refusalWords(people.error).body}
          </Text>
        ) : (
          <PeopleList people={list} actionsFor={actionsFor} />
        )}
        <Text size="xs" c="dimmed" mt="sm">
          {FOOTNOTE}
        </Text>
      </InfoCard>
      {open?.kind === 'add' && (
        <AddUserDialog
          onAdded={issued => setOpen({ kind: 'code', name: issued.user.displayName, code: issued.code, reset: false })}
          onClose={close}
        />
      )}
      {open?.kind === 'change-role' && <ChangeRoleDialog person={open.person} people={list} onClose={close} />}
      {open?.kind === 'remove' && (
        <ConfirmDialog
          words={removeWords(open.person, me)}
          blocked={isOnlyOwner(list, open.person.username)}
          refusal={isOnlyOwner(list, open.person.username) ? lastOwnerAlert(open.person) : refusal}
          busy={remove.isPending}
          onConfirm={confirm}
          onClose={close}
        />
      )}
      {open?.kind === 'reset-password' && (
        <ConfirmDialog words={resetWords(open.person)} refusal={refusal} busy={reset.isPending} onConfirm={confirm} onClose={close} />
      )}
      {open?.kind === 'turn-off-key' && (
        <ConfirmDialog words={turnOffKeyWords(open.person)} refusal={refusal} busy={turnOff.isPending} onConfirm={confirm} onClose={close} />
      )}
      {open?.kind === 'code' && <CodeDialog name={open.name} code={open.code} reset={open.reset} onClose={close} />}
    </>
  )
}
