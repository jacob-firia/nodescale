// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Distance Formatter Hook — thin wrapper around makeStaticDistanceFormatter.
 * The hook owns the React subscription to the site units; the factory owns
 * the formatting. Presenters take a DistanceFormatter argument instead.
 */
import { useMemo } from 'react'
import { useUnitsStore } from '../../app/stores/units-store'
import {
  makeStaticDistanceFormatter,
  type DistanceFormatter,
} from '../lib/distance.utils'

export function useDistanceFormatter(): DistanceFormatter {
  const lengthUnit = useUnitsStore(state => state.lengthUnit)
  return useMemo(() => makeStaticDistanceFormatter(lengthUnit), [lengthUnit])
}
