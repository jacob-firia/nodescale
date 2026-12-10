// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A made-up product's console for the console's own tests: a text wordmark,
 * a mark, two rail entries (the console's dashboard and a page of its own)
 * and that page, mounted the way an app mounts its console.
 */
import type { ReactElement } from 'react'
import { render } from '@testing-library/react'
import { QueryClient } from '@tanstack/react-query'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router-dom'
import { IconHome, IconList } from '@tabler/icons-react'
import { createIotTheme } from '@iot/ui/theme'

import { MeshConfigApiProvider } from '../entities/mesh'
import { platformMeshConfigApi } from '../entities/mesh/api/platform-mesh-config.api'
import { usePageTitle } from '../shared/hooks/use-page-title'
import { DeviceLogApiProvider } from '../widgets/device-log'
import { platformDeviceLogApi } from '../widgets/device-log/api/platform-device-log-api'
import { FirmwareApiProvider } from '../widgets/firmware-updates'
import { platformFirmwareApi } from '../widgets/firmware-updates/api/platform-firmware-api'
import { PageHeading } from '../shared/ui/page-heading'
import type { ConsoleConfig } from './console-config'
import { buildConsoleRoutes, type ConsolePages } from './console-routes'
import { ConsoleProviders } from './shell/console-providers'

function AcmeMark({ size }: { readonly size?: number }): ReactElement {
  return <span role="img" aria-label="Acme mark" style={{ height: size }} />
}

export const TEST_CONSOLE: ConsoleConfig = {
  brand: {
    productId: 'acme',
    appName: 'Acme Console',
    wordmark: { text: 'ACME' },
    mark: AcmeMark,
    primaryColor: 'blue',
  },
  tagline: 'Acme sites',
  nav: [
    { to: '/', label: 'Home', icon: IconHome },
    { to: '/things', label: 'Things', icon: IconList },
  ],
}

/** A page that titles itself, as every console page does. */
function TitledPage({ title }: { readonly title: string }): ReactElement {
  usePageTitle(title)
  return <PageHeading title={title} />
}

export const TEST_PAGES: RouteObject[] = [
  { path: 'things', element: <TitledPage title="Things" /> },
]

/**
 * Mounts the test console at `path`, inside the platform screens' APIs an app
 * mounts; the router tells where it went.
 */
export function renderConsole(
  path: string,
  pages: Partial<ConsolePages> = {},
  config: ConsoleConfig = TEST_CONSOLE
): ReturnType<typeof createMemoryRouter> {
  const router = createMemoryRouter(
    buildConsoleRoutes(config, { pages: TEST_PAGES, ...pages }),
    { initialEntries: [path] }
  )
  render(
    <ConsoleProviders
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      theme={createIotTheme()}
    >
      <MeshConfigApiProvider api={platformMeshConfigApi}>
        <FirmwareApiProvider api={platformFirmwareApi}>
          <DeviceLogApiProvider api={platformDeviceLogApi}>
            <RouterProvider router={router} />
          </DeviceLogApiProvider>
        </FirmwareApiProvider>
      </MeshConfigApiProvider>
    </ConsoleProviders>
  )
  return router
}
