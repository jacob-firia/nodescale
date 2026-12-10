// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

export function TestProviders({
  children,
}: {
  readonly children: React.ReactNode
}) {
  return <MantineProvider env="test">{children}</MantineProvider>
}

/**
 * `TestProviders` plus a router, for components that reach for `useNavigate` or
 * render a `<Link>` — both throw outright without a Router context.
 *
 * Deliberately a second export rather than a router added to `TestProviders`:
 * seven browser tests already compose their own `MemoryRouter` inside
 * `TestProviders`, and react-router rejects the nesting, so widening the base
 * wrapper trades one crash class for another. Tests needing routes, a query
 * client, or MSW still compose their own.
 */
export function RoutedTestProviders({
  children,
}: {
  readonly children: React.ReactNode
}) {
  return (
    <TestProviders>
      <MemoryRouter>{children}</MemoryRouter>
    </TestProviders>
  )
}

/**
 * `TestProviders` plus a query client, for a component whose tree reaches a
 * real `useQuery` or `useQueryClient` somewhere below it. Without one, react-
 * query throws "No QueryClient set" and the test fails on a provider rather
 * than on what it meant to assert.
 *
 * It is easy to need this without meaning to: a browser test mocks the hooks
 * it knows the subject calls, and then a child three levels down -- an
 * identify button, a defaults query behind a section -- calls its own.
 *
 * A fresh client per render, so no cached entry crosses between tests, and
 * retries off so a failure surfaces once instead of three times over the
 * retry schedule.
 */
export function QueryTestProviders({
  children,
}: {
  readonly children: React.ReactNode
}) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return (
    <TestProviders>
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    </TestProviders>
  )
}
