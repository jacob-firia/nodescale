// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// src/shared/test-utils/render.tsx
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  render,
  type RenderOptions,
  type RenderResult,
} from '@testing-library/react'
import type { ReactElement } from 'react'

import { gatewayKeys } from '../../entities/settings/api/settings.keys'
import type { CoreGatewaySettingsResponse } from '../api/generated/types.gen'

const TEST_GATEWAY_SETTINGS: CoreGatewaySettingsResponse = {
  gatewayLat: null,
  gatewayLng: null,
  locationSet: false,
  gatewayTimezone: 'UTC',
  siteName: null,
  siteNotes: null,
  temperatureUnit: 'C',
  lengthUnit: 'm',
  viewModelCacheEnabled: true,
}

function TestProviders({ children }: { readonly children: React.ReactNode }) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  // Pre-seed gateway settings so `useGatewaySettings` returns tz=UTC
  // immediately without waiting on a fetch. Keeps Timestamp rendering
  // deterministic in component tests.
  queryClient.setQueryData(gatewayKeys.settings(), TEST_GATEWAY_SETTINGS)
  return (
    <QueryClientProvider client={queryClient}>
      <MantineProvider env="test">{children}</MantineProvider>
    </QueryClientProvider>
  )
}

// The return type is annotated rather than inferred: `RenderResult` names types
// from @testing-library/dom, which pnpm's strict node_modules layout puts on a
// path this package cannot reference from a declaration (TS2742). Naming it
// through the direct @testing-library/react dep keeps the signature portable.
export function renderWithProviders(
  ui: ReactElement,
  options?: Omit<RenderOptions, 'wrapper'>
): RenderResult {
  return render(ui, { wrapper: TestProviders, ...options })
}

export { screen, within, cleanup, waitFor } from '@testing-library/react'
