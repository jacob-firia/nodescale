// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Mount a page or widget the way the app does (React Query, Mantine, a router)
 * for a jsdom test. Mantine runs in its test env: no transitions or portals,
 * so hover cards and tooltips render inline and synchronously.
 */
import type { ReactElement } from 'react'
import { render, type RenderResult } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { DeviceLogApiProvider } from '../../widgets/device-log'
import { platformDeviceLogApi } from '../../widgets/device-log/api/platform-device-log-api'
import { FirmwareApiProvider } from '../../widgets/firmware-updates'
import { platformFirmwareApi } from '../../widgets/firmware-updates/api/platform-firmware-api'

export function renderWithApp(
  ui: ReactElement,
  { route = '/' }: { route?: string } = {}
): RenderResult {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MantineProvider env="test">
        <FirmwareApiProvider api={platformFirmwareApi}>
          <DeviceLogApiProvider api={platformDeviceLogApi}>
            <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
          </DeviceLogApiProvider>
        </FirmwareApiProvider>
      </MantineProvider>
    </QueryClientProvider>
  )
}
