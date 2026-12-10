// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, type ReactNode } from 'react'
import { PageSkeleton } from '@iot/ui/skeletons'
import { useGatewaySettings } from '../api/settings.queries'
import {
  useTimezoneStore,
  useUnitsStore,
  DEFAULT_UNITS,
} from '../../../app/stores'
import { getBrowserTimezone } from '@iot/ui/shared/lib/timestamp'

interface SettingsBootstrapProps {
  children: ReactNode
}

/**
 * Applies the site timezone from `GET /gateway/settings` to the Zustand
 * timezone store. A store-level subscribe bridge in `timezone-store.ts`
 * propagates the value synchronously to the shared `@iot/ui` module variable,
 * so `currentTimezone` and every `Timestamp` formatter are consistent before
 * any component re-renders.
 *
 * The store-level subscription below (`useTimezoneStore(s => s.timezone)`)
 * makes this component the re-render host for the entire authenticated subtree.
 * A timezone change — at boot or via the settings form mid-session — re-renders
 * this component and cascades through its children, closing the UTC-flash race
 * for every `Timestamp.toString()` / `.format()` / bare `{ts}` JSX expression
 * without requiring per-call-site migration.
 *
 * Render gate: only `isLoading`. We intentionally do NOT gate children on a
 * "timezone applied" flag. `/gateway/settings` requires authentication, so an
 * unauthenticated visitor gets a 401 (`isLoading -> false`, `data === undefined`,
 * `isError === true`). If we held the gate until `data` arrived, the `/login`
 * route — which is a child of this component — would never render and the
 * user could never authenticate.
 *
 * The isConfigured flag distinguishes a gateway deliberately configured to
 * 'UTC' (isConfigured: true) from an unconfigured gateway whose timezone
 * resolved through the browser/UTC fallback chain (isConfigured: false).
 */
export function SettingsBootstrap({
  children,
}: SettingsBootstrapProps): React.ReactElement {
  const { data, isLoading } = useGatewaySettings()

  useEffect(() => {
    if (data) {
      // Preserve the configured-vs-unconfigured distinction BEFORE the fallback
      // chain collapses gatewayTimezone to a concrete string. A site explicitly
      // set to 'UTC' must be treated as configured — only null means "never set".
      const isConfigured = data.gatewayTimezone != null
      const tz = data.gatewayTimezone ?? getBrowserTimezone() ?? 'UTC'
      // Single write: the store's subscribe bridge (timezone-store.ts) calls
      // setCurrentTimezone synchronously — no direct call needed here.
      useTimezoneStore.getState().setTimezone(tz, isConfigured)
      // Units: narrow defensively — unknown strings collapse to the
      // status-quo defaults rather than crashing the subtree.
      useUnitsStore.getState().setUnits({
        temperatureUnit:
          data.temperatureUnit === 'F' ? 'F' : DEFAULT_UNITS.temperatureUnit,
        lengthUnit: data.lengthUnit === 'ft' ? 'ft' : DEFAULT_UNITS.lengthUnit,
      })
    }
  }, [data])

  // LOAD-BEARING subscriptions (see timezone note above): a unit change
  // re-renders this component and the whole authenticated subtree, so every
  // formatter consumer picks up the new units without per-call-site wiring.
  useTimezoneStore(s => s.timezone) // intentionally unused — side-effect only
  useUnitsStore(s => `${s.temperatureUnit}|${s.lengthUnit}`) // intentionally unused — side-effect only

  if (isLoading) {
    return <PageSkeleton fullViewport label="Loading gateway settings" />
  }

  return <>{children}</>
}
