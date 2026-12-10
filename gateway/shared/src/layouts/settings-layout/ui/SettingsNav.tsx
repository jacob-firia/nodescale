// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { NavLink, ScrollArea, Stack, Text } from '@mantine/core'
import type { NavItem } from '../domain/settings-layout.types'

const navLinkStyles = {
  root: { borderRadius: 'var(--mantine-radius-sm)' },
} as const

interface SettingsNavProps {
  navItems: readonly NavItem[]
  activeSection: string
}

export function SettingsNav({ navItems, activeSection }: SettingsNavProps) {
  const handleClick = (id: string) => {
    const el = document.getElementById(id)
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }

  return (
    <ScrollArea type="never">
      <Stack gap="xs">
        {navItems.length > 0 &&
          navItems.map((item, i) => {
            if (item.type === 'group') {
              return (
                <Text
                  key={`group-${i}`}
                  size="xs"
                  fw={700}
                  c="dimmed"
                  tt="uppercase"
                  mt={i > 0 ? 'sm' : 0}
                  px="sm"
                >
                  {item.label}
                </Text>
              )
            }

            return (
              <NavLink
                key={item.id}
                label={item.label}
                leftSection={<item.icon size={16} />}
                active={activeSection === item.id}
                onClick={() => handleClick(item.id)}
                variant="light"
                styles={navLinkStyles}
              />
            )
          })}
      </Stack>
    </ScrollArea>
  )
}
