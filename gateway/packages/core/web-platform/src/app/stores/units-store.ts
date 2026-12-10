// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Units Store
 *
 * Single source of truth for the SITE-SCOPED display unit preferences
 * (temperature, length). Hydrated by SettingsBootstrap from
 * GET /gateway/settings — NOT persisted locally: a stale cached unit would
 * disagree with what other operators at the site see (same rationale as
 * timezone-store).
 *
 * Defaults double as the degraded-mode fallback (settings fetch failed):
 * C / m are the units a site starts with. A pack that adds a
 * display unit of its own (the gateway's `PackRegistration.display_units`)
 * keeps it in its own store.
 */
import { create } from 'zustand'
import type { TemperatureUnit } from '../../shared/lib/temperature.utils'
import type { LengthUnit } from '../../shared/lib/distance.utils'

export interface DisplayUnits {
  temperatureUnit: TemperatureUnit
  lengthUnit: LengthUnit
}

interface UnitsState extends DisplayUnits {
  setUnits: (units: DisplayUnits) => void
}

export const DEFAULT_UNITS: DisplayUnits = {
  temperatureUnit: 'C',
  lengthUnit: 'm',
}

export const useUnitsStore = create<UnitsState>()(set => ({
  ...DEFAULT_UNITS,
  // NOTE: zustand `set` without `replace` shallow-merges, preserving this action.
  // Never pass `replace: true` here — it would drop `setUnits` from the store.
  setUnits: units => set(units),
}))
