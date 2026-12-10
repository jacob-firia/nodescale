// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import {
  ActionIcon,
  Menu,
  Tooltip,
  useMantineColorScheme,
  type MantineColorScheme,
} from '@mantine/core'
import {
  IconCheck,
  IconDeviceDesktop,
  IconMoon,
  IconSun,
} from '@tabler/icons-react'

import { railDockIconSize } from '../../shared/ui/rail-dock'

const CHOICES = [
  { value: 'light', label: 'Light', icon: IconSun },
  { value: 'dark', label: 'Dark', icon: IconMoon },
  { value: 'auto', label: 'System', icon: IconDeviceDesktop },
] as const satisfies readonly {
  value: MantineColorScheme
  label: string
  icon: typeof IconSun
}[]

/**
 * Light, dark, or follow the system. Mantine keeps the choice in local
 * storage.
 * `size` is the button's: the rail dock gives it per layout (44 px in the
 * phone's drawer).
 */
export function ColorSchemeMenu({
  size = 'lg',
}: {
  readonly size?: number | 'md' | 'lg'
} = {}): ReactElement {
  const { colorScheme, setColorScheme } = useMantineColorScheme()
  const current = CHOICES.find(c => c.value === colorScheme) ?? CHOICES[2]
  const Icon = current.icon
  return (
    <Menu position="top-start" withinPortal>
      <Menu.Target>
        <Tooltip label={`Theme: ${current.label}`}>
          <ActionIcon variant="subtle" size={size} aria-label="Theme">
            <Icon size={railDockIconSize(size)} />
          </ActionIcon>
        </Tooltip>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>Theme</Menu.Label>
        {CHOICES.map(c => (
          <Menu.Item
            key={c.value}
            leftSection={<c.icon size={16} />}
            rightSection={
              c.value === colorScheme ? <IconCheck size={14} /> : null
            }
            onClick={() => setColorScheme(c.value)}
          >
            {c.label}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  )
}
