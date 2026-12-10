// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** A notification a page raises shows in the console. */
import { afterEach, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient } from '@tanstack/react-query'
import { Button } from '@mantine/core'
import { toast } from 'sonner'
import { createIotTheme } from '@iot/ui/theme'

import { ConsoleProviders } from './console-providers'

afterEach(cleanup)

it('shows a notification raised inside the console', async () => {
  render(
    <ConsoleProviders client={new QueryClient()} theme={createIotTheme()}>
      <Button onClick={() => toast.success('Name saved')}>Save</Button>
    </ConsoleProviders>
  )
  await userEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText('Name saved')).toBeInTheDocument()
})
