// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useState } from 'react'
import { Menu } from '@mantine/core'
import { IconKey } from '@tabler/icons-react'

/** Over Mantine's tint on :hover and :focus (an inline style outranks it). */
const UNTINTED = { backgroundColor: 'transparent' }

/**
 * Change password, an item for the account menu (`ProfileMenu`'s `items`).
 * It is the menu's first item, so it takes focus as the menu opens. Opened by
 * a pointer it is not tinted until the pointer is on it; reached from the
 * keyboard it is, so the keyboard still sees where it is (Sign out's
 * stylesheet rule does the same for Sign out). It is a module of its own so
 * that a console without it carries neither its code nor its icon.
 */
export function ChangePasswordItem({
  onClick,
}: {
  readonly onClick: () => void
}) {
  const [pointerOn, setPointerOn] = useState(false)
  const [keyboardOn, setKeyboardOn] = useState(false)
  return (
    <Menu.Item
      leftSection={<IconKey size={16} aria-hidden />}
      onClick={onClick}
      onPointerEnter={() => setPointerOn(true)}
      onPointerLeave={() => setPointerOn(false)}
      onFocus={event =>
        setKeyboardOn(event.currentTarget.matches(':focus-visible'))
      }
      onBlur={() => setKeyboardOn(false)}
      style={pointerOn || keyboardOn ? undefined : UNTINTED}
    >
      Change password
    </Menu.Item>
  )
}
