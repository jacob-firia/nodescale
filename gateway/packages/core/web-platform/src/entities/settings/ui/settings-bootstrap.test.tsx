// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import { SettingsBootstrap } from './settings-bootstrap'
import {
  setCurrentTimezone,
  getCurrentTimezone,
} from '@iot/web-platform/shared/lib'
import {
  useTimezoneStore,
  useUnitsStore,
  DEFAULT_UNITS,
} from '@iot/web-platform/app/stores'
const { mockUseGatewaySettings } = vi.hoisted(() => ({
  mockUseGatewaySettings: vi.fn(),
}))

vi.mock('../api/settings.queries', async importOriginal => ({
  ...(await importOriginal<typeof import('../api/settings.queries')>()),
  useGatewaySettings: mockUseGatewaySettings,
}))

function wrap(node: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return (
    <QueryClientProvider client={qc}>
      <MantineProvider>{node}</MantineProvider>
    </QueryClientProvider>
  )
}

describe('SettingsBootstrap', () => {
  beforeEach(() => {
    setCurrentTimezone('UTC')
    mockUseGatewaySettings.mockReset()
    // Provide a safe fallback BEFORE resetting the store. SettingsBootstrap
    // subscribes to the timezone store (it is the re-render host), so
    // setTimezone() below can trigger a re-render of a component that
    // is still being torn down by @testing-library/react cleanup. A non-undefined
    // return value prevents the "Cannot destructure 'data' of undefined" crash.
    // Each test overrides this value with its own mockReturnValue() call.
    mockUseGatewaySettings.mockReturnValue({
      data: undefined,
      isLoading: false,
      error: null,
    })
    useTimezoneStore.getState().setTimezone('UTC', false)
    useUnitsStore.getState().setUnits(DEFAULT_UNITS)
  })

  it('sets the current timezone from the query response', () => {
    mockUseGatewaySettings.mockReturnValue({
      data: { gatewayTimezone: 'America/Los_Angeles' },
      isLoading: false,
      error: null,
    })
    render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
    expect(getCurrentTimezone()).toBe('America/Los_Angeles')
  })

  it("falls back to the browser's detected timezone when the backend returns null", () => {
    // Spy on the static resolvedOptions so we get a deterministic IANA
    // value (the test box's actual TZ could be anything). The fallback
    // chain is: gatewayTimezone -> Intl resolvedOptions.timeZone -> 'UTC'.
    const originalDateTimeFormat = Intl.DateTimeFormat
    const fakeResolved = vi
      .spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions')
      .mockReturnValue({
        locale: 'en-US',
        calendar: 'gregory',
        numberingSystem: 'latn',
        timeZone: 'America/Phoenix',
      } as Intl.ResolvedDateTimeFormatOptions)
    try {
      mockUseGatewaySettings.mockReturnValue({
        data: { gatewayTimezone: null },
        isLoading: false,
        error: null,
      })
      render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
      expect(getCurrentTimezone()).toBe('America/Phoenix')
    } finally {
      fakeResolved.mockRestore()
      // Guard against accidental global pollution.
      expect(Intl.DateTimeFormat).toBe(originalDateTimeFormat)
    }
  })

  it('ultimately falls back to UTC if the browser exposes no timezone', () => {
    // Defensive: some embedded WebViews / locked-down browsers leave
    // resolvedOptions().timeZone unset. The chain must still end at UTC.
    const fakeResolved = vi
      .spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions')
      .mockReturnValue({
        locale: 'en-US',
        calendar: 'gregory',
        numberingSystem: 'latn',
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
      } as any)
    try {
      mockUseGatewaySettings.mockReturnValue({
        data: { gatewayTimezone: null },
        isLoading: false,
        error: null,
      })
      render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
      expect(getCurrentTimezone()).toBe('UTC')
    } finally {
      fakeResolved.mockRestore()
    }
  })

  it('renders a splash while loading', () => {
    mockUseGatewaySettings.mockReturnValue({
      data: undefined,
      isLoading: true,
      error: null,
    })
    const { queryByText } = render(
      wrap(<SettingsBootstrap>hidden-child</SettingsBootstrap>)
    )
    expect(queryByText('hidden-child')).toBeNull()
  })

  it('renders children when loaded', () => {
    mockUseGatewaySettings.mockReturnValue({
      data: { gatewayTimezone: 'UTC' },
      isLoading: false,
      error: null,
    })
    const { getByText } = render(
      wrap(<SettingsBootstrap>visible-child</SettingsBootstrap>)
    )
    expect(getByText('visible-child')).toBeTruthy()
  })

  // The gate never holds on an auth error. /gateway/settings requires
  // authentication, so unauthenticated visitors get a 401 (data=undefined,
  // isLoading=false, error=AuthError). If this component held the gate until
  // `data` arrived, /login (a child of this component) would never render and
  // the user could never authenticate to clear the 401 — soft-bricking the app.
  it('renders children when the settings query has settled with an error (e.g., 401 unauthenticated)', () => {
    mockUseGatewaySettings.mockReturnValue({
      data: undefined,
      isLoading: false,
      error: new Error('Unauthorized'),
    })
    const { getByText } = render(
      wrap(<SettingsBootstrap>login-page</SettingsBootstrap>)
    )
    expect(getByText('login-page')).toBeTruthy()
  })

  describe('units hydration', () => {
    it('hydrates units from the settings response', () => {
      mockUseGatewaySettings.mockReturnValue({
        data: {
          gatewayTimezone: 'UTC',
          temperatureUnit: 'F',
          lengthUnit: 'ft',
        },
        isLoading: false,
        error: null,
      })
      render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
      const { temperatureUnit, lengthUnit } = useUnitsStore.getState()
      expect(temperatureUnit).toBe('F')
      expect(lengthUnit).toBe('ft')
    })

    it('collapses unknown unit strings to defaults', () => {
      mockUseGatewaySettings.mockReturnValue({
        data: {
          gatewayTimezone: 'UTC',
          temperatureUnit: 'kelvin',
          lengthUnit: 'yards',
        },
        isLoading: false,
        error: null,
      })
      render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
      const { temperatureUnit, lengthUnit } = useUnitsStore.getState()
      expect(temperatureUnit).toBe(DEFAULT_UNITS.temperatureUnit)
      expect(lengthUnit).toBe(DEFAULT_UNITS.lengthUnit)
    })
  })

  describe('isConfigured flag', () => {
    it('marks isConfigured true when gatewayTimezone is a non-UTC IANA zone', () => {
      mockUseGatewaySettings.mockReturnValue({
        data: { gatewayTimezone: 'America/Los_Angeles' },
        isLoading: false,
        error: null,
      })
      render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
      expect(useTimezoneStore.getState().isConfigured).toBe(true)
    })

    it('marks isConfigured true when gatewayTimezone is explicitly "UTC" (deliberately configured site)', () => {
      // KEY REGRESSION GUARD: a gateway whose operator set timezone to 'UTC'
      // must produce isConfigured: true — it is NOT an unconfigured gateway.
      mockUseGatewaySettings.mockReturnValue({
        data: { gatewayTimezone: 'UTC' },
        isLoading: false,
        error: null,
      })
      render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
      expect(useTimezoneStore.getState().isConfigured).toBe(true)
    })

    it('marks isConfigured false when gatewayTimezone is null (gateway never configured)', () => {
      mockUseGatewaySettings.mockReturnValue({
        data: { gatewayTimezone: null },
        isLoading: false,
        error: null,
      })
      render(wrap(<SettingsBootstrap>child</SettingsBootstrap>))
      expect(useTimezoneStore.getState().isConfigured).toBe(false)
    })
  })
})
