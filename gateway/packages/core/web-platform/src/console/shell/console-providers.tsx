// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement, ReactNode } from 'react'
import { MantineProvider, type MantineThemeOverride } from '@mantine/core'
import { ModalsProvider } from '@mantine/modals'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

import { ThemedToaster } from './themed-toaster'

/**
 * The providers every console screen needs around `children`: the query
 * client, Mantine with the app's theme (following the person's colour scheme),
 * modals and the notifications. An app adds its own providers inside, and
 * the router inside those.
 */
export function ConsoleProviders({
  client,
  theme,
  children,
}: {
  readonly client: QueryClient
  readonly theme: MantineThemeOverride
  readonly children: ReactNode
}): ReactElement {
  return (
    <QueryClientProvider client={client}>
      <MantineProvider
        theme={theme}
        defaultColorScheme="auto"
        // Under the test runner, overlays render in place with no transition, so a
        // test that mounts the whole console finds an open menu at once. A build
        // replaces the mode with a constant, so the console itself is unchanged.
        env={import.meta.env.MODE === 'test' ? 'test' : 'default'}
      >
        <ModalsProvider>
          {children}
          <ThemedToaster />
        </ModalsProvider>
      </MantineProvider>
    </QueryClientProvider>
  )
}
