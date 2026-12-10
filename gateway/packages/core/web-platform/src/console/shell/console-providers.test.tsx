// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Under the test runner the console's providers draw overlays in place: no portal and no
 * transition. jsdom gives every element a zero-sized box, and a menu that opens through a
 * transition and a positioning pass can still be hidden when a test looks for its items on a
 * loaded machine. The test environment makes the open menu present at once, so a test that
 * mounts the whole console does not depend on timing.
 */
import { Button, Menu } from '@mantine/core'
import { QueryClient } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it } from 'vitest'
import { createIotTheme } from '@iot/ui/theme'

import { ConsoleProviders } from './console-providers'

afterEach(cleanup)

it('opens a menu in place and at once', async () => {
  const { container } = render(
    <ConsoleProviders client={new QueryClient()} theme={createIotTheme()}>
      <Menu>
        <Menu.Target>
          <Button>Account</Button>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Item>Change password</Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </ConsoleProviders>
  )

  await userEvent.click(screen.getByRole('button', { name: 'Account' }))

  // Read synchronously after the click: no wait for a transition.
  const item = screen.getByRole('menuitem', { name: 'Change password' })
  expect(container.contains(item)).toBe(true)
  expect(screen.getByRole('menu')).toBeVisible()
})
