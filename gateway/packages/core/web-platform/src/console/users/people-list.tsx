// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The people on the Users page: a table on a wide screen, and a card per
 * person below it, where four columns would squeeze each name and status
 * onto several lines.
 */
import type { ReactElement } from 'react'
import { Badge, Group, Paper, Stack, Table, Text, useMatches } from '@mantine/core'
import type { Person } from '../../shared/api/generated/types.gen'
import { KeyStatus } from '../../shared/ui/key-status'
import { RowActions, type RowAction } from '../../shared/ui/row-actions'

import { isInvited, lastUsedLabel, ROLE_LABEL } from './users.rules'

const VISUALLY_HIDDEN = {
  position: 'absolute',
  width: 1,
  height: 1,
  overflow: 'hidden',
  clip: 'rect(0 0 0 0)',
} as const

const LABEL_WIDTH = 72

interface PeopleListProps {
  readonly people: readonly Person[]
  /** The actions for one person's row or card. */
  readonly actionsFor: (person: Person) => readonly RowAction[]
}

function RoleBadge({ role }: { readonly role: Person['role'] }): ReactElement {
  return (
    <Badge variant="light" color="gray">
      {ROLE_LABEL[role]}
    </Badge>
  )
}

/** The last use; "—" (no use to report) is dimmed, as the key status's quiet states are. */
function LastUsed({ person }: { readonly person: Person }): ReactElement {
  const label = lastUsedLabel(person.agentKey?.lastUsed)
  return (
    <Text span inherit c={label === '—' ? 'dimmed' : undefined}>
      {label}
    </Text>
  )
}

function Status({ person }: { readonly person: Person }): ReactElement {
  return <KeyStatus agentKey={person.agentKey} invited={isInvited(person)} personRole={person.role} />
}

function PeopleTable({ people, actionsFor }: PeopleListProps): ReactElement {
  return (
    <Table verticalSpacing={10} horizontalSpacing="xs" mt="calc(var(--mantine-spacing-xs) * -1)">
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Name</Table.Th>
          <Table.Th>Role</Table.Th>
          <Table.Th>Agent key</Table.Th>
          <Table.Th>Last used</Table.Th>
          <Table.Th w={44}>
            <span style={VISUALLY_HIDDEN}>Actions</span>
          </Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {people.map(person => (
          <Table.Tr key={person.username} data-person={person.username}>
            <Table.Td>
              <Text size="sm" fw={500} lh={1.3}>
                {person.displayName}
              </Text>
              <Text size="xs" c="dimmed" ff="monospace" lh={1.3}>
                {person.username}
              </Text>
            </Table.Td>
            <Table.Td>
              <RoleBadge role={person.role} />
            </Table.Td>
            <Table.Td style={{ whiteSpace: 'nowrap' }}>
              <Status person={person} />
            </Table.Td>
            <Table.Td style={{ whiteSpace: 'nowrap' }}>
              <LastUsed person={person} />
            </Table.Td>
            <Table.Td style={{ textAlign: 'right' }}>
              <RowActions name={person.displayName} actions={actionsFor(person)} />
            </Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  )
}

function Fact({ label, children }: { readonly label: string; readonly children: ReactElement }): ReactElement {
  return (
    <Group gap="xs" align="baseline" wrap="nowrap">
      <Text size="xs" c="dimmed" w={LABEL_WIDTH} style={{ flexShrink: 0 }}>
        {label}
      </Text>
      <Text size="sm" style={{ minWidth: 0 }}>
        {children}
      </Text>
    </Group>
  )
}

function PeopleCards({ people, actionsFor }: PeopleListProps): ReactElement {
  return (
    <Stack gap="sm">
      {people.map(person => (
        <Paper
          key={person.username}
          data-person={person.username}
          withBorder
          radius="sm"
          style={{
            borderColor: 'var(--ct-color-border-panel)',
            backgroundColor: 'var(--ct-color-surface-panel)',
            padding: 'var(--mantine-spacing-sm) var(--mantine-spacing-sm) var(--mantine-spacing-sm) var(--mantine-spacing-md)',
          }}
        >
          <Stack gap={6}>
            <Group gap="xs" align="flex-start" justify="space-between" wrap="nowrap">
              <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                <Text size="sm" fw={500}>
                  {person.displayName}
                </Text>
                <RoleBadge role={person.role} />
              </Group>
              {/* A flex box, so the button sets the row's height with no line box around it. */}
              <div style={{ display: 'flex', marginTop: -4, marginRight: -6 }}>
                <RowActions name={person.displayName} actions={actionsFor(person)} />
              </div>
            </Group>
            <Text size="xs" c="dimmed" ff="monospace" mt={-6}>
              {person.username}
            </Text>
            <Fact label="Agent key">
              <Status person={person} />
            </Fact>
            <Fact label="Last used">
              <LastUsed person={person} />
            </Fact>
          </Stack>
        </Paper>
      ))}
    </Stack>
  )
}

/** The table from a laptop's width up; a card per person on a tablet or phone. */
export function PeopleList(props: PeopleListProps): ReactElement {
  const wide = useMatches({ base: false, md: true })
  return wide ? <PeopleTable {...props} /> : <PeopleCards {...props} />
}
