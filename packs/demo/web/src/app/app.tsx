// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement, ReactNode } from 'react'
import { QueryClient } from '@tanstack/react-query'
import { ConsoleProviders } from '@iot/web-platform/console'
import { MeshConfigApiProvider } from '@iot/web-platform/entities/mesh'
import { platformMeshConfigApi } from '@iot/web-platform/entities/mesh/platform-api'
import { DeviceLogApiProvider } from '@iot/web-platform/widgets/device-log'
import { platformDeviceLogApi } from '@iot/web-platform/widgets/device-log/platform-api'
import { FirmwareApiProvider } from '@iot/web-platform/widgets/firmware-updates'
import { platformFirmwareApi } from '@iot/web-platform/widgets/firmware-updates/platform-api'
import { demoDeviceKindLabel } from '@/app/device-registry'
import { demoTheme } from './brand'
import { AppRouter } from './router'

/**
 * The console's query client. An ended session needs no handler here: the
 * platform's API client sends the visitor to /login on its first 401, and the
 * rail's alarm badge asks the gateway every 5 s while anyone is signed in.
 */
const queryClient = new QueryClient()

/** The firmware library's example bundle name: the reference application's own bundle. */
const DEMO_BUNDLE_EXAMPLE = 'envsensor-0.3.0.fpk'

export function App(): ReactElement {
  return (
    <AppProviders client={queryClient}>
      <AppRouter />
    </AppProviders>
  )
}

/**
 * The console's providers around `children`, with the platform screens' APIs
 * this app mounts: the router, in the app.
 */
export function AppProviders({
  client,
  children,
}: {
  readonly client: QueryClient
  readonly children: ReactNode
}): ReactElement {
  return (
    <ConsoleProviders client={client} theme={demoTheme}>
      <MeshConfigApiProvider api={platformMeshConfigApi}>
        <FirmwareApiProvider
          api={platformFirmwareApi}
          kindLabel={demoDeviceKindLabel}
          bundleExample={DEMO_BUNDLE_EXAMPLE}
        >
          <DeviceLogApiProvider api={platformDeviceLogApi}>
            {children}
          </DeviceLogApiProvider>
        </FirmwareApiProvider>
      </MeshConfigApiProvider>
    </ConsoleProviders>
  )
}
