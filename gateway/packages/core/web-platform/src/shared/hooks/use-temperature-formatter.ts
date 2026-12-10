// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Temperature Formatter Hook
 *
 * Provides memoized temperature formatting based on site units.
 * Thin wrapper around `makeStaticFormatter` — the hook owns the React
 * subscription to site units, the factory owns the actual formatting.
 *
 * Consumers that need the bound `TemperatureFormatter` type for prop or
 * presenter signatures should import it directly from
 * `@/shared/lib/temperature.utils`.
 */

import { useMemo } from 'react'
import { useUnitsStore } from '../../app/stores/units-store'
import {
  makeStaticFormatter,
  type TemperatureFormatter,
} from '../lib/temperature.utils'

export function useTemperatureFormatter(): TemperatureFormatter {
  const temperatureUnit = useUnitsStore(state => state.temperatureUnit)

  return useMemo(() => makeStaticFormatter(temperatureUnit), [temperatureUnit])
}
