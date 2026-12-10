// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement, ReactNode } from 'react'
import { ActionIcon, Menu } from '@mantine/core'
import { IconDots } from '@tabler/icons-react'

export interface RowAction {
  readonly label: string
  readonly onClick: () => void
  readonly icon?: ReactNode
  /** A destructive action is drawn in red. */
  readonly danger?: boolean
  readonly disabled?: boolean
}

interface RowActionsProps {
  /** Whose row this is; the button is named "Actions for <name>". */
  readonly name: string
  readonly actions: readonly RowAction[]
}

/** The dots button at the end of a table row or a stacked card, and the menu it opens. */
export function RowActions({ name, actions }: RowActionsProps): ReactElement {
  return (
    <Menu position="bottom-end" withinPortal shadow="md">
      <Menu.Target>
        <ActionIcon variant="subtle" color="gray" size="md" aria-label={`Actions for ${name}`}>
          <IconDots size={18} />
        </ActionIcon>
      </Menu.Target>
      <Menu.Dropdown>
        {actions.map(a => (
          <Menu.Item key={a.label} leftSection={a.icon} color={a.danger ? 'red' : undefined} disabled={a.disabled} onClick={a.onClick}>
            {a.label}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  )
}
