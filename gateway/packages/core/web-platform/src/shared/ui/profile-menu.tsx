// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useState, type ReactNode } from 'react'
import { Avatar, Box, Menu, Text, Tooltip, UnstyledButton } from '@mantine/core'
import { IconLogout, IconSelector } from '@tabler/icons-react'

import type { Role } from '../api/generated/types.gen'
import { ROLE_LABELS } from '../lib/roles'
import classes from './profile-menu.module.css'

export interface ProfileMenuProps {
  /** The sign-in name, shown in the menu under "Signed in as". */
  username: string
  /** The person's name on the account button; the username stands in without one. */
  displayName?: string | null
  /** The signed-in user's role, shown under the name. */
  userRole?: Role | null
  onLogout: () => void
  /**
   * The console's own menu items (`Menu.Item`s, such as `ChangePasswordItem`),
   * drawn between the header and Sign out with a divider after them. Left out,
   * the menu is the header and Sign out alone. The console imports them, so a
   * console without them does not carry their code.
   */
  items?: ReactNode
  /**
   * The collapsed rail: the button holds the initial alone, names the person
   * in its tooltip, and the menu opens beside the rail rather than above.
   */
  compact?: boolean
  /**
   * The width of the dock the button sits in, border included; the menu takes
   * it and lines up with the dock's edges.
   */
  menuWidth?: number
  /**
   * The menu's stacking level. A dock inside a layer drawn over the page (a
   * drawer) gives one above that layer, or the menu opens under it.
   */
  menuZIndex?: number
  /**
   * Starts open, drawn in place rather than over the page, without taking
   * focus: a specimen of the open menu on a reference page.
   */
  shownOpen?: boolean
}

/** The compact menu's width: the expanded rail's dock. */
const COMPACT_MENU_WIDTH = 232

/**
 * The account button and the menu it opens: "Signed in as" over the
 * username, then the console's own items (Change password, say), then Sign
 * out. The button is a real button, named by the person
 * and their role, so a keyboard reaches it and a screen reader says whose
 * account it is. While the menu is open the button shows no tooltip, which
 * would sit under the menu.
 */
export function ProfileMenu({
  username,
  displayName,
  userRole,
  onLogout,
  items,
  compact = false,
  menuWidth,
  menuZIndex,
  shownOpen = false,
}: ProfileMenuProps) {
  const [opened, setOpened] = useState(shownOpen)
  const name = displayName?.trim() || username
  const roleLabel = userRole ? ROLE_LABELS[userRole] : null
  const accessibleName = roleLabel ? `${name}, ${roleLabel}` : name
  const initial = name.charAt(0).toUpperCase() || 'U'

  return (
    <Menu
      opened={opened}
      onChange={setOpened}
      position={compact ? 'right-end' : 'top-start'}
      // 8 px clear of the dock: the button starts inside the dock's 1 px
      // border and 3 px padding, so 4 px more above it, and 1 px in from its
      // left edge.
      offset={compact ? 20 : { mainAxis: 12, crossAxis: -1 }}
      width={compact ? COMPACT_MENU_WIDTH : menuWidth}
      zIndex={menuZIndex}
      shadow="md"
      withinPortal={!shownOpen}
      trapFocus={!shownOpen}
      // Drawn in place it is part of the page, so it stays shown when its
      // button is scrolled out of view (a whole-page screenshot).
      hideDetached={!shownOpen}
      // No focus placeholder: a bare focusable div is not an item a menu may
      // hold (axe's aria-required-children), and the menu's first item takes
      // focus when it opens, as a menu's first item does.
      withInitialFocusPlaceholder={false}
    >
      <Menu.Target>
        <Tooltip
          label={accessibleName}
          position="right"
          disabled={!compact || opened}
        >
          <UnstyledButton
            className={compact ? classes.initialButton : classes.button}
            aria-label={accessibleName}
            // Set here: the tooltip between them keeps Menu.Target's own.
            aria-haspopup="menu"
            aria-expanded={opened}
          >
            {compact ? (
              <Avatar size={26} radius="xl" aria-hidden>
                <span className={classes.initial}>{initial}</span>
              </Avatar>
            ) : (
              <>
                <Box className={classes.who}>
                  <Text size="sm" className={classes.name}>
                    {name}
                  </Text>
                  {roleLabel && (
                    <Text size="xs" className={classes.role}>
                      {roleLabel}
                    </Text>
                  )}
                </Box>
                <IconSelector
                  size={16}
                  aria-hidden
                  className={classes.selector}
                />
              </>
            )}
          </UnstyledButton>
        </Tooltip>
      </Menu.Target>

      <Menu.Dropdown aria-label="Account">
        <Box className={classes.header}>
          <Text size="xs" className={classes.signedInAs}>
            Signed in as
          </Text>
          <Text size="sm" className={classes.username}>
            {username}
          </Text>
        </Box>
        <Menu.Divider />
        {items && (
          <>
            {items}
            <Menu.Divider />
          </>
        )}
        <Menu.Item
          className={classes.signOut}
          leftSection={<IconLogout size={16} aria-hidden />}
          onClick={onLogout}
        >
          Sign out
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}
